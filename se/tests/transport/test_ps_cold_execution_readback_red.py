"""Cold execution readback is SQL-scoped to matching Task and Session Owner."""
import pytest
from sqlalchemy import text
from fastapi import HTTPException
from se.tests.transport.test_ps_p003_http_agent_sqlite import sql, personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import ident
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord, AgentSessionMemberRecord
from se.src.infrastructure.storage.models.sql.agent.task import AgentTaskRecord
from se.src.infrastructure.storage.models.sql.agent.execution import AgentExecutionRecord
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.transport.gateway.api.v1.multi_agent_router import get_agent_execution
from se.src.domain.schemas.agent_execution import AgentExecution
from se.src.domain.schemas.identity import Identity


@pytest.mark.asyncio
async def test_cold_execution_readback_scope_and_current_state(sql):
    engine, factory = sql
    async with engine.begin() as conn:
        for table in (AgentSessionRecord.__table__, AgentSessionMemberRecord.__table__,
                      AgentTaskRecord.__table__, AgentExecutionRecord.__table__):
            await conn.run_sync(table.create)
    async with factory() as uow:
        await uow.agents.create_session("qa-session","qa-owner-A",[])
        await uow.agents.create_session("foreign-session","qa-owner-B",[])
        await uow.agents.save_task(dict(id="qa-task",session_id="qa-session",created_by="qa-owner-A",
            assigned_agent_id="qa-agent",status="RUNNING",input={"prompt":"qa"}))
        for eid,sid,tid in [("qa-exec","qa-session","qa-task"),("wrong-session","foreign-session","qa-task"),
                            ("orphan","qa-session","missing"),("taskless","qa-session",None)]:
            await uow.agents.save_execution(dict(id=eid,session_id=sid,task_id=tid,
                agent_id="qa-agent",correlation_id="corr",state="WAITING",wait_reason="RECOVERY",
                revision=2,request={"prompt":"qa"},context_state={"internal":"not-public"},
                transcript=[{"role":"user","content":"not-public"}]))
        await uow.commit()
    _, cold = personal(factory)
    cold.personal_agent_admission = True
    cold.durable_store = DurableAgentStore(factory)
    owner = ident("qa-owner-A")
    result = await get_agent_execution("qa-exec",cold,owner)
    assert result.state.value == "WAITING" and result.wait_reason.value == "RECOVERY"
    assert result.revision == 2 and result.task_id == "qa-task"
    assert "context_state" not in result.model_dump() and "transcript" not in result.model_dump()
    assert not cold._sessions and not cold._executions
    cold._executions["qa-exec"] = result
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE agent_executions SET state='COMPLETED',wait_reason=NULL,revision=3 WHERE id='qa-exec'"))
    current = await get_agent_execution("qa-exec",cold,owner)
    assert current.state.value == "COMPLETED" and current.revision == 3
    for eid,who in [("qa-exec",ident("qa-owner-B")),("wrong-session",owner),("orphan",owner),
                    ("taskless",owner),("missing",owner),("qa-exec",Identity(user_id=owner.user_id,auth_type="api_key"))]:
        with pytest.raises(HTTPException) as denied:
            await get_agent_execution(eid,cold,who)
        assert denied.value.status_code == 403
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET status='inactive' WHERE id='qa-owner-A'"))
    with pytest.raises(HTTPException) as denied:
        await get_agent_execution("qa-exec",cold,owner)
    assert denied.value.status_code == 403
