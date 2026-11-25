"""Owner correction/revoke must preserve original promotion evidence."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
import asyncio
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.tests.integration.test_ctx_f5_3i_b5_tool_response_payload_memory_promotion import (
    _database, _seed_lineage, _service, _source_ref, OWNER, SESSION_ID, OUTPUT,
)
from se.src.transport.gateway.api.v1 import session_router


@pytest.mark.asyncio
async def test_memory_owner_correction_revoke_and_replay(tmp_path, monkeypatch):
    engine, sessions = await _database(tmp_path / "lifecycle.sqlite")
    try:
        async with sessions() as db:
            db.add(User(id=OWNER,email="memory@qa.invalid",password_hash="disabled",status="active"))
            await db.commit()
        await _seed_lineage(sessions)
        promotion=_service(sessions,lambda:"qa-lifecycle")
        record=await promotion.promote(source_ref=_source_ref(),owner_user_id=OWNER)
        class Driver:
            @asynccontextmanager
            async def get_session(self):
                async with sessions() as db:
                    yield db
        container=SimpleNamespace(uow_factory=lambda: SqlAlchemyUnitOfWork(Driver()),
            personal_agent_durability=True,
            storage=SimpleNamespace(promote_tool_response_payload_memory=promotion.promote))
        owner=Identity(user_id=OWNER,auth_type="jwt")
        mid=record.memory_id
        patch=session_router.update_owned_session_memory
        Request=session_router.PersonalMemoryUpdate
        def body(rev,action="correct",content="Owner corrected fact"):
            return Request(expected_revision=rev,action=action,content=content if action=="correct" else None)
        assert (await session_router.read_owned_session_memory(SESSION_ID,mid,owner,container))["revision"]==0
        for who in (Identity(user_id="foreign",auth_type="jwt"),Identity(user_id=OWNER,auth_type="api_key")):
            with pytest.raises(HTTPException) as denied: await patch(SESSION_ID,mid,body(0),who,container)
            assert denied.value.status_code==404
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE users SET status='inactive'"))
        with pytest.raises(HTTPException) as denied:
            await patch(SESSION_ID,mid,body(0),owner,container)
        assert denied.value.status_code==404
        with pytest.raises(HTTPException) as denied:
            await session_router.promote_tool_response_payload_memory_for_session(SESSION_ID,_source_ref(),owner,container)
        assert denied.value.status_code==404
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE users SET status='active'"))
        async def fail_commit(self):
            raise RuntimeError("synthetic commit failure")
        with monkeypatch.context() as m:
            m.setattr(AsyncSession,"commit",fail_commit)
            with pytest.raises(HTTPException) as denied:
                await patch(SESSION_ID,mid,body(0),owner,container)
            assert denied.value.status_code==503
        assert (await session_router.read_owned_session_memory(SESSION_ID,mid,owner,container))["revision"]==0
        result=await patch(SESSION_ID,mid,body(0),owner,container)
        assert result["revision"]==1 and result["state"]=="CORRECTED"
        read=await session_router.read_owned_session_memory(SESSION_ID,mid,owner,container)
        assert read["content"]=="Owner corrected fact" and read["revision"]==1
        assert read["original_content_digest"]==record.content_digest
        with pytest.raises(HTTPException) as denied: await patch(SESSION_ID,mid,body(0),owner,container)
        assert denied.value.status_code==409
        with pytest.raises(HTTPException) as denied:
            await session_router.promote_tool_response_payload_memory_for_session(SESSION_ID,_source_ref(),owner,container)
        assert denied.value.status_code==409
        async def competing(value):
            try: return await patch(SESSION_ID,mid,body(1,content=value),owner,container)
            except HTTPException as exc: return exc.status_code
        outcomes=await asyncio.gather(competing("A"),competing("B"))
        assert sum(isinstance(x,dict) for x in outcomes)==1 and 409 in outcomes
        import json
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE agent_tool_results SET output='{}'"))
        with pytest.raises(HTTPException) as denied:
            await patch(SESSION_ID,mid,body(2),owner,container)
        assert denied.value.status_code==404
        assert (await patch(SESSION_ID,mid,body(2,"revoke"),owner,container))["state"]=="REVOKED"
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE agent_tool_results SET output=:output"),{"output":json.dumps(OUTPUT)})
        assert await session_router.list_owned_session_memory(SESSION_ID,owner,container)==[]
        for operation in (
            lambda: session_router.read_owned_session_memory(SESSION_ID,mid,owner,container),
            lambda: patch(SESSION_ID,mid,body(3),owner,container),
            lambda: session_router.promote_tool_response_payload_memory_for_session(SESSION_ID,_source_ref(),owner,container),
        ):
            with pytest.raises(HTTPException) as denied: await operation()
            assert denied.value.status_code in (404,409)
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT content_digest FROM memory_records"))).scalar_one()==record.content_digest
            assert (await conn.execute(text("SELECT state FROM promotion_reservations"))).scalar_one()=="CONSUMED"
            assert (await conn.execute(text("SELECT count(*) FROM memory_records"))).scalar_one()==1
    finally:
        await engine.dispose()
