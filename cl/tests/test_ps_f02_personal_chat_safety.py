"""PS-F02 RED-first: opt-in personal Client boundary, preserving dirty legacy modules."""
import importlib
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

NativeThread = threading.Thread

from cl.tests.test_p0_02_sse_recovery_ui import (
    Engine, Hitl, ImmediateThread, Runtime, WIRE,
)
import cl.src.ui.bridge as bridge_module


def personal():
    return importlib.import_module("cl.src.ui.personal_chat_bridge")


def bridge(monkeypatch):
    hitl = Hitl()
    runtime = Runtime()
    engine = Engine(hitl)
    reads = []
    def read(session_id):
        reads.append(session_id)
        return {"session_id": session_id, "messages": [
            {"id": "u1", "role": "user", "content": "repeated prompt", "sequence": 1, "turn_id": "t1"},
            {"id": "a1", "role": "assistant", "content": "partial-text", "sequence": 2, "turn_id": "t1"},
        ]}
    engine.gateway_client = SimpleNamespace(get_session=read)
    client = personal().PersonalChatBridge(engine, hitl, runtime)
    client._chat_preferences.update({
        "execution_mode": "ONLINE_AGENT", "agent_enabled": False, "agent_id": None,
    })
    monkeypatch.setattr(bridge_module.threading, "Thread", ImmediateThread)
    states, blocks = [], []
    original_emit = client._emit_conversation_execution_state
    dispatched_js = []
    client._eval_js = lambda statement: dispatched_js.append(statement) or True
    def observe(cid, eid, state, gen):
        # Inspect actual JS dispatch, not merely an attempted callback.
        before = len(dispatched_js)
        result = original_emit(cid, eid, state, gen)
        if any("onConversationExecutionState" in statement
               for statement in dispatched_js[before:]):
            states.append((cid, eid, state, gen))
        return result
    client._emit_conversation_execution_state = observe
    client.render_block = lambda **kw: blocks.append(kw)
    return client, runtime, reads, states, blocks


def test_ps02_existing_bridge_is_not_edited():
    # New opt-in subclass is required; the old UIBridge remains a legacy surface.
    assert hasattr(personal(), "PersonalChatBridge")


def test_ps02_unknown_keeps_partial_and_blocks_same_conversation(monkeypatch):
    client, runtime, reads, states, blocks = bridge(monkeypatch)
    cid = WIRE["session_id"]
    first = client.submit_prompt("repeated prompt", [], cid)
    second = client.submit_prompt("repeated prompt", [], cid)
    assert first["success"] is True
    assert second["success"] is False
    assert second.get("error_code") == "TURN_OUTCOME_UNKNOWN"
    assert runtime.calls == 1
    assert [s[2] for s in states] == ["BUSY", "INDETERMINATE"]
    assert any(b.get("btype") == "stream_content" for b in blocks)
    assert any(b.get("btype") == "stream_end" for b in blocks)


def test_ps02_busy_reservation_prevents_queued_duplicate(monkeypatch):
    targets = []
    class DeferredThread:
        def __init__(self, target, daemon=True): self.target = target
        def start(self): targets.append(self.target)
    monkeypatch.setattr(bridge_module.threading, "Thread", DeferredThread)
    hitl = Hitl()
    runtime = Runtime()
    client = personal().PersonalChatBridge(Engine(hitl), hitl, runtime)
    client._chat_preferences.update({"agent_enabled": False, "execution_mode": "ONLINE_AGENT"})
    client._eval_js = lambda _: True
    first = client.submit_prompt("once", [], "conversation-a")
    duplicate = client.submit_prompt("again", [], "conversation-a")
    assert first["success"] and duplicate["success"] is False
    assert len(targets) == 1 and runtime.calls == 0
    targets.pop()()
    assert runtime.calls == 1


def test_ps02_different_conversation_remains_available(monkeypatch):
    client, runtime, *_ = bridge(monkeypatch)
    client.submit_prompt("same", [], "conversation-a")
    other = client.submit_prompt("different", [], "conversation-b")
    assert other["success"] is True and runtime.calls == 2


def test_ps02_identity_change_discards_old_owner_locks(monkeypatch):
    client, runtime, *_ = bridge(monkeypatch)
    client.submit_prompt("old", [], "conversation-a")
    client._notify_identity_changed(authenticated=True)
    new_owner_send = client.submit_prompt("new", [], "conversation-a")
    assert new_owner_send["success"] is True
    assert runtime.calls == 2


