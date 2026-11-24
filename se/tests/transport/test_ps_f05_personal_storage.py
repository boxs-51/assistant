"""PS-F05 personal-only SQLite online backup and fail-closed restore oracles.

No production DB, no emails/secrets, only temporary fixture SQL.
"""
from __future__ import annotations
import hashlib
import importlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

TABLES=("users","sessions","messages","agent_tasks","agent_tool_calls","agent_tool_results")


def tool():
    return importlib.import_module("se.src.personal_storage")


def make_database(path: Path):
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        for name in TABLES:
            db.execute(f'CREATE TABLE "{name}" (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute(f'INSERT INTO "{name}" VALUES (?, ?)',
                       (name+"-1", "SYNTHETIC-"+name))
        db.commit()


def verify_rows(path):
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        return {name:db.execute(f'SELECT * FROM "{name}" ORDER BY id').fetchall() for name in TABLES}


def test_ps05_online_wal_backup_and_restore_all_canonical_data(tmp_path):
    source=tmp_path/"live.sqlite"
    backup=tmp_path/"archive.sqlite"
    target=tmp_path/"restored.sqlite"
    make_database(source)
    original=verify_rows(source)
    receipt=tool().backup_database(source,backup)
    assert receipt["format"]=="PS_SQLITE_BACKUP_V1"
    assert receipt["database_sha256"]==hashlib.sha256(backup.read_bytes()).hexdigest()
    assert receipt["counts"]=={x:1 for x in TABLES}
    assert verify_rows(backup)==original
    manifest=Path(str(backup)+".manifest.json")
    assert manifest.is_file()
    assert "SYNTHETIC-" not in manifest.read_text(encoding="utf8")
    assert tool().restore_database(backup,target)["database_sha256"]==receipt["database_sha256"]
    assert verify_rows(target)==original
    assert not Path(str(target)+"-wal").exists()


