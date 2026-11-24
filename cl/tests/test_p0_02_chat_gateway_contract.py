"""P0-02 RED01 Client transport oracles: synthetic data, no network."""
import json
from pathlib import Path
import pytest
import requests
from pydantic import ValidationError
from cl.src.core.gateway_client import GatewayLLMClient
from cl.src.schemas.request import GatewayChatRequest
from cl.src.schemas.response import GatewayResponse, GatewayStreamChunk

WIRE = json.loads((Path(__file__).parent / "fixtures/p0_02_chat_wire.json").read_text(encoding="utf-8"))

class FakeResponse:
    def __init__(self, payload=None, lines=(), status=200):
        self.payload = WIRE["response"] if payload is None else payload
        self.lines, self.status_code = lines, status
    def json(self): return self.payload
    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)
    def iter_lines(self):
        for item in self.lines:
            yield item if isinstance(item, bytes) else item.encode("utf-8")
    def __enter__(self): return self
    def __exit__(self, *exc): return False

def client(stream=False):
    gw = GatewayLLMClient("http://127.0.0.1:8000", "synthetic-test-token")
    req = GatewayChatRequest.model_validate({**WIRE["request"], "config": {"stream": stream}})
    return gw, req

def capture_post(monkeypatch, response):
    calls = []
    def post(*args, **kw):
        calls.append((args, kw))
        return response
    monkeypatch.setattr(requests, "post", post)
    return calls

def data_frames(*records):
    return [f"data: {json.dumps(rec)}" for rec in records]

def test_c01_explicit_direct_wire_matches_server_default():
    from se.src.domain.schemas.request import GatewayChatRequest as ServerRequest
    gw, req = client()
    wire = req.model_dump(exclude_none=True)
    assert wire["agent_enabled"] is False
    assert ServerRequest.model_validate(wire).execution_mode.value == "DIRECT"

def test_c02_nonstream_mock_roundtrip(monkeypatch):
    gw, req = client()
    calls = capture_post(monkeypatch, FakeResponse())
    got = gw.send_request(req)
    assert isinstance(got, GatewayResponse)
    assert got.choices[0].message.content == "Hello from mock"
    assert len(calls) == 1

@pytest.mark.parametrize("label,stream", [("C03-CONNECT",False), ("C04-READ",False), ("C08-SSE",True)])
def test_c03_c04_c08_network_deadline_is_bounded(monkeypatch,label,stream):
    gw, req = client(stream)
    lines = ["data: [DONE]"] if stream else ()
    calls = capture_post(monkeypatch, FakeResponse(lines=lines))
    result = gw.send_request(req)
    if stream: list(result)
    timeout = calls[0][1].get("timeout")
    assert timeout is not None, f"{label}: socket operation must not wait forever"
    connect = timeout[0] if isinstance(timeout,tuple) else timeout
    read = timeout[1] if isinstance(timeout,tuple) else timeout
    assert 0 < connect <= 30
    assert read > 15 and read < 600

def test_c05_sse_chunks_comment_done_in_order(monkeypatch):
    gw, req = client(True)
    lines = [": ping", *data_frames(WIRE["chunks"][0],WIRE["chunks"][1]), "data: [DONE]"]
    capture_post(monkeypatch, FakeResponse(lines=lines))
    got = list(gw.send_request(req))
    assert len(got) == 2
    assert all(isinstance(x,GatewayStreamChunk) for x in got)
    assert "".join(x.choices[0].delta.content or "" for x in got) == "Hello from mock"

def test_c06_sse_eof_is_indeterminate_not_success(monkeypatch):
    gw, req = client(True)
    capture_post(monkeypatch, FakeResponse(lines=data_frames(WIRE["chunks"][0])))
    with pytest.raises((RuntimeError,requests.RequestException)):
        list(gw.send_request(req))

def test_c07_sse_failure_is_typed_not_pydantic_schema_error(monkeypatch):
    gw, req = client(True)
    capture_post(monkeypatch, FakeResponse(lines=[*data_frames(WIRE["error"]),"data: [DONE]"]))
    try:
        list(gw.send_request(req))
    except Exception as exc:
        assert not isinstance(exc,ValidationError), "Error frame misparsed as StreamChunk"
        assert getattr(exc,"error_code",None) == "PROVIDER_UNAVAILABLE"
        assert getattr(exc,"retryable",None) is False
    else:
        pytest.fail("SSE provider error incorrectly accepted")

@pytest.mark.parametrize("bad",[b"data: \xff",b"data: {not-json}"])
def test_c09_malformed_sse_raises_safe_transport_failure(monkeypatch,bad):
    gw, req = client(True)
    capture_post(monkeypatch, FakeResponse(lines=[bad]))
    try:
        list(gw.send_request(req))
    except Exception as exc:
        assert isinstance(exc,(RuntimeError,requests.RequestException)), "Raw UTF8/JSON parser errors leak"
    else:
        pytest.fail("Invalid SSE must not complete normally")

def test_c10_same_text_chunks_are_not_content_deduped(monkeypatch):
    gw, req = client(True)
    capture_post(monkeypatch,FakeResponse(lines=[*data_frames(WIRE["chunks"][0],WIRE["chunks"][0]),"data: [DONE]"]))
    assert [x.choices[0].delta.content for x in gw.send_request(req)] == ["Hello ","Hello "]