def test_ps02_get_only_reconciliation_never_promotes_similar_history(monkeypatch):
    client, runtime, reads, states, blocks = bridge(monkeypatch)
    cid = WIRE["session_id"]
    client.submit_prompt("repeated prompt", [], cid)
    before = list(blocks)
    observation = client.reconcile_indeterminate_turn(cid)
    assert reads == [cid]
    assert observation["success"] is True
    assert observation["status"] == "INDETERMINATE"
    assert observation["resolved"] is False
    assert observation["message_count"] == 2
    assert blocks == before, "GET readback cannot clear partial stream"
    assert client.submit_prompt("again", [], cid)["success"] is False
    assert runtime.calls == 1


def test_ps02_get_owner_scope_or_mismatch_fails_closed(monkeypatch):
    client, _, _, _, _ = bridge(monkeypatch)
    cid = WIRE["session_id"]
    client.submit_prompt("first", [], cid)
    client._engine.gateway_client.get_session = lambda _sid: {"session_id": "other", "messages": []}
    failed = client.reconcile_indeterminate_turn(cid)
    assert failed["success"] is False and failed["status"] == "INDETERMINATE"
    assert client.submit_prompt("again", [], cid)["success"] is False


def test_ps02_get_failure_never_sends_post_or_unlocks(monkeypatch):
    client, runtime, _, _, _ = bridge(monkeypatch)
    cid = WIRE["session_id"]
    client.submit_prompt("first", [], cid)
    def denied(_sid): raise PermissionError("FOREIGN-OWNER-SECRET")
    client._engine.gateway_client.get_session = denied
    observation = client.reconcile_indeterminate_turn(cid)
    assert observation["success"] is False
    assert "FOREIGN-OWNER-SECRET" not in str(observation)
    assert client.submit_prompt("again", [], cid)["success"] is False
    assert runtime.calls == 1


def test_ps02_readback_is_singleflight(monkeypatch):
    client, runtime, *_ = bridge(monkeypatch)
    cid = WIRE["session_id"]
    client.submit_prompt("first", [], cid)
    entered, release = threading.Event(), threading.Event()
    calls = []
    def slow_get(sid):
        calls.append(sid)
        entered.set()
        assert release.wait(2)
        return {"session_id": sid, "messages": []}
    client._engine.gateway_client.get_session = slow_get
    results = []
    thread = NativeThread(target=lambda: results.append(client.reconcile_indeterminate_turn(cid)), daemon=True)
    thread.start()
    assert entered.wait(1)
    contender = client.reconcile_indeterminate_turn(cid)
    assert contender["success"] is False and contender.get("error_code") == "RECONCILIATION_IN_PROGRESS"
    release.set()
    thread.join(2)
    assert not thread.is_alive()
    assert len(calls) == 1 and results[0]["resolved"] is False
    assert runtime.calls == 1


def test_ps02_wired_as_real_client_entrypoint_and_scoped_facade():
    source = Path("cl/src/main.py").read_text(encoding="utf8")
    assert "PersonalChatBridge(" in source
    assert "UIBridgeJSFacade(api)" in source
    assert hasattr(personal(), "PersonalChatJSFacade")
    assert hasattr(personal().PersonalChatJSFacade, "reconcile_indeterminate_turn")


def test_ps02_no_unapproved_transparent_retry_or_dirty_source_change():
    source = Path("cl/src/ui/personal_chat_bridge.py").read_text(encoding="utf8")
    assert ".post(" not in source and ".submit_prompt(" in source
    assert "get_session" in source


def test_ps02_late_busy_or_terminal_cannot_overwrite_unknown(monkeypatch):
    client, runtime, reads, states, blocks = bridge(monkeypatch)
    cid = WIRE["session_id"]
    first = client.submit_prompt("one", [], cid)
    original_states = list(states)
    client._emit_conversation_execution_state(
        cid, first["execution_id"], "BUSY", original_states[-1][3]
    )
    client._emit_conversation_execution_state(
        cid, first["execution_id"], "TERMINAL", original_states[-1][3]
    )
    assert states == original_states, "Late events cannot reopen an ambiguous send"
    assert client.submit_prompt("two", [], cid)["success"] is False
    assert runtime.calls == 1


