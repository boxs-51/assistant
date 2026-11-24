"""Personal Studio Task actions must stay in their admission identity."""
from cl.tests.test_ui_app_bridge import _bridge

PAYLOAD = {"agent_id":"reviewer","prompt":"synthetic task"}

def test_identity_change_after_session_stops_task_creation(monkeypatch):
    bridge,_,gateway=_bridge()
    original=gateway.create_agent_session
    calls=[]
    def create(ids):
        result=original(ids)
        bridge._notify_identity_changed(False)
        bridge._notify_identity_changed(True)
        return result
    monkeypatch.setattr(gateway,"create_agent_session",create)
    monkeypatch.setattr(gateway,"create_agent_task",lambda payload: calls.append(payload) or {"task_id":"task-1"})
    assert bridge.run_agent(PAYLOAD)["success"] is False
    assert not calls

def test_identity_change_after_task_creation_stops_start(monkeypatch):
    bridge,_,gateway=_bridge()
    original=gateway.create_agent_task
    calls=[]
    def create(payload):
        result=original(payload)
        bridge._notify_identity_changed(False)
        return result
    monkeypatch.setattr(gateway,"create_agent_task",create)
    monkeypatch.setattr(gateway,"start_agent_task",lambda tid: calls.append(tid) or {"task_id":tid})
    assert bridge.run_agent(PAYLOAD)["success"] is False
    assert not calls

def test_old_task_status_cannot_return_to_new_owner(monkeypatch):
    bridge,_,gateway=_bridge()
    original=gateway.get_agent_task
    def read(tid):
        result=original(tid)
        bridge._notify_identity_changed(False)
        return result
    monkeypatch.setattr(gateway,"get_agent_task",read)
    result=bridge.get_agent_task_status("task-1")
    assert result["success"] is False and "data" not in result

def test_old_cancel_admission_rejected_before_post(monkeypatch):
    bridge,_,gateway=_bridge()
    calls=[]
    monkeypatch.setattr(gateway,"cancel_agent_task",lambda tid:calls.append(tid))
    bridge._notify_identity_changed(True)
    assert bridge.cancel_agent_task("task-1",0)["success"] is False
    assert calls==[]

def test_current_run_and_status_work():
    bridge,_,_= _bridge()
    assert bridge.run_agent(PAYLOAD)["success"] is True
    assert bridge.get_agent_task_status("task-1")["data"]["status"]=="COMPLETED"


HISTORY = [{"task_id":"task-1","session_id":"session-1","assigned_agent_id":"reviewer",
            "status":"COMPLETED","updated_at":"2026-11-24T00:00:00"}]

def test_history_metadata_and_stale_scope(monkeypatch):
    bridge,_,gateway=_bridge()
    monkeypatch.setattr(gateway,"list_agent_tasks",lambda:HISTORY,raising=False)
    assert bridge.list_agent_tasks(0)=={"success":True,"data":HISTORY,"auth_generation":0}
    def read():
        bridge._notify_identity_changed(False)
        return HISTORY
    monkeypatch.setattr(gateway,"list_agent_tasks",read)
    assert bridge.list_agent_tasks(0)["success"] is False

def test_history_rejects_unexpected_private_fields(monkeypatch):
    bridge,_,gateway=_bridge()
    monkeypatch.setattr(gateway,"list_agent_tasks",lambda:[{**HISTORY[0],"input":{"prompt":"qa"}}],raising=False)
    assert bridge.list_agent_tasks(0)["success"] is False
