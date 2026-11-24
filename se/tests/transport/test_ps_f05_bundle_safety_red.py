"""Proposed P0-05 offline bundle contract; synthetic SQL/CAS only.
Missing API is feature RED, not proof of safety enforcement.
"""
import hashlib
import sqlite3
from contextlib import closing
import pytest
from se.src import personal_storage
from se.tests.transport.test_ps_f05_personal_storage import make_database, verify_rows

PAYLOAD = b"synthetic-cas-data" * 31
KEY = "blobs/qa-blob"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


@pytest.fixture
def source(tmp_path):
    db = tmp_path / "source.sqlite"
    make_database(db)
    root = tmp_path / "assets"
    (root / "blobs").mkdir(parents=True)
    (root / KEY).write_bytes(PAYLOAD)
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript("""
        CREATE TABLE file_blobs(id TEXT PRIMARY KEY, storage_backend TEXT NOT NULL,
            bucket TEXT, object_key TEXT NOT NULL, state TEXT NOT NULL,
            size_bytes INTEGER, sha256 TEXT);
        CREATE TABLE files(id TEXT PRIMARY KEY, blob_id TEXT NOT NULL
            REFERENCES file_blobs(id), state TEXT NOT NULL);
        CREATE TABLE alembic_version(version_num TEXT PRIMARY KEY);
        INSERT INTO alembic_version VALUES ('33a_personal_agent_definitions');
        CREATE TABLE personal_agent_definitions(agent_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL, definition_json TEXT NOT NULL);
        INSERT INTO personal_agent_definitions VALUES ('qa-agent','users-1','{"goal":"synthetic"}');
        """)
        conn.execute("INSERT INTO file_blobs VALUES (?,?,?,?,?,?,?)",
            ("qa-blob","object-local",None,KEY,"READY",len(PAYLOAD),DIGEST))
        conn.execute("INSERT INTO files VALUES ('qa-file','qa-blob','READY')")
        conn.commit()
    return db, root


def _api():
    backup = getattr(personal_storage, "backup_personal_bundle", None)
    restore = getattr(personal_storage, "restore_personal_bundle", None)
    assert callable(backup) and callable(restore), "P005_BUNDLE_API_MISSING"
    return backup, restore


def _backup(source, tmp_path):
    backup, _ = _api()
    db, root = source
    result = tmp_path / "backup.bundle"
    backup(db, root, result, writers_quiesced=True)
    return result


def test_bundle_requires_explicit_offline_attestation(source, tmp_path):
    backup, _ = _api()
    db, root = source
    out = tmp_path / "backup.bundle"
    with pytest.raises((ValueError, RuntimeError)):
        backup(db, root, out, writers_quiesced=False)
    assert not out.exists()


@pytest.mark.parametrize("defect", ["missing", "tampered", "traversal",
    "noncanonical", "unknown_backend", "staging", "ready_file_missing_blob"])
def test_incomplete_or_unsafe_snapshot_never_publishes(source, tmp_path, defect):
    backup, _ = _api()
    db, root = source
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"synthetic outside sentinel")
    if defect == "missing":
        (root / KEY).unlink()
    elif defect == "tampered":
        (root / KEY).write_bytes(b"x" * len(PAYLOAD))
    else:
        with closing(sqlite3.connect(db)) as conn:
            if defect == "traversal":
                conn.execute("UPDATE file_blobs SET object_key='../outside.txt'")
            elif defect == "noncanonical":
                conn.execute("UPDATE file_blobs SET object_key='blobs/./qa-blob'")
            elif defect == "unknown_backend":
                conn.execute("UPDATE file_blobs SET storage_backend='remote'")
            elif defect == "staging":
                conn.execute("UPDATE file_blobs SET state='STAGING'")
            else:
                conn.execute("UPDATE file_blobs SET state='MISSING'")
            conn.commit()
    out = tmp_path / "bad.bundle"
    with pytest.raises((OSError, ValueError, RuntimeError)):
        backup(db, root, out, writers_quiesced=True)
    assert not out.exists()
    assert outside.read_bytes() == b"synthetic outside sentinel"


