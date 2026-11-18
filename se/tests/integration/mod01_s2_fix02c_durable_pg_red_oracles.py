"""S2-FIX-02C proposed durable-turn PostgreSQL RED acceptance.

Explicit invocation only (non-test_ filename). Destructive fixture is allowed
ONLY on dedicated EMPTY loopback S2 database and nonprivileged owner role.
Never share R14, production, default PostgreSQL or a user database.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hashlib
import os
import re

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tools.s2_fix02c_pg_preflight import assess, validate_isolated_pg_url
from se.src.application.messages.service import CanonicalMessageService
from se.tests.architecture.test_f4_message_asset_integration import (
    Base, _Uow,
)


TABLE_NAMES = frozenset({
    "users", "organizations", "projects", "sessions", "messages",
})
OPTIONAL_RECEIPT_TABLE_NAMES = frozenset({
    "chat_turn_receipts", "chat_turn_outputs",
})


def _require_test_db():
    readiness = assess()
    if readiness["status"] != "READY_FOR_DB_ATTESTATION":
        if os.getenv("S2_FIX02C_PG_REQUIRE_BACKEND") == "1":
            pytest.fail("S2 PostgreSQL HOLD: isolated test prerequisites missing", pytrace=False)
        pytest.skip("S2 PostgreSQL HOLD: no verified dedicated test backend")
    return validate_isolated_pg_url(os.environ["S2_FIX02C_PG_TEST_DSN"])


def _fixture_tables(include_receipts=True):
    missing = TABLE_NAMES - set(Base.metadata.tables)
    if missing:
        pytest.fail("S2 test-owned SQL table metadata missing", pytrace=False)
    selected = TABLE_NAMES
    if include_receipts:
        selected = selected | (OPTIONAL_RECEIPT_TABLE_NAMES & set(Base.metadata.tables))
    tables = tuple(Base.metadata.tables[name] for name in sorted(selected))
    for table in tables:
        assert table.schema is None, "only public schema is accepted"
        for fk in table.foreign_keys:
            assert fk.column.table.name in selected, (
                "S2 fixture FK dependency scope changed: explicit review needed"
            )
    return tables


@asynccontextmanager
async def isolated_postgres(*, include_receipts=True):
    url = _require_test_db()
    engine = create_async_engine(
        url, pool_pre_ping=True,
        connect_args={"server_settings": {
            "statement_timeout": "20000", "lock_timeout": "5000",
        }},
    )
    try:
        try:
            lock_conn = await engine.connect()
        except Exception:
            pytest.fail("S2 PostgreSQL isolated database cannot be contacted", pytrace=False)
        async with lock_conn:
            key = int.from_bytes(
                hashlib.sha256(
                    ("S2_FIX02C_exclusive:" + url.database).encode()
                ).digest()[:8],
                byteorder="big", signed=True,
            )
            obtained = False
            created = False
            tables = _fixture_tables(include_receipts=include_receipts)
            try:
                async with lock_conn.begin():
                    row = (await lock_conn.execute(text(
                        "SELECT current_database(), current_user, "
                        "host(inet_server_addr()), pg_get_userbyid(d.datdba), "
                        "r.rolsuper, r.rolcreatedb, r.rolcreaterole, "
                        "r.rolreplication, r.rolbypassrls "
                        "FROM pg_catalog.pg_database d "
                        "JOIN pg_catalog.pg_roles r ON r.rolname=current_user "
                        "WHERE d.datname=current_database()"
                    ))).one()
                    db_name, role, addr, owner, *privileges = row
                    if (
                        db_name != url.database or role != url.username
                        or owner != role
                        or not re.fullmatch(r"s2_fix02c_[a-z0-9_]{6,}", role)
                        or addr not in ("127.0.0.1", "::1")
                        or any(privileges)
                    ):
                        pytest.fail(
                            "S2 test PostgreSQL DB/role attestation failed; no DDL",
                            pytrace=False,
                        )
                    acquired = bool((await lock_conn.execute(
                        text("SELECT pg_try_advisory_lock(:key)"), {"key": key}
                    )).scalar_one())
                    if not acquired:
                        pytest.fail(
                            "S2 isolated database already locked; no DDL",
                            pytrace=False,
                        )
                    obtained = True
                    occupied = int((await lock_conn.execute(text(
                        "SELECT "
                        "(SELECT count(*) FROM pg_catalog.pg_class c "
                        " JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
                        " WHERE n.nspname='public') + "
                        "(SELECT count(*) FROM pg_catalog.pg_proc p "
                        " JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace "
                        " WHERE n.nspname='public') + "
                        "(SELECT count(*) FROM pg_catalog.pg_type t "
                        " JOIN pg_catalog.pg_namespace n ON n.oid=t.typnamespace "
                        " WHERE n.nspname='public' AND t.typtype IN ('e','d','r','m')) + "
                        "(SELECT count(*) FROM pg_catalog.pg_extension "
                        " WHERE extname <> 'plpgsql') + "
                        "(SELECT count(*) FROM pg_catalog.pg_namespace n "
                        " WHERE n.nspname NOT IN "
                        " ('public','pg_catalog','information_schema') "
                        " AND n.nspname NOT LIKE 'pg_temp_%' "
                        " AND n.nspname NOT LIKE 'pg_toast%')"
                    ))).scalar_one())
                    if occupied:
                        pytest.fail(
                            "S2 isolated DB is not empty; refusing fixture DDL",
                            pytrace=False,
                        )
                # No existing non-system objects; this fixture owns only pinned tables.
                async with engine.begin() as connection:
                    await connection.run_sync(
                        lambda sync: Base.metadata.create_all(
                            sync, tables=tables, checkfirst=False,
                        )
                    )
                created = True
                factory = async_sessionmaker(engine, expire_on_commit=False)
                yield factory
            finally:
                if created:
                    # All tables are fixture-owned: the DB was attested EMPTY.
                    # Also clean up optional receipts made by a migration test,
                    # even if an exception occurred before that test downgraded.
                    cleanup_tables = _fixture_tables(include_receipts=True)
                    async with engine.begin() as connection:
                        await connection.run_sync(
                            lambda sync: Base.metadata.drop_all(
                                sync, tables=cleanup_tables, checkfirst=True,
                            )
                        )
                if obtained:
                    # Advisory lock is connection-scoped, not a SQL row lock.
                    released = bool((await lock_conn.execute(
                        text("SELECT pg_advisory_unlock(:key)"), {"key": key}
                    )).scalar_one())
                    await lock_conn.commit()
                    if not released:
                        pytest.fail("S2 exclusive lock release failed", pytrace=False)
    finally:
        await engine.dispose()


async def _seed_user_and_session(factory, session_id="s2-pg-synthetic-session"):
    async with _Uow(factory) as uow:
        await uow.session.execute(text(
            "INSERT INTO users (id,email,password_hash) VALUES "
            "(:id,:email,:hash)"
        ), {
            "id": "s2-pg-synthetic-owner",
            "email": "s2-pg-synthetic@example.invalid",
            "hash": "not-a-real-password-hash",
        })
        await uow.sessions.create_session(
            session_id=session_id,
            user_id="s2-pg-synthetic-owner",
            organization_id=None,
        )
        await uow.commit()


@pytest.mark.asyncio
async def test_pg_red_schema_receipt_model_is_explicit_and_not_in_messages():
    async with isolated_postgres():
        assert "chat_turn_receipts" in Base.metadata.tables
        assert "chat_turn_outputs" in Base.metadata.tables


@pytest.mark.asyncio
async def test_pg_red_replayed_request_only_one_durable_message():
    async with isolated_postgres() as factory:
        await _seed_user_and_session(factory)
        service = CanonicalMessageService(lambda: _Uow(factory))
        payload = dict(
            session_id="s2-pg-synthetic-session",
            owner_user_id="s2-pg-synthetic-owner",
            organization_id=None,
            messages=[{"role": "user", "content": "synthetic request"}],
            turn_id="synthetic-turn-one",
            durable_turn=True, policy_fingerprint="a" * 64,
            agent_id="agent-coordinator",
        )
        await service.persist_request_messages(**payload)
        await service.persist_request_messages(**payload)
        async with _Uow(factory) as uow:
            saved = await uow.sessions.get_messages_by_session_id(
                "s2-pg-synthetic-session"
            )
        assert len(saved) == 1, "PostgreSQL duplicate turn was committed"


@pytest.mark.asyncio
async def test_pg_red_parallel_distinct_connection_request_claim_once():
    async with isolated_postgres() as factory:
        await _seed_user_and_session(factory)
        service = CanonicalMessageService(lambda: _Uow(factory))
        payload = dict(
            session_id="s2-pg-synthetic-session",
            owner_user_id="s2-pg-synthetic-owner",
            organization_id=None,
            messages=[{"role": "user", "content": "concurrent synthetic"}],
            turn_id="synthetic-turn-parallel",
            durable_turn=True, policy_fingerprint="a" * 64,
            agent_id="agent-coordinator",
        )
        await asyncio.wait_for(asyncio.gather(
            service.persist_request_messages(**payload),
            service.persist_request_messages(**payload),
        ), timeout=10)
        async with _Uow(factory) as uow:
            saved = await uow.sessions.get_messages_by_session_id(
                "s2-pg-synthetic-session"
            )
        assert len(saved) == 1, "parallel workers appended duplicate turn"


@pytest.mark.asyncio
async def test_pg_red_replayed_assistant_result_only_one_output():
    async with isolated_postgres() as factory:
        await _seed_user_and_session(factory)
        service = CanonicalMessageService(lambda: _Uow(factory))
        await service.persist_request_messages(
            session_id="s2-pg-synthetic-session",
            owner_user_id="s2-pg-synthetic-owner",
            organization_id=None,
            turn_id="synthetic-assistant-turn",
            messages=[{"role": "user", "content": "synthetic input"}],
            durable_turn=True, policy_fingerprint="a" * 64,
            agent_id="agent-coordinator",
        )
        attrs = dict(
            session_id="s2-pg-synthetic-session",
            owner_user_id="s2-pg-synthetic-owner",
            role="assistant",
            content="synthetic assistant result",
            turn_id="synthetic-assistant-turn",
            durable_output=True, output_slot="assistant.final.0",
        )
        await service.persist_message(**attrs)
        await service.persist_message(**attrs)
        async with _Uow(factory) as uow:
            saved = await uow.sessions.get_messages_by_session_id(
                "s2-pg-synthetic-session"
            )
        assert len(saved) == 2, "replayed provider output committed twice"
        assert sum(m.role == "assistant" for m in saved) == 1


@pytest.mark.asyncio
async def test_pg_rollback_injected_failure_does_not_leave_partial_message():
    async with isolated_postgres() as factory:
        await _seed_user_and_session(factory)

        class InjectedPrecommitFailureUow(_Uow):
            async def commit(self):
                raise RuntimeError("synthetic failure before commit")

        service = CanonicalMessageService(
            lambda: InjectedPrecommitFailureUow(factory)
        )
        with pytest.raises(RuntimeError, match="synthetic failure"):
            await service.persist_request_messages(
                session_id="s2-pg-synthetic-session",
                owner_user_id="s2-pg-synthetic-owner",
                organization_id=None,
                messages=[{"role": "user", "content": "rollback test"}],
                turn_id="synthetic-rollback-turn",
                durable_turn=True, policy_fingerprint="a" * 64,
                agent_id="agent-coordinator",
            )
        async with _Uow(factory) as uow:
            saved = await uow.sessions.get_messages_by_session_id(
                "s2-pg-synthetic-session"
            )
        assert saved == []


@pytest.mark.asyncio
async def test_pg_red_changed_same_turn_payload_is_typed_conflict():
    async with isolated_postgres() as factory:
        await _seed_user_and_session(factory)
        service = CanonicalMessageService(lambda: _Uow(factory))
        attrs = dict(
            session_id="s2-pg-synthetic-session",
            owner_user_id="s2-pg-synthetic-owner",
            organization_id=None,
            turn_id="synthetic-conflicting-turn",
            durable_turn=True, policy_fingerprint="a" * 64,
            agent_id="agent-coordinator",
        )
        await service.persist_request_messages(
            **attrs, messages=[{"role": "user", "content": "approved payload"}],
        )
        from se.src.application.messages import MessageTurnConflictError
        with pytest.raises(MessageTurnConflictError):
            await service.persist_request_messages(
                **attrs, messages=[{"role": "user", "content": "changed payload"}],
            )
        async with _Uow(factory) as uow:
            saved = await uow.sessions.get_messages_by_session_id(
                "s2-pg-synthetic-session"
            )
        assert len(saved) == 1


@pytest.mark.asyncio
async def test_pg_foreign_owner_denial_does_not_change_prior_turn():
    from se.src.application.messages import MessageSessionAccessDeniedError

    async with isolated_postgres() as factory:
        await _seed_user_and_session(factory)
        service = CanonicalMessageService(lambda: _Uow(factory))
        with pytest.raises(MessageSessionAccessDeniedError):
            await service.persist_request_messages(
                session_id="s2-pg-synthetic-session",
                owner_user_id="s2-pg-foreign-owner",
                organization_id=None,
                turn_id="synthetic-foreign-turn",
                durable_turn=True, policy_fingerprint="a" * 64,
                agent_id="agent-coordinator",
                messages=[{"role": "user", "content": "unauthorized"}],
            )
        async with _Uow(factory) as uow:
            saved = await uow.sessions.get_messages_by_session_id(
                "s2-pg-synthetic-session"
            )
        assert saved == []
