"""G1 RED-only: real UIBridge submits synthetic stream, no network."""
import json
from pathlib import Path

import requests

from cl.src.schemas.response import GatewayStreamChunk
from cl.src.ui.bridge import UIBridge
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


class ImmediateThread:
    def __init__(self, target, daemon=True):
        self.target = target

    def start(self):
        self.target()


def create_bridge(monkeypatch):
    hitl = Hitl()
    runtime = Runtime()
    bridge = UIBridge(Engine(hitl), hitl, runtime)
    bridge._chat_preferences.update({
        "execution_mode": "ONLINE_AGENT", "agent_enabled": False, "agent_id": None,
    })
    monkeypatch.setattr(bridge_module.threading, "Thread", ImmediateThread)
    states, blocks = [], []
    bridge._emit_conversation_execution_state = (
        lambda cid, eid, state, generation: states.append((cid, eid, state, generation))
    )
    bridge.render_block = lambda **kwargs: blocks.append(kwargs)
    return bridge, runtime, states, blocks


def test_sr_r01_ui_keeps_partial_text_and_unknown_terminal(monkeypatch):
    bridge, runtime, states, blocks = create_bridge(monkeypatch)
    reply = bridge.submit_prompt("repeated prompt", [], WIRE["session_id"])
    assert reply["success"] is True
    assert runtime.calls == 1
    assert any(block.get("btype") == "stream_content" for block in blocks)
    assert [state[2] for state in states] == ["BUSY", "INDETERMINATE"]
    assert not any(state[2] == "TERMINAL" for state in states)


def test_sr_r07_bridge_blocks_second_submit_while_previous_unknown(monkeypatch):
    """Intentional RED: bridge currently accepts another POST after unknown."""
    bridge, runtime, states, blocks = create_bridge(monkeypatch)
    first = bridge.submit_prompt("repeated prompt", [], WIRE["session_id"])
    second = bridge.submit_prompt("repeated prompt", [], WIRE["session_id"])
    assert first["success"] is True
    assert second["success"] is False, (
        "SR-R07: direct Bridge invocation is not singleflight across "
        "an INDETERMINATE turn"
    )
    assert runtime.calls == 1


def test_sr_r09_bridge_exposes_read_only_reconciliation_entrypoint(monkeypatch):
    """Intentional RED: no verified GET-only recovery entrypoint yet."""
    bridge, runtime, states, blocks = create_bridge(monkeypatch)
    assert callable(getattr(bridge, "reconcile_indeterminate_turn", None)), (
        "SR-R09: UIBridge has no owner-scoped GET-only reconciliation entrypoint"
    )