def test_restore_preserves_agent_rows_and_only_canonical_objects(source, tmp_path):
    _, restore = _api()
    db, root = source
    (root / "unreferenced.txt").write_bytes(b"must not be copied")
    bundle = _backup(source, tmp_path)
    target = tmp_path / "restored.sqlite"
    assets = tmp_path / "restored-assets"
    restore(bundle, target, assets)
    assert verify_rows(target) == verify_rows(db)
    with closing(sqlite3.connect(target)) as conn:
        assert conn.execute("SELECT agent_id, owner_user_id FROM personal_agent_definitions").fetchall() == [("qa-agent","users-1")]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert (assets / KEY).read_bytes() == PAYLOAD
    assert not (assets / "unreferenced.txt").exists()


def test_existing_restore_paths_never_clobbered(source, tmp_path):
    _, restore = _api()
    bundle = _backup(source, tmp_path)
    target = tmp_path / "restored.sqlite"
    assets = tmp_path / "restored-assets"
    target.write_bytes(b"sql sentinel")
    assets.mkdir()
    (assets / "sentinel.txt").write_bytes(b"asset sentinel")
    with pytest.raises((ValueError, FileExistsError)):
        restore(bundle, target, assets)
    assert target.read_bytes() == b"sql sentinel"
    assert (assets / "sentinel.txt").read_bytes() == b"asset sentinel"


def test_existing_asset_destination_does_not_publish_sql(source, tmp_path):
    _, restore = _api()
    bundle = _backup(source, tmp_path)
    target = tmp_path / "restored.sqlite"
    assets = tmp_path / "restored-assets"
    assets.mkdir()
    with pytest.raises((ValueError, FileExistsError)):
        restore(bundle, target, assets)
    assert not target.exists()
    assert assets.is_dir()


def test_linked_blob_fails_closed(source, tmp_path):
    backup, _ = _api()
    db, root = source
    outside = tmp_path / "outside.bin"
    outside.write_bytes(PAYLOAD)
    (root / KEY).unlink()
    try:
        (root / KEY).symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Host cannot create symlinks")
    out = tmp_path / "backup.bundle"
    with pytest.raises((OSError, ValueError, RuntimeError)):
        backup(db, root, out, writers_quiesced=True)
    assert not out.exists()
    assert outside.read_bytes() == PAYLOAD


def test_sql_only_control_does_not_capture_external_blobs(source, tmp_path):
    db, root = source
    backup = tmp_path / "sql-only.sqlite"
    target = tmp_path / "sql-restored.sqlite"
    personal_storage.backup_database(db, backup)
    personal_storage.restore_database(backup, target)
    assert verify_rows(target) == verify_rows(db)
    with closing(sqlite3.connect(target)) as conn:
        assert conn.execute("SELECT object_key,sha256 FROM file_blobs").fetchall() == [(KEY,DIGEST)]
    assert (root / KEY).read_bytes() == PAYLOAD
    assert not (tmp_path / "restored-assets").exists()


@pytest.mark.parametrize("defect", ["tampered_blob", "tampered_manifest", "extra",
    "duplicate", "traversal", "missing", "sql_inventory", "compressed"])
def test_restore_rejects_invalid_bundle_before_publication(source, tmp_path, defect):
    import json
    import zipfile
    bundle = _backup(source, tmp_path)
    bad = tmp_path / "bad.bundle"
    with zipfile.ZipFile(bundle) as original:
        members = [(i.filename, original.read(i)) for i in original.infolist()]
    changed = []
    for name, data in members:
        if name == KEY and defect == "tampered_blob":
            data = b"x" * len(data)
        if name == KEY and defect == "missing":
            continue
        if name == "bundle.manifest.json" and defect in ("tampered_manifest","sql_inventory"):
            manifest = json.loads(data)
            if defect == "tampered_manifest":
                manifest["format"] = "unknown"
            else:
                manifest["blobs"] = []
            data = json.dumps(manifest).encode()
        changed.append((name,data))
    if defect == "extra":
        changed.append(("blobs/unreferenced", b"extra"))
    elif defect == "traversal":
        changed.append(("../escape.txt",b"escape"))
    elif defect == "duplicate":
        changed.append((KEY,PAYLOAD))
    with zipfile.ZipFile(bad,"w",compression=zipfile.ZIP_DEFLATED if defect=="compressed" else zipfile.ZIP_STORED) as archive:
        for name,data in changed:
            archive.writestr(name,data)
    target = tmp_path / "restored.sqlite"
    assets = tmp_path / "restored-assets"
    with pytest.raises((ValueError, OSError, RuntimeError, zipfile.BadZipFile)):
        personal_storage.restore_personal_bundle(bad,target,assets)
    assert not target.exists() and not assets.exists()
    assert not (tmp_path/"escape.txt").exists()


