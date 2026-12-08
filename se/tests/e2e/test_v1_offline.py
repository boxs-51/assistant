from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.tool_risk import TOOL_RISK_WARNING_EVENT
from se.src.infrastructure.config.schemas import ConfigSchema, ProviderSettings, ProviderConfig, CircuitBreakerSettings
from se.src.provider.mock import MockProvider
from se.src.provider.exceptions import NoAvailableProviderError
from se.src.provider.policies.routing_policy import RoutingPolicy
from se.src.provider.executor import ProviderExecutor
from se.src.provider.handlers.chat_handler import ChatExecutionHandler
from se.src.provider.handlers.embedding_handler import EmbeddingExecutionHandler
from se.src.provider.handlers.model_handler import ModelOperationHandler
from se.src.provider.handlers.file_handler import FileOperationHandler
from se.src.circuit_breaker import CircuitBreakerManager
from se.src.transport.gateway.api.v1 import (
    admin,
    agent_router,
    auth_router,
    capability_router,
    chat_router,
    embeddings_router,
    events_router,
    files_router,
    health_router,
    models_router,
    multi_agent_router,
    tool_router,
)
from se.src.runtimes.connection.runtime import ConnectionRuntime
from se.src.runtimes.capability.registration import ClientCapabilityRegistrationService
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.registry import CapabilityRegistry
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.capability.contracts.definition import (
    CapabilityDefinition,
    CapabilityExecutionMode,
    CapabilityKind,
)
from se.src.infrastructure.storage.repositories.capability_publications import (
    PublicationConflict,
    PublicationPermissionDenied,
    PublicationStaleRevision,
    _canonical_definition,
    _digest,
)
from se.src.runtimes.capability.policy import CapabilityRoutingPolicy
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.src.runtimes.session.runtime import SessionRuntime
from se.src.runtimes.chat import DirectChatRuntime
from se.src.runtimes.agent.adapters.inference import ProviderInferenceAdapter
from se.src.transport.gateway.authentication.dependency import get_current_identity, verify_admin_ip, get_api_key_service
from se.src.transport.gateway.dependencies import get_container, get_auth


class InMemorySkillPublicationAuthority:
    """Production-interface test double; never used by production code."""

    def __init__(self):
        self.records = {}
        self.observer_catalog = None

    @staticmethod
    def _publisher(identity_or_id):
        if isinstance(identity_or_id, str):
            return identity_or_id
        return str(getattr(identity_or_id, "user_id", "") or "")

    async def publish_user_context(self, definition, *, publisher_id):
        publisher_id = self._publisher(publisher_id)
        current = self.records.get(definition.capability_id)
        if current is not None:
            if (
                current["publisher_type"] != "USER"
                or current["publisher_id"] != publisher_id
            ):
                raise PublicationConflict("Capability id belongs to another publisher.")
            if current["state"] == "REVOKED":
                raise PublicationConflict("Revoked publication remains tombstoned.")
            if current["purpose"] != "DIRECT_CONTEXT":
                raise PublicationStaleRevision(
                    "Namespace promotion requires explicit revision CAS."
                )
            if current["definition"] == definition:
                return current
            raise PublicationStaleRevision(
                "Changed Skill content requires explicit expected-revision CAS."
            )
        self.records[definition.capability_id] = {
            "definition": definition,
            "publisher_type": "USER",
            "publisher_id": publisher_id,
            "visibility": "OWNER_ONLY",
            "state": "ACTIVE",
            "purpose": "DIRECT_CONTEXT",
        }
        if self.observer_catalog is not None:
            self.observer_catalog.register_definition(definition, allow_update=True)
        return self.records[definition.capability_id]

    async def reserve_user_namespace(self, definition, *, publisher_id):
        publisher_id = self._publisher(publisher_id)
        if not publisher_id:
            raise PublicationPermissionDenied("Authenticated owner required.")
        digest = _digest(_canonical_definition(definition))
        current = self.records.get(definition.capability_id)
        if current is not None:
            if not (
                current["publisher_type"] == "USER"
                and current["publisher_id"] == publisher_id
                and current["state"] == "ACTIVE"
                and current["purpose"] == "NAMESPACE_RESERVATION"
                and current["kind"] == definition.kind
                and current.get("payload_digest") == digest
            ):
                raise PublicationConflict(
                    "Namespace logical definition conflicts with reserved origin."
                )
            return current
        self.records[definition.capability_id] = {
            "definition": None,
            "publisher_type": "USER",
            "publisher_id": publisher_id,
            "visibility": "NONE",
            "state": "ACTIVE",
            "purpose": "NAMESPACE_RESERVATION",
            "kind": definition.kind,
            "payload_digest": digest,
        }
        return self.records[definition.capability_id]

    async def reserve_user_namespaces(self, definitions, *, publisher_id):
        """Atomic test-double parity with PostgreSQL owner/kind/contract digest."""
        publisher_id = self._publisher(publisher_id)
        if not publisher_id:
            raise PublicationPermissionDenied("Authenticated owner required.")
        batch = list(definitions)
        ids = [definition.capability_id for definition in batch]
        if len(ids) != len(set(ids)):
            raise PublicationConflict("Duplicate namespace ID in batch.")
        digests = {
            definition.capability_id: _digest(_canonical_definition(definition))
            for definition in batch
        }
        for definition in batch:
            current = self.records.get(definition.capability_id)
            if current is not None and not (
                current["publisher_type"] == "USER"
                and current["publisher_id"] == publisher_id
                and current["state"] == "ACTIVE"
                and current["purpose"] == "NAMESPACE_RESERVATION"
                and current["kind"] == definition.kind
                and current.get("payload_digest") == digests[definition.capability_id]
            ):
                raise PublicationConflict(
                    "Namespace logical contract differs from reserved origin."
                )
        for definition in batch:
            if definition.capability_id not in self.records:
                self.records[definition.capability_id] = {
                    "definition": None,
                    "publisher_type": "USER",
                    "publisher_id": publisher_id,
                    "visibility": "NONE",
                    "state": "ACTIVE",
                    "purpose": "NAMESPACE_RESERVATION",
                    "kind": definition.kind,
                    "payload_digest": digests[definition.capability_id],
                }
        return [self.records[identifier] for identifier in ids]

    async def reserve_system_namespace(self, definition, *, publisher_id="assistant-bootstrap"):
        self._reserve_system_sync(definition, publisher_id=publisher_id)
        return self.records[definition.capability_id]

    def _reserve_system_sync(self, definition, *, publisher_id="assistant-bootstrap"):
        current = self.records.get(definition.capability_id)
        if current is not None and (
            current["publisher_type"] != "SYSTEM"
            or current.get("kind", definition.kind) != definition.kind
        ):
            raise PublicationConflict("Capability id belongs to another publisher.")
        if current is None:
            self.records[definition.capability_id] = {
                "definition": None,
                "publisher_type": "SYSTEM",
                "publisher_id": publisher_id,
                "visibility": "NONE",
                "state": "ACTIVE",
                "purpose": "NAMESPACE_RESERVATION",
                "kind": definition.kind,
            }

    async def publish_system_direct_context(
        self, definition, *, publisher_id="assistant-bootstrap"
    ):
        self.publish_system_direct_context_sync(
            definition, publisher_id=publisher_id
        )
        return self.records[definition.capability_id]

    def publish_system_direct_context_sync(
        self, definition, *, publisher_id="assistant-bootstrap"
    ):
        self._reserve_system_sync(definition, publisher_id=publisher_id)
        self.records[definition.capability_id] = {
            "definition": definition,
            "publisher_type": "SYSTEM",
            "publisher_id": publisher_id,
            "visibility": "SERVER_PUBLIC",
            "state": "ACTIVE",
            "purpose": "DIRECT_CONTEXT",
            "kind": definition.kind,
        }

    async def revoke_user_context(self, capability_id, *, publisher_id):
        current = self.records.get(capability_id)
        if (
            current is None
            or current["publisher_type"] != "USER"
            or current["publisher_id"] != publisher_id
        ):
            raise PublicationPermissionDenied("Unknown caller Skill publication.")
        current["state"] = "REVOKED"
        return current

    async def list_visible_definitions(self, identity):
        user_id = str(getattr(identity, "user_id", "") or "")
        result = []
        for current in self.records.values():
            if current["state"] != "ACTIVE" or current["purpose"] != "DIRECT_CONTEXT":
                continue
            if current["visibility"] == "SERVER_PUBLIC" or (
                current["visibility"] == "OWNER_ONLY"
                and current["publisher_id"] == user_id
            ):
                result.append(current["definition"])
        return sorted(result, key=lambda item: item.capability_id)

    async def get_visible_definition(self, capability_id, identity):
        for definition in await self.list_visible_definitions(identity):
            if definition.capability_id == capability_id:
                return definition
        return None


