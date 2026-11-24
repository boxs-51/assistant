"""Offline SQL + canonical local object backup. Owner-controlled filesystem only."""
from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import zipfile

from . import personal_storage as sql

_FORMAT = "PS_SQL_CAS_BUNDLE_V1"
_DB = "database.sqlite"
_SIDE = _DB + ".manifest.json"
_MANIFEST = "bundle.manifest.json"
_MAX_MEMBERS = 10003
_MAX_FILE = 16 * 1024**3
_MAX_TOTAL = 64 * 1024**3
_MAX_JSON = 16 * 1024**2
_CHUNK = 1024**2


def _identity(info):
    return info.st_dev, info.st_ino


def _no_link(info):
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Linked/reparse paths are not allowed.")


def _path(value, *, fresh=False, directory=False):
    """Check raw components before any resolution (including Windows junctions)."""
    path = Path(value).expanduser().absolute()
    if ".." in path.parts:
        raise ValueError("Parent traversal is not allowed.")
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            if item == path and fresh:
                continue
            raise
        _no_link(info)
        if item != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError("Invalid parent directory.")
    if fresh:
        sql._require_fresh(path)
    elif directory:
        if not path.is_dir():
            raise ValueError("Expected object directory.")
    else:
        _regular(path)
    return path.resolve(strict=not fresh)


def _regular(path):
    info = path.lstat()
    _no_link(info)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected an unlinked regular file.")
    return info


def _disjoint(*paths):
    for i, a in enumerate(paths):
        for b in paths[i+1:]:
            if a == b or a in b.parents or b in a.parents:
                raise ValueError("Backup/restore paths must not overlap.")


