"""S-FREEZE-01 pre-fix RED: fail correlation and WAITING 202."""
from collections import defaultdict
from types import SimpleNamespace
import pytest
from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.transport.gateway.api.v1 import chat_router
from se.tests.transport.test_mod01_post_audit_terminal_source import _BodyRequest

ATTEMPT="11111111-1111-4111-8111-111111111111"

class _Bus:
    def __init__(self, events):
        self.handlers=defaultdict(list)
        self.events=events
    def subscribe(self,name,cb): self.handlers[name].append(cb)
    def unsubscribe(self,name,cb): self.handlers[name].remove(cb)
    async def publish(self,evt):
        assert evt.event_name=="transport.event.request_received"
        for name,payload in self.events:
            received=BaseEvent(event_name=name,session_id=evt.session_id,turn_id=evt.turn_id,payload=payload)
            for callback in tuple(self.handlers[name]):
                await callback(received)
        return True

async def _request(monkeypatch,events):
    async def preflight(*args):
        return None,{"attempt_id":ATTEMPT}
    monkeypatch.setattr(chat_router,"_durable_http_idempotency_preflight",preflight)
    async def delivery(*args, terminal=False, outcome=None):
        if outcome == "pending":
            expected = [payload for name,payload in events if name == "chat.request.pending"][-1]
            assert args[-2:] == (expected["execution_id"], expected["execution_epoch"])
            assert not terminal
            return SimpleNamespace(status_code=202, body={"status":"WAITING_FOR_CONNECTION"})
        assert args[-2:] == ("new", 2) and terminal and outcome is None
        return SimpleNamespace(body={"response":{"status":"committed"}})
    monkeypatch.setattr(chat_router,"_require_durable_delivery",delivery)
    bus=_Bus(events)
    result=await chat_router.chat_completions_proxy(
        _BodyRequest(),
        identity=Identity(auth_type="jwt",user_id="owner",organization_id="org"),
        event_bus=bus,
        config=SimpleNamespace(provider=SimpleNamespace(timeout=2)),
        container=SimpleNamespace(connection_runtime=SimpleNamespace(registry=None)),
    )
    assert not any(bus.handlers.values())
    return result

@pytest.mark.asyncio
async def test_raw_foreign_or_stale_failure_never_settles_claimed_attempt(monkeypatch):
    claim={"attempt_id":ATTEMPT,"execution_id":"new","execution_epoch":2}
    events=[
        ("provider.failed",{"error":"foreign-preclaim","_server_attempt_id":"foreign","status_code":409}),
        ("chat.execution.claimed",claim),
        ("provider.failed",{"error":"stale","_server_attempt_id":ATTEMPT,"_server_execution_id":"old","_server_execution_epoch":1,"status_code":503}),
        ("provider.failed",{"error":"raw","_server_attempt_id":ATTEMPT,"_server_execution_id":"new","_server_execution_epoch":2,"status_code":500}),
        ("chat.output.committed",{**claim,"response":{"status":"committed"}}),
    ]
    assert await _request(monkeypatch,events)=={"status":"committed"}

@pytest.mark.asyncio
async def test_waiting_after_claim_returns_correlated_202_not_raw_provider_success(monkeypatch):
    from starlette.responses import JSONResponse
    claim={"attempt_id":ATTEMPT,"execution_id":"new","execution_epoch":1}
    events=[
        ("chat.execution.claimed",claim),
        ("provider.chat.responded",{"response":{"status":"raw-success"}}),
        ("chat.request.pending",{**claim,"status":"WAITING_FOR_CONNECTION",
                                  "retryable":True}),
    ]
    response=await _request(monkeypatch,events)
    assert isinstance(response,JSONResponse) and response.status_code==202
    assert b"WAITING_FOR_CONNECTION" in response.body

@pytest.mark.asyncio
async def test_unclaimed_failure_must_match_server_attempt_id(monkeypatch):
    from fastapi import HTTPException
    events=[
        ("provider.failed",{"error":"foreign","_server_attempt_id":"other","status_code":409}),
        ("provider.failed",{"error":"own","_server_attempt_id":ATTEMPT,"status_code":503}),
    ]
    with pytest.raises(HTTPException) as error:
        await _request(monkeypatch,events)
    assert error.value.status_code==503


@pytest.mark.asyncio
async def test_pending_from_foreign_attempt_or_stale_epoch_is_ignored(monkeypatch):
    from starlette.responses import JSONResponse
    claim={"attempt_id":ATTEMPT,"execution_id":"current","execution_epoch":3}
    events=[
        ("chat.execution.claimed",claim),
        ("chat.request.pending",{**claim,"attempt_id":"foreign","status":"FOREIGN"}),
        ("chat.request.pending",{**claim,"execution_epoch":2,"status":"STALE"}),
        ("chat.request.pending",{**claim,"status":"WAITING_FOR_CONNECTION","retryable":True}),
    ]
    response=await _request(monkeypatch,events)
    assert isinstance(response,JSONResponse)
    assert response.status_code==202
    assert b"WAITING_FOR_CONNECTION" in response.body
    assert b"FOREIGN" not in response.body and b"STALE" not in response.body
