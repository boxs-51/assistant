"""B3 egress: real ASGI/SQLite with synthetic grant epoch, no live rollout."""
import asyncio
from collections import defaultdict
from types import SimpleNamespace
import httpx
import pytest
from fastapi import FastAPI
from se.src.application.messages import CanonicalMessageService
from se.src.application.messages.response import committed_response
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


class _Grant:
    epoch = 4
    async def lock_current(self, *, uow, user_id, organization_id, agent_id):
        return GrantEpochWitness(user_id, organization_id, agent_id, self.epoch)


class _DeliveryBus:
    def __init__(self, service, grant, stream, revoke):
        self.service, self.grant = service, grant
        self.stream, self.revoke = stream, revoke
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

    async def dispatch(self, inbound):
        request = {**input_request(), "session_id": inbound.session_id,
                   "turn_id": inbound.turn_id, "organization_id": ORG,
                   "idempotency_key_digest": KEY, "client_intent_digest": INTENT,
                   "idempotency_endpoint": "/v1/chat/completions",
                   "require_grant_epoch": True}
        await self.service.persist_request_messages(**request)
        epoch = await self.service.claim_execution(
            session_id=inbound.session_id, turn_id=inbound.turn_id,
            owner_user_id=OWNER, organization_id=ORG, agent_id=request["agent_id"],
            execution_id="exec-delivery", require_grant_epoch=True)
        claim = {"attempt_id": ATTEMPT, "execution_id": "exec-delivery",
                 "execution_epoch": epoch}
        await self.send("chat.execution.claimed", inbound, claim)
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
        if self.revoke:
            self.grant.epoch += 1


@pytest.mark.asyncio
@pytest.mark.parametrize("transport_mode", ["asgi", "tcp"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("revoke", [True, False], ids=["revoked", "current"])
async def test_delivery_rechecks_grant_after_enqueue(monkeypatch, stream, revoke, transport_mode):
    engine, sessions = await _database()
    grant = _Grant()
    factory = lambda: _Uow(sessions)
    bus = _DeliveryBus(CanonicalMessageService(factory, grant_epoch_authority=grant),
                       grant, stream, revoke)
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
        if revoke:
            assert CONTENT not in response.text
            assert "CURRENT_GRANT_REVOKED" in response.text
            assert response.status_code == (200 if stream else 403)
        else:
            assert response.status_code == 200 and CONTENT in response.text
            if stream:
                assert "data: [DONE]" in response.text
    finally:
        if server is not None:
            await _stop_gateway(server, server_task)
        await asyncio.gather(*bus.tasks, return_exceptions=True)
        await engine.dispose()
