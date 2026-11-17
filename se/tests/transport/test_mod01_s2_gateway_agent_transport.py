import pytest
from fastapi import HTTPException
from se.src.transport.gateway.api.v1.chat_router import parse_and_validate_request

class Request:
    async def json(self):
        return {"model":"mock","messages":[{"role":"user","content":"hello"}],
                "agent_enabled":True,"agent_id":{"untrusted":"SYNTHETIC_SELECTOR_LEAK_MARKER"}}

@pytest.mark.asyncio
async def test_invalid_selector_does_not_echo_untrusted_payload():
    with pytest.raises(HTTPException) as exc:
        await parse_and_validate_request(Request())
    assert exc.value.status_code == 422
    assert "agent_id" in repr(exc.value.detail)
    assert "SYNTHETIC_SELECTOR_LEAK_MARKER" not in repr(exc.value.detail)


# Gateway-to-Workflow integration uses the already tested support loader/bus.
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.contracts import (
    AgentExecutionResult, AgentLoopState, InferenceMessage,
)
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy
from se.tests.architecture.test_mod01_s2_server_agent_policy import (
    source_loader, policy,
)
from se.tests.transport.test_r2_1_failure_transport import _FailureBus, _Request


class RoutedBus(_FailureBus):
    def __init__(self, workflow):
        super().__init__()
        self.workflow = workflow

    def publish(self, event):
        if event.event_name != "transport.event.request_received":
            return super().publish(event)

        async def dispatch():
            await self.workflow._execute_agent(
                BaseEvent(
                    event_name="context.event.built",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload=event.payload,
                ),
                dict(event.payload["request_body"]),
            )

        task = asyncio.create_task(dispatch())
        self.tasks.append(task)
        return task


def setup_gateway():
    container = source_loader()
    container.config = SimpleNamespace(
        agent=SimpleNamespace(selection_policy=policy())
    )
    result = AgentExecutionResult(
        execution_id="s2-gateway-smoke", agent_id="agent-coordinator",
        state=AgentLoopState.COMPLETED,
        final_message=InferenceMessage(role="assistant", content="mock response"),
    )
    container.agent_runtime = SimpleNamespace(execute=AsyncMock(return_value=result))
    workflow = WorkflowRuntime()
    workflow.container = container
    workflow._execute_direct = AsyncMock()
    bus = RoutedBus(workflow)
    workflow.event_bus = bus
    return container, workflow, bus


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("denial", ["unapproved", "ownerless"])
async def test_gateway_real_workflow_denial(stream, denial):
    container, workflow, bus = setup_gateway()
    identity = Identity(
        auth_type="guest",
        user_id=None if denial == "ownerless" else "user-1",
    )
    expected = (
        "AGENT_SELECTOR_NOT_APPROVED" if denial == "unapproved"
        else "AGENT_OWNER_REQUIRED"
    )
    body = {
        "model": "mock",
        "messages": [{"role": "user", "content": "hello"}],
        "agent_enabled": True,
        "config": {"stream": stream},
    }
    if denial == "unapproved":
        body["agent_id"] = "agent-web-researcher"
    deps = dict(
        identity=identity,
        event_bus=bus,
        config=SimpleNamespace(provider=SimpleNamespace(timeout=5)),
        container=container,
    )
    if stream:
        response = await chat_completions_proxy(_Request(body), **deps)
        chunks = [chunk async for chunk in response.body_iterator]
        data = [
            json.loads(chunk[6:]) for chunk in chunks
            if chunk.startswith("data: ") and chunk != "data: [DONE]\n\n"
        ]
        assert len(data) == 1
        assert data[0]["error_code"] == expected
        assert data[0]["failure_domain"] == "AGENT_SELECTION"
        assert chunks[-1] == "data: [DONE]\n\n"
    else:
        with pytest.raises(HTTPException) as exc:
            await chat_completions_proxy(_Request(body), **deps)
        assert exc.value.status_code == 403
        assert exc.value.detail["error_code"] == expected
    await asyncio.gather(*bus.tasks)
    container.agent_runtime.execute.assert_not_awaited()
    workflow._execute_direct.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_gateway_real_workflow_default_dispatches_one_agent(stream):
    container, workflow, bus = setup_gateway()
    body = {
        "model": "mock",
        "messages": [{"role": "user", "content": "hello"}],
        "agent_enabled": True,
        "config": {"stream": stream},
    }
    response = await chat_completions_proxy(
        _Request(body),
        identity=Identity(auth_type="guest", user_id="user-1"),
        event_bus=bus,
        config=SimpleNamespace(provider=SimpleNamespace(timeout=5)),
        container=container,
    )
    if stream:
        chunks = [chunk async for chunk in response.body_iterator]
        assert any("mock response" in chunk for chunk in chunks)
        assert chunks[-1].startswith("data: [DONE]")
    else:
        assert response["metadata"]["agent_id"] == "agent-coordinator"
        assert response["choices"][0]["message"]["content"] == "mock response"
    await asyncio.gather(*bus.tasks)
    container.agent_runtime.execute.assert_awaited_once()
    context = container.agent_runtime.execute.await_args.args[0]
    assert context.agent_id == "agent-coordinator"
    workflow._execute_direct.assert_not_awaited()
