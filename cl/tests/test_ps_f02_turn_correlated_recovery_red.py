"""P0-02 PS-RED: an authenticated DIRECT SSE turn can be confirmed by SQL GET.

All data synthetic. No POST replay or external provider.
"""
from cl.tests.test_ps_f02_personal_chat_safety import bridge
from cl.src.ui.personal_chat_bridge import PersonalChatBridge

def _capture_native_stream(monkeypatch):
    client, runtime, reads, states, blocks = bridge(monkeypatch)
    client.render_block = lambda **kw: PersonalChatBridge.render_block(client, **kw)
    cid = "sse-recovery-s1"
    first = client.submit_prompt("synthetic", [], cid)
    assert first["success"] is True
    assert runtime.calls == 1
    assert client._personal_attempts[cid]["state"] == "INDETERMINATE"
    return client, runtime, cid, first


def _row(role, turn, seq):
    return {"id": "qa-m"+str(seq), "role": role,
            "turn_id": turn, "sequence": seq,
            "content": {"type":"text","data":"synthetic"}}


def test_verified_turn_get_can_unlock_once_only(monkeypatch):
    client, runtime, cid, first = _capture_native_stream(monkeypatch)
    pages=[]
    def get_page(session_id, *, after_sequence, limit):
        pages.append((session_id,after_sequence,limit))
        return [_row("user","server-t1",200),_row("assistant","server-t1",201)]
    client._engine.gateway_client.get_session_messages = get_page
    result=client.reconcile_indeterminate_turn(cid)
    assert pages == [(cid,0,500)]
    assert result["success"] is True
    assert result["status"]=="RECOVERED_COMMITTED"
    assert result["resolved"] is True
    assert client._personal_attempts[cid]["state"]=="RECOVERED_COMMITTED"
    assert client.submit_prompt("next",[],cid)["success"] is True
    assert runtime.calls == 2


def test_user_only_record_does_not_prove_assistant_committed(monkeypatch):
    client, runtime, cid, _ = _capture_native_stream(monkeypatch)
    client._engine.gateway_client.get_session_messages = (
        lambda *_a,**_kw: [_row("user","server-t1",200)]
    )
    result=client.reconcile_indeterminate_turn(cid)
    assert result["status"]=="INDETERMINATE" and result["resolved"] is False
    assert client.submit_prompt("retry",[],cid)["success"] is False
    assert runtime.calls == 1


def test_wrong_turn_or_assistant_without_user_never_unlocks(monkeypatch):
    for rows in (
        [_row("user","other-turn",200),_row("assistant","other-turn",201)],
        [_row("assistant","server-t1",201)],
        [_row("user","server-t1",200),_row("assistant","other-turn",201)],
        [],
    ):
        client, runtime, cid, _ = _capture_native_stream(monkeypatch)
        client._engine.gateway_client.get_session_messages = (
            lambda *_a, _rows=rows, **_kw: list(_rows))
        status=client.reconcile_indeterminate_turn(cid)
        assert status["status"]=="INDETERMINATE" and status["resolved"] is False
        assert client.submit_prompt("again",[],cid)["success"] is False
        assert runtime.calls==1


def test_long_history_cursor_finds_turn_beyond_first_500(monkeypatch):
    client,runtime,cid,_ = _capture_native_stream(monkeypatch)
    seen=[]
    def read(sid,*,after_sequence,limit):
        seen.append((after_sequence,limit))
        if after_sequence==0:
            return [_row("user","older-"+str(i),i) for i in range(1,501)]
        return [_row("user","server-t1",501),_row("assistant","server-t1",502)]
    client._engine.gateway_client.get_session_messages=read
    result=client.reconcile_indeterminate_turn(cid)
    assert seen==[(0,500),(500,500)]
    assert result["status"]=="RECOVERED_COMMITTED" and result["resolved"] is True


def test_malformed_history_or_foreign_session_fails_closed(monkeypatch):
    client,runtime,cid,_ = _capture_native_stream(monkeypatch)
    client._engine.gateway_client.get_session_messages=(
        lambda *_a,**_kw: [{"turn_id":"server-t1","role":"assistant",
                            "sequence":"201","content":"synthetic"}])
    result=client.reconcile_indeterminate_turn(cid)
    assert result["success"] is False
    assert client.submit_prompt("again",[],cid)["success"] is False
    assert runtime.calls==1


def test_missing_canonical_turn_retains_original_get_only_behavior(monkeypatch):
    client,runtime,reads,*_=bridge(monkeypatch)
    cid="sse-recovery-s1"
    first=client.submit_prompt("synthetic",[],cid)
    assert first["success"] is True
    assert client._personal_attempts[cid].get("server_turn_id") is None
    result=client.reconcile_indeterminate_turn(cid)
    assert result["status"]=="INDETERMINATE" and result["resolved"] is False
    assert reads==[cid]
    assert client.submit_prompt("again",[],cid)["success"] is False


def test_concurrent_owner_change_during_confirmed_get_never_unlocks(monkeypatch):
    import threading
    from cl.tests.test_ps_f02_personal_chat_safety import NativeThread
    client,runtime,cid,_=_capture_native_stream(monkeypatch)
    entered,release=threading.Event(),threading.Event()
    def slow_page(*_args,**_kwargs):
        entered.set()
        assert release.wait(3)
        return [_row("user","server-t1",200),_row("assistant","server-t1",201)]
    client._engine.gateway_client.get_session_messages=slow_page
    results=[]
    worker=NativeThread(target=lambda:results.append(
        client.reconcile_indeterminate_turn(cid)),daemon=True)
    worker.start()
    assert entered.wait(1)
    client._notify_identity_changed(authenticated=True)
    release.set()
    worker.join(3)
    assert not worker.is_alive()
    assert results[0]["resolved"] is False
    assert client._personal_attempts.get(cid) is None


def test_conflicting_authenticated_chunks_never_prove_turn(monkeypatch):
    import requests
    from cl.src.schemas.response import GatewayStreamChunk
    from cl.tests.test_p0_02_sse_recovery_ui import WIRE
    client,runtime,reads,states,blocks=bridge(monkeypatch)
    cid="sse-recovery-s1"
    client.render_block=lambda **kw: PersonalChatBridge.render_block(client,**kw)
    def stream(_req):
        runtime.calls += 1
        def chunks():
            yield GatewayStreamChunk.model_validate(WIRE["stream_chunk"])
            second=dict(WIRE["stream_chunk"])
            second["turn_id"]="server-t2"
            yield GatewayStreamChunk.model_validate(second)
            raise requests.ReadTimeout("qa simulated disconnect")
        return chunks()
    runtime.chat=stream
    result=client.submit_prompt("synthetic",[],cid)
    assert result["success"] is True
    assert client._personal_attempts[cid]["turn_id_conflict"] is True
    client._engine.gateway_client.get_session_messages=(
        lambda *_a,**_kw: (_ for _ in ()).throw(AssertionError("must not trust conflicting turn")))
    observation=client.reconcile_indeterminate_turn(cid)
    assert observation["status"]=="INDETERMINATE" and observation["resolved"] is False
    assert client.submit_prompt("again",[],cid)["success"] is False
    assert runtime.calls == 1


def test_reordered_same_turn_assistant_never_proves_commit(monkeypatch):
    client,runtime,cid,_=_capture_native_stream(monkeypatch)
    client._engine.gateway_client.get_session_messages=(
        lambda *_a,**_kw:[_row("assistant","server-t1",1),
                          _row("user","server-t1",2)])
    result=client.reconcile_indeterminate_turn(cid)
    assert result["success"] is False
    assert client.submit_prompt("again",[],cid)["success"] is False
