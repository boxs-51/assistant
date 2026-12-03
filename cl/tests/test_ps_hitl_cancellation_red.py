"""Cancelled remote invocations must release pending/queued HITL approval."""
import threading
from types import SimpleNamespace

import pytest

from cl.src.core.capability_dispatcher import CapabilityDispatcher
from cl.src.hitl.hitl_manager import HITLManager
from cl.src.ui.hitl import HitlManager
from cl.tests.test_cl_ui_1a_hitl_correlation import ApprovalHarness
from cl.tests.test_realtime_dispatcher_contract import _Realtime, _envelope, _wait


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
