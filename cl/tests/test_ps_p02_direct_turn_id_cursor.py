"""P0-02 Client cursored Owner readback, optional server turn_id compatibility."""
import pytest
from cl.src.core.gateway_client import GatewayLLMClient
from cl.src.schemas.response import GatewayStreamChunk


def test_sse_correlated_turn_round_trip_and_legacy_absence():
    frame={"id":"qa","model":"mock",
           "choices":[{"index":0,"delta":{"content":"synthetic"}}],
           "session_id":"s-owner","turn_id":"turn-abc"}
    current=GatewayStreamChunk.model_validate(frame)
    assert current.turn_id=="turn-abc"
    assert current.model_dump(exclude_none=True)["turn_id"]=="turn-abc"
    legacy=GatewayStreamChunk.model_validate({k:v for k,v in frame.items()
                                             if k!="turn_id"})
    assert legacy.turn_id is None
    assert "turn_id" not in legacy.model_dump(exclude_none=True)


def test_owner_gateway_history_cursor_is_get_only(monkeypatch):
    seen=[]
    class Reply:
        status_code=200
        def json(self):return [{"id":"m101","turn_id":"turn-101","sequence":101}]
    def send(method,url,**kwargs):
        seen.append((method,url,kwargs))
        return Reply()
    monkeypatch.setattr("cl.src.core.gateway_client.requests.request",send)
    client=GatewayLLMClient("http://127.0.0.1:8765")
    client.set_access_token("QA-FALSE-TOKEN")
    result=client.get_session_messages("session-1",after_sequence=100,limit=50)
    assert result[0]["sequence"]==101
    assert len(seen)==1 and seen[0][0]=="GET"
    assert seen[0][1]=="http://127.0.0.1:8765/v1/sessions/session-1/messages"
    assert seen[0][2]["params"]=={"limit":50,"after_sequence":100}
    assert seen[0][2]["headers"]["Authorization"]=="Bearer QA-FALSE-TOKEN"


@pytest.mark.parametrize("sid,seq,limit",[
    ("../foreign",0,100),("s/foreign",0,100),
    ("s",True,100),("s",-1,100),("s",0,0),("s",0,501),
])
def test_history_cursor_refuses_unsafe_input_without_http(monkeypatch,sid,seq,limit):
    def unexpected(*_a,**_k):
        raise AssertionError("Invalid history must not reach HTTP")
    monkeypatch.setattr("cl.src.core.gateway_client.requests.request",unexpected)
    with pytest.raises(ValueError):
        GatewayLLMClient("http://127.0.0.1:8765").get_session_messages(
            sid,after_sequence=seq,limit=limit)