@pytest.mark.parametrize("status",[401,403,422,429,503])
def test_c12_http_error_status_survives(monkeypatch,status):
    gw, req = client()
    capture_post(monkeypatch,FakeResponse(status=status))
    with pytest.raises(requests.HTTPError) as err: gw.send_request(req)
    assert err.value.response.status_code == status
    assert "synthetic-test-token" not in str(err.value)

def test_c13_unknown_post_never_automatically_replays(monkeypatch):
    gw, req = client()
    calls = []
    def lost(*args,**kw):
        calls.append((args,kw))
        raise requests.ConnectionError("synthetic-response-lost")
    monkeypatch.setattr(requests,"post",lost)
    with pytest.raises(requests.ConnectionError): gw.send_request(req)
    assert len(calls) == 1

def test_c14_history_get_has_network_deadline(monkeypatch):
    gw, _ = client()
    calls = []
    def request(*args,**kw):
        calls.append((args,kw))
        return FakeResponse(payload={"session_id":"s","messages":[]})
    monkeypatch.setattr(requests,"request",request)
    assert gw.get_session("s")["session_id"] == "s"
    assert calls[0][1].get("timeout") is not None, "Unbounded history GET"


def test_c09_oversize_sse_frame_is_rejected_before_json_parser(monkeypatch):
    gw, req = client(True)
    oversized = b"data: {" + b"x" * (2 * 1024 * 1024)
    capture_post(monkeypatch, FakeResponse(lines=[oversized]))
    try:
        list(gw.send_request(req))
    except Exception as exc:
        assert getattr(exc,"error_code",None) == "SSE_FRAME_TOO_LARGE", (
            "Oversized frames must use bounded typed rejection, not JSONDecodeError"
        )
    else:
        pytest.fail("Oversized SSE was accepted")


def test_c14_idempotent_history_get_retries_once_on_transient_transport_failure(monkeypatch):
    gw, _ = client()
    calls = []
    def transient(*args,**kw):
        calls.append((args,kw))
        if len(calls)==1:
            raise requests.ConnectionError("synthetic GET transient")
        return FakeResponse(payload={"session_id":"s","messages":[]})
    monkeypatch.setattr(requests,"request",transient)
    try:
        got = gw.get_session("s")
    except requests.ConnectionError:
        pytest.fail("Read-only GET should use bounded retry after transient failure")
    assert got["session_id"] == "s"
    assert [args[0] for args,kw in calls] == ["GET","GET"]



def test_c19_nonstream_and_sse_preserve_server_session_identity(monkeypatch):
    gw, req = client()
    committed = {**WIRE["response"], "session_id": "server-owned-s1"}
    capture_post(monkeypatch, FakeResponse(payload=committed))
    assert gw.send_request(req).session_id == "server-owned-s1"

    gw, streaming = client(True)
    frame = {**WIRE["chunks"][0], "session_id": "server-owned-s1"}
    capture_post(monkeypatch, FakeResponse(lines=[*data_frames(frame), "data: [DONE]"]))
    assert list(gw.send_request(streaming))[0].session_id == "server-owned-s1"


def test_c09_content_streaming_parser_handles_split_sse_lines_and_crlf(monkeypatch):
    gw, streaming = client(True)
    frame = data_frames(WIRE["chunks"][0])[0].encode("utf8") + b"\r\n\r\n"
    class StreamingResponse(FakeResponse):
        def iter_content(self, chunk_size=4096):
            yield frame[:7]
            yield frame[7:18]
            yield frame[18:]
            yield b"data: [DONE]\r\n\r\n"
    capture_post(monkeypatch, StreamingResponse())
    got = list(gw.send_request(streaming))
    assert got[0].choices[0].delta.content == "Hello "


def test_c06_waiting_without_done_is_not_a_complete_reply(monkeypatch):
    gw, streaming = client(True)
    pending = {"status":"WAITING","wait_reason":"CONNECTION","session_id":"s1"}
    capture_post(monkeypatch,FakeResponse(lines=data_frames(pending)))
    result = list(gw.send_request(streaming))
    assert result == [pending]



def test_c06_waiting_with_explanatory_error_code_stays_pending(monkeypatch):
    gw, streaming = client(True)
    payload = {
        "status":"WAITING","wait_reason":"CONNECTION",
        "error_code":"RECONNECT_PENDING","session_id":"pending-s",
    }
    capture_post(monkeypatch,FakeResponse(lines=data_frames(payload)))
    assert list(gw.send_request(streaming)) == [payload]


def test_c06_agent_fallback_status_is_not_provider_failure(monkeypatch):
    gw, streaming = client(True)
    fallback = {"status":"AGENT_FALLBACK","error":"Model is unavailable",
                "source":"legacy"}
    capture_post(monkeypatch,FakeResponse(
        lines=[*data_frames(fallback,WIRE["chunks"][0]),"data: [DONE]"]
    ))
    got=list(gw.send_request(streaming))
    assert got[0] == fallback
    assert got[1].choices[0].delta.content == "Hello "