def _blob_key(blob_id):
    if not isinstance(blob_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", blob_id):
        raise ValueError("Invalid blob identifier.")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", blob_id, re.I):
        raise ValueError("Reserved blob identifier.")
    return "blobs/" + blob_id


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Invalid SHA256.")
    return value


def _size(value, limit=_MAX_FILE):
    if type(value) is not int or not 0 <= value <= limit:
        raise ValueError("Invalid bundle size.")
    return value


def _inventory(database):
    with closing(sql._readonly(database)) as conn:
        sql._inspect(conn)
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Invalid SQL foreign keys.")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"file_blobs", "files"} <= tables:
            raise ValueError("Canonical asset schema unavailable.")
        if conn.execute("SELECT 1 FROM file_blobs WHERE state IN ('STAGING','DELETING') UNION ALL SELECT 1 FROM files WHERE state IN ('STAGING','DELETING') LIMIT 1").fetchone():
            raise ValueError("Unfinished asset operations; writers must be quiesced.")
        if conn.execute("SELECT 1 FROM files f LEFT JOIN file_blobs b ON f.blob_id=b.id WHERE f.state='READY' AND (b.id IS NULL OR b.state!='READY') LIMIT 1").fetchone():
            raise ValueError("READY file has no READY blob.")
        excluded = dict(conn.execute("SELECT state, count(*) FROM file_blobs WHERE state!='READY' GROUP BY state"))
        rows = conn.execute("SELECT id,storage_backend,bucket,object_key,size_bytes,sha256 FROM file_blobs WHERE state='READY' ORDER BY id LIMIT ?", (_MAX_MEMBERS-2,)).fetchall()
        if len(rows) > _MAX_MEMBERS-3:
            raise ValueError("Too many blobs.")
        revisions = [r[0] for r in conn.execute("SELECT version_num FROM alembic_version ORDER BY version_num LIMIT 2")] if "alembic_version" in tables else []
        if len(revisions)>1:
            raise ValueError("Ambiguous SQL revision.")
    blobs, keys = [], set()
    for ident, backend, bucket, key, size, digest in rows:
        if backend != "object-local" or bucket is not None or key != _blob_key(ident) or key.casefold() in keys:
            raise ValueError("Unsupported or ambiguous blob locator.")
        keys.add(key.casefold())
        blobs.append(dict(id=ident, key=key, size_bytes=_size(size), sha256=_digest(digest)))
    return dict(blobs=blobs, excluded_blob_states=excluded,
                alembic_revision=revisions[0] if revisions else None)


def _transfer(reader, writer, size, digest=None):
    h = hashlib.sha256()
    remaining = size
    while remaining:
        chunk = reader.read(min(_CHUNK, remaining))
        if not chunk:
            raise ValueError("Truncated bundle payload.")
        writer.write(chunk)
        h.update(chunk)
        remaining -= len(chunk)
    if reader.read(1):
        raise ValueError("Payload size changed.")
    if digest is not None and h.hexdigest() != digest:
        raise ValueError("Payload SHA256 mismatch.")
    return h.hexdigest()


@contextmanager
def _read_file(path):
    before = _regular(path)
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if _identity(before) != _identity(opened) or opened.st_nlink != 1:
            raise ValueError("Input file replaced.")
        yield stream
        after = _regular(path)
        if (_identity(before), before.st_size, before.st_mtime_ns) != (_identity(after), after.st_size, after.st_mtime_ns):
            raise ValueError("Input file changed.")


def _json_bytes(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")
    _size(len(data), _MAX_JSON)
    return data


def _manifest(database, side, inventory):
    return dict(format=_FORMAT, database_sha256=sql._sha256(database),
                size_bytes=_size(database.stat().st_size),
                sql_manifest_sha256=sql._sha256(side), **inventory)


def _zip_file(archive, key, path, size, digest):
    with _read_file(path) as reader, archive.open(key, "w", force_zip64=True) as writer:
        _transfer(reader, writer, size, digest)


def _check_sql_sidecars(path, *, fresh=False):
    for suffix in ("-wal", "-shm", "-journal"):
        side = Path(str(path) + suffix)
        if fresh:
            sql._require_fresh(side)
        elif os.path.lexists(side):
            _regular(side)


def backup_personal_bundle(database, assets_root, destination, *, writers_quiesced=False):
    """Offline only. Caller must stop ALL SQL/object writers before attesting."""
    if writers_quiesced is not True:
        raise ValueError("Stop all SQL/object writers before backup.")
    database = _path(database)
    root = _path(assets_root, directory=True)
    destination = _path(destination, fresh=True)
    _disjoint(database, root, destination)
    _check_sql_sidecars(database)
    _size(database.stat().st_size)
    with tempfile.TemporaryDirectory(prefix=".personal-bundle-", dir=destination.parent) as temp:
        stage = Path(temp)
        snapshot = stage / _DB
        sql.backup_database(database, snapshot)
        side = sql._manifest_path(snapshot)
        inventory = _inventory(snapshot)
        manifest = _manifest(snapshot, side, inventory)
        side_size = _size(side.stat().st_size, _MAX_JSON)
        data = _json_bytes(manifest)
        _size(manifest["size_bytes"] + side_size + len(data) +
              sum(x["size_bytes"] for x in inventory["blobs"]), _MAX_TOTAL)
        output = stage / "archive.partial"
        with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_STORED) as archive:
            _zip_file(archive, _DB, snapshot, manifest["size_bytes"], manifest["database_sha256"])
            _zip_file(archive, _SIDE, side, side_size, manifest["sql_manifest_sha256"])
            archive.writestr(_MANIFEST, data)
            for item in inventory["blobs"]:
                path = _path(root / item["key"])
                _zip_file(archive, item["key"], path, item["size_bytes"], item["sha256"])
        with output.open("rb+") as stream:
            os.fsync(stream.fileno())
        sql._publish_fresh(output, destination)
        return manifest


def _entries(archive):
    entries = {}
    folded = set()
    total = 0
    infos = archive.infolist()
    if len(infos)>_MAX_MEMBERS:
        raise ValueError("Too many archive members.")
    for info in infos:
        name = info.filename
        mode = info.external_attr >> 16
        if (name != info.orig_filename or name.casefold() in folded
                or info.is_dir() or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
                or info.external_attr & 0x400
                or info.compress_type != zipfile.ZIP_STORED
                or info.flag_bits & 1 or info.compress_size != info.file_size):
            raise ValueError("Unsafe archive member.")
        if name not in (_DB, _SIDE, _MANIFEST):
            if not name.startswith("blobs/") or name != _blob_key(name[6:]):
                raise ValueError("Unexpected archive member.")
        total += _size(info.file_size, _MAX_JSON if name in (_SIDE, _MANIFEST) else _MAX_FILE)
        folded.add(name.casefold())
        entries[name] = info
    _size(total, _MAX_TOTAL)
    if not {_DB, _SIDE, _MANIFEST} <= entries.keys():
        raise ValueError("Required bundle member missing.")
    return entries


def _extract(archive, info, target, digest=None):
    with archive.open(info) as reader, target.open("xb") as writer:
        _transfer(reader, writer, info.file_size, digest)
        writer.flush()
        os.fsync(writer.fileno())


def _unlink_owned(path, identity):
    try:
        info = path.lstat()
        _no_link(info)
        if _identity(info) == identity and stat.S_ISREG(info.st_mode):
            # Do not follow an exchanged parent directory during cleanup.
            for parent in path.parents:
                _no_link(parent.lstat())
            path.unlink()
    except (OSError, ValueError):
        pass


def _rmdir_owned(path, identity):
    try:
        info = path.lstat()
        _no_link(info)
        if _identity(info) == identity and stat.S_ISDIR(info.st_mode):
            for parent in path.parents:
                _no_link(parent.lstat())
            path.rmdir()
    except (OSError, ValueError):
        pass


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest field.")
        result[key] = value
    return result


def _verify_archive(bundle, stage, objects):
    snapshot = stage / _DB
    side = stage / _SIDE
    with _read_file(bundle) as source, zipfile.ZipFile(source, "r") as archive:
        entries = _entries(archive)
        declared = json.loads(archive.read(entries[_MANIFEST]), object_pairs_hook=_unique_json)
        if not isinstance(declared, dict) or declared.get("format") != _FORMAT:
            raise ValueError("Invalid bundle format.")
        _extract(archive, entries[_DB], snapshot, _digest(declared.get("database_sha256")))
        _extract(archive, entries[_SIDE], side, _digest(declared.get("sql_manifest_sha256")))
        inventory = _inventory(snapshot)
        expected = _manifest(snapshot, side, inventory)
        if _json_bytes(expected) != _json_bytes(declared):
            raise ValueError("Bundle manifest does not match SQL inventory.")
        if set(entries) != {_DB, _SIDE, _MANIFEST} | {b["key"] for b in inventory["blobs"]}:
            raise ValueError("Bundle member set does not match SQL inventory.")
        for item in inventory["blobs"]:
            info = entries[item["key"]]
            if info.file_size != item["size_bytes"]:
                raise ValueError("Blob size mismatch.")
            _extract(archive, info, objects / item["id"], item["sha256"])
    verified = stage / "verified.sqlite"
    sql.restore_database(snapshot, verified)
    if sql._sha256(verified) != expected["database_sha256"]:
        raise ValueError("Restored SQL digest mismatch.")
    return expected, verified


def restore_personal_bundle(bundle, destination_db, destination_assets):
    """Verify everything before publication; restore only to fresh paths."""
    bundle = _path(bundle)
    destination = _path(destination_db, fresh=True)
    assets = _path(destination_assets, fresh=True)
    _disjoint(bundle, destination, assets)
    _check_sql_sidecars(destination, fresh=True)
    _size(bundle.stat().st_size, _MAX_TOTAL + 64*1024**2)
    with tempfile.TemporaryDirectory(prefix=".personal-restore-", dir=destination.parent) as temp:
        with tempfile.TemporaryDirectory(prefix=".personal-objects-", dir=assets.parent) as object_temp:
            objects = Path(object_temp)
            expected, verified = _verify_archive(bundle, Path(temp), objects)
            sql._require_fresh(destination)
            _check_sql_sidecars(destination, fresh=True)
            created_files = []
            created_dirs = []
            try:
                assets.mkdir(mode=0o700)
                created_dirs.append((assets, _identity(assets.lstat())))
                blob_dir = assets / "blobs"
                blob_dir.mkdir(mode=0o700)
                created_dirs.append((blob_dir, _identity(blob_dir.lstat())))
                for item in expected["blobs"]:
                    staged = objects / item["id"]
                    target = blob_dir / item["id"]
                    identity = _identity(staged.lstat())
                    sql._publish_fresh(staged, target)
                    created_files.append((target, identity))
                    if target.stat().st_size != item["size_bytes"] or sql._sha256(target) != item["sha256"]:
                        raise ValueError("Published blob verification failed.")
                _check_sql_sidecars(destination, fresh=True)
                identity = _identity(verified.lstat())
                sql._publish_fresh(verified, destination)
                created_files.append((destination, identity))
                if sql._sha256(destination) != expected["database_sha256"]:
                    raise ValueError("Published SQL verification failed.")
            except BaseException:
                for path, identity in reversed(created_files):
                    _unlink_owned(path, identity)
                for path, identity in reversed(created_dirs):
                    _rmdir_owned(path, identity)
                raise
            return expected
