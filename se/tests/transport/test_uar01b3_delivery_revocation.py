"""B3 egress: real ASGI/SQLite with synthetic grant epoch, no live rollout."""
import asyncio
from collections import defaultdict
from types import SimpleNamespace
import httpx
import pytest
from fastapi import FastAPI
from se.src.application.messages import CanonicalMessageService
from se.src.application.messages.response import committed_response, failed_detail
from se.src.application.policy.chat_grant_epoch import GrantEpochWitness
from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.transport.gateway.api.v1 import chat_router
from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow
from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import input_request
from se.tests.e2e.test_r7_j_real_network_exit_gate import _start_gateway, _stop_gateway

ATTEMPT = "11111111-1111-4111-8111-111111111111"
OWNER, ORG = "synthetic-owner", "synthetic-org"
KEY, INTENT = "b"*64, "c"*64
CONTENT = "synthetic-delivery-result"
FAILURE = "SYNTHETIC_DELIVERY_FAILURE"


class _Grant:
    epoch = 4
    async def lock_current(self, *, uow, user_id, organization_id, agent_id):
        return GrantEpochWitness(user_id, organization_id, agent_id, self.epoch)


class _DeliveryBus:
    def __init__(self, service, grant, stream, revoke, outcome="completed", *, key=KEY, intent=INTENT, after_enqueue=None):
        self.service, self.grant = service, grant
        self.stream, self.revoke = stream, revoke
        self.outcome = outcome
        self.key, self.intent = key, intent
        self.after_enqueue = after_enqueue
        self.handlers = defaultdict(list)
        self.tasks = []

    def subscribe(self, name, callback):
        self.handlers[name].append(callback)

    def unsubscribe(self, name, callback):
        self.handlers[name].remove(callback)

    async def send(self, name, inbound, payload):
        event = BaseEvent(event_name=name, session_id=inbound.session_id,
                          turn_id=inbound.turn_id, payload=payload)
        for callback in tuple(self.handlers[name]):
            await callback(event)

    def publish(self, inbound):
        task = asyncio.create_task(self.dispatch(inbound))
        self.tasks.append(task)
        return task

    async def _finish_enqueue(self):
        if self.after_enqueue is not None:
            await self.after_enqueue()
        elif self.revoke:
            self.grant.epoch += 1

    async def dispatch(self, inbound):
        request = {**input_request(), "session_id": inbound.session_id,
                   "turn_id": inbound.turn_id, "organization_id": ORG,
                   "idempotency_key_digest": self.key, "client_intent_digest": self.intent,
                   "idempotency_endpoint": "/v1/chat/completions",
                   "require_grant_epoch": True}
        if self.outcome == "duplicate":
            request.update(session_id="canonical-leader", turn_id="leader-turn")
            await self.service.persist_request_messages(**request)
            await self.service.claim_execution(
                session_id=request["session_id"], turn_id=request["turn_id"],
                owner_user_id=OWNER, organization_id=ORG, agent_id=request["agent_id"],
                execution_id="leader-exec", require_grant_epoch=True)
            await self.send("chat.request.pending", inbound, {
                "attempt_id": ATTEMPT, "status": "PENDING_OR_COMMITTED",
                "session_id": request["session_id"], "turn_id": request["turn_id"],
                "retryable": True})
            await self._finish_enqueue()
            return
        await self.service.persist_request_messages(**request)
        epoch = await self.service.claim_execution(
            session_id=inbound.session_id, turn_id=inbound.turn_id,
            owner_user_id=OWNER, organization_id=ORG, agent_id=request["agent_id"],
            execution_id="exec-delivery", require_grant_epoch=True)
        claim = {"attempt_id": ATTEMPT, "execution_id": "exec-delivery",
                 "execution_epoch": epoch}
        await self.send("chat.execution.claimed", inbound, claim)
        if self.outcome != "completed":
            failed = self.outcome == "failed"
            await self.service.persist_execution_terminal(
                session_id=inbound.session_id, turn_id=inbound.turn_id,
                owner_user_id=OWNER, execution_id="exec-delivery", execution_epoch=epoch,
                terminal_state="FAILED" if failed else "WAITING_FOR_CONNECTION",
                attempt_id=ATTEMPT, failure_code=FAILURE if failed else None,
                failure_status_code=409 if failed else None)
            if failed:
                await self.send("chat.output.failed", inbound,
                                {**claim, **failed_detail(FAILURE, "exec-delivery"),
                                 "status_code": 409})
            else:
                await self.send("chat.request.pending", inbound,
                                {**claim, "status": "WAITING_FOR_CONNECTION",
                                 "session_id": inbound.session_id, "turn_id": inbound.turn_id,
                                 "retryable": True})
            await self._finish_enqueue()
            return
        message = await self.service.persist_message(
            session_id=inbound.session_id, turn_id=inbound.turn_id,
            role="assistant", content=CONTENT, durable_output=True,
            execution_id="exec-delivery", execution_epoch=epoch,
            require_grant_epoch=True, attempt_id=ATTEMPT)
        if self.stream:
            marker = {"_server_attempt_id": ATTEMPT,
                      "_server_execution_id": "exec-delivery",
                      "_server_execution_epoch": epoch}
            await self.send("provider.stream.chunk_emitted", inbound,
                            {**marker, "_server_attempt_id": "foreign",
                             "chunk": {"content": "foreign-result"}})
            await self.send("provider.stream.chunk_emitted", inbound,
                            {**marker, "chunk": {"content": CONTENT}})
        await self.send("chat.output.committed", inbound,
                        {**claim, "response": committed_response(message)})
        # Callbacks have queued all frames; revoke before the consumer resumes.
        await self._finish_enqueue()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["completed", "waiting", "failed", "duplicate"])
