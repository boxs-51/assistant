"""MOD01-S2 independent READ-ONLY audit oracles; delete after execution."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from se.src.infrastructure.config.schemas import AgentSelectionPolicySettings
from se.src.runtimes.session.runtime import SessionRuntime
from se.src.application.messages.errors import MessageAccessDeniedError
from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity

def _event():
    return BaseEvent(
        event_name="transport.event.request_received", session_id="synthetic-session",
        turn_id="synthetic-turn", payload={
            "identity": Identity(auth_type="guest", user_id="synthetic-owner").model_dump(),
            "request_body": {
                "_chat_execution_mode": "AGENT", "agent_enabled": True,
                "agent_id": "synthetic-not-approved",
                "messages": [{"role": "user", "content": "synthetic"}]
            },
        })

def test_s2_unapproved_enforcement_policy_version_must_fail_closed():
    with pytest.raises(ValueError):
        AgentSelectionPolicySettings(
            mode="ENFORCED", version="unapproved-experimental",
            canonical_agent_id="agent-web-researcher",
            canonical_manifest_sha256="a"*64,
            canonical_instruction_sha256="b"*64,
        )

@pytest.mark.asyncio
async def test_s2_invalid_agent_request_must_not_enter_message_persistence():
    runtime = SessionRuntime()
    runtime.message_service = SimpleNamespace(
        persist_request_messages=AsyncMock(side_effect=ValueError("sentinel stop before DB"))
    )
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    await runtime._on_request_received(_event())
    runtime.message_service.persist_request_messages.assert_not_awaited()

@pytest.mark.asyncio
async def test_s2_foreign_session_denial_requires_terminal_failure():
    runtime = SessionRuntime()
    runtime.message_service = SimpleNamespace(
        persist_request_messages=AsyncMock(side_effect=MessageAccessDeniedError("synthetic foreign session"))
    )
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    await runtime._on_request_received(_event())
    events = [call.args[0] for call in runtime.event_bus.publish.await_args_list]
    assert len(events)==1 and events[0].event_name=="provider.failed"
    assert events[0].payload.get("status_code") in (403, 404)

from se.tests.architecture.test_phase2 import FakeSessionRepository, FakeUow, FakeBus

@pytest.mark.asyncio
async def test_proof_invalid_agent_request_is_committed_before_workflow():
    repo=FakeSessionRepository()
    uow=FakeUow(repo)
    runtime=SessionRuntime()
    runtime.uow_factory=lambda: uow
    runtime.event_bus=FakeBus()
    await runtime._on_request_received(_event())
    assert uow.committed is True
    assert len(repo.added_messages)==1
    assert runtime.event_bus.published[0].event_name=="session.event.loaded"
