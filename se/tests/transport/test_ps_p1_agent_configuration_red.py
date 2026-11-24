"""Personal Owner Agent configuration management, immutable copy and lineage-safe behavior."""
import pytest
from fastapi import HTTPException
from se.tests.transport.test_ps_p003_http_agent_sqlite import sql, personal, count
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.src.transport.gateway.api.v1 import agent_router
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability

async def configuration(name, container, identity):
    handler=getattr(agent_router,"get_personal_agent_configuration",None)
    assert callable(handler),"P1_AGENT_CONFIGURATION_READ_MISSING"
    return await handler(name,container,identity)

@pytest.mark.asyncio
async def test_owner_reads_durable_configuration_after_restart(sql):
    engine,factory=sql
    owner=ident("qa-owner-A")
    first,_=personal(factory)
    original=agent()
    await register_agent_capability(original,owner,first)
    cold,_=personal(factory)
    from se.src.application.personal_agents import hydrate_owner_agents
    await hydrate_owner_agents(cold)
    result=await configuration(original.name,cold,owner)
    assert result["definition"]==original.model_dump(mode="json")
    assert result["revision"]==1 and result["state"]=="ACTIVE"
    assert len(result["canonical_digest"])==64
    assert await count(engine)==1

@pytest.mark.asyncio
async def test_foreign_configuration_read_is_not_found(sql):
    _,factory=sql
    first,_=personal(factory)
    original=agent()
    await register_agent_capability(original,ident("qa-owner-A"),first)
    for principal in [ident("qa-owner-B"),ident("unknown")]:
        with pytest.raises(HTTPException) as exc:
            await configuration(original.name,first,principal)
        assert exc.value.status_code==404

@pytest.mark.asyncio
async def test_immutable_copy_preserves_existing_agent_and_task_selection(sql):
    engine,factory=sql
    owner=ident("qa-owner-A")
    container,coordinator=personal(factory)
    original=agent()
    await register_agent_capability(original,owner,container)
    session=coordinator.create_session(owner,[original.name])
    task=coordinator.create_task(session.session_id,original.name,{"prompt":"qa"},owner)
    revised=original.model_copy(update={"name":original.name+"-v2","instruction":"revised"})
    await register_agent_capability(revised,owner,container)
    assert coordinator._require_agent(task.assigned_agent_id,owner)==original
    assert container.agent_registry.get(revised.name)==revised
    assert await count(engine)==2
    with pytest.raises(HTTPException) as exc:
        await register_agent_capability(original.model_copy(update={"instruction":"overwrite"}),owner,container)
    assert exc.value.status_code==409
    assert container.agent_registry.get(original.name)==original


@pytest.mark.asyncio
async def test_legacy_and_non_jwt_configuration_read_denied(sql):
    from se.src.domain.schemas.identity import Identity
    _,factory=sql
    owner=ident("qa-owner-A")
    container,_=personal(factory)
    original=agent()
    await register_agent_capability(original,owner,container)
    for principal in [Identity(user_id="qa-owner-A",auth_type="api_key")]:
        with pytest.raises(HTTPException) as exc:
            await configuration(original.name,container,principal)
        assert exc.value.status_code==404
    container.personal_agent_durability=False
    with pytest.raises(HTTPException) as exc:
        await configuration(original.name,container,owner)
    assert exc.value.status_code==404


@pytest.mark.asyncio
async def test_configuration_digest_tamper_fails_closed(sql):
    from sqlalchemy import text
    engine,factory=sql
    container,_=personal(factory)
    owner=ident("qa-owner-A")
    original=agent()
    await register_agent_capability(original,owner,container)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE personal_agent_definitions SET canonical_digest='bad'"))
    with pytest.raises(HTTPException) as exc:
        await configuration(original.name,container,owner)
    assert exc.value.status_code==503


@pytest.mark.asyncio
async def test_inactive_owner_configuration_not_found(sql):
    from sqlalchemy import text
    engine,factory=sql
    container,_=personal(factory)
    owner=ident("qa-owner-A")
    original=agent()
    await register_agent_capability(original,owner,container)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET status='inactive' WHERE id='qa-owner-A'"))
    with pytest.raises(HTTPException) as exc:
        await configuration(original.name,container,owner)
    assert exc.value.status_code==404
