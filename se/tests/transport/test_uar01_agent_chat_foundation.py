"""UAR-01A: opt-in Agent chat admission, real isolated SQLite, fake inference."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.agent import AgentAdmissionUpdate
from se.src.infrastructure.config.schemas import AgentSettings, AgentSelectionPolicySettings
from se.src.runtimes.agent.contracts.inference import InferenceMessage
from se.src.runtimes.agent.contracts.loop import AgentLoopState
from se.src.runtimes.agent.contracts.result import AgentExecutionResult
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.src.transport.gateway.api.v1.agent_router import put_personal_agent_admission
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.tests.transport.test_ps_p003_http_agent_sqlite import sql, personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["default", "explicit", "metadata", "missing", "disabled", "foreign", "runtime_missing", "legacy"])
async def test_uar01_agent_admission(sql, case):
    _, factory = sql
    c, _ = personal(factory)
    owner = ident("qa-owner-A")
    definition = agent()

    async def execute(context):
        return AgentExecutionResult(execution_id=context.execution_id,
            agent_id=context.agent_id, state=AgentLoopState.COMPLETED,
            final_message=InferenceMessage(role="assistant", content="qa"))

    c.agent_runtime = SimpleNamespace(execute=AsyncMock(side_effect=execute))
    await register_agent_capability(definition, owner, c)
    c.config = SimpleNamespace(agent=AgentSettings(selection_policy=AgentSelectionPolicySettings(
        mode="LEGACY", canonical_agent_id=definition.name,
        server_default_enabled=case != "legacy")))
    w = WorkflowRuntime()
    w.container = c
    w.event_bus = SimpleNamespace(publish=AsyncMock())
    w._execute_direct = AsyncMock()
    body = {"_chat_execution_mode": "AGENT", "messages": [{"role": "user", "content": "qa"}]}
    if case == "explicit":
        body["agent_id"] = definition.name
    if case == "metadata":
        body["metadata"] = {"routing": {"default_agent_id": "untrusted-agent"}}
    if case == "missing":
        body["agent_id"] = "missing-agent"
    if case == "disabled":
        await put_personal_agent_admission(definition.name, AgentAdmissionUpdate(enabled=False, expected_revision=1), c, owner)
    if case == "foreign":
        owner = ident("qa-owner-B")
    if case == "runtime_missing":
        c.agent_runtime = None
    e = BaseEvent(event_name="transport.event.request_received", session_id="qa-session",
                  turn_id="qa-turn", payload={"identity": owner, "request_body": body})
    receipts = []

    async def publish(event):
        if event.event_name == "chat.command.persist_admitted":
            receipts.append(w.consume_chat_admission(event))

    w.event_bus.publish.side_effect = publish
    await w._on_chat_request_received(e)
    events = [call.args[0] for call in w.event_bus.publish.await_args_list]
    errors = {"metadata": "AGENT_SELECTOR_NOT_APPROVED", "missing": "AGENT_DEFAULT_UNAVAILABLE",
              "disabled": "AGENT_NOT_PERMITTED", "foreign": "AGENT_NOT_PERMITTED",
              "runtime_missing": "AGENT_RUNTIME_UNAVAILABLE"}
    if case in errors:
        assert len(events) == 1 and events[0].event_name == "provider.failed"
        assert events[0].payload["error_code"] == errors[case]
        assert receipts == []
        w._execute_direct.assert_not_awaited()
        if c.agent_runtime:
            c.agent_runtime.execute.assert_not_awaited()
        return
    assert len(receipts) == 1 and receipts[0] is not None
    receipt = receipts[0]
    if case == "legacy":
        assert receipt.agent_id is None
        await w._execute_agent(e, body)
        w._execute_direct.assert_awaited_once()
        return
    assert receipt.agent_id == definition.name
    assert receipt.selection_source == ("EXPLICIT" if case == "explicit" else "SERVER_DEFAULT")
    assert not receipt.enforced
    await w._execute_agent(e, body)
    c.agent_runtime.execute.assert_awaited_once()
    context = c.agent_runtime.execute.await_args.args[0]
    assert context.agent_id == definition.name and context.task_id is None
    w._execute_direct.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["success", "policy_off", "mode_drift", "selector_drift", "revoked", "route_missing"])
async def test_uar01_session_route_binding(sql, case):
    from se.src.runtimes.session.runtime import SessionRuntime

    _, factory = sql
    c, _ = personal(factory)
    owner = ident("qa-owner-A")
    definition = agent()

    async def execute(context):
        return AgentExecutionResult(execution_id=context.execution_id,
            agent_id=context.agent_id, state=AgentLoopState.COMPLETED,
            final_message=InferenceMessage(role="assistant", content="qa"))

    c.agent_runtime = SimpleNamespace(execute=AsyncMock(side_effect=execute))
    await register_agent_capability(definition, owner, c)
    c.config = SimpleNamespace(agent=AgentSettings(selection_policy=AgentSelectionPolicySettings(
        mode="LEGACY", canonical_agent_id=definition.name, server_default_enabled=True)))
    w = WorkflowRuntime()
    w.container = c
    c.workflow_runtime = w
    w._execute_direct = AsyncMock()
    session = SessionRuntime()
    session.context = SimpleNamespace(container=c)
    session.event_bus = SimpleNamespace(publish=AsyncMock())
    session._persist_admitted_request = AsyncMock()
    command = BaseEvent(event_name="transport.event.request_received", session_id="qa-session",
                        turn_id="qa-turn", payload={"identity": owner, "request_body": {
                            "_chat_execution_mode": "AGENT", "messages": [{"role": "user", "content": "qa"}]}})
    w.event_bus = SimpleNamespace(publish=AsyncMock(side_effect=session._on_admitted_request))
    await w._on_chat_request_received(command)
    session._persist_admitted_request.assert_awaited_once()
    accepted = session._persist_admitted_request.await_args.args[0]
    route = accepted.payload["_server_route"]
    assert route["foundation"] is True and route["enforced"] is False
    assert route["agent_id"] == definition.name
    assert "_server_admission_ticket" not in accepted.payload
    assert "_server_durable_turn" not in accepted.payload
    if case == "policy_off":
        c.config.agent = AgentSettings(selection_policy=AgentSelectionPolicySettings(
            canonical_agent_id=definition.name))
    elif case == "mode_drift":
        accepted.payload["request_body"]["_chat_execution_mode"] = "DIRECT"
    elif case == "selector_drift":
        accepted.payload["request_body"]["agent_id"] = "other-agent"
    elif case == "revoked":
        await put_personal_agent_admission(definition.name,
            AgentAdmissionUpdate(enabled=False, expected_revision=1), c, owner)
    elif case == "route_missing":
        del accepted.payload["_server_route"]
    w.event_bus = SimpleNamespace(publish=AsyncMock())
    await w._handle_context_built(accepted)
    w._execute_direct.assert_not_awaited()
    if case == "success":
        c.agent_runtime.execute.assert_awaited_once()
        assert c.agent_runtime.execute.await_args.args[0].task_id is None
    else:
        c.agent_runtime.execute.assert_not_awaited()
        failure = w.event_bus.publish.await_args.args[0]
        assert failure.event_name == "provider.failed"
        assert failure.payload["error_code"] in {"AGENT_DEFAULT_UNAVAILABLE", "AGENT_NOT_PERMITTED"}


def test_uar01_legacy_policy_fingerprint_unchanged():
    import hashlib
    p = AgentSelectionPolicySettings()
    old_json = p.model_dump_json(exclude={"server_default_enabled"})
    assert WorkflowRuntime._policy_fingerprint(p) == hashlib.sha256(old_json.encode()).hexdigest()
