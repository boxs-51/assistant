"""Actual SQLite QA: reject conflicting summary at create, replay and read."""
import sqlite3
from types import SimpleNamespace
import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from se.src.context.manager import ContextEngine
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.user_data.user import User
import se.src.main  # ORM registry


class ModelAnswer:
    def __init__(self, fact):
        self.fact = fact
        self.calls = 0
    async def execute_with_fallback(self, client, body, **kwargs):
        self.calls += 1
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=self.fact))])


@pytest.mark.asyncio
async def test_conflicting_summary_never_commits_into_canonical_sqlite(tmp_path):
    path = tmp_path / "summary_fact_qa.sqlite"
    url = "sqlite+aiosqlite:///" + path.as_posix()
    engine = create_async_engine(url)
    async with engine.begin() as con:
        await con.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as setup:
        setup.add(User(id="qa-owner", email="qa-fact-summary@example.com",
                       password_hash="synthetic-test-only", status="active"))
        await setup.commit()
    class Driver:
        get_session = staticmethod(maker)
    factory = lambda: SqlAlchemyUnitOfWork(Driver())
    async with factory() as uow:
        await uow.sessions.create_session(
            "qa-owner", None, session_id="qa-fact-session")
        await uow.sessions.add_message(
            "qa-fact-session", "user",
            {"type": "text", "data": "Tôi chọn SQLite cho dữ liệu hội thoại."}, turn_id="turn-1")
        await uow.sessions.add_message(
            "qa-fact-session", "assistant",
            {"type": "text", "data": "Tôi đã ghi nhận lựa chọn."}, turn_id="turn-1")
        await uow.commit()
    identity = Identity(user_id="qa-owner", auth_type="jwt")
    context = ContextEngine(None, factory)
    wrong = ModelAnswer("Người dùng đã chọn PostgreSQL cho dữ liệu hội thoại.")
    with pytest.raises(ValueError, match="fact"):
        await context.summarize_session(
            "qa-fact-session", wrong, object(),
            identity=identity, model="qa-model")
    async with factory() as uow:
        row = await uow.sessions.get_by_id("qa-fact-session")
        messages = await uow.sessions.get_messages_by_session_id("qa-fact-session")
        assert (row.metadata_json or {}).get("summary_v1") is None
        assert len(messages) == 2
        assert [m.sequence for m in messages] == [1, 2]

    correct = ModelAnswer("Người dùng đã chọn SQLite cho dữ liệu hội thoại.")
    record = await context.summarize_session(
        "qa-fact-session", correct, object(),
        identity=identity, model="qa-model")
    assert record["summary"] == "Người dùng đã chọn SQLite cho dữ liệu hội thoại."
    assert len(record["source_digest"]) == 64
    await engine.dispose()
    reopened_engine = create_async_engine(url)
    reopened_maker = async_sessionmaker(reopened_engine, expire_on_commit=False)
    class ReopenedDriver:
        get_session = staticmethod(reopened_maker)
    reopened = lambda: SqlAlchemyUnitOfWork(ReopenedDriver())
    reopened_context = ContextEngine(None, reopened)
    receipt = await reopened_context.get_verified_compaction_summary(
        "qa-fact-session", "qa-owner")
    assert receipt is not None
    assert receipt.summary == "Người dùng đã chọn SQLite cho dữ liệu hội thoại."
    assert receipt.covered_messages == (
        ("user", "Tôi chọn SQLite cho dữ liệu hội thoại."),
        ("assistant", "Tôi đã ghi nhận lựa chọn."),
    )
    async with reopened() as uow:
        row = await uow.sessions.get_by_id("qa-fact-session", for_update=True)
        bad = dict(row.metadata_json)
        bad["summary_v1"] = {**bad["summary_v1"],
                             "summary": "Người dùng đã chọn PostgreSQL cho dữ liệu hội thoại."}
        row.metadata_json = bad
        await uow.commit()
    assert await reopened_context.get_verified_compaction_summary(
        "qa-fact-session", "qa-owner") is None
    assert await reopened_context.read_session_summary(
        "qa-fact-session", identity) == {"status": "UNVERIFIED"}
    refreshed = await reopened_context.summarize_session(
        "qa-fact-session", ModelAnswer("Người dùng đã chọn SQLite cho dữ liệu hội thoại."), object(),
        identity=identity, model="qa-model")
    assert refreshed["summary"] == "Người dùng đã chọn SQLite cho dữ liệu hội thoại."
    assert await reopened_context.read_session_summary(
        "qa-fact-session", identity) == refreshed
    async with reopened() as uow:
        assert len(await uow.sessions.get_messages_by_session_id(
            "qa-fact-session")) == 2
    await reopened_engine.dispose()

    with sqlite3.connect(path) as con:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        assert con.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id='qa-fact-session'"
        ).fetchone()[0] == 2