def test_restore_sql_publish_failure_rolls_back_owned_asset_outputs(source,tmp_path,monkeypatch):
    bundle = _backup(source,tmp_path)
    target = tmp_path/"restored.sqlite"
    assets = tmp_path/"restored-assets"
    original = personal_storage._publish_fresh
    def fail_at_sql(stage, destination):
        if destination==target:
            raise OSError("synthetic SQL publication failure")
        return original(stage,destination)
    monkeypatch.setattr(personal_storage,"_publish_fresh",fail_at_sql)
    with pytest.raises(OSError):
        personal_storage.restore_personal_bundle(bundle,target,assets)
    assert not target.exists() and not assets.exists()
    assert bundle.exists()


def test_restore_existing_sql_sidecar_rejected(source,tmp_path):
    bundle = _backup(source,tmp_path)
    target = tmp_path/"restored.sqlite"
    assets = tmp_path/"restored-assets"
    side = tmp_path/"restored.sqlite-wal"
    side.write_bytes(b"existing sentinel")
    with pytest.raises((FileExistsError,ValueError)):
        personal_storage.restore_personal_bundle(bundle,target,assets)
    assert side.read_bytes()==b"existing sentinel"
    assert not target.exists() and not assets.exists()


def test_restore_rejects_oversized_declared_payload(source,tmp_path,monkeypatch):
    from se.src import personal_bundle
    bundle = _backup(source,tmp_path)
    monkeypatch.setattr(personal_bundle,"_MAX_TOTAL",1024)
    target=tmp_path/"restored.sqlite"
    assets=tmp_path/"restored-assets"
    with pytest.raises(ValueError,match="size"):
        personal_storage.restore_personal_bundle(bundle,target,assets)
    assert not target.exists() and not assets.exists()


def test_hardlinked_blob_refused_even_when_hash_matches(source,tmp_path):
    import os
    db,root=source
    outside=tmp_path/"outside.bin"
    outside.write_bytes(PAYLOAD)
    (root/KEY).unlink()
    os.link(outside,root/KEY)
    output=tmp_path/"backup.bundle"
    with pytest.raises(ValueError):
        personal_storage.backup_personal_bundle(db,root,output,writers_quiesced=True)
    assert not output.exists()
    assert outside.read_bytes()==PAYLOAD


def test_archive_link_member_refused(source,tmp_path):
    import zipfile
    import stat
    bundle=_backup(source,tmp_path)
    bad=tmp_path/"bad.bundle"
    with zipfile.ZipFile(bundle) as reader, zipfile.ZipFile(bad,"w") as writer:
        for info in reader.infolist():
            data=reader.read(info)
            if info.filename==KEY:
                info.create_system=3
                info.external_attr=(stat.S_IFLNK|0o777)<<16
            writer.writestr(info,data)
    target=tmp_path/"restored.sqlite"
    assets=tmp_path/"restored-assets"
    with pytest.raises(ValueError):
        personal_storage.restore_personal_bundle(bad,target,assets)
    assert not target.exists() and not assets.exists()


def test_duplicate_manifest_field_refused(source,tmp_path):
    import zipfile
    bundle=_backup(source,tmp_path)
    bad=tmp_path/"bad.bundle"
    with zipfile.ZipFile(bundle) as reader, zipfile.ZipFile(bad,"w") as writer:
        for info in reader.infolist():
            data=reader.read(info)
            if info.filename=="bundle.manifest.json":
                data=data[:-1]+b',"format":"PS_SQL_CAS_BUNDLE_V1"}'
            writer.writestr(info,data)
    target=tmp_path/"restored.sqlite"
    assets=tmp_path/"restored-assets"
    with pytest.raises(ValueError,match="Duplicate"):
        personal_storage.restore_personal_bundle(bad,target,assets)
    assert not target.exists() and not assets.exists()
