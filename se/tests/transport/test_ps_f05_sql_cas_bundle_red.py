"""P0-05 RED-first: complete personal data backup, isolated SQL + CAS bytes.

Existing backup_database stays SQL-only. These tests require a separate
future Owner-approved bundle API; never read the Owner's real database.
"""
import asyncio
import hashlib
import sqlite3
from contextlib import closing

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from se.src.infrastructure.config.schemas import DriverConfig
from se.src.infrastructure.storage.drivers.object_local.driver import LocalObjectStorageDriver
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.personal_storage import backup_database, restore_database
from se.tests.transport.test_ps_f05_personal_storage import verify_rows

BLOB_ID = "qa-blob-p005"
OWNER_ID = "qa-owner-p005"
ASSET_ID = "qa-asset-p005"
PAYLOAD = b"QA_SYNTHETIC_PERSONAL_ASSET_BYTES" * 11


def seeded_sql_and_cas(tmp_path):
    """Real ORM schema and FileBlob/FileAsset rows, local synthetic bytes."""
    import se.src.main  # registers canonical SQL models, not the live app
    database = tmp_path / "owner.sqlite"
    async def init():
        engine = create_async_engine("sqlite+aiosqlite:///" + database.as_posix())
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        finally:
            await engine.dispose()
    asyncio.run(init())
    root = tmp_path / "assets"
    object_key = "blobs/" + BLOB_ID
    target = root / object_key
    target.parent.mkdir(parents=True)
    target.write_bytes(PAYLOAD)
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    with closing(sqlite3.connect(database)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute(
            "INSERT INTO users (id,email,name,password_hash,status)"
            " VALUES (?,?,?,?,?)",
            (OWNER_ID, "owner-p005@qa.invalid", "QA Owner", "QA-NOT-REAL", "active"))
        db.execute(
            "INSERT INTO file_blobs"
            " (id, storage_backend, object_key, state, size_bytes, sha256)"
            " VALUES (?,?,?,?,?,?)",
            (BLOB_ID, "object-local", object_key, "READY", len(PAYLOAD), digest))
        db.execute(
            "INSERT INTO files"
            " (id,owner_user_id,blob_id,filename,mime_type,origin_type,state,revision)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (ASSET_ID, OWNER_ID, BLOB_ID, "synthetic.txt", "text/plain",
             "USER_UPLOAD", "READY", 0))
        db.commit()
    return database, root, object_key, digest


def test_sql_only_backup_preserves_metadata_but_not_external_bytes(tmp_path):
    """GREEN control: current SQL-only API is correct within narrow scope."""
    database, assets_root, key, digest = seeded_sql_and_cas(tmp_path)
    async def read_original():
        driver = LocalObjectStorageDriver(DriverConfig(
            enabled=True, required=True, options={"root": str(assets_root)}))
        await driver.connect()
        try:
            chunks = await driver.open_stream(key)
            return b"".join([chunk async for chunk in chunks])
        finally:
            await driver.disconnect()
    assert asyncio.run(read_original()) == PAYLOAD

    archive = tmp_path / "archive.sqlite"
    restored = tmp_path / "restored.sqlite"
    backup_database(database, archive)
    restore_database(archive, restored)
    with closing(sqlite3.connect(restored)) as db:
        row = db.execute(
            "SELECT object_key,sha256 FROM file_blobs WHERE id=?",
            (BLOB_ID,)).fetchone()
        assert row == (key, digest)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    restored_assets = tmp_path / "restored-assets"
    assert not (restored_assets / key).exists(), (
        "SQL-only restore must NOT pretend that external assets were restored")


def test_p005_red_full_personal_bundle_restores_sql_and_canonical_asset(tmp_path):
    """Behavioral RED: a usable personal backup must also restore CAS bytes."""
    from se import src
    from se.src import personal_storage
    database, assets_root, key, digest = seeded_sql_and_cas(tmp_path)
    bundle = tmp_path / "owner.bundle"
    restored_sql = tmp_path / "restored-full.sqlite"
    restored_assets = tmp_path / "restored-full-assets"

    backup_bundle = getattr(personal_storage, "backup_personal_bundle", None)
    restore_bundle = getattr(personal_storage, "restore_personal_bundle", None)
    assert callable(backup_bundle) and callable(restore_bundle), (
        "P0-05 functional RED: no safe SQL + CAS bundle backup/restore API")
    backup_bundle(database, assets_root, bundle, writers_quiesced=True)
    assert bundle.exists()
    restore_bundle(bundle, restored_sql, restored_assets)
    with closing(sqlite3.connect(restored_sql)) as db:
        row = db.execute(
            "SELECT object_key,sha256 FROM file_blobs WHERE id=?",
            (BLOB_ID,)).fetchone()
        assert row == (key, digest)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert hashlib.sha256((restored_assets / key).read_bytes()).hexdigest() == digest
