"""S-FREEZE-03 RED-first: SQLSTATE + SQL roles + fail-closed transaction.

Offline, no PostgreSQL contact or DDL. Live lock privileges/races are HOLD.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
import importlib

import pytest
from sqlalchemy.exc import DBAPIError

from se.src.application.messages.sql_failure import classify_sql_failure
from se.src.infrastructure.storage.sql_contracts.chat_permissions import (
    build_reviewed_grant_plan, validate_privilege_contract,
)


class _PgOrig(Exception):
    def __init__(self, code):
        super().__init__("SENSITIVE_SQL_PASSWORD_SENTINEL")
        self.sqlstate = code


def pg_error(code):
    return DBAPIError(
        "SENSITIVE_SQL_QUERY_SENTINEL",
        {"api_key": "SENSITIVE_SQL_PASSWORD_SENTINEL"},
        _PgOrig(code),
    )


@pytest.mark.parametrize(("state", "http", "public_code"), [
    ("PZ201", 409, "DURABLE_MIXED_WRITER_CONFLICT"),
    ("PZ202", 409, "DURABLE_ORIGIN_INVALID"),
    ("PZ203", 409, "DURABLE_ORIGIN_IMMUTABLE"),
    ("PZ204", 409, "GRANT_REASSIGNMENT_BLOCKED"),
    ("42501", 503, "SQL_ROLE_PRIVILEGE_UNAVAILABLE"),
    ("40P01", 503, "SQL_TRANSACTION_CONFLICT"),
    ("40001", 503, "SQL_TRANSACTION_CONFLICT"),
    ("55P03", 503, "SQL_TRANSACTION_CONFLICT"),
    ("57014", 503, "SQL_TRANSACTION_CONFLICT"),
    ("99999", 503, "SQL_AUTHORITY_UNAVAILABLE"),
])
def test_sqlstate_is_normalized_without_sql_details(state, http, public_code):
    public = classify_sql_failure(pg_error(state))
    assert public.status_code == http
    assert public.error_code == public_code
    assert public.retry_agent is False
    assert public.retry_tool is False
    assert public.failure_domain == "MESSAGE_PERSISTENCE"
    assert "SENSITIVE" not in str(public)
    assert "SENSITIVE" not in public.public_message


def test_nested_asyncpg_wrappers_and_invalid_metadata_fail_closed():
    cause = _PgOrig("PZ201")
    outer = RuntimeError("SENSITIVE_OUTER_SENTINEL")
    outer.__cause__ = DBAPIError("statement", {}, cause)
    assert classify_sql_failure(outer).error_code == "DURABLE_MIXED_WRITER_CONFLICT"
    malformed = _PgOrig("PZ201; DROP TABLE messages")
    assert classify_sql_failure(DBAPIError("sql", {}, malformed)).status_code == 503
    assert classify_sql_failure(RuntimeError("PZ201 in string")).status_code == 503


def test_reviewed_sql_grants_explicit_two_roles_and_never_public():
    p = build_reviewed_grant_plan(
        runtime_role="s2_chat_worker", mutation_role="s2_auth_mutator"
    )
    assert p
    commands = "\n".join(p)
    assert "GRANT" in commands
    assert "public.sessions" in commands
    assert "public.members" in commands
    assert "public.chat_turn_receipts" in commands
    assert "public.role_permissions" in commands
    assert "public.member_roles" in commands
    assert "TO \"s2_chat_worker\"" in commands
    assert "TO \"s2_auth_mutator\"" in commands
    assert "TO PUBLIC" not in commands
    assert "SUPERUSER" not in commands
    assert "GRANT INSERT ON public.sessions" in commands
    assert "GRANT INSERT, DELETE ON public.member_roles" in commands
    assert "GRANT UPDATE (auth_grant_epoch) ON public.members" in commands
    assert "GRANT UPDATE ON public.member_roles" not in commands
    assert "BYPASSRLS" not in commands
    assert "SECURITY DEFINER" not in commands
    assert validate_privilege_contract(p)


def test_role_plan_rejects_ambiguous_or_unsafe_role_identifiers():
    for bad in ("", "PUBLIC", "pg_catalog", "pg_read_all_data",
                "pg_signal_backend", 'role"; DROP TABLE members; --'):
        with pytest.raises(ValueError):
            build_reviewed_grant_plan(
                runtime_role=bad, mutation_role="s2_auth_mutator"
            )


def test_32g_is_linear_child_and_preserves_invoker_member_epoch_invariants():
    m = importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions."
        "32g_s_freeze03_sql_grant_contract"
    )
    assert m.down_revision == "32f_s_freeze02_recovery_binding"
    ddl = m._POSTGRES_EPOCH_FENCE.upper()
    assert "AUTH_GRANT_EPOCH" in ddl
    assert "NEW.AUTH_GRANT_EPOCH" in ddl and "OLD.AUTH_GRANT_EPOCH" in ddl
    assert "BEFORE UPDATE" in m._POSTGRES_EPOCH_TRIGGER.upper()
    assert "SECURITY INVOKER" in ddl
    assert "SECURITY DEFINER" not in ddl
    assert "ORDER BY" in m._POSTGRES_SORTED_GRANT_EPOCH.upper()
    assert "FOR UPDATE" in m._POSTGRES_SORTED_GRANT_EPOCH.upper()
    assert "ORDER BY" in m._POSTGRES_SORTED_PERMISSION_EPOCH.upper()
    assert "FOR UPDATE OF M" in m._POSTGRES_SORTED_PERMISSION_EPOCH.upper()
    assert "CREATE OR REPLACE FUNCTION" in m._REPLACE_ROLE_PERMISSION.upper()
    assert "SECURITY INVOKER" in m._REPLACE_ROLE_PERMISSION.upper()


@pytest.mark.asyncio
async def test_sql_uow_rolls_back_without_logging_sql_or_secrets(monkeypatch):
    from se.src.infrastructure.storage.core import unit_of_work
    class FakeCtx:
        __aexit__ = AsyncMock()
    ctx = FakeCtx()
    uow = unit_of_work.SqlAlchemyUnitOfWork.__new__(
        unit_of_work.SqlAlchemyUnitOfWork
    )
    uow._session_ctx = ctx
    uow.session = SimpleNamespace(rollback=AsyncMock())
    uow.rollback = AsyncMock()
    log = []
    monkeypatch.setattr(
        unit_of_work, "logger",
        SimpleNamespace(error=lambda *a, **kw: log.append((a, kw))),
    )
    error = pg_error("PZ201")
    await uow.__aexit__(type(error), error, error.__traceback__)
    uow.rollback.assert_awaited_once()
    ctx.__aexit__.assert_awaited_once()
    assert "SENSITIVE" not in repr(log)
    assert "DBAPIError" in repr(log)


@pytest.mark.asyncio
@pytest.mark.parametrize(("state", "http", "code"), [
    ("PZ201", 409, "DURABLE_MIXED_WRITER_CONFLICT"),
    ("PZ202", 409, "DURABLE_ORIGIN_INVALID"),
    ("PZ203", 409, "DURABLE_ORIGIN_IMMUTABLE"),
    ("PZ204", 409, "GRANT_REASSIGNMENT_BLOCKED"),
    ("42501", 503, "SQL_ROLE_PRIVILEGE_UNAVAILABLE"),
    ("40P01", 503, "SQL_TRANSACTION_CONFLICT"),
])
async def test_session_runtime_sqlstate_maps_to_canonical_failure(
    state, http, code,
):
    from se.tests.architecture.test_mod01_s2_fix02c_durable_runtime import (
        runtime_fixture, admitted_event, emitted,
    )
    engine, factory, runtime, bus = await runtime_fixture()
    runtime.message_service = SimpleNamespace(
        persist_request_messages=AsyncMock(side_effect=pg_error(state)),
    )
    try:
        await runtime._persist_admitted_request(admitted_event())
        failures = emitted(bus, "provider.failed")
        assert len(failures) == 1
        assert failures[0].payload["error_code"] == code
        assert failures[0].payload["status_code"] == http
        assert failures[0].payload["retryable"] is False
        assert "SENSITIVE" not in repr(failures[0].payload)
        assert not emitted(bus, "session.event.loaded")
    finally:
        await engine.dispose()


def test_grant_manifest_rejects_extra_admin_or_acl_escalation():
    from se.src.infrastructure.storage.sql_contracts.chat_permissions import (
        privilege_readback_sql,
    )
    plan = build_reviewed_grant_plan(
        runtime_role="s2_chat_worker", mutation_role="s2_auth_mutator",
    )
    assert not validate_privilege_contract(
        (*plan, 'GRANT DELETE ON public.members TO "s2_chat_worker";')
    )
    assert not validate_privilege_contract(
        ('GRANT ALL PRIVILEGES ON public.sessions TO "s2_chat_worker";',)
    )
    probe = privilege_readback_sql()
    assert "has_table_privilege" in probe
    assert "has_column_privilege" in probe
    assert "auth_grant_epoch" in probe
    assert "UPDATE" in probe
    assert "GRANT " not in probe
    assert "current_user" in probe


def test_auth_mutation_acl_readback_is_separate_and_read_only():
    from se.src.infrastructure.storage.sql_contracts.chat_permissions import (
        privilege_readback_sql,
    )
    runtime = privilege_readback_sql()
    mutation = privilege_readback_sql("mutation")
    assert "auth_grant_epoch" in mutation
    assert "role_permissions" in mutation
    assert "agent_executions" not in mutation
    assert "agent_executions" in runtime
    assert all(x not in mutation.upper() for x in (
        "GRANT ", "REVOKE ", "UPDATE PUBLIC", "DELETE FROM"
    ))
    with pytest.raises(ValueError):
        privilege_readback_sql("untrusted")


def test_sql_role_readback_rejects_missing_duplicate_and_escalated_authority():
    from se.src.infrastructure.storage.sql_contracts.chat_permissions import (
        expected_privilege_keys, validate_privilege_readback,
        privilege_readback_sql,
    )
    keys = expected_privilege_keys("runtime")
    assert "role:not_superuser" in keys
    assert "role:not_bypassrls" in keys
    assert "table:chat_turn_outbox:INSERT" in keys
    assert "column:chat_turn_outbox.delivered_at:UPDATE" in keys
    assert "column:users.status:SELECT" in keys
    mutation = expected_privilege_keys("mutation")
    assert "table:member_roles:DELETE" in mutation
    assert "table:role_permissions:INSERT" in mutation
    assert "column:members.auth_grant_epoch:UPDATE" in mutation
    valid = [(k, True) for k in keys]
    assert validate_privilege_readback(valid, "runtime") is True
    assert validate_privilege_readback(valid[:-1], "runtime") is False
    assert validate_privilege_readback(valid + [valid[0]], "runtime") is False
    assert validate_privilege_readback(
        [(k, False if k == "role:not_superuser" else True) for k in keys],
        "runtime"
    ) is False
    assert validate_privilege_readback(
        [(k, 1) for k in keys], "runtime"
    ) is False
    query = privilege_readback_sql("runtime")
    assert "pg_catalog.pg_roles" in query
    assert "rolsuper" in query and "rolbypassrls" in query
    assert "EXECUTE " not in query and "GRANT " not in query
