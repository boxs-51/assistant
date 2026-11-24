"""PS-STAB-03 RED-first: personal SQLite preflight and early-startup cleanup.

These tests use ONLY synthetic SQLite and fake startup resources.
"""
from pathlib import Path
from types import SimpleNamespace
import asyncio
import sqlite3

import pytest

from se.tests.architecture.test_ps_f01_personal_bootstrap import base_config, personal


def candidate():
    from se.src import personal_preflight
    return personal_preflight


def cfg_with_db(path: Path):
    raw=base_config().model_dump(mode="python")
    raw["storage"]={"drivers":{"sqlite":{
        "enabled":True, "required":True, "options":{"path":str(path)}
    }}}
    from se.src.infrastructure.config.schemas import ConfigSchema
    return personal().prepare_personal_config(ConfigSchema.model_validate(raw))


def test_preflight_missing_db_fails_closed_and_does_not_create_file(tmp_path):
    missing=tmp_path/"missing.sqlite"
    with pytest.raises((FileNotFoundError,ValueError),match="SQLite|database|schema"):
        candidate().assert_personal_database_ready(cfg_with_db(missing))
    assert not missing.exists()
    assert not Path(str(missing)+"-wal").exists()


def test_preflight_wrong_schema_fails_without_mutating_database(tmp_path):
    db=tmp_path/"wrong.sqlite"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY)")
    baseline=db.read_bytes()
    with pytest.raises((ValueError,RuntimeError),match="schema|table"):
        candidate().assert_personal_database_ready(cfg_with_db(db))
    assert db.read_bytes()==baseline


def test_preflight_only_inspects_existing_canonical_sqlite(tmp_path):
    from sqlalchemy.ext.asyncio import create_async_engine
    from se.src.infrastructure.storage.models.sql.base import Base
    import se.src.main

    db=tmp_path/"owner.sqlite"
    async def initialize():
        eng=create_async_engine("sqlite+aiosqlite:///"+db.as_posix())
        try:
            async with eng.begin() as con:
                await con.run_sync(Base.metadata.create_all)
        finally:await eng.dispose()
    asyncio.run(initialize())
    baseline=db.read_bytes()
    evidence=candidate().assert_personal_database_ready(cfg_with_db(db))
    assert evidence["schema_ready"] is True
    assert evidence["counts"]["users"]==0
    assert evidence["counts"]["agent_tasks"]==0
    assert db.read_bytes()==baseline


@pytest.mark.asyncio
async def test_existing_main_early_security_failure_releases_open_resources(monkeypatch, tmp_path):
    """Characterize early failure, NOT an excuse to overwrite dirty main.py."""
    import se.src.main as main_module
    from se.src.infrastructure.config.schemas import ConfigSchema

    events=[]
    class FakeHTTP:
        def __init__(self,**kwargs):self.is_closed=False
        async def aclose(self):
            self.is_closed=True
            events.append("http_closed")
    class FakeStorage:
        async def disconnect(self):events.append("storage_disconnected")

    async def fake_bootstrap_storage(config):
        events.append("storage_opened")
        return FakeStorage(), lambda: None

    async def no_op(*args,**kwargs):pass
    def fail_security(*args,**kwargs):
        events.append("security_failed")
        raise RuntimeError("PSSTAB03_SYNTHETIC_SECURITY_FAULT")

    monkeypatch.setattr(main_module, "bootstrap_observability",lambda cfg:cfg)
    monkeypatch.setattr(main_module.FastAPIInstrumentor, "instrument_app",lambda *a,**k:None)
    monkeypatch.setattr(main_module.httpx, "AsyncClient",FakeHTTP)
    monkeypatch.setattr(main_module,"bootstrap_storage",fake_bootstrap_storage)
    monkeypatch.setattr(main_module,"_observe_legacy_waiting_residue",no_op)
    monkeypatch.setattr(main_module,"EventingManager",lambda **kwargs:object())
    monkeypatch.setattr(main_module,"bootstrap_security",fail_security)
    app=SimpleNamespace(state=SimpleNamespace(bootstrap_config=cfg_with_db(tmp_path/"nonexistent.sqlite")))
    with pytest.raises(RuntimeError,match="PSSTAB03_SYNTHETIC_SECURITY_FAULT"):
        async with main_module.lifespan(app):
            raise AssertionError("Unreachable")
    assert "storage_opened" in events and "security_failed" in events
    assert "storage_disconnected" in events
    assert "http_closed" in events


