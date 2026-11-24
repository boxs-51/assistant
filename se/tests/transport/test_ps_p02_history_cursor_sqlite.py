"""P0-02 exclusive sequence cursor against isolated SQLite, no Owner data."""
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from se.src.infrastructure.storage.repositories.chat_data.sessions import SessionRepository
from se.src.transport.gateway.api.v1.session_router import list_session_messages
from se.src.domain.schemas.identity import Identity


@pytest.mark.asyncio
async def test_cursor_returns_newer_canonical_turns_not_oldest_100(tmp_path):
    db_file=tmp_path/"synthetic-history.sqlite"
    with closing(sqlite3.connect(db_file)) as conn:
        conn.execute("""
            CREATE TABLE messages(
              id TEXT PRIMARY KEY, session_id TEXT NOT NULL, role TEXT NOT NULL,
              content JSON NOT NULL, turn_id TEXT NOT NULL, sequence INTEGER NOT NULL,
              durable_writer_marker TEXT, created_at TIMESTAMP NOT NULL,
              completed_at TIMESTAMP)
        """)
        for seq in range(1,132):
            conn.execute(
                "INSERT INTO messages(id,session_id,role,content,turn_id,sequence,created_at)"
                " VALUES(?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                (f"m{seq}","s-owner","user",json.dumps({"type":"text","data":str(seq)}),
                 f"turn-{seq}",seq))
        conn.execute(
            "INSERT INTO messages(id,session_id,role,content,turn_id,sequence,created_at)"
            " VALUES(?,?,?,?,?,?,CURRENT_TIMESTAMP)",
            ("foreign-1","s-foreign","user",'{"type":"text","data":"foreign"}',"t-foreign",110))
        conn.commit()
    engine=create_async_engine("sqlite+aiosqlite:///"+db_file.as_posix())
    try:
        session_factory=async_sessionmaker(engine,expire_on_commit=False)
        async with session_factory() as session:
            repository=SessionRepository(session)
            oldest=await repository.get_messages_by_session_id("s-owner")
            assert len(oldest)==100 and [x.sequence for x in oldest]==list(range(1,101))
            fresh=await repository.get_messages_by_session_id(
                "s-owner",limit=50,after_sequence=100)
            assert [x.sequence for x in fresh]==list(range(101,132))
            assert all(x.session_id=="s-owner" for x in fresh)
            assert await repository.get_messages_by_session_id(
                "s-owner",limit=50,after_sequence=131)==[]
            for invalid in (-1,True,"100"):
                with pytest.raises(ValueError):
                    await repository.get_messages_by_session_id(
                        "s-owner",limit=50,after_sequence=invalid)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_cursor_route_keeps_owner_authorization_before_reading_messages():
    called=[]
    class Repo:
        async def get_by_id(self,name):
            return SimpleNamespace(id=name,user_id="qa-owner-A")
        async def get_messages_by_session_id(self,name,**kwargs):
            called.append((name,kwargs))
            return [SimpleNamespace(id="m101",role="assistant",
                                    content={"type":"text","data":"synthetic"},
                                    turn_id="turn-101",sequence=101,
                                    created_at=None,completed_at=None)]
    class Uow:
        sessions=Repo()
        async def __aenter__(self):return self
        async def __aexit__(self,*_):return False
    container=SimpleNamespace(uow_factory=lambda:Uow())
    with pytest.raises(HTTPException) as denied:
        await list_session_messages("s",Identity(user_id="qa-owner-B",auth_type="jwt"),
                                    container,after_sequence=100,limit=50)
    assert denied.value.status_code==403 and called==[]
    messages=await list_session_messages(
        "s",Identity(user_id="qa-owner-A",auth_type="jwt"),
        container,after_sequence=100,limit=50)
    assert len(messages)==1 and messages[0]["sequence"]==101
    assert called==[("s",{"limit":50,"after_sequence":100})]


@pytest.mark.asyncio
async def test_history_route_rejects_invalid_cursor_and_limit():
    for sequence,limit in ((-1,100),(None,0),(None,501)):
        with pytest.raises(HTTPException) as denied:
            await list_session_messages("s",Identity(user_id="qa-owner-A",auth_type="jwt"),
                                        object(),after_sequence=sequence,limit=limit)
        assert denied.value.status_code==422
