"""Opt-in personal-server SQLite snapshots, with fail-closed fresh-path restore.

SQL-only APIs include canonical database pages; opt-in bundle APIs also cover
canonical local objects. Configuration/secrets require separate owner custody. Never overwrite an
existing database or start a server from this module.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

_FORMAT = "PS_SQLITE_BACKUP_V1"
_REQUIRED_TABLES = (
    "users",
    "sessions",
    "messages",
    "agent_tasks",
    "agent_tool_calls",
    "agent_tool_results",
)


def _checked_path(value: str | Path, *, fresh_output: bool = False) -> Path:
    raw = Path(value).expanduser()
    # resolve() follows a dangling link and can make an occupied output alias
    # look absent. Reject the raw output leaf BEFORE resolving it.
    if fresh_output and raw.is_symlink():
        raise ValueError("Refusing a symbolic-link SQLite output path.")
    return raw.resolve(strict=False)


def _readonly(source: Path):
    if not source.is_file():
        raise FileNotFoundError("SQLite source database does not exist.")
    # Use SQLite's URI read-only mode. A missing database must NEVER be created.
    return sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5.0)


def _inspect(connection: sqlite3.Connection) -> dict[str, int]:
    integrity = connection.execute("PRAGMA integrity_check").fetchone()
    if integrity is None or integrity[0] != "ok":
        raise ValueError("SQLite integrity check failed.")
    tables = {
        row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    if set(_REQUIRED_TABLES) - tables:
        raise ValueError("SQLite canonical schema is missing required tables.")
    return {
        name: int(connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
        for name in _REQUIRED_TABLES
    }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _stage(parent: Path) -> Path:
    if not parent.is_dir():
        raise FileNotFoundError("Destination directory does not exist.")
    fd, name = tempfile.mkstemp(prefix=".personal-sqlite-", suffix=".partial", dir=parent)
    os.close(fd)
    return Path(name)


def _require_fresh(target: Path) -> None:
    if os.path.lexists(target):
        raise FileExistsError("Refusing to overwrite an existing target.")


def _publish_fresh(staging: Path, target: Path) -> None:
    # Atomic no-replace on NTFS and POSIX: no TOCTOU between exists and open.
    # Hard link and stage are on the same filesystem by construction.
    os.link(staging, target)


def _manifest_path(archive: Path) -> Path:
    return Path(str(archive) + ".manifest.json")


def backup_database(source: str | Path, destination: str | Path) -> dict:
    """Consistent online SQLite copy. The live database is never modified."""
    source = _checked_path(source)
    destination = _checked_path(destination, fresh_output=True)
    manifest = _manifest_path(destination)
    if source in (destination, manifest):
        raise ValueError("Backup destination must differ from source database.")
    _require_fresh(destination)
    _require_fresh(manifest)

    stage_db = stage_manifest = None
    created_archive = False
    try:
        stage_db = _stage(destination.parent)
        with closing(_readonly(source)) as reader:
            with closing(sqlite3.connect(stage_db, timeout=5.0)) as writer:
                reader.backup(writer, pages=256, sleep=0.02)
                writer.commit()
        with closing(_readonly(stage_db)) as snapshot:
            counts = _inspect(snapshot)
        receipt = {
            "format": _FORMAT,
            "database_sha256": _sha256(stage_db),
            "size_bytes": stage_db.stat().st_size,
            "counts": counts,
            "created_utc": datetime.now(timezone.utc).isoformat(),
        }
        stage_manifest = _stage(destination.parent)
        with stage_manifest.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(receipt, f, sort_keys=True, separators=(",", ":"))
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        _publish_fresh(stage_db, destination)
        created_archive = True
        try:
            _publish_fresh(stage_manifest, manifest)
        except BaseException:
            # Only roll back the newly created link to our own staged inode.
            if (destination.exists() and
                    destination.stat().st_ino == stage_db.stat().st_ino and
                    destination.stat().st_dev == stage_db.stat().st_dev):
                destination.unlink()
            raise
        return receipt
    finally:
        if stage_db is not None:
            stage_db.unlink(missing_ok=True)
        if stage_manifest is not None:
            stage_manifest.unlink(missing_ok=True)


def restore_database(archive: str | Path, destination: str | Path) -> dict:
    """Validate a backup and restore ONLY into a never-existing fresh path."""
    archive = _checked_path(archive)
    destination = _checked_path(destination, fresh_output=True)
    _require_fresh(destination)
    if archive == destination:
        raise ValueError("Restore target must differ from backup.")
    manifest_path = _manifest_path(archive)
    if not manifest_path.is_file():
        raise FileNotFoundError("SQLite backup manifest is missing.")
    receipt = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(receipt, dict) or receipt.get("format") != _FORMAT:
        raise ValueError("SQLite backup manifest format is invalid.")
    digest = receipt.get("database_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        raise ValueError("SQLite backup checksum is invalid.")
    if not archive.is_file() or _sha256(archive) != digest:
        raise ValueError("SQLite backup SHA256 checksum mismatch.")
    if receipt.get("size_bytes") != archive.stat().st_size:
        raise ValueError("SQLite backup size mismatch.")
    with closing(_readonly(archive)) as reader:
        counts = _inspect(reader)
    if counts != receipt.get("counts"):
        raise ValueError("SQLite backup schema/counts mismatch.")

    stage = None
    try:
        stage = _stage(destination.parent)
        with archive.open("rb") as source, stage.open("wb") as target:
            shutil.copyfileobj(source, target, length=1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        if _sha256(stage) != digest:
            raise ValueError("SQLite backup changed during restore.")
        with closing(_readonly(stage)) as restored:
            if _inspect(restored) != counts:
                raise ValueError("Restored SQLite integrity/schema mismatch.")
        _publish_fresh(stage, destination)
        return receipt
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def backup_personal_bundle(database, assets_root, destination, *, writers_quiesced=False):
    """Offline SQL and CAS snapshot; explicit quiescence attestation required."""
    from .personal_bundle import backup_personal_bundle as backup
    return backup(database, assets_root, destination, writers_quiesced=writers_quiesced)


def restore_personal_bundle(bundle, destination_db, destination_assets):
    """Restore verified bundle to fresh SQL and asset paths."""
    from .personal_bundle import restore_personal_bundle as restore
    return restore(bundle, destination_db, destination_assets)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Offline opt-in personal SQLite backup/restore; never overwrites."
    )
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    func = backup_database if args.action == "backup" else restore_database
    result = func(args.source, args.output)
    print(json.dumps({
        "format": result["format"],
        "database_sha256": result["database_sha256"],
        "size_bytes": result["size_bytes"],
        "counts": result["counts"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