class OfflineObserverCapabilityCatalog(CapabilityCatalog):
    """Nonauthoritative compatibility projection used only by this fixture."""

    def __init__(self, authority):
        super().__init__()
        self._publication_authority = authority

    def register_definition(self, definition, *args, **kwargs):
        registered = super().register_definition(definition, *args, **kwargs)
        metadata = dict(registered.metadata or {})
        if (
            metadata.get("server_managed") is True
            and metadata.get("provenance") == "SERVER_TEST_FIXTURE"
            and str(metadata.get("instruction") or "").strip()
        ):
            self._publication_authority.publish_system_direct_context_sync(
                registered
            )
        return registered


class InlineEventBus:
    def __init__(self):
        self.handlers = {}

    def subscribe(self, name, handler):
        self.handlers.setdefault(name, []).append(handler)

    def unsubscribe(self, name, handler):
        handlers = self.handlers.get(name, [])
        if handler in handlers:
            handlers.remove(handler)

    async def _do_publish(self, event: BaseEvent):
        handlers = list(self.handlers.get(event.event_name, []))
        for handler in handlers:
            result = handler(event)
            if asyncio.iscoroutine(result):
                asyncio.create_task(result)
        return None

    def publish(self, event: BaseEvent):
        try:
            loop = asyncio.get_running_loop()
            return loop.create_task(self._do_publish(event))
        except RuntimeError:
            return None


class FakeWS:
    def __init__(self):
        self.connected = []

    async def connect(self, websocket):
        await websocket.accept()
        self.connected.append(websocket)

    def disconnect(self, websocket):
        if websocket in self.connected:
            self.connected.remove(websocket)

    async def subscribe(self, websocket, event):
        return None

    async def unsubscribe(self, websocket, event):
        return None

    async def shutdown(self):
        self.connected.clear()


class FakeAuthManager:
    async def authenticate(self, websocket):
        return Identity(
            auth_type="jwt",
            user_id="offline-user",
            permissions=["admin:read", "admin:write"],
            scopes={"profile", "email"},
        )


class FakeAuthFacade:
    async def initiate_registration(self, data):
        return {"status": "pending", "email": str(data.email)}

    async def confirm_registration(self, email, otp):
        from se.src.domain.schemas.auth import TokenSchema
        return TokenSchema(access_token="offline", refresh_token="offline-refresh")

    async def login(self, data):
        from se.src.domain.schemas.auth import TokenSchema
        return TokenSchema(access_token="offline", refresh_token="offline-refresh")

    async def refresh_access_token(self, token):
        from se.src.domain.schemas.auth import AccessTokenSchema
        return AccessTokenSchema(access_token="offline")

    async def logout(self, token):
        return None

    async def handle_oauth_callback(self, provider, user):
        from se.src.domain.schemas.auth import TokenSchema
        return TokenSchema(access_token="offline-oauth", refresh_token="offline-refresh")

    async def get_current_user_info(self, identity):
        from se.src.domain.schemas.auth import UserMeSchema
        return UserMeSchema(
            id=identity.user_id or "offline-user",
            email="offline@example.com",
            roles=["member"],
        )


class FakeAPIKeys:
    async def create_api_key(self, data, identity):
        return {
            "id": "mock-key",
            "full_key": "mock-api-key",
            "prefix": "mock",
            "created_at": "1970-01-01T00:00:00Z",
        }

    async def list_api_keys(self, identity):
        return []

    async def revoke_api_key(self, key_id, identity):
        return True


class FakeOAuthClient:
    async def authorize_redirect(self, request, redirect_uri):
        from fastapi.responses import RedirectResponse
        return RedirectResponse(str(redirect_uri))

    async def authorize_access_token(self, request):
        return {"access_token": "offline"}

    async def userinfo(self, token):
        return {"email": "offline@example.com", "sub": "offline-user", "name": "Offline"}

    async def get(self, *args, **kwargs):
        return httpx.Response(200, json=[])


class FakeOAuth:
    _clients = {"mock": object()}

    def create_client(self, provider):
        return FakeOAuthClient()


class FakeCoordinator:
    def __init__(self):
        self.sessions = {}
        self.messages = {}
        self.tasks = {}
        self.executor = None

    async def create_session_async(self, identity, agent_ids):
        sid = f"mock-session-{len(self.sessions)+1}"
        self.sessions[sid] = {
            "session_id": sid,
            "owner_user_id": identity.user_id,
            "agent_ids": list(agent_ids),
            "status": "ACTIVE",
        }
        return self.sessions[sid]

    def add_agent(self, sid, aid, identity):
        self.sessions[sid]["agent_ids"].append(aid)
        return self.sessions[sid]

    def list_messages(self, sid, identity):
        return self.messages.get(sid, [])

    async def send_message_async(self, **kw):
        item = {
            "message_id": f"mock-message-{len(self.messages.get(kw['session_id'], []))+1}",
            **kw,
        }
        self.messages.setdefault(kw["session_id"], []).append(item)
        return item

    async def create_task_async(self, **kw):
        tid = f"mock-task-{len(self.tasks)+1}"
        item = {"task_id": tid, "status": "CREATED", **kw}
        self.tasks[tid] = item
        return item

    def get_task(self, tid, identity):
        return self.tasks[tid]

    def cancel_task(self, tid, identity):
        self.tasks[tid]["status"] = "CANCELLED"
        return self.tasks[tid]

    def close_session(self, sid, identity):
        self.sessions[sid]["status"] = "CLOSED"
        return self.sessions[sid]

    async def execute_task(self, tid, identity, executor):
        return await executor(self.tasks[tid])

    async def start_task(self, tid, identity, executor):
        self.tasks[tid]["status"] = "RUNNING"
        return self.tasks[tid]

    def get_execution(self, eid, identity):
        return {"execution_id": eid, "status": "completed"}


