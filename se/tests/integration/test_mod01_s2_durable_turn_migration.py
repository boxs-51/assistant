"""S2-FIX-02C-DURABLE-TURN RED-first additive schema and migration gates.

Only temporary SQLite files and offline PostgreSQL SQL compilation are used.
This does NOT claim real PostgreSQL acceptance.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.chat_data import session as _session


ROOT = Path(__file__).resolve().parents[3]
PREV = "31t_direct_terminal_permission"
NEW = "32a_s2_durable_turn_receipts"


def _config(tmp_path, monkeypatch):
    db = tmp_path / "s2_durable_turn_isolated.sqlite"
    uri = f"sqlite+aiosqlite:///{db.as_posix()}"
    monkeypatch.setenv("ASSISTANT_ALEMBIC_DATABASE_URL", uri)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option(
        "script_location",
        str(ROOT / "se/src/infrastructure/storage/migrations/sql"),
    )
    return db, config


def _assert_relational_contract():
    receipts = Base.metadata.tables["chat_turn_receipts"]
    outputs = Base.metadata.tables["chat_turn_outputs"]
    assert {c.name for c in receipts.primary_key.columns} == {
        "session_id", "turn_id",
    }
    assert {c.name for c in outputs.primary_key.columns} == {
        "session_id", "turn_id", "output_slot",
    }
    assert receipts.c.owner_user_id.foreign_keys == set()
    assert receipts.c.request_hash.nullable is False
    assert outputs.c.message_id.nullable is True
    assert any(
        isinstance(c, UniqueConstraint)
        and {x.name for x in c.columns} == {"message_id"}
        for c in outputs.constraints
    )
    assert any(
        isinstance(c, ForeignKeyConstraint)
        and c.ondelete == "CASCADE"
        and {x.name for x in c.columns} == {"session_id", "turn_id"}
        for c in outputs.constraints
    )
    assert any(
        isinstance(c, ForeignKeyConstraint)
        and c.ondelete == "SET NULL"
        and {x.name for x in c.columns} == {"message_id"}
        for c in outputs.constraints
    )
    assert any(isinstance(c, CheckConstraint) for c in receipts.constraints)
    assert "ix_chat_turn_receipts_owner_state" in {
        index.name for index in receipts.indexes
    }


def test_receipt_output_models_have_exact_composite_keys_and_retention_rules():
    _assert_relational_contract()
    assert {c.name for c in Base.metadata.tables["messages"].primary_key.columns} == {"id"}
    assert not any(
        isinstance(c, UniqueConstraint)
        and {"session_id", "turn_id"} <= {x.name for x in c.columns}
        for c in Base.metadata.tables["messages"].constraints
    )


def test_postgresql_offline_ddl_has_request_claim_output_fences_and_no_messages_change():
    _assert_relational_contract()
    ddl = "\n".join(
        str(CreateTable(Base.metadata.tables[table]).compile(
            dialect=postgresql.dialect()
        ))
        for table in ("chat_turn_receipts", "chat_turn_outputs")
    )
    assert "PRIMARY KEY (session_id, turn_id)" in ddl
    assert "PRIMARY KEY (session_id, turn_id, output_slot)" in ddl
    assert "ON DELETE CASCADE" in ddl
    assert "ON DELETE SET NULL" in ddl
    assert "UNIQUE (message_id)" in ddl


def test_migration_is_linear_child_of_reviewed_head(tmp_path, monkeypatch):
    _, config = _config(tmp_path, monkeypatch)
    scripts = ScriptDirectory.from_config(config)
    # 32a remains independently testable after its reviewed linear child 32b.
    assert scripts.get_heads() == ["33e_personal_memory_state"]
    assert scripts.get_revision("33e_personal_memory_state").down_revision == "33d_personal_agent_admission"
    assert scripts.get_revision("33d_personal_agent_admission").down_revision == "33c_personal_agent_selections"
    assert scripts.get_revision("33c_personal_agent_selections").down_revision == "33b_personal_skill_publications"
    assert scripts.get_revision("33b_personal_skill_publications").down_revision == "33a_personal_agent_definitions"
    assert scripts.get_revision("33a_personal_agent_definitions").down_revision == "32h_s_freeze04_key_retention"
    assert scripts.get_revision(
        "32h_s_freeze04_key_retention"
    ).down_revision == "32g_s_freeze03_sql_grant_contract"
    assert scripts.get_revision(
        "32g_s_freeze03_sql_grant_contract"
    ).down_revision == "32f_s_freeze02_recovery_binding"
    assert scripts.get_revision(
        "32f_s_freeze02_recovery_binding"
    ).down_revision == "32e_s_freeze01_terminal_states"
    assert scripts.get_revision(
        "32e_s_freeze01_terminal_states"
    ).down_revision == "32d_s2_auth_grant_epoch"
    assert scripts.get_revision("32d_s2_auth_grant_epoch").down_revision == "32c_s2_chat_lifecycle_source"
    assert scripts.get_revision("32c_s2_chat_lifecycle_source").down_revision == "32b_s2_mixed_writer_fence"
    assert scripts.get_revision("32b_s2_mixed_writer_fence").down_revision == NEW
    assert scripts.get_revision(NEW).down_revision == PREV


def test_sqlite_upgrade_preserves_old_messages_and_empty_downgrade(tmp_path, monkeypatch):
    db, config = _config(tmp_path, monkeypatch)
    command.upgrade(config, PREV)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash) VALUES (?,?,?)",
            ("s2-owner", "s2@example.invalid", "fake-password-hash"),
        )
        conn.execute(
            "INSERT INTO sessions (id,user_id,status,next_message_sequence) VALUES (?,?,'active',?)",
            ("s2-session", "s2-owner", 1),
        )
        conn.execute(
            "INSERT INTO messages (id,session_id,role,content,turn_id,sequence,"
            "created_at) VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)",
            ("s2-old-message","s2-session","user",'"legacy"', "old-turn",1),
        )
        conn.commit()
    command.upgrade(config, NEW)
    with sqlite3.connect(db) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert {"chat_turn_receipts", "chat_turn_outputs"} <= tables
        assert conn.execute(
            "SELECT count(*) FROM messages WHERE id='s2-old-message'"
        ).fetchone()[0] == 1
        assert conn.execute(
            "SELECT turn_id FROM messages WHERE id='s2-old-message'"
        ).fetchone()[0] == "old-turn"
    command.downgrade(config, PREV)
    with sqlite3.connect(db) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert "chat_turn_receipts" not in tables
        assert "chat_turn_outputs" not in tables
        assert conn.execute(
            "SELECT count(*) FROM messages WHERE id='s2-old-message'"
        ).fetchone()[0] == 1


def test_sqlite_downgrade_rejects_nonempty_durable_receipts(tmp_path, monkeypatch):
    db, config = _config(tmp_path, monkeypatch)
    command.upgrade(config, NEW)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash) VALUES (?,?,?)",
            ("s2-owner", "s2@example.invalid", "fake-password-hash"),
        )
        conn.execute(
            "INSERT INTO sessions (id,user_id,status,next_message_sequence) VALUES (?,?,'active',?)",
            ("s2-session", "s2-owner", 0),
        )
        conn.execute(
            "INSERT INTO chat_turn_receipts "
            "(session_id,turn_id,owner_user_id,request_hash,state) "
            "VALUES (?,?,?,?,?)",
            ("s2-session", "turn-1", "s2-owner", "a"*64, "REQUEST_PERSISTED"),
        )
        conn.commit()
    with pytest.raises(RuntimeError, match="receipt|active|nonempty|refuse|downgrade"):
        command.downgrade(config, PREV)
    with sqlite3.connect(db) as conn:
        assert conn.execute(
            "SELECT count(*) FROM chat_turn_receipts"
        ).fetchone()[0] == 1
        assert conn.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()[0] == NEW


def test_sqlite_claim_and_output_constraints_with_retention_tombstone(tmp_path, monkeypatch):
    db, config = _config(tmp_path, monkeypatch)
    command.upgrade(config, NEW)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        conn.execute(
            "INSERT INTO users(id,email,password_hash) VALUES (?,?,?)",
            ("s2-owner", "s2@example.invalid", "fake-password-hash"),
        )
        conn.execute(
            "INSERT INTO sessions(id,user_id,status,next_message_sequence)"
            " VALUES (?,?,'active',?)",
            ("s2-session", "s2-owner", 1),
        )
        conn.execute(
            "INSERT INTO messages(id,session_id,role,content,turn_id,sequence,"
            "created_at) VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)",
            ("s2-assistant-msg","s2-session","assistant",'"answer"', "turn-1",1),
        )
        claim = (
            "INSERT INTO chat_turn_receipts "
            "(session_id,turn_id,owner_user_id,request_hash,state) "
            "VALUES (?,?,?,?,?)"
        )
        conn.execute(
            claim, ("s2-session","turn-1","s2-owner","a"*64,"REQUEST_PERSISTED")
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                claim, ("s2-session","turn-1","s2-owner","a"*64,"REQUEST_PERSISTED")
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                claim, ("s2-session","turn-2","s2-owner","short","REQUEST_PERSISTED")
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                claim, ("s2-session","turn-2","s2-owner","b"*64,"UNRECOGNIZED")
            )
        output = (
            "INSERT INTO chat_turn_outputs "
            "(session_id,turn_id,output_slot,response_hash,message_id) "
            "VALUES (?,?,?,?,?)"
        )
        conn.execute(
            output,
            ("s2-session","turn-1","assistant.final.0","c"*64,"s2-assistant-msg"),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                output,
                ("s2-session","turn-1","assistant.final.0","c"*64,"s2-assistant-msg"),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                output,
                ("s2-session","turn-1","assistant.final.1","c"*64,"s2-assistant-msg"),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                output,
                ("s2-session","missing","assistant.final.0","c"*64,None),
            )
        conn.execute("DELETE FROM messages WHERE id='s2-assistant-msg'")
        assert conn.execute(
            "SELECT message_id FROM chat_turn_outputs"
        ).fetchone() == (None,)
        assert conn.execute(
            "SELECT count(*) FROM chat_turn_receipts"
        ).fetchone() == (1,)
        # The Session remains the authority for retaining the turn receipt.
        conn.execute("DELETE FROM sessions WHERE id='s2-session'")
        assert conn.execute(
            "SELECT count(*) FROM chat_turn_receipts"
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM chat_turn_outputs"
        ).fetchone() == (0,)
        conn.commit()
    command.downgrade(config, PREV)
