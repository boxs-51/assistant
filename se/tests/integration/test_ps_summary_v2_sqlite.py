"""Actual isolated SQLite QA for evidence-backed v2 and restart/revoke."""
import json
import sqlite3
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from se.src.context.manager import ContextEngine
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.user_data.user import User
import se.src.main


class StructuredModel:
    def __init__(self, quote):
        self.quote = quote
        self.calls = 0

    async def execute_with_fallback(self, client, body, **kwargs):
        self.calls += 1
        data = {
            "version": 2, "summary": "Người dùng đã chốt SQLite cho hội thoại.",
            "claims": [{
                "key": "storage.database", "value": "SQLite",
                "status": "ACTIVE", "evidence_sequences": [1],
                "quote": self.quote, "supersedes_sequences": [],
            }],
        }
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=json.dumps(data, ensure_ascii=False)))])


@pytest.mark.asyncio
async def test_v2_evidence_survives_sqlite_restart_and_revocation(tmp_path):
    path = tmp_path / "qa_v2_claims.sqlite"
    url = "sqlite+aiosqlite:///" + path.as_posix()
    eng = create_async_engine(url)
    async with eng.begin() as con:
        await con.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    class Driver:
        get_session = staticmethod(maker)
    factory = lambda: SqlAlchemyUnitOfWork(Driver())
    async with maker() as sql:
        sql.add(User(id="qa-v2-owner", email="qa-v2-owner@example.com",
                     password_hash="synthetic-no-login", status="active"))
        await sql.commit()
    quote = "Tôi chọn SQLite làm cơ sở dữ liệu cho hội thoại."
    async with factory() as uow:
        await uow.sessions.create_session(
            "qa-v2-owner", None, session_id="qa-v2-session")
        await uow.sessions.add_message(
            "qa-v2-session", "user",
            {"type": "text", "data": quote}, turn_id="t1")
        await uow.sessions.add_message(
            "qa-v2-session", "assistant",
            {"type": "text", "data": "Tôi đã ghi nhận lựa chọn SQLite."},
            turn_id="t1")
        await uow.commit()
    owner = Identity(user_id="qa-v2-owner", auth_type="jwt")
    model = StructuredModel(quote)
    context = ContextEngine(None, factory)
    record = await context.summarize_session(
        "qa-v2-session", model, object(), identity=owner, model="qa-summary")
    assert record["version"] == 2 and model.calls == 1
    assert record["claims"][0]["evidence"][0]["sequence"] == 1
    assert record["claims"][0]["evidence"][0]["role"] == "user"
    assert len(record["claims"][0]["evidence"][0]["content_digest"]) == 64
    async with factory() as uow:
        rows = await uow.sessions.get_messages_by_session_id("qa-v2-session")
        metadata = (await uow.sessions.get_by_id("qa-v2-session")).metadata_json
        assert len(rows) == 2
        assert "summary_v2" in metadata and "summary_v1" not in metadata
        assert rows[0].content["data"] == quote
    await eng.dispose()

    reopened_engine = create_async_engine(url)
    reopened_maker = async_sessionmaker(
        reopened_engine, expire_on_commit=False)
    class ReopenedDriver:
        get_session = staticmethod(reopened_maker)
    reopened = lambda: SqlAlchemyUnitOfWork(ReopenedDriver())
    restored = ContextEngine(None, reopened)
    assert await restored.read_session_summary("qa-v2-session", owner) == record
    proof = await restored.get_verified_compaction_summary(
        "qa-v2-session", "qa-v2-owner")
    assert proof is not None
    assert "storage.database: SQLite" in proof.summary
    assert await restored.get_verified_compaction_summary(
        "qa-v2-session", "foreign") is None
    replay = await restored.summarize_session(
        "qa-v2-session", model, object(), identity=owner, model="qa-summary")
    assert replay == record and model.calls == 1
    async with reopened() as uow:
        session = await uow.sessions.get_by_id("qa-v2-session", for_update=True)
        tampered = dict(session.metadata_json)
        wrong = dict(tampered["summary_v2"])
        claims = json.loads(json.dumps(wrong["claims"]))
        claims[0]["evidence"][0]["message_id"] = "foreign-message"
        wrong["claims"] = claims
        tampered["summary_v2"] = wrong
        session.metadata_json = tampered
        await uow.commit()
    assert await restored.get_verified_compaction_summary(
        "qa-v2-session", "qa-v2-owner") is None
    assert await restored.read_session_summary(
        "qa-v2-session", owner) == {"status": "UNVERIFIED"}

    # Regeneration must overwrite only v2 metadata, never canonical Messages.
    repaired = await restored.summarize_session(
        "qa-v2-session", model, object(), identity=owner, model="qa-summary")
    assert repaired == record and model.calls == 2
    async with reopened() as uow:
        await uow.sessions.add_message(
            "qa-v2-session", "user",
            {"type": "text", "data":
             "Tôi đính chính: từ giờ hãy dùng PostgreSQL thay cho SQLite."},
            turn_id="t2")
        await uow.commit()
    assert await restored.get_verified_compaction_summary(
        "qa-v2-session", "qa-v2-owner") is None
    assert await restored.read_session_summary(
        "qa-v2-session", owner) == {"status": "STALE"}
    await reopened_engine.dispose()

    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id='qa-v2-session'"
        ).fetchone()[0] == 3
