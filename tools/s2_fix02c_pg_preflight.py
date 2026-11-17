"""S2-FIX-02C test-only PostgreSQL readiness. No DB access, no secret prints."""
from __future__ import annotations

import argparse
from importlib.util import find_spec
import json
import os
import re
from sqlalchemy.engine import make_url


def validate_isolated_pg_url(raw: str):
    try:
        url = make_url(raw)
    except Exception:
        raise ValueError("S2 isolated PostgreSQL URL is malformed") from None
    if url.drivername != "postgresql+asyncpg":
        raise ValueError("S2 needs postgresql+asyncpg")
    if (url.host or "").lower() not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("S2 PostgreSQL must be loopback-only")
    if url.port is None or not 55000 <= url.port <= 55999:
        raise ValueError("S2 PostgreSQL requires dedicated port 55000..55999")
    if not re.fullmatch(r"s2_fix02c_[a-z0-9_]{6,}", url.database or ""):
        raise ValueError("S2 PostgreSQL DB must be exclusively named")
    if not re.fullmatch(r"s2_fix02c_[a-z0-9_]{6,}", url.username or ""):
        raise ValueError("S2 PostgreSQL role must be exclusively named")
    if url.query:
        raise ValueError("S2 PostgreSQL URL query options are disallowed")
    return url


def assess(env=None, driver_present=None):
    env = os.environ if env is None else env
    if driver_present is None:
        driver_present = find_spec("asyncpg") is not None
    dsn_ok = False
    if env.get("S2_FIX02C_PG_TEST_DSN"):
        try:
            validate_isolated_pg_url(env["S2_FIX02C_PG_TEST_DSN"])
        except ValueError:
            pass
        else:
            dsn_ok = True
    gates = {
        "enabled": env.get("S2_FIX02C_PG_TEST_ENABLED") == "1",
        "require_backend": env.get("S2_FIX02C_PG_REQUIRE_BACKEND") == "1",
        "dedicated_loopback_database_and_role": dsn_ok,
        "asyncpg_driver": bool(driver_present),
    }
    return {
        "status": "READY_FOR_DB_ATTESTATION" if all(gates.values()) else "HOLD",
        "gates": gates,
        "missing": [name for name, value in gates.items() if not value],
        "db_contacted": False,
        "ddl_executed": False,
        "pg_tests_executed": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    outcome = assess()
    print(json.dumps(outcome, indent=2, sort_keys=True))
    return 2 if args.strict and outcome["status"] == "HOLD" else 0


if __name__ == "__main__":
    raise SystemExit(main())