@pytest_asyncio.fixture
async def offline_app():
    app = FastAPI()
    identity = Identity(
        auth_type="jwt",
        user_id="offline-user",
        permissions=["admin:read", "admin:write"],
        scopes={"profile", "email"},
    )

    config = ConfigSchema(
        provider=ProviderSettings(
            priority=["mock"], 
            timeout=5, 
            retry=0,
            config={"mock": ProviderConfig(enabled=True, base_url="http://testserver", options={"seed": "v1-offline"})}
        ),
        circuit_breaker=CircuitBreakerSettings()
    )
    bus = InlineEventBus()
    ws = FakeWS()
    provider = MockProvider(config=ProviderConfig(enabled=True, base_url="http://testserver", options={"seed": "v1-offline"}))
    breakers = CircuitBreakerManager(config=config.circuit_breaker)
    executor = ProviderExecutor(breakers, max_retries=0)
    providers = {"mock": provider}
    routing = RoutingPolicy(providers, config=config.provider)
    handler_kwargs = dict(
        providers=providers,
        routing_policy=routing,
        executor=executor,
        circuit_breaker_manager=breakers,
        timeout=config.provider.timeout,
    )

    app_transport = httpx.ASGITransport(app=app)
    runtime = SimpleNamespace(
        providers=providers,
        routing_policy=routing,
        circuit_breaker_manager=breakers,
        chat_handler=ChatExecutionHandler(**handler_kwargs),
        embedding_handler=EmbeddingExecutionHandler(**handler_kwargs),
        model_handler=ModelOperationHandler(**handler_kwargs),
        file_handler=FileOperationHandler(**handler_kwargs),
        _http_client=httpx.AsyncClient(transport=app_transport, base_url="http://testserver"),
        event_bus=bus,
    )

    async def _handle_chat(event):
        try:
            body = event.payload.get("request_body", {})
            if body.get("config", {}).get("stream"):
                async for chunk in runtime.chat_handler.stream_with_fallback(runtime._http_client, body):
                    bus.publish(BaseEvent(
                        event_name="provider.stream.chunk_emitted",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={"chunk": chunk.model_dump(), "sse": chunk.to_sse()},
                    ))
                bus.publish(BaseEvent(
                    event_name="provider.stream.completed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={},
                ))
            else:
                response = await runtime.chat_handler.execute_with_fallback(runtime._http_client, body)
                bus.publish(BaseEvent(
                    event_name="provider.chat.responded",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={"response": response.model_dump()},
                ))
        except Exception as exc:
            bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={"error": str(exc), "status_code": 503},
            ))

    async def _handle_embeddings(event):
        try:
            result = await runtime.embedding_handler.execute(
                runtime._http_client, event.payload.get("request_body", {})
            )
            bus.publish(BaseEvent(
                event_name="provider.embeddings.responded",
                session_id=event.session_id,
                payload={"response": result},
            ))
        except Exception as exc:
            bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                payload={"error": str(exc), "status_code": 503},
            ))

    async def _handle_models(event):
        try:
            result = await runtime.model_handler.execute(
                event.payload.get("provider_name"),
                event.payload.get("model_id"),
                runtime._http_client,
            )
            bus.publish(BaseEvent(
                event_name="provider.model.responded",
                session_id=event.session_id,
                payload={"result": result},
            ))
        except KeyError as exc:
            bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                payload={"error": str(exc), "status_code": 404},
            ))

    async def _handle_request_received(event):
        bus.publish(BaseEvent(
            event_name="context.event.built",
            session_id=event.session_id,
            turn_id=event.turn_id,
            payload=event.payload,
        ))

    bus.subscribe("transport.event.request_received", _handle_request_received)

    async def _handle_files(event):
        try:
            result = await runtime.file_handler.execute(
                event.payload, runtime._http_client
            )
            bus.publish(BaseEvent(
                event_name="provider.file.responded",
                session_id=event.session_id,
                payload={"result": result},
            ))
        except KeyError as exc:
            bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                payload={"error": str(exc), "status_code": 404},
            ))
        except Exception as exc:
            bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                payload={"error": str(exc), "status_code": 500},
            ))

    bus.subscribe("provider.chat.execute", _handle_chat)
    bus.subscribe("provider.embeddings.execute", _handle_embeddings)
    bus.subscribe("provider.model.execute", _handle_models)
    bus.subscribe("provider.file.execute", _handle_files)

    agent_store = {}
    tool_store = {}
    agent_registry = SimpleNamespace(
        register=lambda x: agent_store.__setitem__(x.name, x),
        get=lambda x: agent_store.get(x),
        list_all=lambda: list(agent_store.values()),
    )
    tool_registry = SimpleNamespace(
        register=lambda x: tool_store.__setitem__(x.name, x),
        get=lambda x: tool_store.get(x),
        get_all=lambda: list(tool_store.values()),
    )

    publication_authority = InMemorySkillPublicationAuthority()
    catalog = OfflineObserverCapabilityCatalog(publication_authority)
    publication_authority.observer_catalog = catalog
    connection_runtime=ConnectionRuntime()
    connection_runtime.registration_service=ClientCapabilityRegistrationService(catalog, connection_runtime.registry)
    # Offline fixture models a healthy SQL schema for the upgraded /ready
    # contract. Production checks run on an actual isolated SQLite UoW.
    class _OfflineReadinessUow:
        async def __aenter__(self):
            self.session = self
            return self

        async def __aexit__(self, *_):
            return False

        async def execute(self, statement):
            assert "FROM sessions, messages" in str(statement)
            return None

    container = SimpleNamespace(
        config=config,
        uow_factory=lambda: _OfflineReadinessUow(),
        storage=SimpleNamespace(drivers={}, repositories={}, get_cache_driver=lambda: None),
        http_client=runtime._http_client,
        eventing_manager=SimpleNamespace(bus=bus, ws_manager=ws),
        event_bus=bus,
        auth_manager=FakeAuthManager(),
        provider_runtime=runtime,
        circuit_breaker_manager=breakers,
        agent_registry=agent_registry,
        tool_registry=tool_registry,
        multi_agent_coordinator=FakeCoordinator(),
        oauth=FakeOAuth(),
        capability_runtime=CapabilityRuntime(
            registry=CapabilityRegistry(),
            catalog=catalog,
            routing_policy=CapabilityRoutingPolicy(),
            publication_authority=publication_authority,
        ),
        connection_runtime=connection_runtime
    )
    container.inference_port = ProviderInferenceAdapter(
        runtime, runtime._http_client
    )
    assistant_messages = []

    async def persist_message(*, session_id, turn_id, role, content, **_):
        assert session_id and turn_id and role == "assistant"
        assistant_messages.append(content)
        return SimpleNamespace(content=content)

    container.message_service = SimpleNamespace(persist_message=persist_message)
    session_runtime = SessionRuntime()
    await session_runtime.initialize(SimpleNamespace(
        container=container, event_bus=bus, uow_factory=container.uow_factory
    ))
    container.direct_chat_runtime = DirectChatRuntime(
        inference=container.inference_port,
        capability_runtime=container.capability_runtime,
    )
    container.agent_runtime = None
    workflow_runtime = WorkflowRuntime()
    workflow_runtime.container = container
    workflow_runtime.event_bus = bus
    bus.subscribe("context.event.built", workflow_runtime._handle_context_built)
    container.workflow_runtime = workflow_runtime
    container.require = lambda key: getattr(container, key)
    app.state.container = container
    app.state.assistant_messages = assistant_messages

    for router in [
        auth_router.router,
        files_router.router,
        models_router.router,
        chat_router.router,
        embeddings_router.router,
        admin.router,
        agent_router.router,
        tool_router.router,
        capability_router.router,
        events_router.router,
        multi_agent_router.router,
        health_router.router,
    ]:
        app.include_router(router)

    app.dependency_overrides[get_container] = lambda: container
    app.dependency_overrides[get_current_identity] = lambda: identity
    app.dependency_overrides[verify_admin_ip] = lambda: None
    app.dependency_overrides[get_auth] = lambda: FakeAuthFacade()
    app.dependency_overrides[get_api_key_service] = lambda: FakeAPIKeys()

    try:
        yield app
    finally:
        await session_runtime.stop()
        await runtime._http_client.aclose()


