"""32i HMAC v2 additive SQL contract; SQLite only, never production DDL."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[3]
PRE_32I = "32h_s_freeze04_key_retention"
REV_32I = "32i_s2_hmac_key_identity"


def _config(tmp_path, monkeypatch):
    db = tmp_path / "s2_hmac_v2.sqlite"
    monkeypatch.setenv("ASSISTANT_ALEMBIC_DATABASE_URL",
                       f"sqlite+aiosqlite:///{db.as_posix()}")
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location",
                        str(ROOT / "se/src/infrastructure/storage/migrations/sql"))
    return db, cfg


def test_32i_preserves_v1_nulls_and_enforces_v2_identity_unique(tmp_path, monkeypatch):
    db, cfg = _config(tmp_path, monkeypatch)
    command.upgrade(cfg, PRE_32I)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO chat_request_idempotency "
            "(owner_user_id,endpoint,key_digest,intent_digest,session_id,turn_id) "
            "VALUES (?,?,?,?,?,?)",
            ("owner", "/v1/chat/completions", "a"*64, "b"*64, "s-v1", "t-v1"),
        )
        conn.commit()
    command.upgrade(cfg, REV_32I)
    with sqlite3.connect(db) as conn:
        cols = {row[1] for row in conn.execute(
            "PRAGMA table_info(chat_request_idempotency)"
        )}
        assert {"digest_scheme", "mac_key_id", "identity_digest"} <= cols
        assert conn.execute(
            "SELECT digest_scheme,mac_key_id,identity_digest "
            "FROM chat_request_idempotency WHERE session_id='s-v1'"
        ).fetchone() == (None, None, None)
        insert = (
            "INSERT INTO chat_request_idempotency "
            "(owner_user_id,endpoint,key_digest,intent_digest,session_id,turn_id,"
            "digest_scheme,mac_key_id,identity_digest) VALUES (?,?,?,?,?,?,?,?,?)"
        )
        conn.execute(insert, (
            "owner", "/v1/chat/completions", "c"*64, "d"*64, "s-v2", "t-v2",
            "HMAC_V2", "A", "e"*64,
        ))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, (
                "owner", "/v1/chat/completions", "f"*64, "d"*64, "s-v3", "t-v3",
                "HMAC_V2", "B", "e"*64,
            ))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, (
                "owner", "/v1/chat/completions", "1"*64, "d"*64, "s-bad", "t-bad",
                "HMAC_V2", None, "2"*64,
            ))
        conn.commit()
    with pytest.raises(RuntimeError, match="Refusing downgrade"):
        command.downgrade(cfg, PRE_32I)
