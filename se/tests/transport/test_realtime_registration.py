from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from se.src.application.policy.authorization import AuthorizationService
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.event_bus.ws_manager import WebSocketConnectionManager
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.registration import ClientCapabilityRegistrationService
from se.src.runtimes.connection.runtime import ConnectionRuntime
from se.src.runtimes.connection.protocol import RealtimeEnvelope
from se.src.runtimes.agent.resume_claim import (
    ResumeClaimDeferred,
    ResumeClaimRejected,
)
from se.src.transport.gateway.api.v1 import events_router
from se.src.transport.gateway.authentication.dependency import (
    get_current_identity,
    get_websocket_identity
)
from se.src.transport.gateway.dependencies import get_container


def make_app():
    catalog = CapabilityCatalog()
    connection_runtime = ConnectionRuntime(
        ClientCapabilityRegistrationService(catalog, None),
    )
    connection_runtime.registration_service.connections = connection_runtime.registry
    container = SimpleNamespace(
        eventing_manager=SimpleNamespace(ws_manager=WebSocketConnectionManager()),
        connection_runtime=connection_runtime,
    )
    container.require=lambda key: getattr(container, key)
    identity = Identity(
        user_id="user-1",
        session_id="session-1",
        auth_type="jwt",
    )
    app = FastAPI()
    app.include_router(events_router.router)
    app.dependency_overrides[get_container] = lambda: container
    app.dependency_overrides[get_current_identity] = lambda: identity
    async def _mock_ws_identity(*args, **kwargs):
        return identity
    app.dependency_overrides[get_websocket_identity] = _mock_ws_identity
    return app, catalog, connection_runtime


def registration_payload():
    return {
        "connection_id": "conn-1",
        "client_id": "desktop-1",
        "owner_id": "user-1",
        "capabilities": [
            {
                "kind": "TOOL",
                "location": "CLIENT",
                "driver_kind": "REMOTE_CLIENT",
                "owner_type": "CLIENT",
                "implementation_id": "desktop-1:filesystem.read",
                "definition": {
                    "id": "filesystem.read",
                    "name": "filesystem.read",
                    "description": "Read a local file",
                    "input_schema": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"],
                    },
                },
            }
        ],
    }


def test_websocket_registers_client_capabilities_and_unregisters_on_disconnect():
    app, catalog, connection_runtime = make_app()

    with TestClient(app) as client:
        with client.websocket_connect("/v1/events/ws?args={}&kwargs={}") as websocket:
            websocket.send_json(
                {
                    "type": "connection.register",
                    "message_id": "connect-1",
                    "connection_id": "conn-1",
                    "session_id": "session-1",
                    "payload": {"client_id": "desktop-1"},
                }
            )
            connected = websocket.receive_json()
            assert connected["type"] == "connection.registered"
            assert connected["payload"]["state"] == "ACTIVE"

            websocket.send_json(
                {
                    "type": "capability.register",
                    "message_id": "capability-1",
                    "connection_id": "conn-1",
                    "session_id": "session-1",
                    "payload": registration_payload(),
                }
            )
            registered = websocket.receive_json()
            assert registered["type"] == "capability.registered"
            assert registered["payload"]["capabilities"][0]["state"] == "ENABLED"
            assert catalog.get_implementation("desktop-1:filesystem.read").state.value == "ENABLED"

        assert connection_runtime.registry.get("conn-1").state.value == "DISCONNECTED"
        implementation = catalog.get_implementation("desktop-1:filesystem.read")
        assert implementation.state.value == "REMOVED"
        assert catalog.list_implementations(
            "filesystem.read",
            routable_only=True,
        ) == []


def test_r8_f_retryable_resume_conflict_preserves_same_claim_id():
    claim = SimpleNamespace(claim_id="claim-r8-f-retry")
    deferred = ResumeClaimDeferred(
        "RESUME_CONFLICT",
        "transient Task activity conflict",
        retryable=True,
    )
    rejected = ResumeClaimRejected(
        "RESUME_CONFLICT",
        "non-retryable conflict",
    )

    assert (
        events_router._resume_retry_claim_id(claim, deferred)
        == "claim-r8-f-retry"
    )
    assert events_router._resume_retry_claim_id(claim, rejected) is None
    assert events_router._resume_retry_claim_id(None, deferred) is None


def test_websocket_cannot_register_second_connection_on_same_transport():
    app, catalog, runtime = make_app()
    with TestClient(app) as client:
        with client.websocket_connect("/v1/events/ws?args={}&kwargs={}") as ws:
            frame={"type":"connection.register","message_id":"first","connection_id":"conn-1",
                   "session_id":"session-1","payload":{"client_id":"desktop-1"}}
            ws.send_json(frame)
            assert ws.receive_json()["type"]=="connection.registered"
            ws.send_json({"type":"capability.register","message_id":"cap","connection_id":"conn-1",
                          "payload":registration_payload()})
            assert ws.receive_json()["type"]=="capability.registered"
            ws.send_json({**frame,"message_id":"second","connection_id":"conn-2"})
            assert ws.receive_json()["status"]=="error"
            assert runtime.registry.is_active("conn-1")
        assert runtime.registry.get("conn-1").state.value=="DISCONNECTED"
        assert not catalog.list_implementations("filesystem.read",routable_only=True)
        assert [item.connection_id for item in runtime.registry.lifecycle.list()]==["conn-1"]


