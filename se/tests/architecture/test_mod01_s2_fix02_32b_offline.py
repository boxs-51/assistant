"""32b mixed-worker PostgreSQL fence — RED-first offline contract.

No migration DDL is applied by this file. SQLite in-memory UoW fixtures
exercise writer stamping only; the PostgreSQL function is inspected using
a fake Alembic operations object, not installed/executed.
"""
from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from pathlib import Path
from sqlalchemy import UniqueConstraint, select

from se.src.application.messages import CanonicalMessageService
from se.src.infrastructure.storage.models.sql.chat_data.session import Message
from se.src.infrastructure.storage.repositories.chat_data.sessions import (
    SessionRepository,
)
from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow
from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import (
    input_request,
)

ROOT = Path(__file__).resolve().parents[3]
MIGRATION_NAME = (
    "se.src.infrastructure.storage.migrations.sql.versions."
    "32b_s2_mixed_writer_fence"
)


def test_32b_linear_child_and_message_model():
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option(
        "script_location",
        str(ROOT / "se/src/infrastructure/storage/migrations/sql"),
    )
    scripts = ScriptDirectory.from_config(config)
    assert scripts.get_current_head() is not None
    assert "32h_s_freeze04_key_retention" in {revision.revision for revision in scripts.walk_revisions()}
    assert scripts.get_revision(
        "32h_s_freeze04_key_retention"
    ).down_revision == "32g_s_freeze03_sql_grant_contract"
    assert scripts.get_revision(
        "32g_s_freeze03_sql_grant_contract"
    ).down_revision == "32f_s_freeze02_recovery_binding"
    assert scripts.get_revision(
        "32f_s_freeze02_recovery_binding"
    ).down_revision == "32e_s_freeze01_terminal_states"
    assert scripts.get_revision(
        "32e_s_freeze01_terminal_states"
    ).down_revision == "32d_s2_auth_grant_epoch"
    assert scripts.get_revision("32d_s2_auth_grant_epoch").down_revision == "32c_s2_chat_lifecycle_source"
    assert scripts.get_revision(
        "32c_s2_chat_lifecycle_source"
    ).down_revision == "32b_s2_mixed_writer_fence"
    assert scripts.get_revision(
        "32b_s2_mixed_writer_fence"
    ).down_revision == "32a_s2_durable_turn_receipts"
    marker = Message.__table__.c.durable_writer_marker
    assert marker.nullable is True
    assert marker.default is None and marker.server_default is None
    assert marker.type.length == 24
    assert not any(
        isinstance(c, UniqueConstraint)
        and {"session_id", "turn_id"} <= {col.name for col in c.columns}
        for c in Message.__table__.constraints
    )


def test_32b_ddl_is_pg_invoker_and_hard_fences_direct_orm():
    migration = importlib.import_module(MIGRATION_NAME)
    operations = []

    class _FakeOp:
        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def add_column(self, table_name, column, **kwargs):
            operations.append(("column", table_name, column, kwargs))

        def execute(self, statement):
            operations.append(("sql", str(statement)))

    with patch.object(migration, "op", _FakeOp()):
        migration.upgrade()

    columns = [record for record in operations if record[0] == "column"]
    assert len(columns) == 1
    assert columns[0][1] == "messages"
    assert columns[0][2].name == "durable_writer_marker"
    assert columns[0][2].nullable and columns[0][2].server_default is None

    ddl = "\n".join(record[1] for record in operations if record[0] == "sql")
    upper = ddl.upper()
    assert "SECURITY INVOKER" in upper
    assert "VOLATILE" in upper
    assert "BEFORE INSERT OR UPDATE" in upper
    assert "FOR EACH ROW" in upper
    assert "FOR UPDATE" in upper
    assert "PUBLIC.CHAT_TURN_RECEIPTS" in upper
    assert "PUBLIC.SESSIONS" in upper
    assert "IS DISTINCT FROM" in upper
    assert "PZ201" in ddl and "PZ202" in ddl and "PZ203" in ddl
    assert "DISABLE TRIGGER" not in upper
    assert "SECURITY DEFINER" not in upper


