"""G1 RED-only: reuse the real Gateway client and RED01 synthetic responses."""
import json
from pathlib import Path

import pytest
import requests

from cl.src.core.gateway_client import GatewayLLMClient, GatewayStreamError
from cl.src.schemas.request import GatewayChatRequest
from cl.tests.test_p0_02_chat_gateway_contract import FakeResponse, capture_post, data_frames

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures/p0_02_sse_recovery_g1.json").read_text(encoding="utf8")
)


def client():
    gateway = GatewayLLMClient("http://127.0.0.1:8000", "synthetic-recovery-token")
    request = GatewayChatRequest.model_validate(FIXTURE["request"])
    return gateway, request


def test_sr_r01_chunk_then_eof_retains_partial_and_never_reposts(monkeypatch):
    gateway, request = client()
    calls = capture_post(monkeypatch, FakeResponse(
        lines=data_frames(FIXTURE["stream_chunk"])
    ))
    stream = iter(gateway.send_request(request))
    first = next(stream)
    assert first.choices[0].delta.content == "partial-text"
    with pytest.raises(GatewayStreamError) as failure:
        next(stream)
    assert failure.value.error_code == "SSE_INCOMPLETE"
    assert len(calls) == 1


def test_sr_r02_read_timeout_after_partial_does_not_repost(monkeypatch):
    gateway, request = client()

    class ReadInterrupted(FakeResponse):
        def iter_lines(self):
            yield data_frames(FIXTURE["stream_chunk"])[0].encode()
            raise requests.ReadTimeout("synthetic socket loss")

    calls = capture_post(monkeypatch, ReadInterrupted())
    stream = iter(gateway.send_request(request))
    first = next(stream)
    assert first.choices[0].delta.content == "partial-text"
    with pytest.raises(requests.ReadTimeout):
        next(stream)
    assert len(calls) == 1


def test_sr_r03_done_is_success_only_when_read_by_client(monkeypatch):
    gateway, request = client()
    calls = capture_post(monkeypatch, FakeResponse(
        lines=data_frames(FIXTURE["stream_chunk"]) + ["data: [DONE]"]
    ))
    chunks = list(gateway.send_request(request))
    assert len(calls) == 1
    assert [c.choices[0].delta.content for c in chunks] == ["partial-text"]


def test_tool_risk_warning_is_a_notice_and_preserves_stream_completion(monkeypatch):
    gateway, request = client()
    warning = {
        "object": "tool_risk_warning",
        "capability_id": "mcp__Tệp thử__read",
        "invocation_id": "fixture",
        "attempt": 1,
        "sources": ["project", "prompt"],
    }
    calls = capture_post(monkeypatch, FakeResponse(
        lines=data_frames(warning, FIXTURE["stream_chunk"]) + ["data: [DONE]"]
    ))

    notice, chunk = list(gateway.send_request(request))

    assert notice == warning
    assert chunk.choices[0].delta.content == "partial-text"
    assert len(calls) == 1


def test_sr_r04_error_frame_then_done_is_failure(monkeypatch):
    gateway, request = client()
    calls = capture_post(monkeypatch, FakeResponse(lines=[
        *data_frames({"error": "synthetic rejection",
                      "error_code": "PROVIDER_UNAVAILABLE",
                      "retryable": False}),
        "data: [DONE]",
    ]))
    with pytest.raises(GatewayStreamError) as failure:
        list(gateway.send_request(request))
    assert failure.value.error_code == "PROVIDER_UNAVAILABLE"
    assert len(calls) == 1


def test_sr_r12_direct_stream_must_correlate_server_turn_before_loss(monkeypatch):
    """Intentional RED: session_id alone cannot distinguish two identical sends."""
    gateway, request = client()
    capture_post(monkeypatch, FakeResponse(
        lines=data_frames(FIXTURE["stream_chunk"]) + ["data: [DONE]"]
    ))
    first = next(iter(gateway.send_request(request)))
    assert first.session_id == FIXTURE["session_id"]
    assert getattr(first, "turn_id", None), (
        "SR-R12: DIRECT chunk needs a server-authenticated turn reference; "
        "same prompt text or session_id alone cannot correlate the lost POST"
    )