@pytest.mark.asyncio
async def test_connection_ack_failure_retires_just_created_binding():
    app, catalog, runtime = make_app()
    class BrokenSocket:
        async def send_json(self, data):
            raise OSError("synthetic ACK failure")
    envelope=RealtimeEnvelope(type="connection.register",message_id="qa-ack",
                               connection_id="qa-ack",payload={"client_id":"desktop-1"})
    with pytest.raises(OSError):
        await events_router._ensure_connection(BrokenSocket(),
            Identity(user_id="user-1",auth_type="jwt"),runtime,envelope)
    assert runtime.registry.get("qa-ack").state.value=="DISCONNECTED"
    assert runtime.registry.get_socket("qa-ack") is None


@pytest.mark.asyncio
async def test_receive_failure_cleans_registered_transport():
    import json

    app, catalog, runtime = make_app()
    container = app.dependency_overrides[get_container]()
    class BrokenReceiver:
        client = SimpleNamespace(host="qa")
        def __init__(self):
            self.frames = iter([
                {"type":"connection.register","message_id":"connect",
                 "connection_id":"conn-1","session_id":"session-1",
                 "payload":{"client_id":"desktop-1"}},
                {"type":"capability.register","message_id":"cap",
                 "connection_id":"conn-1","payload":registration_payload()},
            ])
            self.sent = []
        async def accept(self):
            pass
        async def receive_text(self):
            frame = next(self.frames, None)
            if frame is None:
                raise OSError("synthetic receiver failure")
            return json.dumps(frame)
        async def send_json(self, data):
            self.sent.append(data)
    socket = BrokenReceiver()
    with pytest.raises(OSError, match="synthetic receiver failure"):
        await events_router.websocket_endpoint(socket,
            Identity(user_id="user-1",auth_type="jwt"),container)
    assert [item["type"] for item in socket.sent] == [
        "connection.registered", "capability.registered"]
    assert runtime.registry.get("conn-1").state.value == "DISCONNECTED"
    assert not catalog.list_implementations("filesystem.read",routable_only=True)
    assert socket not in container.eventing_manager.ws_manager.active_connections


def test_websocket_unicode_capability_payload_never_logs_raw_frame(monkeypatch):
    """Personal Windows stdout can use cp1252; raw Tool metadata is private."""
    app, _, _ = make_app()
    raw_frames = []
    original = events_router.logger
    class Cp1252Guard:
        def __getattr__(self, name):
            return getattr(original, name)
        def info(self, event, *args, **kwargs):
            if "data" in kwargs:
                payload = str(kwargs["data"])
                raw_frames.append(payload)
                payload.encode("cp1252")  # RED: Unicode capability description.
            return original.info(event, *args, **kwargs)
    monkeypatch.setattr(events_router, "logger", Cp1252Guard())
    registration = registration_payload()
    registration["capabilities"][0]["definition"]["description"] = (
        "Đọc tập tin riêng tư 🔒"
    )
    with TestClient(app) as client:
        with client.websocket_connect("/v1/events/ws?args={}&kwargs={}") as ws:
            ws.send_json({
                "type": "connection.register", "message_id": "conn-unicode",
                "connection_id": "conn-1", "session_id": "session-1",
                "payload": {"client_id": "desktop-1"},
            })
            assert ws.receive_json()["type"] == "connection.registered"
            ws.send_json({
                "type": "capability.register", "message_id": "cap-unicode",
                "connection_id": "conn-1", "session_id": "session-1",
                "payload": registration,
            })
            assert ws.receive_json()["type"] == "capability.registered"
    assert raw_frames == [], "WebSocket envelopes must never be logged verbatim"


@pytest.mark.asyncio
async def test_r7_ticket_replay_unicode_storage_failure_does_not_break_client_ack(monkeypatch):
    from unittest.mock import AsyncMock
    original = events_router.logger
    warnings = []
    class Cp1252LogGuard:
        def __getattr__(self, name):
            return getattr(original, name)
        def warning(self, message, **kwargs):
            (str(message) + str(kwargs)).encode("cp1252")
            warnings.append((message, kwargs))
        def exception(self, message, **kwargs):
            raise AssertionError("Untrusted SQL exception must not reach console traceback")
    monkeypatch.setattr(events_router, "logger", Cp1252LogGuard())
    ws = SimpleNamespace(send_json=AsyncMock())
    loader = AsyncMock(side_effect=RuntimeError("Bảng riêng tư bị thiếu 🔒"))
    container = SimpleNamespace(
        agent_durable_store=SimpleNamespace(load_pending_resume_tickets=loader),
    )
    await events_router._publish_waiting_tickets(
        ws, Identity(user_id="user-1", auth_type="jwt"),
        container, connection_id="conn-1", client_id="desktop-1",
    )
    ws.send_json.assert_not_awaited()
    assert len(warnings) == 1
    assert warnings[0][1] == {"failure_type": "RuntimeError"}