def test_preflight_launcher_checks_database_before_app_is_created(tmp_path, monkeypatch):
    from se.src import personal_preflight_launch
    fake_cfg=cfg_with_db(tmp_path/"absent.sqlite")
    calls=[]
    monkeypatch.setattr(personal_preflight_launch,"load_personal_config",lambda:fake_cfg)
    monkeypatch.setattr(personal_preflight_launch,"create_personal_app",
                        lambda config:calls.append("app") or object())
    import uvicorn
    monkeypatch.setattr(uvicorn,"run",lambda *a,**k:calls.append("uvicorn"))
    with pytest.raises(FileNotFoundError):
        personal_preflight_launch.main()
    assert calls==[]


def test_preflight_launcher_preserves_loopback_single_worker(tmp_path, monkeypatch):
    from se.src import personal_preflight_launch
    cfg=cfg_with_db(tmp_path/"exists.sqlite")
    called=[]
    monkeypatch.setattr(personal_preflight_launch,"load_personal_config",lambda:cfg)
    monkeypatch.setattr(personal_preflight_launch,"assert_personal_database_ready",
                        lambda config:{"schema_ready":True,"migration_status":"HEAD_VERIFIED","counts":{}})
    monkeypatch.setattr(personal_preflight_launch,"create_personal_app",
                        lambda config:object())
    import uvicorn
    monkeypatch.setattr(uvicorn,"run",lambda app,**kw:called.append(kw))
    personal_preflight_launch.main()
    assert len(called)==1
    assert called[0]["host"]=="127.0.0.1"
    assert called[0]["workers"]==1 and called[0]["reload"] is False


def test_preflight_mismatched_alembic_head_is_rejected(tmp_path):
    from sqlalchemy.ext.asyncio import create_async_engine
    from se.src.infrastructure.storage.models.sql.base import Base
    import se.src.main
    db=tmp_path/"wrong_revision.sqlite"
    async def initialize():
        eng=create_async_engine("sqlite+aiosqlite:///"+db.as_posix())
        try:
            async with eng.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        finally:await eng.dispose()
    asyncio.run(initialize())
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        con.execute("INSERT INTO alembic_version (version_num) VALUES (?)",("qa-bogus-revision",))
    with pytest.raises((ValueError,RuntimeError),match="migration|revision|Alembic"):
        candidate().assert_personal_database_ready(cfg_with_db(db))


def test_preflight_launcher_requires_migration_head_witness(tmp_path, monkeypatch):
    from se.src import personal_preflight_launch
    config=cfg_with_db(tmp_path/"canonical_missing_revision.sqlite")
    called=[]
    monkeypatch.setattr(personal_preflight_launch,"load_personal_config",lambda:config)
    monkeypatch.setattr(personal_preflight_launch,"assert_personal_database_ready",
                        lambda cfg:{"schema_ready":True,"migration_status":"ABSENT","counts":{}})
    monkeypatch.setattr(personal_preflight_launch,"create_personal_app",
                        lambda cfg:called.append("create_app"))
    import uvicorn
    monkeypatch.setattr(uvicorn,"run",lambda app,**kw:called.append("uvicorn"))
    with pytest.raises((ValueError,RuntimeError),match="migration|revision|Alembic"):
        personal_preflight_launch.main()
    assert called==[]
