"""Durable Owner Session history and close across fresh coordinators."""
import pytest
from sqlalchemy import text
from fastapi import HTTPException
from se.tests.transport.test_ps_p003_http_agent_sqlite import sql, personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.transport.gateway.api.v1.multi_agent_router import list_agent_messages, send_agent_message, close_agent_session
from se.src.domain.schemas.multi_agent import AgentMessageRequest, AgentMessageType
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord, AgentSessionMemberRecord
from se.src.infrastructure.storage.models.sql.agent.message import AgentMessageRecord
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.application.personal_agents import hydrate_owner_agents


@pytest.mark.asyncio
async def test_cold_session_messages_and_close(sql):
    engine, factory = sql
    async with engine.begin() as conn:
        for table in (AgentSessionRecord.__table__, AgentSessionMemberRecord.__table__, AgentMessageRecord.__table__):
            await conn.run_sync(table.create)
    def fresh():
        c, coord = personal(factory)
        coord.durable_store = DurableAgentStore(factory)
        coord.personal_agent_admission = True
        return c, coord
    owner = ident("qa-owner-A")
    c, warm = fresh()
    body = agent()
    await register_agent_capability(body, owner, c)
    session = await warm.create_session_async(owner, [body.name])
    def request(payload, sender=owner.user_id):
        return AgentMessageRequest(session_id=session.session_id, sender_id=sender,
            recipient_id=body.name, message_type=AgentMessageType.USER, payload={"text":payload})
    first = await send_agent_message(request("first"), warm, owner)
    cc, cold = fresh()
    await hydrate_owner_agents(cc)
    assert not cold._sessions
    history = await list_agent_messages(session.session_id, cold, owner)
    assert [m.message_id for m in history] == [first.message_id]
    second = await send_agent_message(request("second"), cold, owner)
    assert {m.message_id for m in await list_agent_messages(session.session_id, warm, owner)} == {first.message_id,second.message_id}
    for op in (lambda: list_agent_messages(session.session_id,cold,ident("qa-owner-B")),
               lambda: send_agent_message(request("spoof",body.name),cold,owner),
               lambda: close_agent_session(session.session_id,cold,ident("qa-owner-B"))):
        with pytest.raises(HTTPException) as denied:
            await op()
        assert denied.value.status_code == 403
    # A failed transaction must not publish a ghost message or closed Session.
    def failed_factory():
        uow = factory()
        async def fail():
            raise OSError("synthetic commit failure")
        uow.commit = fail
        return uow
    normal_store = warm.durable_store
    warm.durable_store = DurableAgentStore(failed_factory)
    try:
        with pytest.raises(HTTPException) as denied:
            await send_agent_message(request("rollback"),warm,owner)
        assert denied.value.status_code == 503
        with pytest.raises(HTTPException) as denied:
            await close_agent_session(session.session_id,warm,owner)
        assert denied.value.status_code == 503
        assert session.status.value == "ACTIVE"
    finally:
        warm.durable_store = normal_store
    assert len(await list_agent_messages(session.session_id,cold,owner)) == 2
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT status FROM agent_sessions"))).scalar_one() == "ACTIVE"

    closed = await close_agent_session(session.session_id,cold,owner)
    assert closed.status.value == "CANCELLED"
    assert (await close_agent_session(session.session_id,warm,owner)).status.value == "CANCELLED"
    with pytest.raises(HTTPException) as denied:
        await send_agent_message(request("late"),warm,owner)
    assert denied.value.status_code == 403
    assert len(await list_agent_messages(session.session_id,cold,owner)) == 2
    async with engine.begin() as conn:
        assert (await conn.execute(text("SELECT status FROM agent_sessions"))).scalar_one() == "CANCELLED"
        await conn.execute(text("UPDATE users SET status='inactive' WHERE id='qa-owner-A'"))
    with pytest.raises(HTTPException) as denied:
        await list_agent_messages(session.session_id,warm,owner)
    assert denied.value.status_code == 403
    before = len(warm._sessions)
    with pytest.raises(PermissionError):
        await warm.create_session_async(owner, [])
    assert len(warm._sessions) == before
    with pytest.raises(HTTPException) as denied:
        await close_agent_session(session.session_id,cold,owner)
    assert denied.value.status_code == 403
