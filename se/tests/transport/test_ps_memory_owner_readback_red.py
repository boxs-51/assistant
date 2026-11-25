"""Personal Owner Memory readback uses real promotion and source lineage."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.tests.integration.test_ctx_f5_3i_b5_tool_response_payload_memory_promotion import (
    _database, _seed_lineage, _service, _source_ref, OWNER, SESSION_ID, OUTPUT,
)
from se.src.transport.gateway.api.v1 import session_router


@pytest.mark.asyncio
async def test_personal_memory_readback_scope_and_current_proof(tmp_path):
    engine, sessions = await _database(tmp_path / "readback.sqlite")
    try:
        async with sessions() as db:
            db.add(User(id=OWNER,email="memory@qa.invalid",password_hash="disabled",status="active"))
            await db.commit()
        await _seed_lineage(sessions)
        record=await _service(sessions,lambda:"qa-promotion").promote(
            source_ref=_source_ref(),owner_user_id=OWNER)
        @asynccontextmanager
        async def factory():
            async with sessions() as db:
                yield SimpleNamespace(session=db)
        container=SimpleNamespace(uow_factory=factory,personal_agent_durability=True)
        owner=Identity(user_id=OWNER,auth_type="jwt")
        listing=await session_router.list_owned_session_memory(SESSION_ID,owner,container)
        assert [item["memory_id"] for item in listing]==[record.memory_id]
        assert "content" not in listing[0]
        assert await session_router.list_owned_session_memory(
            SESSION_ID,owner,container,limit=1,after_id=record.memory_id)==[]
        with pytest.raises(HTTPException) as denied:
            await session_router.list_owned_session_memory(SESSION_ID,owner,container,after_id="bad")
        assert denied.value.status_code==422
        container.personal_agent_durability=False
        try:
            with pytest.raises(HTTPException) as denied:
                await session_router.read_owned_session_memory(SESSION_ID,record.memory_id,owner,container)
            assert denied.value.status_code==503
        finally:
            container.personal_agent_durability=True

        detail=await session_router.read_owned_session_memory(SESSION_ID,record.memory_id,owner,container)
        assert detail["content"]==OUTPUT and detail["source_ref"]["session_id"]==SESSION_ID
        for sid,who in [(SESSION_ID,Identity(user_id="foreign",auth_type="jwt")),
                        (SESSION_ID,Identity(user_id=OWNER,auth_type="api_key")),
                        ("foreign-session",owner)]:
            with pytest.raises(HTTPException) as denied:
                await session_router.read_owned_session_memory(sid,record.memory_id,who,container)
            assert denied.value.status_code==404
        with pytest.raises(HTTPException) as denied:
            await session_router.list_owned_session_memory(SESSION_ID,owner,container,limit=51)
        assert denied.value.status_code==422
        # Revoked or missing promotion authority cannot grant readback.
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE promotion_reservations SET state='REVOKED'"))
        assert await session_router.list_owned_session_memory(SESSION_ID,owner,container)==[]
        with pytest.raises(HTTPException) as denied:
            await session_router.read_owned_session_memory(SESSION_ID,record.memory_id,owner,container)
        assert denied.value.status_code==404
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE promotion_reservations SET state='CONSUMED'"))
            await conn.execute(text("UPDATE memory_records SET content_json='{}'"))
        with pytest.raises(HTTPException) as denied:
            await session_router.read_owned_session_memory(SESSION_ID,record.memory_id,owner,container)
        assert denied.value.status_code==503
        import json
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE memory_records SET content_json=:value"),{"value":json.dumps(OUTPUT)})
            await conn.execute(text("UPDATE sessions SET user_id='foreign'"))
        with pytest.raises(HTTPException) as denied:
            await session_router.list_owned_session_memory(SESSION_ID,owner,container)
        assert denied.value.status_code==404
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE sessions SET user_id=:owner"),{"owner":OWNER})
            await conn.execute(text("UPDATE users SET status='inactive'"))
        with pytest.raises(HTTPException) as denied:
            await session_router.list_owned_session_memory(SESSION_ID,owner,container)
        assert denied.value.status_code==404
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE users SET status='active'"))
            await conn.execute(text("UPDATE agent_tool_results SET output='{}'"))
        with pytest.raises(HTTPException) as denied:
            await session_router.read_owned_session_memory(SESSION_ID,record.memory_id,owner,container)
        assert denied.value.status_code==404
    finally:
        await engine.dispose()
