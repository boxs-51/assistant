"""Personal Memory Client uses only scoped paths and current Owner identity."""
from types import SimpleNamespace
import pytest
from cl.src.core.gateway_client import GatewayLLMClient
from cl.tests.test_ui_app_bridge import _bridge

MID="a"*64
SID="qa-session"
ITEM={"memory_id":MID,"source_ref":{"session_id":SID},"revision":0,"state":"ORIGINAL"}


def test_memory_gateway_client_paths_and_mutation_payload(monkeypatch):
    client=GatewayLLMClient("http://127.0.0.1:1","qa-token")
    calls=[]
    def request(method,path,**kwargs):
        calls.append((method,path,kwargs))
        return SimpleNamespace(json=lambda:{})
    monkeypatch.setattr(client,"_request",request)
    client.list_session_memory(SID,limit=10,after_id=MID)
    client.read_session_memory(SID,MID)
    client.update_session_memory(SID,MID,0,"correct","qa")
    client.update_session_memory(SID,MID,1,"revoke")
    assert calls==[
        ("GET",f"/v1/sessions/{SID}/memory",{"params":{"limit":10,"after_id":MID}}),
        ("GET",f"/v1/sessions/{SID}/memory/{MID}",{}),
        ("PATCH",f"/v1/sessions/{SID}/memory/{MID}",{"json":{"expected_revision":0,"action":"correct","content":"qa"}}),
        ("PATCH",f"/v1/sessions/{SID}/memory/{MID}",{"json":{"expected_revision":1,"action":"revoke","content":None}}),
    ]
    for sid in ("../x","a/b","a%2fb","a?x","a#x",".."):
        with pytest.raises(ValueError): client.list_session_memory(sid)
    with pytest.raises(ValueError): client.read_session_memory(SID,"bad")
    with pytest.raises(ValueError): client.update_session_memory(SID,MID,True,"correct","qa")
    assert len(calls)==4


def test_memory_bridge_fences_old_owner_and_response_identity(monkeypatch):
    bridge,_,gateway=_bridge()
    monkeypatch.setattr(gateway,"list_session_memory",lambda *a,**kw:[ITEM],raising=False)
    assert bridge.list_session_memory(SID,auth_generation=0)["data"]==[ITEM]
    monkeypatch.setattr(gateway,"list_session_memory",lambda *a,**kw:[{**ITEM,"content":"private"}],raising=False)
    assert not bridge.list_session_memory(SID,auth_generation=0)["success"]
    monkeypatch.setattr(gateway,"read_session_memory",lambda *a:{**ITEM,"content":"qa"},raising=False)
    assert bridge.read_session_memory(SID,MID,0)["data"]["content"]=="qa"
    monkeypatch.setattr(gateway,"read_session_memory",lambda *a:{**ITEM,"source_ref":{"session_id":"foreign"}},raising=False)
    assert not bridge.read_session_memory(SID,MID,0)["success"]
    calls=[]
    def update(*args):
        calls.append(args)
        bridge._notify_identity_changed(False)
        return {"memory_id":MID,"revision":1,"state":"CORRECTED"}
    monkeypatch.setattr(gateway,"update_session_memory",update,raising=False)
    response=bridge.update_session_memory(SID,MID,0,"correct","qa",0)
    assert not response["success"] and "data" not in response
    assert not bridge.update_session_memory(SID,MID,0,"revoke",None,0)["success"]
    assert len(calls)==1