@pytest.mark.asyncio
async def test_v1_provider_apis_are_offline(offline_app: FastAPI):
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        chat = await client.post(
            "/v1/chat/completions",
            json={
                "model": "mock-chat",
                "messages": [{"role": "user", "content": "hello"}],
                "config": {"stream": False},
                "metadata": {
                    "routing": {"prefer_provider": "mock"},
                }
            },
        )
        assert chat.status_code == 200, chat.text
        assert chat.json()["metadata"]["provider"] == "mock"

        embeddings = await client.post(
            "/v1/embeddings",
            json={"model": "mock-embedding", "provider": "mock", "input": ["hello"]},
        )
        assert embeddings.status_code == 200, embeddings.text

        models = await client.get("/v1/models/", params={"provider_name": "mock"})
        assert models.status_code == 200, models.text

        detail = await client.get(
            "/v1/models/mock-chat", params={"provider_name": "mock"}
        )
        assert detail.status_code == 200, detail.text

        upload = await client.post(
            "/v1/files/",
            params={"provider_name": "mock", "display_name": "x.txt"},
            files={"file": ("x.txt", b"hello", "text/plain")},
        )
        assert upload.status_code in {200, 201}, upload.text
        file_id = upload.json()["name"]

        metadata = await client.get(
            f"/v1/files/{file_id}",
            params={"provider_name": "mock", "action": "metadata"},
        )
        assert metadata.status_code == 200, metadata.text

        downloaded = await client.get(
            f"/v1/files/{file_id}",
            params={"provider_name": "mock", "action": "download"},
        )
        assert downloaded.status_code == 200
        assert downloaded.content == b"hello"

        deleted = await client.delete(
            f"/v1/files/{file_id}", params={"provider_name": "mock"}
        )
        assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_direct_chat_read_tool_uses_gateway_provider_and_capability_runtime(
    offline_app: FastAPI,
):
    from se.src.domain.schemas.response import GatewayChoice, GatewayResponse
    from se.src.domain.schemas.message import GatewayMessage
    from se.src.domain.schemas.tool import FunctionCall, GatewayToolCall
    from se.src.runtimes.capability.contracts.definition import (
        CapabilityDefinition,
        CapabilityEffect,
    )
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver

    container = offline_app.state.container
    calls = []

    async def read_status(**arguments):
        calls.append(arguments)
        return {"status": "ready"}

    definition = CapabilityDefinition(
        id="status.read",
        name="status.read",
        description="Read status",
        input_schema={"type": "object"},
        effects={CapabilityEffect.READ},
    )
    container.capability_runtime.register_capability(
        PythonCapabilityDriver(definition, read_status)
    )

    provider = container.provider_runtime.providers["mock"]
    original_chat = provider.chat.chat

    async def scripted_chat(**kwargs):
        body = kwargs.get("body") or {}
        messages = body.get("messages") or []
        if any(item.get("role") == "tool" for item in messages):
            message = GatewayMessage(role="assistant", content="status is ready")
        else:
            message = GatewayMessage(
                role="assistant",
                content="",
                tool_calls=[
                    GatewayToolCall(
                        id="call-status",
                        function=FunctionCall(name="status.read", arguments="{}"),
                    )
                ],
            )
        return GatewayResponse(
            id="direct-tool-e2e",
            model=body.get("model") or "mock-chat",
            choices=[GatewayChoice(index=0, message=message, finish_reason="stop")],
            metadata={"provider": "mock"},
        )

    provider.chat.chat = scripted_chat
    try:
        transport = httpx.ASGITransport(app=offline_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": "mock-chat",
                    "agent_enabled": False,
                    "messages": [{"role": "user", "content": "read status"}],
                    "metadata": {"routing": {"prefer_provider": "mock"}},
                },
            )
        assert response.status_code == 200, response.text
        assert response.json()["choices"][0]["message"]["content"] == "status is ready"
        assert offline_app.state.assistant_messages == ["status is ready"]
        assert calls == [{}]
    finally:
        provider.chat.chat = original_chat


@pytest.mark.asyncio
async def test_direct_chat_injects_registered_context_skill_into_provider_request(
    offline_app: FastAPI,
):
    from se.src.domain.schemas.response import GatewayChoice, GatewayResponse
    from se.src.domain.schemas.message import GatewayMessage

    container = offline_app.state.container
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        registered = await client.post(
            "/v1/capabilities/skills",
            json={
                "name": "skill.citations",
                "description": "Citation guidance",
                "instruction": "Cite every factual claim.",
                "execution_mode": "CONTEXT_ONLY",
            },
        )
        assert registered.status_code == 201, registered.text

        provider = container.provider_runtime.providers["mock"]
        original_chat = provider.chat.chat
        captured = []

        async def capture_chat(**kwargs):
            body = kwargs.get("body") or {}
            captured.append(body)
            return GatewayResponse(
                id="context-skill-e2e",
                model=body.get("model") or "mock-chat",
                choices=[
                    GatewayChoice(
                        index=0,
                        message=GatewayMessage(role="assistant", content="done"),
                        finish_reason="stop",
                    )
                ],
                metadata={"provider": "mock"},
            )

        provider.chat.chat = capture_chat
        try:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": "mock-chat",
                    "agent_enabled": False,
                    "messages": [{"role": "user", "content": "answer"}],
                    "metadata": {"routing": {"prefer_provider": "mock"}},
                },
            )
        finally:
            provider.chat.chat = original_chat

    assert response.status_code == 200, response.text
    assert captured
    assert "[CONTEXT SKILLS]" in captured[0]["messages"][0]["content"]
    assert "Cite every factual claim." in captured[0]["messages"][0]["content"]


