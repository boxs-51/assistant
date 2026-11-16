"""Read-only R14-PG-01 Windows readiness check; never contacts a database.

Do not print database URLs, credentials, environment values or passwords.
This is a preparation gate, never evidence of PostgreSQL parity.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil


def assess_readiness(env=None, *, driver_present=None, binaries=None):
    env = os.environ if env is None else env
    if driver_present is None:
        driver_present = importlib.util.find_spec("asyncpg") is not None
    if binaries is None:
        binaries = {
            name: shutil.which(name) is not None
            for name in ("pg_ctl", "initdb", "psql")
        }
    required = env.get("R14_PG01_REQUIRE_BACKEND") == "1"
    enabled = env.get("R14_PG01_TEST_ENABLED") == "1"
    raw_dsn = env.get("R14_PG01_TEST_DSN", "")
    valid_dsn = False
    if raw_dsn:
        # Reuse the exact fixture parser instead of a second DSN policy.
        from se.tests.integration.test_r14_pg01_postgres_races import (
            _validate_pg01_url,
        )
        try:
            _validate_pg01_url(raw_dsn)
        except (ValueError, TypeError):
            pass
        else:
            valid_dsn = True

    checks = {
        "required_backend_flag": required,
        "test_opt_in_flag": enabled,
        "dedicated_loopback_dsn_valid": valid_dsn,
        "asyncpg_installed": bool(driver_present),
        "local_pg_ctl_present": bool(binaries.get("pg_ctl")),
        "local_initdb_present": bool(binaries.get("initdb")),
        "local_psql_present": bool(binaries.get("psql")),
    }
    missing = [name for name, ok in checks.items() if not ok]
    return {
        "status": "HOLD" if missing else "READY_FOR_LOCAL_ATTESTATION",
        "checks": checks,
        "missing": missing,
        "database_contacted": False,
        "ddl_executed": False,
        "pg_race_tests_executed": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only R14-PG-01 PostgreSQL test readiness"
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="exit code 2 if any readiness precondition is missing",
    )
    args = parser.parse_args(argv)
    evidence = assess_readiness()
    print(json.dumps(evidence, indent=2, sort_keys=True))
    if args.strict and evidence["status"] == "HOLD":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
