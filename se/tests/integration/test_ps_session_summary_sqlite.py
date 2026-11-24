"""Actual SQLite durability for owner-scoped versioned Session Summary."""
from types import SimpleNamespace
import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from se.src.context.manager import ContextEngine
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.infrastructure.storage.models.sql.base import Base
import se.src.main  # registers the canonical ORM model graph


class FixedSummaryModel:
    def __init__(self):
        self.calls = []
    async def execute_with_fallback(self, client, body, **kwargs):
        self.calls.append(body)
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="Owner selected a local storage design."))])


@pytest.mark.asyncio
async def test_summary_survives_sqlite_restart_without_deleting_canonical_messages(tmp_path):
    db = tmp_path / "summary_qa.sqlite"
    url = "sqlite+aiosqlite:///" + db.as_posix()
    engine = create_async_engine(url)
    async with engine.begin() as con:
        await con.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    class Driver:
        get_session = staticmethod(maker)
    factory = lambda: SqlAlchemyUnitOfWork(Driver())
    async with factory() as uow:
        await uow.sessions.create_session(
            "owner-qa", None, session_id="summary-sql")
        await uow.sessions.add_message(
            "summary-sql", "user",
            {"type": "text", "data": "Choose SQLite."}, turn_id="turn-1")
        await uow.sessions.add_message(
            "summary-sql", "assistant",
            {"type": "text", "data": "Use transactions."}, turn_id="turn-1")
        await uow.commit()

    model = FixedSummaryModel()
    result = await ContextEngine(None, factory).summarize_session(
        "summary-sql", model, object(),
        identity=Identity(user_id="owner-qa", auth_type="jwt"),
        model="qa-fixed-model")
    assert result["through_sequence"] == 2
    assert len(model.calls) == 1
    await engine.dispose()

    engine2 = create_async_engine(url)
    maker2 = async_sessionmaker(engine2, expire_on_commit=False)
    class ReopenedDriver:
        get_session = staticmethod(maker2)
    reopened = lambda: SqlAlchemyUnitOfWork(ReopenedDriver())
    async with reopened() as uow:
        row = await uow.sessions.get_by_id("summary-sql")
        messages = await uow.sessions.get_messages_by_session_id("summary-sql")
        assert len(messages) == 2
        assert row.user_id == "owner-qa"
        assert row.metadata_json["summary_v1"] == result
        assert [m.sequence for m in messages] == [1, 2]
    replay = await ContextEngine(None, reopened).summarize_session(
        "summary-sql", model, object(),
        identity=Identity(user_id="owner-qa", auth_type="jwt"),
        model="qa-fixed-model")
    assert replay == result and len(model.calls) == 1
    engine_context = ContextEngine(None, reopened)
    proof = await engine_context.get_verified_compaction_summary(
        "summary-sql", "owner-qa")
    assert proof.source_digest == result["source_digest"]
    assert proof.covered_messages == (
        ("user", "Choose SQLite."), ("assistant", "Use transactions."))
    assert (await engine_context.get_verified_compaction_summary(
        "summary-sql", "foreign-owner")) is None

    async with reopened() as uow:
        source_id = (await uow.sessions.get_messages_by_session_id(
            "summary-sql"))[0].id
        await uow.sessions.add_message(
            "summary-sql", "user",
            {"type": "text", "data": "A newer turn."}, turn_id="turn-2")
        await uow.commit()
    appended = await engine_context.get_verified_compaction_summary(
        "summary-sql", "owner-qa")
    assert appended == proof
    async with reopened() as uow:
        await uow.sessions.update_message_content(
            "summary-sql", source_id, "Edited old source.")
        await uow.commit()
    assert await engine_context.get_verified_compaction_summary(
        "summary-sql", "owner-qa") is None

    await engine2.dispose()

    import sqlite3
    with sqlite3.connect(db) as con:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 3
