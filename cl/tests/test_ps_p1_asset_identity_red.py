"""P1 personal Client: stale asynchronous asset results must not cross auth generations."""
import json
import pytest

from cl.src.ui.personal_chat_bridge import PersonalChatBridge
from cl.tests.test_cas_f6_client_asset_flow import _Engine, _Gateway, _Hitl, _ClientRuntime


def bridge():
    gateway = _Gateway()
    runtime = _ClientRuntime()
    instance = PersonalChatBridge(_Engine(gateway), _Hitl(), runtime)
    events = []
    instance._eval_js = events.append
    return instance, gateway, runtime, events


def test_old_upload_result_cannot_be_emitted_after_identity_change(monkeypatch):
    c, gateway, _, events = bridge()
    original = gateway.upload_asset
    def upload(path):
        result = original(path)
        c._notify_identity_changed(authenticated=False)
        c._notify_identity_changed(authenticated=True)
        return result
    monkeypatch.setattr(gateway, "upload_asset", upload)
    c._upload_asset_worker("C:/synthetic/qa.txt")
    assert not any("onFilePrepareComplete" in item for item in events), "stale attachment returned to new identity"


def test_old_content_result_cannot_be_returned_after_identity_change(monkeypatch):
    c, gateway, _, _ = bridge()
    def content(*args, **kwargs):
        c._notify_identity_changed(authenticated=False)
        c._notify_identity_changed(authenticated=True)
        return b"QA_OLD_OWNER_BYTES"
    monkeypatch.setattr(gateway, "asset_content", content)
    result = c.read_asset_content("asset-1")
    assert result.get("success") is False
    assert "base64_data" not in result.get("data", {})


def test_logged_out_asset_read_rejected_before_gateway_access():
    c, gateway, runtime, _ = bridge()
    runtime.ready = False
    result = c.read_asset_content("asset-1")
    assert result.get("success") is False
    assert gateway.metadata_calls == [] and gateway.content_calls == []


def test_default_preview_has_bounded_size_before_fetch(monkeypatch):
    c, gateway, _, _ = bridge()
    original = gateway.asset_metadata
    def metadata(asset_id):
        result = original(asset_id)
        result["size_bytes"] = 33 * 1024 * 1024
        return result
    monkeypatch.setattr(gateway, "asset_metadata", metadata)
    result = c.read_asset_content("asset-1")
    assert result.get("success") is False
    assert gateway.content_calls == []


def test_current_identity_asset_read_stays_available():
    c, gateway, _, _ = bridge()
    result = c.read_asset_content("asset-1")
    assert result["success"] is True
    assert result["data"]["base64_data"] == "aGVsbG8="


def test_queued_worker_cannot_upload_under_later_identity(monkeypatch):
    c, gateway, _, events = bridge()
    workers = []
    class DeferredThread:
        def __init__(self, target, args, daemon):
            workers.append((target,args))
        def start(self):
            pass
    monkeypatch.setattr("cl.src.ui.bridge.threading.Thread",DeferredThread)
    c.prepare_files_async(["C:/synthetic/qa.txt"],{"C:/synthetic/qa.txt":"1"},0)
    c._notify_identity_changed(authenticated=False)
    c._notify_identity_changed(authenticated=True)
    target,args = workers[0]
    target(*args)
    assert gateway.upload_calls == []
    assert not any("onFilePrepareComplete" in event for event in events)


def test_generation_switch_between_metadata_and_body(monkeypatch):
    c,gateway,_,_=bridge()
    original=gateway.asset_metadata
    def metadata(asset_id):
        result=original(asset_id)
        c._notify_identity_changed(authenticated=False)
        return result
    monkeypatch.setattr(gateway,"asset_metadata",metadata)
    assert c.read_asset_content("asset-1")["success"] is False
    assert gateway.content_calls==[]


def test_stale_js_admission_denied_before_upload_or_read():
    c,gateway,_,_=bridge()
    c._notify_identity_changed(authenticated=True)
    c.prepare_files_async(["C:/synthetic/qa.txt"],{"C:/synthetic/qa.txt":"1"},0)
    assert c.read_asset_content("asset-1",auth_generation=0)["success"] is False
    assert gateway.upload_calls==[] and gateway.metadata_calls==[]


def test_scope_pins_original_authorization_header():
    from cl.src.core.gateway_client import GatewayLLMClient
    gateway=GatewayLLMClient("http://127.0.0.1:1234",api_key="synthetic-old")
    snapshot=gateway.asset_request_snapshot()
    gateway.set_access_token("synthetic-new")
    assert snapshot.headers["Authorization"]=="Bearer synthetic-old"
    assert gateway.headers["Authorization"]=="Bearer synthetic-new"


def test_streamed_content_over_bound_rejected_and_closed(monkeypatch):
    import requests
    from cl.src.core.gateway_client import GatewayLLMClient
    gateway=GatewayLLMClient("http://127.0.0.1:1234",api_key="synthetic")
    class Response:
        status_code=200
        headers={}
        closed=False
        def iter_content(self,chunk_size):
            yield b"1234"
            yield b"56"
        def close(self):
            self.closed=True
    response=Response()
    def request(*args,**kwargs):
        assert kwargs["stream"] is True
        return response
    monkeypatch.setattr(requests,"request",request)
    with pytest.raises(ValueError,match="bounded"):
        gateway.asset_content("asset-1",max_bytes=5)
    assert response.closed


def test_content_size_mismatch_rejected(monkeypatch):
    c,gateway,_,_=bridge()
    monkeypatch.setattr(gateway,"asset_content",lambda *a,**k:b"123456")
    assert c.read_asset_content("asset-1")["success"] is False


def test_http_error_stream_closed_without_reading_body(monkeypatch):
    import requests
    from cl.src.core.gateway_client import GatewayLLMClient
    gateway=GatewayLLMClient("http://127.0.0.1:1234",api_key="synthetic")
    class Response:
        status_code=503
        closed=False
        def json(self):
            raise AssertionError("Unbounded error body read")
        def close(self):
            self.closed=True
    response=Response()
    monkeypatch.setattr(requests,"request",lambda *a,**k:response)
    with pytest.raises(requests.HTTPError,match="streaming request failed"):
        gateway.asset_content("asset-1",max_bytes=5)
    assert response.closed


def test_real_loopback_asset_range_with_pinned_token():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from cl.src.core.gateway_client import GatewayLLMClient
    observed=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            observed.append((self.headers.get("Authorization"),self.headers.get("Range")))
            self.send_response(206)
            self.send_header("Content-Length","3")
            self.send_header("Content-Range","bytes 1-3/5")
            self.end_headers()
            self.wfile.write(b"ell")
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    worker=threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    try:
        gateway=GatewayLLMClient(f"http://127.0.0.1:{server.server_port}",api_key="synthetic-old")
        scoped=gateway.asset_request_snapshot()
        gateway.set_access_token("synthetic-new")
        assert scoped.asset_content("asset-1","bytes=1-3",max_bytes=3)==b"ell"
        assert observed==[("Bearer synthetic-old","bytes=1-3")]
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
