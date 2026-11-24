"""Read-only first-run gate for an existing personal SQLite database.

No migration, create_all, database creation, or modification to existing
legacy Server lifespan. Use before binding a personal-only listener.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3

from .infrastructure.config.schemas import ConfigSchema
from .personal_storage import _inspect, _readonly


def _canonical_alembic_head() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    root=Path(__file__).resolve().parents[2]
    configuration=Config(str(root/"alembic.ini"))
    configuration.set_main_option(
        "script_location",str(root/"se/src/infrastructure/storage/migrations/sql")
    )
    heads=ScriptDirectory.from_config(configuration).get_heads()
    if len(heads)!=1:
        raise ValueError("Personal SQLite migration chain is not single-head.")
    return heads[0]


def assert_personal_database_ready(config: ConfigSchema) -> dict:
    """Fail closed if the canonical SQLite store is absent/inconsistent."""
    if config.gateway.host != "127.0.0.1" or not config.auth.enable or config.auth.allow_guest:
        raise ValueError("Personal preflight requires Owner-only loopback profile.")
    if (config.agent.selection_policy.mode != "LEGACY"
            or config.agent.durable_turn_writer_enabled
            or config.agent.post_audit_lifecycle_enabled):
        raise ValueError("ENFORCED mode must remain OFF for personal preflight.")
    config.auth.validate_runtime_secrets()

    driver=config.storage.drivers.get("sqlite")
    if not driver or not driver.enabled:
        raise ValueError("Personal canonical SQLite database is required.")
    path_str=driver.options.get("path")
    if not isinstance(path_str,str) or not path_str.strip():
        raise ValueError("Personal canonical SQLite database path is missing.")
    raw=Path(path_str).expanduser()
    if raw.is_symlink():
        raise ValueError("Refusing a linked personal SQLite database path.")
    path=raw.resolve(strict=False)
    if not path.is_file():
        raise FileNotFoundError("Personal SQLite database is missing; no file created.")

    with closing(_readonly(path)) as connection:
        counts=_inspect(connection)
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Personal SQLite foreign key integrity check failed.")
        version_table=connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'"
        ).fetchone()
        if version_table:
            versions=[row[0] for row in connection.execute(
                "SELECT version_num FROM alembic_version"
            )]
            head=_canonical_alembic_head()
            if versions != [head]:
                raise ValueError("Personal SQLite Alembic revision does not match current head.")
            revision_status="HEAD_VERIFIED"
        else:
            revision_status="ABSENT"
    # Counts are useful status signals, not authentication data.
    return {
        "schema_ready":True,
        "counts":counts,
        "migration_status":revision_status,
    }


def main() -> None:
    """Explicit offline read-only preflight; does not launch a network service."""
    from .personal_server import load_personal_config
    summary=assert_personal_database_ready(load_personal_config())
    print("Personal SQLite core schema and integrity check: PASS")
    print("Alembic revision:",summary["migration_status"])
    print("Database rows:",{key:summary["counts"][key] for key in ("users","sessions","messages","agent_tasks")})


if __name__=="__main__":
    main()
