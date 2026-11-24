"""P0-04 RED-first: malformed pywebview HITL choice must never approve."""
from types import SimpleNamespace
import pytest
from cl.src.ui.hitl import HitlManager
from cl.tests.test_cl_ui_1a_hitl_correlation import ApprovalHarness, _start_dialog


@pytest.mark.parametrize("untrusted_choice", [
    1, 2, -1, 0.5, {"approve": True}, ["approve"], object(),
])
def test_invalid_truthy_hitl_choice_does_not_approve_or_consume(untrusted_choice):
    harness=ApprovalHarness()
    manager=HitlManager(harness,SimpleNamespace(),timeout=1.0)
    thread,result=_start_dialog(manager)
    id=harness.wait_for_show_count(1)["approval_id"]
    assert manager.respond(untrusted_choice,id) is False
    assert manager.respond(True,id) is True
    thread.join(1.0)
    assert result==[True]
    assert harness.hidden==[id]


@pytest.mark.parametrize("choice,expected",[
    (True,True),(False,False),
    ("true",True),("approve",True),("yes",True),
    ("false",False),("deny",False),
])
def test_existing_explicit_hitl_decisions_remain_supported(choice,expected):
    harness=ApprovalHarness()
    manager=HitlManager(harness,SimpleNamespace(),timeout=1.0)
    thread,result=_start_dialog(manager)
    id=harness.wait_for_show_count(1)["approval_id"]
    assert manager.respond(choice,id) is True
    thread.join(1.0)
    assert result==[expected]
