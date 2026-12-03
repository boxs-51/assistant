"""One-turn Client Memory selection, pinned to authenticated chat submission."""
import pytest
from cl.tests.test_ps_f02_personal_chat_safety import bridge
from cl.src.core.gateway_client import GatewayLLMClient
from cl.src.ui.personal_chat_bridge import PersonalChatJSFacade
from se.src.domain.schemas.request import GatewayChatRequest
from cl.tests.test_ps_client_owner_gateway_ui import ui_modules,run_ui

MID="a"*64
SID="qa-session"
REF={"memory_id":MID,"expected_revision":1}
ENVELOPE={"session_id":SID,"auth_generation":0,"refs":[REF]}


def test_selected_prompt_wire_and_no_implicit_reuse(monkeypatch):
    client,runtime,*_=bridge(monkeypatch)
    gateway=GatewayLLMClient("http://127.0.0.1:1","synthetic-old")
    client._engine.gateway_client=gateway
    runtime.principal_type="user"
    sent=[]
    class Response:
        status_code=200
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def raise_for_status(self): pass
        def iter_lines(self): return iter([b"data: [DONE]"])
    def post(url,**kwargs):
        assert url=="http://127.0.0.1:1/v1/chat/completions"
        sent.append((kwargs["headers"]["Authorization"],kwargs["json"]))
        return Response()
    monkeypatch.setattr("cl.src.core.gateway_client.requests.post",post)
    facade=PersonalChatJSFacade(client)
    assert facade.submit_prompt("qa",[],SID,ENVELOPE)["success"]
    assert sent[0][0]=="Bearer synthetic-old"
    assert GatewayChatRequest.model_validate(sent[0][1]).model_dump()["memory_selection"]==[REF]
    assert sent[0][1]["memory_selection"]==[REF]
    assert sent[0][1]["session_id"]==SID
    assert sent[0][1]["messages"][0]["role"]=="user"
    assert runtime.calls==0
    assert facade.submit_prompt("ordinary",[],SID)["success"]
    assert len(sent)==1 and runtime.calls==1


def test_selected_prompt_denies_stale_owner_mode_and_scope(monkeypatch):
    client,runtime,*_=bridge(monkeypatch)
    client._engine.gateway_client=GatewayLLMClient("http://127.0.0.1:1","synthetic-old")
    runtime.principal_type="user"
    for envelope in [{**ENVELOPE,"auth_generation":1},{**ENVELOPE,"session_id":"foreign"},
                     {**ENVELOPE,"refs":[{**REF,"content":"forged"}]}]:
        with pytest.raises(RuntimeError): PersonalChatJSFacade(client).submit_prompt("qa",[],SID,envelope)
    client._chat_preferences["agent_enabled"]=True
    with pytest.raises(RuntimeError): PersonalChatJSFacade(client).submit_prompt("qa",[],SID,ENVELOPE)
    assert runtime.calls==0


def test_memory_selection_ui_is_one_shot_and_session_scoped(ui_modules):
    run_ui(ui_modules,True,r"""
const store=await import('./js/state/conversationStore.js');
store.beginConversationSelection('qa-session');
store.markSelectionReady('qa-session',1);
const mid='a'.repeat(64);
const api=window.pywebview.api;
api.list_session_memory=async()=>({success:true,data:[{memory_id:mid,state:'ORIGINAL',revision:0}]});
api.read_session_memory=async()=>({success:true,data:{memory_id:mid,revision:0,state:'ORIGINAL',content:'QA private'}});
get('#memory-session').value='qa-session';
await get('#memory-load').listeners.click();
get('#memory-record').value=mid;
await get('#memory-read').listeners.click();
await get('#memory-select').listeners.click();
const chosen=store.consumeMemorySelection('qa-session');
if(chosen.refs[0].memory_id!==mid||chosen.refs[0].expected_revision!==0||chosen.auth_generation!==0)throw Error('bad pin');
if(JSON.stringify(chosen).includes('QA private'))throw Error('content leaked');
if(store.consumeMemorySelection('qa-session')!==null)throw Error('not one shot');
await get('#memory-select').listeners.click();
store.beginConversationSelection('other');
store.beginConversationSelection('qa-session');
if(store.consumeMemorySelection('qa-session')!==null)throw Error('selection survived switch');
""",connected=True)


@pytest.mark.parametrize("change",["token","owner","mode","auth_transition"])
def test_selected_queued_worker_never_sends_after_identity_or_mode_change(monkeypatch,change):
    import cl.src.ui.bridge as bridge_module
    client,runtime,*_=bridge(monkeypatch)
    gateway=GatewayLLMClient("http://127.0.0.1:1","synthetic-old")
    client._engine.gateway_client=gateway
    runtime.principal_type="user"
    queued=[]
    class Deferred:
        def __init__(self,target,daemon=True): self.target=target
        def start(self): queued.append(self.target)
    monkeypatch.setattr(bridge_module.threading,"Thread",Deferred)
    sent=[]
    monkeypatch.setattr("cl.src.core.gateway_client.requests.post",lambda *a,**k: sent.append(k))
    assert PersonalChatJSFacade(client).submit_prompt("qa",[],SID,ENVELOPE)["success"]
    assert len(queued)==1
    if change=="token": gateway.set_access_token("synthetic-new")
    elif change=="owner": client._notify_identity_changed(True)
    elif change=="mode": client._chat_preferences["agent_enabled"]=True
    else: client._asset_auth_transition=True
    queued.pop()()
    assert not sent and runtime.calls==0


@pytest.mark.parametrize("text,files", [("/tool",[]),("qa",[{"asset_id":"qa"}]),("",[])])
def test_selected_turn_rejects_incompatible_content(monkeypatch,text,files):
    client,runtime,*_=bridge(monkeypatch)
    client._engine.gateway_client=GatewayLLMClient("http://127.0.0.1:1","synthetic")
    runtime.principal_type="user"
    with pytest.raises(RuntimeError):
        PersonalChatJSFacade(client).submit_prompt(text,files,SID,ENVELOPE)
    assert runtime.calls==0