@pytest.mark.asyncio
async def test_caller_skill_without_durable_authority_fails_closed(
    offline_app: FastAPI,
):
    container = offline_app.state.container
    authority = container.capability_runtime.publication_authority
    container.capability_runtime.publication_authority = None
    try:
        transport = httpx.ASGITransport(app=offline_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            response = await client.post(
                "/v1/capabilities/skills",
                json={
                    "name": "skill.no-authority",
                    "description": "Must fail closed",
                    "instruction": "MUST NEVER ENTER LOCAL AUTHORITY",
                    "execution_mode": "CONTEXT_ONLY",
                },
            )
        assert response.status_code == 503, response.text
        assert not container.capability_runtime.catalog.contains_definition(
            "skill.no-authority"
        )
    finally:
        container.capability_runtime.publication_authority = authority


@pytest.mark.asyncio
async def test_generic_declarative_context_skill_is_owner_direct_only(
    offline_app: FastAPI,
):
    container = offline_app.state.container
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        response = await client.post(
            "/v1/capabilities/",
            json={
                "kind": "SKILL",
                "location": "DECLARATIVE",
                "driver_kind": "DECLARATIVE",
                "owner_type": "USER",
                "owner_id": "offline-user",
                "implementation_id": "observer-only:skill.generic",
                "definition": {
                    "id": "skill.generic",
                    "name": "skill.generic",
                    "description": "Generic context skill",
                    "kind": "SKILL",
                    "execution_kind": "SKILL",
                    "execution_mode": "CONTEXT_ONLY",
                    "source": "HTTP_CALLER",
                    "metadata": {"instruction": "GENERIC OWNER CONTEXT"},
                },
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["implementations"] == []

        bad = await client.post(
            "/v1/capabilities/",
            json={
                "kind": "TOOL",
                "location": "DECLARATIVE",
                "driver_kind": "DECLARATIVE",
                "owner_type": "USER",
                "owner_id": "offline-user",
                "implementation_id": "bad-kind",
                "definition": {
                    "id": "skill.bad-kind",
                    "name": "skill.bad-kind",
                    "description": "Bad mismatch",
                    "kind": "SKILL",
                    "execution_kind": "SKILL",
                    "execution_mode": "CONTEXT_ONLY",
                    "source": "HTTP_CALLER",
                    "metadata": {"instruction": "MUST NOT PUBLISH"},
                },
            },
        )
        assert bad.status_code == 422
    assert "skill.bad-kind" not in container.capability_runtime.publication_authority.records
    assert not container.capability_runtime.catalog.contains_definition("skill.bad-kind")


@pytest.mark.asyncio
async def test_direct_rechecks_skill_after_revoke_between_provider_rounds(
    offline_app: FastAPI,
):
    from se.src.domain.schemas.message import GatewayMessage
    from se.src.domain.schemas.response import GatewayChoice, GatewayResponse
    from se.src.domain.schemas.tool import FunctionCall, GatewayToolCall
    from se.src.runtimes.capability.contracts.definition import (
        CapabilityDefinition,
        CapabilityEffect,
    )
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver

    container = offline_app.state.container
    identity = Identity(auth_type="jwt", user_id="offline-user")
    skill_id = "skill.revoked-between-rounds"
    marker_text = "REVOKE_BEFORE_SECOND_PROVIDER_SEND"

    async def revoke_skill():
        await container.capability_runtime.revoke_caller_context_skill(
            skill_id,
            identity=identity,
        )
        return {"revoked": True}

    tool_definition = CapabilityDefinition(
        id="security.revoke-skill",
        name="security.revoke-skill",
        description="Revoke the test Skill between inference rounds",
        input_schema={"type": "object"},
        effects={CapabilityEffect.READ},
    )
    container.capability_runtime.register_capability(
        PythonCapabilityDriver(tool_definition, revoke_skill)
    )

    provider = container.provider_runtime.providers["mock"]
    original_chat = provider.chat.chat
    captured = []

    async def scripted_chat(**kwargs):
        body = kwargs.get("body") or {}
        captured.append(body)
        if len(captured) == 1:
            message = GatewayMessage(
                role="assistant",
                content="",
                tool_calls=[
                    GatewayToolCall(
                        id="revoke-call",
                        function=FunctionCall(
                            name="security.revoke-skill",
                            arguments="{}",
                        ),
                    )
                ],
            )
        else:
            message = GatewayMessage(role="assistant", content="done")
        return GatewayResponse(
            id=f"revoke-round-{len(captured)}",
            model=body.get("model") or "mock-chat",
            choices=[
                GatewayChoice(
                    index=0,
                    message=message,
                    finish_reason="stop",
                )
            ],
            metadata={"provider": "mock"},
        )

    transport = httpx.ASGITransport(app=offline_app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            registered = await client.post(
                "/v1/capabilities/skills",
                json={
                    "name": skill_id,
                    "description": "Revocation freshness probe",
                    "instruction": marker_text,
                    "execution_mode": "CONTEXT_ONLY",
                },
            )
            assert registered.status_code == 201, registered.text

            provider.chat.chat = scripted_chat
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": "mock-chat",
                    "agent_enabled": False,
                    "messages": [{"role": "user", "content": "run"}],
                    "metadata": {"routing": {"prefer_provider": "mock"}},
                },
            )
    finally:
        provider.chat.chat = original_chat

    assert response.status_code == 200, response.text
    assert len(captured) == 2
    first_system = "\n".join(
        item.get("content", "")
        for item in captured[0]["messages"]
        if item.get("role") == "system"
    )
    second_system = "\n".join(
        item.get("content", "")
        for item in captured[1]["messages"]
        if item.get("role") == "system"
    )
    assert marker_text in first_system
    assert marker_text not in second_system


@pytest.mark.asyncio
async def test_executable_skill_runs_from_capability_api_through_provider_runtime(
    offline_app: FastAPI,
):
    """P1A intentionally keeps caller executable Skills outside the rollout."""
    container = offline_app.state.container
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        registered = await client.post(
            "/v1/capabilities/skills",
            json={
                "name": "skill.review-executable",
                "description": "Review content",
                "instruction": "Review carefully and return a concise result.",
                "execution_mode": "ONE_SHOT",
                "effects": ["READ"],
                "metadata": {"model": "mock-chat"},
            },
        )
    assert registered.status_code == 422, registered.text
    assert not container.capability_runtime.catalog.contains_definition(
        "skill.review-executable"
    )
    assert "skill.review-executable" not in container.capability_runtime.publication_authority.records


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["capability", "chat", "outage-json", "outage-sse"])
async def test_server_agent_capability_runs_agent_tool_loop_via_http(
    offline_app: FastAPI, monkeypatch, route,
):
    from se.src.domain.schemas.message import GatewayMessage
    from se.src.domain.schemas.response import GatewayChoice, GatewayResponse
    from se.src.domain.schemas.tool import FunctionCall, GatewayToolCall
    from se.src.runtimes.agent.adapters.policy import DefaultAgentExecutionPolicy
    from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
    from se.src.runtimes.agent.contracts.context_builder import AgentContextSnapshot
    from se.src.runtimes.agent.contracts.inference import (
        InferenceMessage,
        InferenceToolDefinition,
    )
    from se.src.runtimes.agent.contracts.policy import PolicyDecision
    from se.src.runtimes.agent.runtime import AgentRuntime
    from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver

    container = offline_app.state.container
    tool_calls = []
    warning_turns = []

    async def admit_synthetic_agent(container, identity, agent_id, **kwargs):
        assert identity.user_id == "offline-user"
        assert agent_id == "agent-capability-e2e"

    async def warn_before_tool(invocation, arguments, *, chat_turn_id, task_execution_id=None):
        assert invocation.capability_id == "agent.echo"
        warning_turns.append(chat_turn_id)
        await container.event_bus.publish(BaseEvent(
            event_name=TOOL_RISK_WARNING_EVENT,
            session_id=invocation.session_id,
            turn_id=chat_turn_id,
            payload={"owner_user_id": invocation.owner_user_id, "warning": {
                "object": "tool_risk_warning", "capability_id": "agent.echo",
                "invocation_id": invocation.invocation_id, "attempt": invocation.attempt,
                "sources": ["prompt"],
            }},
        ))

    async def echo(**arguments):
        tool_calls.append(arguments)
        return {"echo": arguments["value"]}

    tool_definition = CapabilityDefinition(
        id="agent.echo",
        name="agent.echo",
        description="Echo for agent",
        input_schema={
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["value"],
        },
    )
    container.capability_runtime.register_capability(
        PythonCapabilityDriver(tool_definition, echo)
    )

    class ContextBuilder:
        async def build(self, context, request):
            if request.prior_messages:
                messages = tuple(
                    InferenceMessage.model_validate(item)
                    for item in request.prior_messages
                )
            else:
                messages = (
                    InferenceMessage(
                        role="system", content=context.agent.instruction
                    ),
                    InferenceMessage(
                        role="user", content=context.input.get("prompt", "")
                    ),
                )
            return AgentContextSnapshot(
                execution_id=context.execution_id,
                iteration=request.iteration,
                messages=messages,
                tools=(
                    InferenceToolDefinition(
                        name="agent.echo",
                        description="Echo for agent",
                        parameters=tool_definition.input_schema,
                    ),
                ),
            )

    class AllowToolPolicy:
        def is_visible(self, *, agent_id, capability_id):
            return capability_id == "agent.echo"

        def authorize(self, *, identity, agent_id, capability_id):
            return PolicyDecision.ALLOW

    execution_policy = DefaultAgentExecutionPolicy()
    tool_port = CapabilityToolExecutionAdapter(
        container.capability_runtime,
        AllowToolPolicy(),
        execution_policy,
    )
    container.agent_runtime = AgentRuntime(
        context_builder=ContextBuilder(),
        inference=container.inference_port,
        tool_execution=tool_port,
        execution_policy=execution_policy,
    )

    provider = container.provider_runtime.providers["mock"]
    original_chat = provider.chat.chat
    inference_calls = []

    async def scripted_chat(**kwargs):
        body = kwargs.get("body") or {}
        inference_calls.append(body)
        if route.startswith("outage-"):
            raise NoAvailableProviderError("SYNTHETIC_UPSTREAM_PRIVATE_DETAIL", status_code=503)
        if any(item.get("role") == "tool" for item in body.get("messages", [])):
            message = GatewayMessage(role="assistant", content="agent done")
        else:
            message = GatewayMessage(
                role="assistant",
                content="",
                tool_calls=[
                    GatewayToolCall(
                        id="agent-call-1",
                        function=FunctionCall(
                            name="agent.echo",
                            arguments='{"value":"from-agent"}',
                        ),
                    )
                ],
            )
        return GatewayResponse(
            id=f"agent-inference-{len(inference_calls)}",
            model=body.get("model") or "mock-chat",
            choices=[GatewayChoice(index=0, message=message, finish_reason="stop")],
            metadata={"provider": "mock"},
        )

    provider.chat.chat = scripted_chat
    try:
        transport = httpx.ASGITransport(app=offline_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            tool = await client.post(
                "/v1/capabilities/tools",
                json={
                    "name": "agent.echo",
                    "description": "Echo for agent",
                    "parameters": tool_definition.input_schema,
                },
            )
            assert tool.status_code == 201, tool.text
            agent = await client.post(
                "/v1/capabilities/agents",
                json={
                    "name": "agent-capability-e2e",
                    "goal": "Execute echo",
                    "instruction": "Use agent.echo, then finish.",
                    "tools": ["agent.echo"],
                },
            )
            assert agent.status_code == 201, agent.text
            assert agent.json()["implementations"][0]["driver_kind"] == "AGENT_RUNTIME"

            if route == "capability":
                executed = await client.post("/v1/capabilities/agent-capability-e2e/execute", json={
                    "invocation_id": "inv-agent-e2e",
                    "session_id": "session-agent-e2e",
                    "arguments": {"prompt": "echo this"},
                    "metadata": {
                        "model": "mock-chat",
                        "routing": {"prefer_provider": "mock"},
                    },
                })
            else:
                monkeypatch.setattr(
                    "se.src.application.personal_agents.authorize_new_agent_execution", admit_synthetic_agent,
                )
                container.personal_agent_durability = True
                container.authorization_service = container.capability_runtime.authorization
                container.capability_runtime.tool_risk_warnings = SimpleNamespace(before_dispatch=warn_before_tool)
                executed = await client.post("/v1/chat/completions", json={
                    "agent_enabled": True, "agent_id": "agent-capability-e2e",
                    "model": "mock-chat", "config": {"stream": route != "outage-json"},
                    "messages": [{"role": "user", "content": "echo this"}],
                    "metadata": {"turn_id": "client-supplied", "routing": {"prefer_provider": "mock"}},
                })
    finally:
        provider.chat.chat = original_chat

    if route.startswith("outage-"):
        assert executed.status_code == (200 if route == "outage-sse" else 503)
        assert "PROVIDER_FALLBACK_EXHAUSTED" in executed.text
        assert "No available provider." in executed.text
        assert "SYNTHETIC_UPSTREAM_PRIVATE_DETAIL" not in executed.text
        assert not tool_calls and not warning_turns
        return

    assert executed.status_code == 200, executed.text
    if route == "capability":
        result = executed.json()
        assert result["invocation_id"] == "inv-agent-e2e"
        assert result["output"]["output"] == "agent done"
    else:
        assert "agent done" in executed.text and "[DONE]" in executed.text
        assert len(warning_turns) == 1
        assert warning_turns[0] and warning_turns[0] != "client-supplied"
        assert executed.text.count('"object": "tool_risk_warning"') == 1
    assert tool_calls == [{"value": "from-agent"}]
    assert len(inference_calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_direct_chat_projects_provider_unavailability_safely(offline_app, stream):
    async def unavailable(**kwargs):
        raise NoAvailableProviderError(
            "SYNTHETIC_UPSTREAM_PRIVATE_DETAIL", provider_name="gemini",
            status_code=503, error_code="UNAVAILABLE",
        )

    offline_app.state.container.direct_chat_runtime = SimpleNamespace(execute=unavailable)
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post("/v1/chat/completions", json={
            "model": "mock-chat", "config": {"stream": stream},
            "messages": [{"role": "user", "content": "hello"}],
        })
    assert response.status_code == (200 if stream else 503)
    assert "PROVIDER_FALLBACK_EXHAUSTED" in response.text
    assert "SYNTHETIC_UPSTREAM_PRIVATE_DETAIL" not in response.text


@pytest.mark.asyncio
async def test_v1_streaming_chat_is_offline(offline_app: FastAPI):
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        async with client.stream(
            "POST",
            "/v1/chat/completions",
            json={
                "model": "mock-chat",
                "messages": [{"role": "user", "content": "one two"}],
                "config": {"stream": True},
                "metadata": {
                    "routing": {"prefer_provider": "mock"},
                }
            },
        ) as response:
            body = await response.aread()
            assert response.status_code == 200, body
            text = body.decode()
            # DIRECT mode performs its bounded inference/tool loop before the
            # transport emits the final correlated SSE chunk.
            assert "mock:one two" in text
            assert "[DONE]" in text
            frames = [json.loads(line[6:]) for line in text.splitlines()
                      if line.startswith("data: ") and line != "data: [DONE]"]
            content_frame = next(frame for frame in frames if frame.get("choices"))
            assert content_frame["metadata"]["provider"] == "mock"
    assert offline_app.state.assistant_messages == ["mock:one two"]


@pytest.mark.asyncio
async def test_v1_auth_api_is_offline(offline_app: FastAPI):
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        assert (await client.post("/v1/auth/register/initiate", json={"email": "offline@example.com", "password": "secret123", "name": "Offline"})).status_code == 200
        assert (await client.post("/v1/auth/register/verify", json={"email": "offline@example.com", "otp": "123456"})).status_code == 200
        assert (await client.post("/v1/auth/login", json={"email": "offline@example.com", "password": "secret123"})).status_code == 200
        assert (await client.post("/v1/auth/refresh", json={"refresh_token": "offline-refresh"})).status_code == 200
        assert (await client.post("/v1/auth/logout", json={"refresh_token": "offline-refresh"})).status_code == 204
        assert (await client.get("/v1/auth/me")).status_code == 200
        assert (await client.post("/v1/auth/api-keys", json={"name": "x"})).status_code == 201
        assert (await client.get("/v1/auth/api-keys")).status_code == 200
        assert (await client.delete("/v1/auth/api-keys/mock-key")).status_code == 204
        assert (await client.post("/v1/auth/oauth/mock", json={"provider": "mock", "provider_user_id": "offline-user", "email": "offline@example.com"})).status_code == 410


@pytest.mark.asyncio
async def test_v1_agent_tool_admin_health_multi_agent(offline_app: FastAPI):
    from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver

    offline_app.state.container.multi_agent_coordinator.executor = lambda task: {"task_id": task["task_id"]}
    offline_app.state.container.capability_runtime.register_capability(
        PythonCapabilityDriver(
            CapabilityDefinition(
                id="offline.tool",
                name="offline.tool",
                description="offline",
            ),
            lambda **kwargs: kwargs,
        )
    )
    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        tool = {"name": "offline.tool", "description": "offline", "parameters": {"type": "object", "properties": {}}}
        assert (await client.post("/v1/tools/", json=tool)).status_code == 201
        agent = {"name": "offline-agent", "goal": "test", "instruction": "test", "tools": ["offline.tool"]}
        assert (await client.post("/v1/agents/", json=agent)).status_code == 201
        session = await client.post("/v1/multi-agent/sessions", json={"agent_ids": []})
        assert session.status_code == 201
        sid = session.json()["session_id"]
        assert (await client.post(f"/v1/multi-agent/sessions/{sid}/agents", json={"agent_id": "offline-agent"})).status_code == 200
        assert (await client.get(f"/v1/multi-agent/sessions/{sid}/messages")).status_code == 200
        assert (await client.post("/v1/multi-agent/messages", json={"session_id": sid, "sender_id": "offline-user", "payload": {"x": 1}})).status_code == 201
        task = await client.post("/v1/multi-agent/tasks", json={"session_id": sid, "assigned_agent_id": "offline-agent", "input": {"prompt": "hi"}})
        assert task.status_code == 201
        tid = task.json()["task_id"]
        assert (await client.get(f"/v1/multi-agent/tasks/{tid}")).status_code == 200
        started = await client.post(f"/v1/multi-agent/tasks/{tid}/start")
        assert started.status_code == 200
        assert started.json()["status"] == "RUNNING"
        assert (await client.post(f"/v1/multi-agent/tasks/{tid}/cancel")).status_code == 200
        assert (await client.post(f"/v1/multi-agent/sessions/{sid}/close")).status_code == 200
        assert (await client.get("/v1/multi-agent/executions/ex1")).status_code == 200
        assert (await client.post("/v1/admin/reload/routing")).status_code == 200
        assert (await client.get("/v1/admin/circuit-breakers/status")).status_code == 200
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/ready")).status_code == 200
        assert (await client.get("/metrics")).status_code == 200
        assert (await client.get("/stats")).status_code == 200


@pytest.mark.asyncio
async def test_v1_capability_control_plane_registers_tool_skill_and_agent(offline_app: FastAPI):
    from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver
    # 1. Pre-register Mock Driver cho Server Tool trong Capability Runtime
    container = getattr(offline_app.state, "container", None)
    if container and container.capability_runtime:
        def_echo = CapabilityDefinition(
            id="cap.echo",
            name="cap.echo",
            description="Server Echo Tool",
            input_schema={"type": "object"},
        )
        driver = PythonCapabilityDriver(def_echo, lambda *args, **kwargs: "echo response")
        container.capability_runtime.register_capability(driver)

    transport = httpx.ASGITransport(app=offline_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # --- REGISTER SERVER TOOL ---
        tool_payload = {
            "name": "cap.echo",
            "description": "Server Echo Tool",
            "parameters": {"type": "object"},
        }
        registered_tool = await client.post("/v1/capabilities/tools", json=tool_payload)
        assert registered_tool.status_code == 201, registered_tool.text
        assert registered_tool.json()["kind"] == "TOOL"

        # --- REGISTER SERVER SKILL ---
        skill_payload = {
            "name": "cap.review",
            "description": "Server Review Skill",
            "instruction": "Review carefully",
        }
        registered_skill = await client.post("/v1/capabilities/skills", json=skill_payload)
        assert registered_skill.status_code == 201, registered_skill.text
        assert registered_skill.json()["kind"] == "SKILL"

        # --- REGISTER SERVER AGENT ---
        agent_payload = {
            "name": "cap-agent",
            "goal": "Echo Goal",
            "instruction": "Use cap.echo",
            "tools": ["cap.echo"],  # Tool cap.echo da duoc dang ky o tren
            "skills": ["cap.review"],
        }
        registered_agent = await client.post("/v1/capabilities/agents", json=agent_payload)
        assert registered_agent.status_code == 422, registered_agent.text

        # P1A keeps caller SQL-only Skill authority out of AGENT/DCS. Agent
        # registration itself remains supported when it does not depend on it.
        agent_payload["name"] = "cap-agent-no-caller-skill"
        agent_payload["skills"] = []
        registered_agent = await client.post("/v1/capabilities/agents", json=agent_payload)
        assert registered_agent.status_code == 201, registered_agent.text
        assert registered_agent.json()["kind"] == "AGENT"

        # --- VERIFY FETCH ---
        fetched = await client.get("/v1/capabilities/cap.echo")
        assert fetched.status_code == 200
        assert fetched.json()["capability_id"] == "cap.echo"

        listed = await client.get("/v1/capabilities/", params={"kind": "SKILL"})
        assert listed.status_code == 200, listed.text
        assert [item["capability_id"] for item in listed.json()] == ["cap.review"]

        executed = await client.post(
            "/v1/capabilities/cap.echo/execute",
            json={"arguments": {}},
        )
        assert executed.status_code == 200, executed.text
        assert executed.json()["output"] == "echo response"

        agents = await client.get("/v1/agents/")
        assert agents.status_code == 200
        assert any(item["name"] == "cap-agent-no-caller-skill" for item in agents.json())

        tools = await client.get("/v1/tools/")
        assert tools.status_code == 200
        assert any(item["name"] == "cap.echo" for item in tools.json())



@pytest.mark.asyncio
@pytest.mark.parametrize("auth_type", ["api_key", "admin_key"])
async def test_api_key_only_identity_fails_closed_for_caller_publication(
    offline_app: FastAPI, auth_type: str,
):
    """API keys without user_id must be rejected with 403, not a 500/SQL write.

    P1A caller ownership is user-scoped. Mapping an API key into the user ID
    namespace would require a separate authenticated principal/ACL contract.
    """
    container = offline_app.state.container
    original_override = offline_app.dependency_overrides[get_current_identity]
    authority = container.capability_runtime.publication_authority
    original_records = set(authority.records)
    blocked_ids = {
        "sec408-key-specialized",
        "sec408-key-generic",
        "sec408-key-tool",
        "sec408-key-agent",
    }
    offline_app.dependency_overrides[get_current_identity] = lambda: Identity(
        auth_type=auth_type, api_key_id="sec408-api-key-only",
        permissions=["admin:read", "admin:write"], scopes={"profile", "email"},
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=offline_app),
            base_url="http://testserver",
        ) as client:
            specialized = await client.post(
                "/v1/capabilities/skills",
                json={
                    "name": "sec408-key-specialized",
                    "description": "must not publish via API key only",
                    "instruction": "MUST_NOT_PUBLISH",
                },
            )
            generic = await client.post(
                "/v1/capabilities/",
                json={
                    "kind": "SKILL",
                    "location": "DECLARATIVE",
                    "driver_kind": "DECLARATIVE",
                    "owner_type": "USER",
                    "implementation_id": "key:skill.generic",
                    "definition": {
                        "id": "sec408-key-generic",
                        "name": "sec408-key-generic",
                        "description": "Denied API-key skill",
                        "kind": "SKILL",
                        "execution_kind": "SKILL",
                        "execution_mode": "CONTEXT_ONLY",
                        "source": "HTTP_CALLER",
                        "metadata": {"instruction": "MUST_NOT_PUBLISH"},
                    },
                },
            )
            tool = await client.post(
                "/v1/capabilities/",
                json={
                    "kind": "TOOL",
                    "location": "DECLARATIVE",
                    "driver_kind": "DECLARATIVE",
                    "owner_type": "USER",
                    "implementation_id": "key:tool.generic",
                    "definition": {
                        "id": "sec408-key-tool",
                        "name": "sec408-key-tool",
                        "description": "Denied API-key tool namespace",
                        "kind": "TOOL",
                    },
                },
            )
            agent = await client.post(
                "/v1/capabilities/agents",
                json={
                    "name": "sec408-key-agent",
                    "goal": "Denied API-key agent namespace",
                    "instruction": "MUST_NOT_REGISTER",
                    "tools": [],
                    "skills": [],
                },
            )
            revoke = await client.delete(
                "/v1/capabilities/skills/sec408-key-specialized"
            )
        for response in (specialized, generic, tool, agent, revoke):
            assert response.status_code == 403, response.text
            assert "User identity is required" in response.text
        assert set(authority.records) == original_records
        assert not any(
            container.capability_runtime.catalog.contains_definition(item)
            for item in blocked_ids
        )
    finally:
        offline_app.dependency_overrides[get_current_identity] = original_override


@pytest.mark.asyncio
async def test_skill_gateway_descriptor_contract_legacy_vs_durable(offline_app: FastAPI):
    """Stage A: legacy GET descriptors differ from SQL-published DIRECT views.

    The offline authority is an interface double. Real PostgreSQL CAS, restart
    and two-OS proof live in test_skill_publication_cross_worker.py.
    """
    from pathlib import Path

    from se.src.runtimes.capability.local_support_loader import LocalSupportLoader
    from se.src.runtimes.capability.policy import CapabilityAccessProfile

    container = offline_app.state.container
    runtime = container.capability_runtime
    loader = LocalSupportLoader(
        SimpleNamespace(
            capability_runtime=runtime,
            authorization_service=runtime.authorization,
        ),
        Path(__file__).resolve().parents[3] / "skills" / "v1",
        Path(__file__).resolve().parents[3] / "agents" / "__p1a_no_agents__",
    )
    builtin_ids = {"skill-command-safety", "skill-web-research"}
    assert builtin_ids.issubset(set(loader.discover()["skills"]))
    for builtin_id in builtin_ids:
        descriptor = runtime.catalog.get_definition(builtin_id)
        assert descriptor.metadata["lazy"] is True
        assert descriptor.metadata["loaded"] is False
        assert not descriptor.metadata.get("instruction")

    authority = runtime.publication_authority
    transport = httpx.ASGITransport(app=offline_app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            # The legacy API exposed manifest descriptors (without bodies).
            runtime.publication_authority = None
            legacy = await client.get(
                "/v1/capabilities/", params={"kind": "SKILL"}
            )
            assert legacy.status_code == 200, legacy.text
            legacy_ids = {
                item["capability_id"] for item in legacy.json()
            }
            assert builtin_ids.issubset(legacy_ids)
            for builtin_id in builtin_ids:
                detail = await client.get(
                    f"/v1/capabilities/{builtin_id}"
                )
                assert detail.status_code == 200, detail.text
                metadata = detail.json()["definition"]["metadata"]
                assert metadata["lazy"] and not metadata["loaded"]
                assert not metadata.get("instruction")

            # With durable authority configured, API list/detail are
            # publication-only; Catalog/AGENT discovery must not be promoted.
            runtime.publication_authority = authority
            durable = await client.get(
                "/v1/capabilities/", params={"kind": "SKILL"}
            )
            assert durable.status_code == 200, durable.text
            assert not builtin_ids.intersection(
                item["capability_id"] for item in durable.json()
            )
            for builtin_id in builtin_ids:
                detail = await client.get(
                    f"/v1/capabilities/{builtin_id}"
                )
                assert detail.status_code == 404, detail.text

            identity = Identity(auth_type="jwt", user_id="offline-user")
            available = await runtime.get_available_capabilities(
                identity, CapabilityAccessProfile.AGENT_POLICY
            )
            assert builtin_ids.issubset(
                item.capability_id for item in available
            )
            assert not builtin_ids.intersection(
                item.capability_id
                for item in await runtime.get_direct_context_skills(identity)
            )
    finally:
        runtime.publication_authority = authority


def test_v1_client_capabilities_websocket_registration(offline_app: FastAPI):
    """Test dang ky Client Capabilities (Tool, Skill, Agent) qua WebSocket flow."""
    with TestClient(offline_app) as client:
        with client.websocket_connect("/v1/events/ws") as ws:
            # 1. Dang ky connection truoc khi thuc hien cac thao tac capability
            ws.send_json({
                "type": "connection.register",
                "message_id": "conn-001",
                "connection_id": "conn-12345",
                "payload": {},
            })
            conn_res = ws.receive_json()
            assert conn_res.get("status") in ("success", "registered", "ok") or conn_res.get("type") == "connection.registered"

            # 2. Subscribe test
            ws.send_json({"action": "subscribe", "event_name": "mock.event"})
            assert ws.receive_json()["status"] == "success"

            # 3. Register Client Tool via WebSocket
            client_tool_registration = {
                "type": "capability.register",
                "message_id": "test-msg-001",
                "connection_id": "conn-12345",
                "payload": {
                    "connection_id": "conn-12345",
                    "client_id": "client-001",
                    "owner_id": "offline-user",
                    "capabilities": [
                        {
                            "definition": {
                                "name": "client.screen_capture",
                                "description": "Client-side screen capture tool",
                                "parameters": {"type": "object"},
                            },
                            "kind": "TOOL",
                            "location": "CLIENT",
                            "driver_kind": "REMOTE_CLIENT",
                            "owner_type": "CLIENT",
                            "implementation_id": "impl-screen-capture-001",
                        }
                    ],
                },
            }
            ws.send_json(client_tool_registration)
            
            response = ws.receive_json()
            assert response.get("type") in ("capability.registered", "connection.registered") or response.get("status") == "success"