@pytest.mark.parametrize("transport_mode", ["asgi", "tcp"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("revoke", [True, False], ids=["revoked", "current"])
async def test_delivery_rechecks_grant_after_enqueue(monkeypatch, stream, revoke, transport_mode, outcome):
    engine, sessions = await _database()
    grant = _Grant()
    try:
        await assert_live_delivery_boundary(monkeypatch, sessions, grant, stream, revoke, transport_mode, outcome)
    finally:
        await engine.dispose()


async def assert_live_delivery_boundary(monkeypatch, sessions, grant, stream, revoke, transport_mode, outcome, revoke_grant=None):
    factory = lambda: _Uow(sessions)
    ready = asyncio.Event()
    async def after_enqueue():
        try:
            await revoke_grant()
        finally:
            ready.set()
    if revoke_grant is not None:
        original = chat_router._read_durable_delivery
        async def read(*args, **kwargs):
            await asyncio.wait_for(ready.wait(), 10)
            return await original(*args, **kwargs)
        monkeypatch.setattr(chat_router, "_read_durable_delivery", read)
    bus = _DeliveryBus(CanonicalMessageService(factory, grant_epoch_authority=grant),
                       grant, stream, revoke, outcome,
                       after_enqueue=after_enqueue if revoke_grant is not None else None)
    async def preflight(*args):
        return None, {"attempt_id": ATTEMPT, "key_digest": KEY, "intent_digest": INTENT}
    monkeypatch.setattr(chat_router, "_durable_http_idempotency_preflight", preflight)
    app = FastAPI()
    app.include_router(chat_router.router)
    identity = Identity(auth_type="jwt", user_id=OWNER, organization_id=ORG)
    config = SimpleNamespace(provider=SimpleNamespace(timeout=5),
                             gateway=SimpleNamespace(response_hard_timeout_seconds=15))
    container = SimpleNamespace(connection_runtime=SimpleNamespace(registry=None),
                                uow_factory=factory, chat_grant_epoch_authority=grant)
    def override(value):
        def dependency():
            return value
        return dependency
    for dependency, value in [(chat_router.get_current_identity, identity),
                              (chat_router.get_event_bus, bus),
                              (chat_router.get_config, config),
                              (chat_router.get_container, container)]:
        app.dependency_overrides[dependency] = override(value)
    server = server_task = None
    try:
        if transport_mode == "tcp":
            server, server_task, port = await _start_gateway(app)
            options = {"base_url": f"http://127.0.0.1:{port}", "trust_env": False}
        else:
            options = {"transport": httpx.ASGITransport(app=app), "base_url": "http://test"}
        async with httpx.AsyncClient(**options, timeout=20) as client:
            response = await client.post("/v1/chat/completions", json={
                "model": "synthetic-model", "agent_enabled": True,
                "messages": [{"role": "user", "content": "synthetic input"}],
                "config": {"stream": stream},
            })
        await asyncio.gather(*bus.tasks)
        assert "foreign-result" not in response.text
        assert not any(bus.handlers.values())
        expected = {"completed": CONTENT, "waiting": "WAITING_FOR_CONNECTION",
                    "failed": FAILURE, "duplicate": "PENDING_OR_COMMITTED"}[outcome]
        if revoke:
            assert expected not in response.text
            assert "CURRENT_GRANT_REVOKED" in response.text
            assert response.status_code == (200 if stream else 403)
            assert "data: [DONE]" not in response.text
        else:
            assert response.status_code == (200 if stream else {"completed": 200,
                       "waiting": 202, "failed": 409, "duplicate": 202}[outcome])
            assert expected in response.text
            if stream:
                assert ("data: [DONE]" in response.text) == (outcome not in {"waiting", "duplicate"})
    finally:
        if server is not None:
            await _stop_gateway(server, server_task)
        await asyncio.gather(*bus.tasks, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["completed", "waiting", "failed"])
@pytest.mark.parametrize("revoke", [True, False], ids=["revoked", "current"])
async def test_replay_sse_rechecks_grant_before_first_body(revoke, outcome):
    engine, sessions = await _database()
    grant = _Grant()
    async def revoke_grant():
        grant.epoch += 1
    try:
        await assert_replay_sse_boundary(sessions, grant, revoke_grant if revoke else None, outcome)
    finally:
        await engine.dispose()


async def assert_replay_sse_boundary(sessions, grant, revoke_grant, outcome, *, boundary="start", monkeypatch=None):
    """Shared real preflight/TCP oracle, synthetic or physical SQL grant."""
    factory = lambda: _Uow(sessions)
    payload = {"model": "synthetic-model", "agent_enabled": True,
               "messages": [{"role": "user", "content": "synthetic input"}],
               "config": {"stream": boundary != "http_before_send"}}
    key = "synthetic-replay-key-0001"
    bus = _DeliveryBus(CanonicalMessageService(factory, grant_epoch_authority=grant),
                       grant, False, False, outcome,
                       key=chat_router.digest_idempotency_key(key),
                       intent=chat_router.fingerprint_client_intent(payload))
    app = FastAPI()
    app.include_router(chat_router.router)
    identity = Identity(auth_type="jwt", user_id=OWNER, organization_id=ORG)
    config = SimpleNamespace(agent=SimpleNamespace(
        selection_policy=SimpleNamespace(mode="ENFORCED"),
        durable_turn_writer_enabled=True, post_audit_lifecycle_enabled=True))
    container = SimpleNamespace(uow_factory=factory, chat_grant_epoch_authority=grant)
    def override(value):
        def dependency():
            return value
        return dependency
    for dependency, value in [(chat_router.get_current_identity, identity),
                              (chat_router.get_event_bus, bus),
                              (chat_router.get_config, config),
                              (chat_router.get_container, container)]:
        app.dependency_overrides[dependency] = override(value)
    seen_start = []
    sent_first = False
    if boundary == "http_before_send" and revoke_grant is not None:
        original = chat_router._durable_http_idempotency_preflight
        async def preflight(*args, **kwargs):
            cached, witness = await original(*args, **kwargs)
            assert cached is not None and witness is None
            await revoke_grant()
            return cached, witness
        monkeypatch.setattr(chat_router, "_durable_http_idempotency_preflight", preflight)
    async def intercept_app(scope, receive, send):
        async def intercept(message):
            nonlocal sent_first
            if message["type"] == "http.response.start":
                seen_start.append(message["status"])
                if boundary == "start" and revoke_grant is not None:
                    await revoke_grant()
            await send(message)
            if (boundary == "after_frame" and not sent_first
                    and message["type"] == "http.response.body" and message.get("body")):
                sent_first = True
                if revoke_grant is not None:
                    await revoke_grant()
        await app(scope, receive, intercept)
    server = server_task = None
    try:
        await bus.dispatch(BaseEvent(event_name="transport.event.request_received",
                                      session_id="replay-session", turn_id="replay-turn", payload={}))
        server, server_task, port = await _start_gateway(intercept_app)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}",
                                     trust_env=False, timeout=20) as client:
            response = await client.post("/v1/chat/completions", json=payload,
                                         headers={"Idempotency-Key": key})
        status = (403 if revoke_grant is not None else {"completed":200,"waiting":202,"failed":409}[outcome]) if boundary == "http_before_send" else 200
        assert seen_start == [status] and response.status_code == status
        assert not bus.tasks, "Replay must not dispatch execution"
        expected = {"completed": CONTENT, "waiting": "WAITING_FOR_CONNECTION",
                    "failed": FAILURE}[outcome]
        if revoke_grant is not None:
            assert (expected in response.text) == (boundary == "after_frame")
            assert "CURRENT_GRANT_REVOKED" in response.text
            assert "data: [DONE]" not in response.text
        else:
            assert expected in response.text
            assert ("data: [DONE]" in response.text) == (boundary != "http_before_send" and outcome != "waiting")
    finally:
        if server is not None:
            await _stop_gateway(server, server_task)


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary,outcome", [
    ("http_before_send","completed"), ("http_before_send","waiting"),
    ("http_before_send","failed"), ("after_frame","completed"),
    ("after_frame","failed"),
])
@pytest.mark.parametrize("revoke", [True, False], ids=["revoked", "current"])
async def test_replay_egress_remaining_boundaries(monkeypatch, boundary, outcome, revoke):
    engine, sessions = await _database()
    grant = _Grant()
    async def revoke_grant():
        grant.epoch += 1
    try:
        await assert_replay_sse_boundary(sessions, grant, revoke_grant if revoke else None,
            outcome, boundary=boundary, monkeypatch=monkeypatch)
    finally:
        await engine.dispose()
