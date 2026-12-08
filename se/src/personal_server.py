"""Owner-only loopback launch profile.

This opt-in profile preserves legacy create_app(), config files and Agent routing.
Secrets are operator-supplied via existing GATEWAY_AUTH__* environment overrides.
"""
from __future__ import annotations

from contextlib import asynccontextmanager, closing
from pathlib import Path
import sqlite3
import stat
from uuid import uuid4

import yaml

from .infrastructure.config.core import ConfigLoader
from .infrastructure.config.schemas import ConfigSchema

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _checked_routing_path(config: ConfigSchema, root: Path) -> Path:
    raw = config.provider.routing_rules_path
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Personal provider routing path is missing.")
    path = Path(raw)
    if not path.is_absolute():
        path = root / path
    path = path.resolve(strict=False)
    if not path.is_file():
        raise ValueError("Personal provider routing rules are unavailable.")
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ValueError("Personal provider routing rules are invalid.") from None
    if not isinstance(loaded, dict) or not isinstance(loaded.get("rules"), list):
        raise ValueError("Personal provider routing rules must be an array.")
    configured = config.provider.configs
    for entry in loaded["rules"]:
        if not isinstance(entry, dict):
            raise ValueError("Personal provider routing rule must be an object.")
        models = entry.get("models")
        chain = entry.get("provider_chain")
        if not (isinstance(models, list) and models and
                all(isinstance(m, str) and m.strip() for m in models)):
            raise ValueError("Personal provider routing models are invalid.")
        if not (isinstance(chain, list) and chain and
                all(isinstance(p, str) and p in configured
                    and configured[p].enabled and p in config.provider.priority
                    for p in chain)):
            raise ValueError("Personal provider routing chain is not available.")
    return path


def prepare_personal_config(config: ConfigSchema, *, repo_root: Path | None = None) -> ConfigSchema:
    """Freeze secure one-Owner defaults; reject unapproved Agent cutover."""
    root = (repo_root or _REPO_ROOT).resolve()
    if (config.agent.selection_policy.mode != "LEGACY"
            or config.agent.durable_turn_writer_enabled
            or config.agent.post_audit_lifecycle_enabled):
        raise ValueError("Personal launch requires LEGACY Agent with ENFORCED OFF.")
    # Existing canonical validator; never invent local weak-secret exceptions.
    config.auth.validate_runtime_secrets()

    candidates = config.provider.priority
    if not candidates or not any(
        name in config.provider.configs and config.provider.configs[name].enabled
        for name in candidates
    ):
        raise ValueError("Personal launch needs an enabled provider in priority.")

    rules = _checked_routing_path(config, root)
    port = config.gateway.port
    updated = config.model_dump(mode="python")
    updated["gateway"].update({
        "host": "127.0.0.1",
        "debug": False,
        "allowed_origins": [
            f"http://localhost:{port}", f"http://127.0.0.1:{port}",
        ],
    })
    updated["auth"].update({"enable": True, "allow_guest": False})
    updated["provider"]["routing_rules_path"] = str(rules)
    updated["provider"]["context_compaction_enabled"] = True
    # The offline Personal QA provider has one verified chat model.
    if updated["provider"].get("priority") == ["mock"] and not updated["provider"].get("summary_model"):
        updated["provider"]["summary_model"] = "mock-chat"

    # Fix the personal database and file roots independently of shell CWD.
    # Preserve explicitly configured absolute Owner paths.
    for driver_name, field in (
        ("sqlite", "path"), ("object-local", "root"), ("chroma", "path"),
    ):
        driver = updated["storage"]["drivers"].get(driver_name)
        if not isinstance(driver, dict):
            continue
        options = driver.setdefault("options", {})
        configured = options.get(field)
        if driver_name == "sqlite" and not configured:
            configured = "data/gateway_storage.db"
        if not isinstance(configured, str) or not configured.strip():
            continue
        path = Path(configured)
        options[field] = str(
            (path if path.is_absolute() else root / path).resolve(strict=False)
        )

    # Revalidate fully rather than bypassing frozen Pydantic model guards.
    result = ConfigSchema.model_validate(updated)
    result.auth.validate_runtime_secrets()
    return result


def load_personal_config(*, repo_root: Path | None = None) -> ConfigSchema:
    root = (repo_root or _REPO_ROOT).resolve()
    base_file = root / "se" / "config" / "default.yaml"
    if not base_file.is_file():
        raise ValueError("Personal server default config is unavailable.")
    config = ConfigLoader(
        default_config_path=str(base_file), dotenv_path=str(root / ".env")
    ).load_config()
    return prepare_personal_config(config, repo_root=root)


def create_personal_app(config: ConfigSchema):
    # This public factory must not allow raw ConfigSchema callers to bypass
    # loopback/auth/routing checks enforced by the CLI path.
    secure_config = prepare_personal_config(config)
    from . import main as main_module
    app = main_module.create_app(secure_config)
    app.state.personal_agent_durability = True
    driver = secure_config.storage.drivers.get("sqlite")
    if driver is not None and driver.enabled:
        database = Path(driver.options["path"])
        lock_path = database.with_name(f"{database.name}.personal.lock")
        inner_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def exclusive_lifespan(application):
            for path in (database, lock_path):
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    continue
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    raise ValueError("Personal SQLite and its process lock require unlinked files.")
            # The lock lives in a separate file. The canonical SQLite database
            # remains available to the application and read-only tooling.
            with closing(sqlite3.connect(lock_path, timeout=0, isolation_level=None)) as connection:
                try:
                    connection.execute("BEGIN EXCLUSIVE")
                    connection.execute(
                        "CREATE TABLE IF NOT EXISTS personal_profile ("
                        "slot INTEGER PRIMARY KEY CHECK (slot = 1), id TEXT NOT NULL)"
                    )
                    profile = connection.execute(
                        "SELECT id FROM personal_profile WHERE slot = 1"
                    ).fetchone()
                    if profile is None:
                        profile = (uuid4().hex,)
                        connection.execute("INSERT INTO personal_profile VALUES (1, ?)", profile)
                        connection.commit()
                        connection.execute("BEGIN EXCLUSIVE")
                except sqlite3.OperationalError as exc:
                    if (exc.sqlite_errorcode & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                        raise RuntimeError("Personal SQLite database is already in use.") from None
                    raise
                application.state.personal_sqlite_process = (profile[0], uuid4().hex)
                try:
                    async with inner_lifespan(application) as lifespan_state:
                        yield lifespan_state
                finally:
                    del application.state.personal_sqlite_process

        app.router.lifespan_context = exclusive_lifespan
    return app


def main() -> None:
    import uvicorn

    cfg = load_personal_config()
    uvicorn.run(
        create_personal_app(cfg),
        host="127.0.0.1",
        port=cfg.gateway.port,
        reload=False,
        workers=1,
    )


if __name__ == "__main__":
    main()
