"""R14-PG-01 preflight: no network access, secrets or database mutation."""
from __future__ import annotations

import json

from tools import r14_pg01_preflight as preflight


def test_preflight_missing_components_is_explicit_hold():
    evidence = preflight.assess_readiness(
        {}, driver_present=False,
        binaries={"pg_ctl": False, "initdb": False, "psql": False},
    )
    assert evidence["status"] == "HOLD"
    assert len(evidence["missing"]) == 7
    assert evidence["database_contacted"] is False
    assert evidence["ddl_executed"] is False
    assert evidence["pg_race_tests_executed"] is False


def test_preflight_valid_dsn_is_not_disclosed():
    secret = "synthetic_NOT_A_REAL_PASSWORD"
    env = {
        "R14_PG01_TEST_ENABLED": "1",
        "R14_PG01_REQUIRE_BACKEND": "1",
        "R14_PG01_TEST_DSN": (
            "postgresql+asyncpg://tester:" + secret +
            "@127.0.0.1:55432/r14_pg01_isolated"
        ),
    }
    evidence = preflight.assess_readiness(
        env, driver_present=True,
        binaries={"pg_ctl": True, "initdb": True, "psql": True},
    )
    assert evidence["status"] == "READY_FOR_LOCAL_ATTESTATION"
    assert evidence["missing"] == []
    assert secret not in json.dumps(evidence)
    assert "postgresql+asyncpg://" not in json.dumps(evidence)
    assert evidence["database_contacted"] is False


def test_preflight_rejects_default_pg_port_without_leaking_credentials():
    evidence = preflight.assess_readiness(
        {
            "R14_PG01_TEST_ENABLED": "1",
            "R14_PG01_REQUIRE_BACKEND": "1",
            "R14_PG01_TEST_DSN": (
                "postgresql+asyncpg://u:NOT_A_SECRET"
                "@localhost:5432/r14_pg01_isolated"
            ),
        },
        driver_present=True,
        binaries={"pg_ctl": True, "initdb": True, "psql": True},
    )
    assert evidence["status"] == "HOLD"
    assert evidence["missing"] == ["dedicated_loopback_dsn_valid"]
    assert "NOT_A_SECRET" not in json.dumps(evidence)


def test_preflight_strict_has_distinct_nonzero_exit(monkeypatch, capsys):
    monkeypatch.setattr(
        preflight, "assess_readiness",
        lambda: {"status": "HOLD", "missing": ["asyncpg_installed"]},
    )
    assert preflight.main(["--strict"]) == 2
    output = capsys.readouterr().out
    assert '"status": "HOLD"' in output


def test_preflight_dsn_parsing_does_not_import_integration_suite(monkeypatch):
    import builtins
    original = builtins.__import__
    def forbid_test_module(name, *args, **kwargs):
        if name.startswith("se.tests.integration.test_r14_pg01_postgres_races"):
            raise AssertionError("preflight must not import heavy integration module")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", forbid_test_module)
    outcome = preflight.assess_readiness(
        {"R14_PG01_TEST_ENABLED": "1",
         "R14_PG01_REQUIRE_BACKEND": "1",
         "R14_PG01_TEST_DSN":
             "postgresql+asyncpg://runner@127.0.0.1:55432/r14_pg01_isolated"},
        driver_present=True,
        binaries={"pg_ctl": True, "initdb": True, "psql": True},
    )
    assert outcome["status"] == "READY_FOR_LOCAL_ATTESTATION"