def test_ps05_backup_only_committed_wal_data_and_does_not_change_source(tmp_path):
    source=tmp_path/"online.sqlite";backup=tmp_path/"snapshot.sqlite"
    make_database(source)
    with closing(sqlite3.connect(source,timeout=5)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO messages VALUES (?,?)",("pending","SHOULD_NOT_BACKUP"))
        before=hashlib.sha256(source.read_bytes()).hexdigest()
        result=tool().backup_database(source,backup)
        assert result["counts"]["messages"]==1
        assert hash_of_rows(backup,"messages")==[("messages-1","SYNTHETIC-messages")]
        assert hash_of_rows(source,"messages")==[("messages-1","SYNTHETIC-messages")]
        assert before==hashlib.sha256(source.read_bytes()).hexdigest()
        writer.rollback()


def hash_of_rows(path,table):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(f'SELECT * FROM "{table}" ORDER BY id').fetchall()


def test_ps05_refuse_existing_backup_and_restore_targets_no_clobber(tmp_path):
    source=tmp_path/"source.sqlite";backup=tmp_path/"backup.sqlite";restore=tmp_path/"restore.sqlite"
    make_database(source)
    backup.write_bytes(b"EXISTING BACKUP SENTINEL")
    with pytest.raises((FileExistsError,ValueError)):
        tool().backup_database(source,backup)
    assert backup.read_bytes()==b"EXISTING BACKUP SENTINEL"
    backup.unlink()
    tool().backup_database(source,backup)
    restore.write_bytes(b"EXISTING RESTORE SENTINEL")
    with pytest.raises((FileExistsError,ValueError)):
        tool().restore_database(backup,restore)
    assert restore.read_bytes()==b"EXISTING RESTORE SENTINEL"


def test_ps05_restore_tampered_backup_fails_before_target_creation(tmp_path):
    source=tmp_path/"source.sqlite";backup=tmp_path/"backup.sqlite";target=tmp_path/"restored.sqlite"
    make_database(source);tool().backup_database(source,backup)
    with backup.open("ab") as f:f.write(b"CORRUPTED-SENTINEL")
    with pytest.raises((ValueError,RuntimeError),match="hash|checksum|integrity|SHA"):
        tool().restore_database(backup,target)
    assert not target.exists()


def test_ps05_restore_tampered_manifest_fails_before_target_creation(tmp_path):
    source=tmp_path/"source.sqlite";backup=tmp_path/"backup.sqlite";target=tmp_path/"restored.sqlite"
    make_database(source);tool().backup_database(source,backup)
    manifest=Path(str(backup)+".manifest.json")
    record=json.loads(manifest.read_text(encoding="utf8"))
    record["database_sha256"]="0"*64
    manifest.write_text(json.dumps(record),encoding="utf8")
    with pytest.raises((ValueError,RuntimeError)):
        tool().restore_database(backup,target)
    assert not target.exists()


def test_ps05_backup_rejects_missing_or_wrong_schema_without_output(tmp_path):
    source=tmp_path/"broken.sqlite";backup=tmp_path/"backup.sqlite"
    with closing(sqlite3.connect(source)) as db:
        db.execute("CREATE TABLE sessions(id TEXT)")
    with pytest.raises((ValueError,RuntimeError),match="schema|table"):
        tool().backup_database(source,backup)
    assert not backup.exists() and not Path(str(backup)+".manifest.json").exists()
    with pytest.raises((FileNotFoundError,ValueError)):
        tool().backup_database(tmp_path/"missing.sqlite",backup)
    assert not (tmp_path/"missing.sqlite").exists()


def test_ps05_restore_wrong_target_same_as_backup_is_denied(tmp_path):
    source=tmp_path/"source.sqlite";backup=tmp_path/"backup.sqlite"
    make_database(source);tool().backup_database(source,backup)
    before=hashlib.sha256(backup.read_bytes()).hexdigest()
    with pytest.raises((FileExistsError,ValueError)):
        tool().restore_database(backup,backup)
    assert hashlib.sha256(backup.read_bytes()).hexdigest()==before


def test_ps05_original_schema_is_accepted_without_fake_tables(tmp_path):
    # Prove the actual SQLAlchemy model registry, not only fake fixture tables.
    import asyncio
    from sqlalchemy.ext.asyncio import create_async_engine
    from se.src.infrastructure.storage.models.sql.base import Base
    import se.src.main  # registers ORM models for create_all

    source=tmp_path/"canonical.sqlite";backup=tmp_path/"canonical.backup.sqlite"
    async def init():
        engine=create_async_engine("sqlite+aiosqlite:///"+source.as_posix())
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        finally:
            await engine.dispose()
    asyncio.run(init())
    result=tool().backup_database(source,backup)
    assert set(TABLES).issubset(result["counts"])
    assert all(result["counts"][t]==0 for t in TABLES)
    assert verify_rows(backup)=={t:[] for t in TABLES}


def test_ps05_dangling_symlink_backup_destination_fails_closed(tmp_path):
    source=tmp_path/"source.sqlite"
    make_database(source)
    target=tmp_path/"different.sqlite"
    alias=tmp_path/"alias.sqlite"
    try:
        alias.symlink_to(target)
    except (OSError,NotImplementedError):
        pytest.skip("Host does not grant symlink fixture creation")
    assert alias.is_symlink() and not target.exists()
    with pytest.raises((FileExistsError,ValueError)):
        tool().backup_database(source,alias)
    assert not target.exists(), "Never follow an existing dangling symlink at output path"


def test_ps05_dangling_symlink_restore_destination_fails_closed(tmp_path):
    source=tmp_path/"source.sqlite";backup=tmp_path/"snapshot.sqlite"
    make_database(source)
    tool().backup_database(source,backup)
    target=tmp_path/"different.sqlite"
    alias=tmp_path/"alias.sqlite"
    try:
        alias.symlink_to(target)
    except (OSError,NotImplementedError):
        pytest.skip("Host does not grant symlink fixture creation")
    assert alias.is_symlink() and not target.exists()
    with pytest.raises((FileExistsError,ValueError)):
        tool().restore_database(backup,alias)
    assert not target.exists()


def test_ps05_backup_output_refuses_link_even_without_os_symlink_privilege(tmp_path, monkeypatch):
    import os
    source=tmp_path/"source.sqlite"
    make_database(source)
    alias=tmp_path/"alias.sqlite"
    real=Path.is_symlink
    monkeypatch.setattr(Path,"is_symlink",lambda self: self==alias or real(self))
    with pytest.raises((FileExistsError,ValueError)):
        tool().backup_database(source,alias)
    assert not alias.exists()


def test_ps05_restore_output_refuses_link_even_without_os_symlink_privilege(tmp_path, monkeypatch):
    source=tmp_path/"source.sqlite";backup=tmp_path/"backup.sqlite"
    make_database(source)
    tool().backup_database(source,backup)
    alias=tmp_path/"alias.sqlite"
    real=Path.is_symlink
    monkeypatch.setattr(Path,"is_symlink",lambda self: self==alias or real(self))
    with pytest.raises((FileExistsError,ValueError)):
        tool().restore_database(backup,alias)
    assert not alias.exists()