@pytest.mark.asyncio
async def test_32b_request_and_assistant_are_stamped_and_replay_is_stable():
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())
        attrs = dict(
            session_id="s2-durable-test-session", owner_user_id="synthetic-owner",
            turn_id="s2-test-turn", role="assistant",
            content="synthetic output", durable_output=True,
        )
        first = await service.persist_message(**attrs)
        replay = await service.persist_message(**attrs)
        assert first.id == replay.id
        async with _Uow(sessions) as uow:
            rows = (await uow.session.execute(
                select(Message).where(
                    Message.session_id == "s2-durable-test-session"
                ).order_by(Message.sequence)
            )).scalars().all()
            assert len(rows) == 2
            assert [m.durable_writer_marker for m in rows] == [
                "S2_DURABLE_V1", "S2_DURABLE_V1",
            ]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_32b_legacy_and_conditional_no_receipt_stay_unmarked():
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        raw = input_request()
        for key in ("durable_turn", "policy_fingerprint", "agent_id"):
            raw.pop(key)
        await service.persist_request_messages(**raw)
        await service.persist_message(
            session_id="s2-durable-test-session", turn_id="s2-test-turn",
            role="assistant", content="synthetic legacy",
            durable_output_if_present=True,
        )
        async with _Uow(sessions) as uow:
            messages = (await uow.session.execute(
                select(Message).where(
                    Message.session_id == "s2-durable-test-session"
                )
            )).scalars().all()
            assert len(messages) == 2
            assert all(m.durable_writer_marker is None for m in messages)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_32b_invalid_marker_rejected_before_sequence_increment():
    engine, sessions = await _database()
    try:
        async with _Uow(sessions) as uow:
            await uow.sessions.create_session(
                user_id="synthetic-owner", organization_id=None,
                session_id="s2-durable-test-session",
            )
            await uow.commit()
        with pytest.raises(ValueError, match="marker"):
            async with _Uow(sessions) as uow:
                await uow.sessions.add_message(
                    session_id="s2-durable-test-session",
                    turn_id="bad-marker", role="user",
                    content={"type": "text", "data": "synthetic"},
                    durable_writer_marker="UNTRUSTED",
                )
                await uow.commit()
        async with _Uow(sessions) as uow:
            session = await uow.sessions.get_by_id("s2-durable-test-session")
            assert session.next_message_sequence == 0
            assert not (await uow.sessions.get_messages_by_session_id(
                "s2-durable-test-session"
            ))
    finally:
        await engine.dispose()


@pytest.mark.parametrize("has_evidence", [True, False])
def test_32b_postgresql_downgrade_refuses_data_or_unverified_writers(
    has_evidence,
):
    migration = importlib.import_module(MIGRATION_NAME)
    assert migration.down_revision == "32a_s2_durable_turn_receipts"

    class _FakeBind:
        dialect = SimpleNamespace(name="postgresql")
        def execute(self, sql):
            return SimpleNamespace(
                scalar_one_or_none=lambda: 1 if has_evidence else None,
            )

    class _FakeOp:
        def get_bind(self):
            return _FakeBind()

        def drop_column(self, *args, **kwargs):
            pytest.fail("PostgreSQL hard fence was removed without approval")

    # Neither evidence-bearing PG nor unverified (possibly live) empty PG
    # may drop the function/trigger/marker through automatic downgrade.
    with patch.object(migration, "op", _FakeOp()):
        with pytest.raises(RuntimeError, match="Refusing"):
            migration.downgrade()


def test_32b_sqlite_downgrade_rejects_receipt_data_offline():
    migration = importlib.import_module(MIGRATION_NAME)

    class _FakeBind:
        dialect = SimpleNamespace(name="sqlite")
        def execute(self, sql):
            return SimpleNamespace(scalar_one_or_none=lambda: 1)

    class _FakeOp:
        def get_bind(self):
            return _FakeBind()

        def drop_column(self, *args, **kwargs):
            pytest.fail("Test schema was erased despite receipt data")

    with patch.object(migration, "op", _FakeOp()):
        with pytest.raises(RuntimeError, match="Refusing"):
            migration.downgrade()
