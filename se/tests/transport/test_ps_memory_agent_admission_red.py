"""MP-02 admission boundary: unsupported selected turns cannot persist."""
from types import SimpleNamespace

import pytest
from se.src.domain.schemas.event import BaseEvent
from se.src.runtimes.workflow.runtime import WorkflowRuntime


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,authority_result,expected", [
    ("AGENT", "ok", 403),
    ("DIRECT", "missing", 403),
    ("DIRECT", "denied", 403),
    ("DIRECT", "unavailable", 503),
    ("DIRECT", "ok", None),
])
async def test_memory_selection_admission_before_session_write(mode, authority_result, expected):
    events, calls = [], []
    refs = [{"memory_id": "a"*64, "expected_revision": 1}]

    class Bus:
        async def publish(self, event):
            events.append(event)

    class Authority:
        async def resolve(self, owner, session_id, selection):
            calls.append((owner.user_id, session_id, selection))
            if authority_result == "denied":
                raise PermissionError("synthetic stale revision")
            if authority_result == "unavailable":
                raise RuntimeError("synthetic storage outage")
            return [{"memory_id": "a"*64, "revision": 1, "content": "QA reference"}]

    runtime = WorkflowRuntime()
    runtime.event_bus = Bus()
    runtime.container = SimpleNamespace(personal_agent_durability=True,
        direct_chat_runtime=SimpleNamespace(personal_memory_selection=(
            None if authority_result == "missing" else Authority())))
    event = BaseEvent(event_name="transport.event.request_received", session_id="qa-session",
        turn_id="qa-turn", payload={"identity": {"user_id": "qa-owner", "auth_type": "jwt"},
        "request_body": {"_chat_execution_mode": mode, "model": "qa",
                         "messages": [{"role": "user", "content": "qa"}],
                         "memory_selection": refs}})
    await runtime._on_chat_request_received(event)
    assert len(events) == 1
    assert not runtime._pending_chat_admissions
    if expected is not None:
        assert events[0].event_name == "provider.failed"
        assert events[0].payload["error_code"] == "MEMORY_SELECTION_UNAVAILABLE"
        assert events[0].payload["status_code"] == expected
        assert "QA reference" not in str(events[0].payload)
    else:
        assert events[0].event_name == "chat.command.persist_admitted"
        assert events[0].payload["request_body"]["memory_selection"] == refs
        assert "QA reference" not in str(events[0].payload)
    assert calls == ([] if mode == "AGENT" or authority_result == "missing"
                     else [("qa-owner", "qa-session", refs)])
