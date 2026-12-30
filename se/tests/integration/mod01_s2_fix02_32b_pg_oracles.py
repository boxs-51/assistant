"""FIX-02 32b PostgreSQL trigger acceptance (explicit opt-in, not auto-collected).

This creates the trigger/function ONLY in an uncommitted transaction on the
strictly isolated S2 Test PostgreSQL fixture; ROLLBACK removes the DDL.
Never run on default, shared, R14, Main or production databases.
These are single-backend SQLSTATE controls, not old/new process race proof.
"""
from __future__ import annotations

import importlib

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from se.src.application.messages import CanonicalMessageService
from se.tests.architecture.test_f4_message_asset_integration import _Uow
from se.src.infrastructure.storage.models.sql.chat_data.session import Message
from se.tests.integration.mod01_s2_fix02c_durable_pg_red_oracles import (
    _seed_user_and_session,
    isolated_postgres,
)

MIGRATION = importlib.import_module(
    "se.src.infrastructure.storage.migrations.sql.versions."
    "32b_s2_mixed_writer_fence"
)
SESSION = "s2-pg-synthetic-session"
OWNER = "s2-pg-synthetic-owner"
TURN = "s2-pg-32b-durable"
LEGACY = "s2-pg-32b-legacy"

INSERT = text(
    "INSERT INTO public.messages "
    "(id,session_id,role,content,turn_id,sequence,durable_writer_marker) "
    "VALUES (:id,:sid,'assistant','{}',:tid,:seq,:marker)"
)


def _sqlstate(exc):
    cursor = exc
    for _ in range(5):
        if cursor is None:
            break
        found = getattr(cursor, "sqlstate", None) or getattr(cursor, "pgcode", None)
        if found:
            return str(found)
        cursor = getattr(cursor, "orig", None) or getattr(cursor, "__cause__", None)
    return None


async def _reject(session, *, statement, params, state):
    # Each error is confined to a SAVEPOINT; PG transaction stays usable.
    with pytest.raises(DBAPIError) as captured:
        async with session.begin_nested():
            await session.execute(statement, params)
    assert _sqlstate(captured.value) == state, (
        "Expected sanitized SQLSTATE for the 32b trigger"
    )


async def _reject_orm(session, message, state):
    with pytest.raises(DBAPIError) as captured:
        async with session.begin_nested():
            session.add(message)
            await session.flush()
    assert _sqlstate(captured.value) == state


@pytest.mark.asyncio
async def test_pg_32b_trigger_fences_legacy_insert_and_identity_update():
    async with isolated_postgres() as factory:
        await _seed_user_and_session(factory)
        service = CanonicalMessageService(lambda: _Uow(factory))
        await service.persist_request_messages(
            session_id=SESSION, owner_user_id=OWNER, organization_id=None,
            messages=[{"role": "user", "content": "synthetic PG 32b"}],
            turn_id=TURN, durable_turn=True,
            policy_fingerprint="a" * 64, agent_id="agent-coordinator",
        )

        async with factory() as session:
            try:
                # DDL and all test DML remain in ONE uncommitted transaction.
                await session.execute(text(MIGRATION._PG_TRIGGER_FUNCTION))
                await session.execute(text(MIGRATION._PG_TRIGGER))

                await _reject_orm(session, Message(
                    id="32b-illegal-orm", session_id=SESSION,
                    role="assistant", content="{}", turn_id=TURN,
                    sequence=2, durable_writer_marker=None,
                ), "PZ201")

                await _reject(
                    session, statement=INSERT,
                    params=dict(id="32b-illegal-legacy", sid=SESSION,
                                tid=TURN, seq=2, marker=None),
                    state="PZ201",
                )
                await _reject_orm(session, Message(
                    id="32b-illegal-orm", session_id=SESSION,
                    role="assistant", content="{}", turn_id=TURN,
                    sequence=2, durable_writer_marker=None,
                ), "PZ201")

                await _reject(
                    session, statement=INSERT,
                    params=dict(id="32b-illegal-orphan", sid=SESSION,
                                tid=LEGACY, seq=2, marker="S2_DURABLE_V1"),
                    state="PZ202",
                )
                await _reject_orm(session, Message(
                    id="32b-illegal-orm", session_id=SESSION,
                    role="assistant", content="{}", turn_id=TURN,
                    sequence=2, durable_writer_marker=None,
                ), "PZ201")

                await _reject(
                    session, statement=INSERT,
                    params=dict(id="32b-illegal-marker", sid=SESSION,
                                tid=TURN, seq=2, marker="FAKE_DURABLE"),
                    state="PZ202",
                )

                # A legacy Message in a different turn remains legal.
                await session.execute(INSERT, dict(
                    id="32b-legitimate-legacy", sid=SESSION,
                    tid=LEGACY, seq=2, marker=None,
                ))

                await _reject(
                    session,
                    statement=text(
                        "UPDATE public.messages SET turn_id=:new_turn "
                        "WHERE id=:id AND session_id=:sid"
                    ),
                    params=dict(new_turn=TURN, id="32b-legitimate-legacy",
                                sid=SESSION),
                    state="PZ203",
                )
                await _reject(
                    session,
                    statement=text(
                        "UPDATE public.messages "
                        "SET durable_writer_marker='S2_DURABLE_V1' "
                        "WHERE id=:id"
                    ),
                    params=dict(id="32b-legitimate-legacy"),
                    state="PZ203",
                )
                # Content-only editing does not change identity/marker.
                await session.execute(text(
                    "UPDATE public.messages SET content='{}' "
                    "WHERE id='32b-legitimate-legacy'"
                ))
                # The marker is not a secret; the DB fence tests existence
                # of receipt, while Agent admission is enforced by the app.
                await session.execute(INSERT, dict(
                    id="32b-stamped-durable", sid=SESSION,
                    tid=TURN, seq=3, marker="S2_DURABLE_V1",
                ))
            finally:
                # Even on exception, leave no trigger/function/table data.
                await session.rollback()

        async with factory() as session:
            rows = (await session.execute(text(
                "SELECT id FROM public.messages WHERE session_id=:sid "
                "ORDER BY sequence"
            ), {"sid": SESSION})).scalars().all()
            assert len(rows) == 1
            assert "32b-legitimate-legacy" not in rows
            assert "32b-stamped-durable" not in rows
            assert (await session.execute(text(
                "SELECT to_regprocedure("
                "'public.s2_guard_message_durable_origin_v1()')"
            ))).scalar_one() is None
            await session.rollback()
