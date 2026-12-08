"""Desktop chat recovery across a synthetic interruption and history readback."""
import json
from pathlib import Path

import requests

from cl.src.schemas.response import GatewayStreamChunk
from cl.src.ui.bridge import UIBridge
from cl.src.ui.personal_chat_bridge import PersonalChatBridge, PersonalChatJSFacade
import cl.src.ui.bridge as bridge_module

WIRE = json.loads(
    (Path(__file__).parent / "fixtures/p0_02_sse_recovery_g1.json").read_text(encoding="utf8")
)


class Hitl:
    def set_approval_callback(self, callback):
        self.callback = callback


class Engine:
    workspace_dir = "."
    approval_timeout_seconds = 1

    def __init__(self, hitl):
        self.hitl = hitl
        self.registry = type("Registry", (), {"tools": {}, "skills": {}})()


class Runtime:
    ready = True

    def __init__(self):
        self.calls = 0

    def chat(self, request):
        assert request.agent_enabled is False
        assert request.config.stream is True
        self.calls += 1

        def interrupted_stream():
            yield GatewayStreamChunk.model_validate(WIRE["stream_chunk"])
            raise requests.ReadTimeout("synthetic SSE interrupted")

        return interrupted_stream()


class HistoryGateway:
    def __init__(self):
        self.reads = []
        self.history = WIRE["history"]["user_only"]

    def get_session_messages(self, session_id, *, after_sequence, limit):
        self.reads.append((session_id, after_sequence, limit))
        return self.history


class ImmediateThread:
    def __init__(self, target, daemon=True):
        self.target = target

    def start(self):
        self.target()


def create_bridge(monkeypatch, bridge_type=PersonalChatBridge):
    hitl = Hitl()
    runtime = Runtime()
    bridge = bridge_type(Engine(hitl), hitl, runtime)
    bridge._chat_preferences.update({
        "execution_mode": "ONLINE_AGENT", "agent_enabled": False, "agent_id": None,
    })
    monkeypatch.setattr(bridge_module.threading, "Thread", ImmediateThread)
    states, blocks = [], []
    monkeypatch.setattr(
        UIBridge, "_emit_conversation_execution_state",
        lambda self, cid, eid, state, generation: states.append((cid, eid, state, generation)),
    )
    monkeypatch.setattr(UIBridge, "render_block", lambda self, **kwargs: blocks.append(kwargs))
    return bridge, runtime, states, blocks


def test_sr_r01_ui_keeps_partial_text_and_unknown_terminal(monkeypatch):
    bridge, runtime, states, blocks = create_bridge(monkeypatch, UIBridge)
    reply = bridge.submit_prompt("repeated prompt", [], WIRE["session_id"])
    assert reply["success"] is True
    assert runtime.calls == 1
    assert any(block.get("btype") == "stream_content" for block in blocks)
    assert [state[2] for state in states] == ["BUSY", "INDETERMINATE"]
    assert not any(state[2] == "TERMINAL" for state in states)


def test_sr_r07_bridge_blocks_second_submit_while_previous_unknown(monkeypatch):
    bridge, runtime, states, blocks = create_bridge(monkeypatch)
    first = bridge.submit_prompt("repeated prompt", [], WIRE["session_id"])
    second = bridge.submit_prompt("repeated prompt", [], WIRE["session_id"])
    assert first["success"] is True
    assert second["success"] is False
    assert second["error_code"] == "TURN_OUTCOME_UNKNOWN"
    assert runtime.calls == 1


def test_sr_r09_desktop_reconciliation_requires_committed_history_without_reposting(monkeypatch):
    bridge, runtime, states, _ = create_bridge(monkeypatch)
    gateway = HistoryGateway()
    runtime.gateway = gateway
    facade = PersonalChatJSFacade(bridge)
    session_id = WIRE["session_id"]
    assert facade.submit_prompt("repeated prompt", [], session_id)["success"]

    pending = facade.reconcile_indeterminate_turn(session_id)
    assert pending["resolved"] is False
    assert pending["status"] == "INDETERMINATE"
    gateway.history = WIRE["history"]["committed"]

    committed = facade.reconcile_indeterminate_turn(session_id)
    assert committed["resolved"] is True
    assert committed["status"] == "RECOVERED_COMMITTED"
    assert [state[2] for state in states] == [
        "BUSY", "INDETERMINATE", "RECONCILING", "INDETERMINATE",
        "RECONCILING", "RECOVERED_COMMITTED",
    ]
    assert gateway.reads == [(session_id, 0, 500), (session_id, 0, 500)]
    assert runtime.calls == 1