def test_ps02_normal_terminal_allows_next_personal_turn(monkeypatch):
    client, runtime, _, _, _ = bridge(monkeypatch)
    runtime.chat = lambda request: iter(())
    cid = "normal-chat"
    first = client.submit_prompt("one", [], cid)
    second = client.submit_prompt("two", [], cid)
    assert first["success"] and second["success"]


def test_ps02_reconciler_old_owner_cannot_clear_new_owner_singleflight(monkeypatch):
    client, runtime, *_ = bridge(monkeypatch)
    cid = WIRE["session_id"]
    client.submit_prompt("one", [], cid)
    entered, release = threading.Event(), threading.Event()
    old_results = []
    def old_read(session_id):
        entered.set()
        assert release.wait(2)
        return {"session_id": session_id, "messages": []}
    client._engine.gateway_client.get_session = old_read
    old_worker = NativeThread(
        target=lambda: old_results.append(client.reconcile_indeterminate_turn(cid)),
        daemon=True,
    )
    old_worker.start()
    assert entered.wait(1)
    client._notify_identity_changed(authenticated=True)
    client.submit_prompt("new-owner", [], cid)
    second_entered, second_release = threading.Event(), threading.Event()
    def new_read(session_id):
        second_entered.set()
        assert second_release.wait(5)
        return {"session_id": session_id, "messages": []}
    client._engine.gateway_client.get_session = new_read
    new_results = []
    new_worker = NativeThread(
        target=lambda: new_results.append(client.reconcile_indeterminate_turn(cid)),
        daemon=True,
    )
    new_worker.start()
    assert second_entered.wait(1)
    release.set()
    old_worker.join(2)
    assert old_results[0]["success"] is False
    contender = client.reconcile_indeterminate_turn(cid)
    assert contender.get("error_code") == "RECONCILIATION_IN_PROGRESS"
    second_release.set()
    new_worker.join(2)
    assert not new_worker.is_alive()
    assert new_results[0]["status"] == "INDETERMINATE"


def test_ps02_same_chat_concurrent_submits_reserve_one_worker(monkeypatch):
    targets = []
    class DeferredThread:
        def __init__(self, target, daemon=True):
            self.target = target
        def start(self):
            targets.append(self.target)
    monkeypatch.setattr(bridge_module.threading, "Thread", DeferredThread)
    hitl = Hitl()
    runtime = Runtime()
    client = personal().PersonalChatBridge(Engine(hitl), hitl, runtime)
    client._chat_preferences.update({"agent_enabled": False, "execution_mode": "ONLINE_AGENT"})
    client._eval_js = lambda _: True
    start = threading.Barrier(8)
    results = []
    guard = threading.Lock()
    def dispatch(index):
        start.wait(2)
        result = client.submit_prompt("message-" + str(index), [], "shared-session")
        with guard:
            results.append(result)
    threads = [NativeThread(target=dispatch, args=(i,), daemon=True) for i in range(8)]
    for thread in threads: thread.start()
    for thread in threads: thread.join(2)
    assert all(not thread.is_alive() for thread in threads)
    assert len(results) == 8
    assert sum(bool(r.get("success")) for r in results) == 1
    assert len(targets) == 1
    targets[0]()
    assert runtime.calls == 1
    assert client.submit_prompt("again", [], "shared-session")["success"] is False


def test_ps02_personal_facade_extends_only_one_read_only_method():
    import inspect
    from cl.src.ui.bridge import UIBridgeJSFacade
    expected = {
        name for name, func in inspect.getmembers(UIBridgeJSFacade, inspect.isfunction)
        if not name.startswith("_")
    }
    exposed = {
        name for name, func in inspect.getmembers(personal().PersonalChatJSFacade, inspect.isfunction)
        if not name.startswith("_")
    }
    assert exposed == expected | {"reconcile_indeterminate_turn"}
    assert "execute_gateway_endpoint" not in exposed
    assert "render_block" not in exposed


def test_ps02_facade_rejected_duplicate_raises_for_existing_draft_restoration(monkeypatch):
    client, runtime, _, _, _ = bridge(monkeypatch)
    facade = personal().PersonalChatJSFacade(client)
    cid = WIRE["session_id"]
    first = facade.submit_prompt("first", [], cid)
    assert first["success"] is True
    with pytest.raises(RuntimeError, match="TURN_OUTCOME_UNKNOWN"):
        facade.submit_prompt("second draft", [], cid)
    assert runtime.calls == 1
