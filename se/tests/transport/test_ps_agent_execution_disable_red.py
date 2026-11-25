"""New Chat/Capability admissions honor physical disable on isolated SQL."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import text
from se.tests.transport.test_ps_p003_http_agent_sqlite import sql, personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.transport.gateway.api.v1.agent_router import put_personal_agent_admission
from se.src.domain.schemas.agent import AgentAdmissionUpdate
from se.src.domain.schemas.event import BaseEvent
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.src.runtimes.agent.contracts.result import AgentExecutionResult
from se.src.runtimes.agent.contracts.loop import AgentLoopState
from se.src.runtimes.agent.contracts.inference import InferenceMessage
from se.src.runtimes.capability.contracts.context import CapabilityExecutionContext
from se.src.runtimes.capability.contracts.error import CapabilityError


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["ingress", "workflow", "capability", "delegation", "runtime_capability"])
async def test_new_agent_admissions_follow_durable_disable(sql, path):
    engine, factory = sql
    c, _ = personal(factory)
    from se.src.runtimes.capability.policy import CapabilityRoutingPolicy
    c.capability_runtime.routing_policy = CapabilityRoutingPolicy()
    owner = ident("qa-owner-A")
    body = agent()
    async def execute(context):
        return AgentExecutionResult(execution_id=context.execution_id,
            agent_id=context.agent_id, state=AgentLoopState.COMPLETED,
            final_message=InferenceMessage(role="assistant", content="qa"))
    c.agent_runtime = SimpleNamespace(execute=AsyncMock(side_effect=execute))
    await register_agent_capability(body, owner, c)
    driver = c.capability_runtime.driver_registry.get("server:agent:"+body.name)
    workflow = WorkflowRuntime()
    workflow.container = c
    workflow.event_bus = SimpleNamespace(publish=AsyncMock())
    workflow._execute_direct = AsyncMock()
    request = {"_chat_execution_mode":"AGENT","agent_id":body.name,
               "messages":[{"role":"user","content":"qa"}]}

    async def invoke(expected=None):
        c.agent_runtime.execute.reset_mock()
        workflow.event_bus.publish.reset_mock()
        event = BaseEvent(event_name="transport.event.request_received", session_id="qa-session",
            turn_id="qa-turn", payload={"identity":owner, "request_body":request})
        if path in ("capability","delegation","runtime_capability"):
            kwargs = dict(execution_id="parent",caller_agent_execution_id="parent",
                          task_id="task") if path=="delegation" else {}
            context = CapabilityExecutionContext.create(identity=owner, **kwargs)
            async def call():
                if path == "runtime_capability":
                    return await c.capability_runtime.execute_capability(body.name, {"prompt":"qa"}, owner)
                return await driver.execute(context, {"prompt":"qa"})
            if expected:
                with pytest.raises(CapabilityError) as exc:
                    await call()
                assert exc.value.code == expected
                c.agent_runtime.execute.assert_not_awaited()
            else:
                await call()
                c.agent_runtime.execute.assert_awaited_once()
        else:
            if path == "ingress":
                await workflow._on_chat_request_received(event)
            else:
                await workflow._execute_agent(event, request)
            events = [call.args[0] for call in workflow.event_bus.publish.await_args_list]
            if expected:
                assert len(events)==1 and events[0].event_name=="provider.failed"
                assert events[0].payload["error_code"]==expected
                c.agent_runtime.execute.assert_not_awaited()
            elif path=="ingress":
                assert len(events)==1 and events[0].event_name=="chat.command.persist_admitted"
            else:
                assert events[-1].event_name=="chat.command.persist_legacy_agent_final"
                c.agent_runtime.execute.assert_awaited_once()
            workflow._execute_direct.assert_not_awaited()

    await invoke()
    await put_personal_agent_admission(body.name, AgentAdmissionUpdate(enabled=False,expected_revision=1), c, owner)
    await invoke("AGENT_NOT_PERMITTED")
    await put_personal_agent_admission(body.name, AgentAdmissionUpdate(enabled=True,expected_revision=2), c, owner)
    await invoke()
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET status='inactive' WHERE id='qa-owner-A'"))
    await invoke("AGENT_NOT_PERMITTED")
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET status='active' WHERE id='qa-owner-A'"))
        await conn.execute(text("UPDATE personal_agent_definitions SET canonical_digest='bad'"))
    await invoke("AGENT_ADMISSION_UNAVAILABLE")
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM personal_agent_definitions"))
    await invoke("AGENT_NOT_PERMITTED")
