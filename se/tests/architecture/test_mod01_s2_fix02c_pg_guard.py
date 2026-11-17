"""Non-destructive S2-FIX-02C PostgreSQL readiness contract."""
import json

import pytest

from tools.s2_fix02c_pg_preflight import assess, validate_isolated_pg_url


@pytest.mark.parametrize("unsafe", [
    "sqlite+aiosqlite:///tmp.db",
    "postgresql+asyncpg://s2_fix02c_testrole@remote.example:55432/s2_fix02c_testdb",
    "postgresql+asyncpg://s2_fix02c_testrole@localhost:5432/s2_fix02c_testdb",
    "postgresql+asyncpg://s2_fix02c_testrole@localhost:55432/assistant",
    "postgresql+asyncpg://postgres@localhost:55432/s2_fix02c_testdb",
    "postgresql+asyncpg://s2_fix02c_testrole@localhost:55432/s2_fix02c_testdb?sslmode=disable",
])
def test_pg_guard_rejects_unsafe_dsn(unsafe):
    with pytest.raises(ValueError):
        validate_isolated_pg_url(unsafe)


def test_pg_guard_allows_only_test_owned_loopback_namespace():
    url = validate_isolated_pg_url(
        "postgresql+asyncpg://s2_fix02c_testrole:synthetic_placeholder"
        "@127.0.0.1:55432/s2_fix02c_testdb"
    )
    assert url.database == "s2_fix02c_testdb"
    assert url.username == "s2_fix02c_testrole"


def test_pg_readiness_no_secret_or_real_contact():
    secret = "synthetic_not_a_real_pg_password"
    evidence = assess({
        "S2_FIX02C_PG_TEST_ENABLED": "1",
        "S2_FIX02C_PG_REQUIRE_BACKEND": "1",
        "S2_FIX02C_PG_TEST_DSN": (
            "postgresql+asyncpg://s2_fix02c_testrole:" + secret +
            "@127.0.0.1:55432/s2_fix02c_testdb"
        ),
    }, driver_present=True)
    assert evidence["status"] == "READY_FOR_DB_ATTESTATION"
    assert evidence["db_contacted"] is False
    assert evidence["ddl_executed"] is False
    assert secret not in json.dumps(evidence)
    assert "postgresql+asyncpg://" not in json.dumps(evidence)


def test_pg_missing_backend_reports_explicit_hold_without_credentials():
    evidence = assess({}, driver_present=False)
    assert evidence["status"] == "HOLD"
    assert set(evidence["missing"]) == {
        "enabled", "require_backend",
        "dedicated_loopback_database_and_role", "asyncpg_driver",
    }
    assert evidence["pg_tests_executed"] is False



def test_pg_ddl_fixture_is_pinned_to_five_base_and_two_optional_tables():
    """Never let a migration test expand into a full production schema DROP."""
    from se.tests.integration.mod01_s2_fix02c_durable_pg_red_oracles import (
        _fixture_tables,
    )
    base = {table.name for table in _fixture_tables(include_receipts=False)}
    all_owned = {table.name for table in _fixture_tables(include_receipts=True)}
    assert base == {
        "users", "organizations", "projects", "sessions", "messages",
    }
    assert all_owned == base | {
        "chat_turn_receipts", "chat_turn_outputs",
    }
