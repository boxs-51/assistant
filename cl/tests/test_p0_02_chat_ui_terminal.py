"""P0-02 RED01: UI transport terminal must not be mistaken for completed chat."""
import requests
from cl.src.ui.bridge import UIBridge
import cl.src.ui.bridge as bridge_module


class Hitl:
    def set_approval_callback(self, callback): self.callback = callback

class Engine:
    workspace_dir = "."
    approval_timeout_seconds = 1
    def __init__(self, hitl):
        self.hitl = hitl
        self.registry = type("Registry", (), {"tools": {}, "skills": {}})()

class Runtime:
    ready = True
    def chat(self, payload):
        assert payload.agent_enabled is False
        raise requests.ConnectionError("synthetic unknown response after POST")


def test_c11_connection_loss_marks_indeterminate_not_success(monkeypatch):
    hitl = Hitl()
    bridge = UIBridge(Engine(hitl), hitl, Runtime())
    bridge._chat_preferences.update({"execution_mode": "ONLINE_AGENT",
                                     "agent_enabled": False, "agent_id": None})
    states, blocks = [], []
    bridge._emit_conversation_execution_state = lambda cid, eid, state, auth: states.append(state)
    bridge.render_block = lambda **kwargs: blocks.append(kwargs)

    class ImmediateThread:
        def __init__(self, target, daemon): self.target = target
        def start(self): self.target()

    monkeypatch.setattr(bridge_module.threading, "Thread", ImmediateThread)
    result = bridge.submit_prompt("hello", [], "session-1")
    assert result["success"] is True
    assert states[0] == "BUSY"
    assert any(item.get("role") == "system" for item in blocks)
    assert states[-1] == "INDETERMINATE", (
        "Unknown network result must not collapse into generic TERMINAL"
    )
