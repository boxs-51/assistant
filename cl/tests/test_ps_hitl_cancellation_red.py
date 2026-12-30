"""Cancelled remote invocations must release pending/queued HITL approval."""
import threading
from types import SimpleNamespace

import pytest

from cl.src.core.capability_dispatcher import CapabilityDispatcher
from cl.src.core.local_capability_executor import LocalCapabilityExecutor, LocalExecutionCancelled
from cl.src.hitl.hitl_manager import HITLManager
from cl.src.ui.hitl import HitlManager
from cl.tests.test_cl_ui_1a_hitl_correlation import ApprovalHarness
from cl.tests.test_realtime_dispatcher_contract import _Realtime, _envelope, _wait


@pytest.mark.parametrize("change", ["cancel", "disconnect", "principal", "connection", "registration", "denied"])
def test_guarded_cached_result_cannot_outlive_its_dispatch(change):
    checking, release = threading.Event(), threading.Event()
    calls = []

    class Realtime(_Realtime):
        def confirm_dispatch_authority(self, envelope, cancelled):
            checking.set()
            assert release.wait(timeout=3)
            # Simulate a late positive decision even after cancellation.
            return change != "denied"

    registry = SimpleNamespace(tools={"tool.echo": {
        "func": lambda value: calls.append(value) or value,
        "metadata": {"base_risk": "LOW"},
    }})
    realtime = Realtime()
    dispatcher = CapabilityDispatcher(registry, realtime, max_workers=1, max_pending=1)
    dispatcher.update_registration_snapshot(["tool.echo"])
    try:
        dispatcher.dispatch(_envelope())
        _wait(lambda: len(realtime.events) == 1)
        assert realtime.events[0][0] == "result"
        request = _envelope()
        request["message_id"] = request["payload"]["dispatch_id"] = "second-wire-id"
        dispatcher.dispatch(request)
        assert checking.wait(timeout=2)
        if change == "cancel":
            assert dispatcher.cancel("inv-1")
        elif change == "disconnect":
            dispatcher.fail_all()
        elif change == "principal":
            dispatcher.reset_principal()
        elif change == "connection":
            dispatcher.set_realtime(Realtime("conn-2"))
        elif change == "registration":
            dispatcher.update_registration_snapshot([])
        release.set()
        # The single worker can run this only after finishing the check.
        dispatcher._executor.submit(lambda: None).result(timeout=3)
        assert calls == ["x"]
        assert len(realtime.events) == 1
        if change == "connection":
            assert dispatcher.realtime.events == []
        assert not dispatcher._replay_checks
        assert dispatcher._capacity.acquire(blocking=False)
        dispatcher._capacity.release()
    finally:
        release.set()
        dispatcher.shutdown()


@pytest.mark.parametrize("change", [None, "registration", "binding", "connection"])
def test_pending_desktop_approval_checks_current_tool_before_call(change):
    harness = ApprovalHarness()
    ui = HitlManager(harness, SimpleNamespace(), timeout=4.0)
    hitl = HITLManager()
    hitl.set_approval_callback(ui.show_dialog)
    calls = []
    registry = SimpleNamespace(tools={"tool.echo": {
        "func": lambda value: calls.append(("original", value)) or value,
        "metadata": {"base_risk": "HIGH"},
    }})
    realtime = _Realtime()
    dispatcher = CapabilityDispatcher(registry, realtime, hitl=hitl)
    dispatcher.update_registration_snapshot(["tool.echo"])
    try:
        dispatcher.dispatch(_envelope())
        prompt = harness.wait_for_show_count(1)
        if change == "registration":
            dispatcher.update_registration_snapshot([])
        elif change == "binding":
            registry.tools["tool.echo"]["func"] = lambda value: calls.append(("replacement", value))
        elif change == "connection":
            realtime = _Realtime("conn-2")
            dispatcher.set_realtime(realtime)
        assert ui.respond(True, prompt["approval_id"])
        _wait(lambda: bool(realtime.events))
        if change is None:
            assert realtime.events[0][0:3] == ("result", "inv-1", "x")
            assert calls == [("original", "x")]
        else:
            assert realtime.events[0][0:2] == ("error", "inv-1")
            assert realtime.events[0][2]["code"] == "CAPABILITY_DISPATCH_AUTHORITY_LOST"
            assert calls == []
    finally:
        dispatcher.fail_all()
        dispatcher.shutdown()


def test_cancel_during_before_target_hook_does_not_enter_callable():
    cancellation = threading.Event()
    calls = []
    registry = SimpleNamespace(tools={"tool.echo": {
        "func": lambda value: calls.append(value),
        "metadata": {"base_risk": "LOW"},
    }})
    executor = LocalCapabilityExecutor(registry)

    with pytest.raises(LocalExecutionCancelled):
        executor.execute("tool.echo", {"value": "x"}, _envelope(), cancellation,
                         before_target_call=cancellation.set)

    assert calls == []


@pytest.mark.parametrize("queued", [False, True])
def test_cancelled_remote_approval_releases_worker_without_user_action(queued):
    harness = ApprovalHarness()
    ui = HitlManager(harness, SimpleNamespace(), timeout=4.0)
    hitl = HITLManager()
    entered = threading.Event()
    def approval_callback(request, **kwargs):
        if "inv-2" in request["reason"]:
            entered.set()
        return ui.show_dialog(request, **kwargs)
    hitl.set_approval_callback(approval_callback)
    called = []
    registry = SimpleNamespace(tools={"tool.echo": {
        "func": lambda value: called.append(value) or value,
        "metadata": {"base_risk": "HIGH"},
    }})
    realtime = _Realtime()
    dispatcher = CapabilityDispatcher(registry, realtime, hitl=hitl, max_workers=2)
    dispatcher.update_registration_snapshot(["tool.echo"])
    try:
        dispatcher.dispatch(_envelope())
        first = harness.wait_for_show_count(1)
        if queued:
            dispatcher.dispatch(_envelope("inv-2"))
            assert entered.wait(1.0)
        target = "inv-2" if queued else "inv-1"
        assert dispatcher.cancel(target)
        _wait(lambda: any(e[0:2] == ("cancelled", target) for e in realtime.events), timeout=1.0)
        assert called == []
        if queued:
            assert len(harness.shown) == 1
            assert ui.respond(True, first["approval_id"])
            _wait(lambda: any(e[0:2] == ("result", "inv-1") for e in realtime.events))
            assert called == ["x"]
        else:
            assert harness.hidden == [first["approval_id"]]
            assert ui.respond(True, first["approval_id"]) is False
        assert ui._pending_approvals == {}
    finally:
        dispatcher.fail_all()
        for request in list(harness.shown):
            ui.respond(False, request["approval_id"])
        dispatcher.shutdown()
