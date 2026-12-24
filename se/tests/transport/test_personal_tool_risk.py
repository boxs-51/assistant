import asyncio
from contextlib import asynccontextmanager
import json
import threading
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from se.src.application.policy.tool_risk import ToolRiskWarningService
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.tool_risk import (
    TOOL_RISK_ATTEMPT_SOURCES, TOOL_RISK_WARNING_EVENT, ToolRiskSettings,
)
from se.src.infrastructure.config.sources.env_loader import EnvLoader
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.agent import (
    AgentExecutionRecord, AgentSessionRecord, AgentTaskRecord,
)
from se.src.infrastructure.storage.models.sql.chat_data.project import Project
from se.src.infrastructure.storage.models.sql.chat_data.session import Message, Session
from se.src.infrastructure.storage.models.sql.user_data.organization import Organization
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.repositories.chat_data.projects import ProjectRepository
from se.src.infrastructure.storage.repositories.chat_data.sessions import SessionRepository
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityEffect, CapabilityIdempotency
from se.src.runtimes.capability.contracts.implementation import (
    CapabilityExecutionLocation, CapabilityImplementation, CapabilityImplementationState, CapabilityOwnerType,
)
from se.src.runtimes.capability.contracts.error import CapabilityError
from se.src.runtimes.capability.contracts.invocation import RemoteOutcomeState
from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver
from se.src.runtimes.capability.drivers.remote_client_driver import RemoteClientDriver
from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
from se.src.runtimes.capability.policy import CapabilityRoutingPolicy
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.connection.multiplexer import RemoteConnectionLost
from se.src.runtimes.connection.registry import ConnectionStateError
from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy
from se.tests.transport.test_p0_02_direct_chat_terminal import ManualStreamBus, StreamRequest, deps


def test_personal_risk_operator_settings_accept_existing_gateway_environment(monkeypatch):
    monkeypatch.setenv("GATEWAY_TOOL_RISK__ENABLED", "true")
    monkeypatch.setenv("GATEWAY_TOOL_RISK__PROMPT_RULES_ENABLED", "false")
    monkeypatch.setenv(
        "GATEWAY_TOOL_RISK__DEFAULT_PROJECT_RULES",
        '[{"capability_id":"file.read","match_arguments":{"file_paths":"notes/report.md"}}]',
    )
    settings = ToolRiskSettings.model_validate(EnvLoader(prefix="GATEWAY_").load()["tool_risk"])
    assert settings.enabled and not settings.prompt_rules_enabled
    rule = settings.default_project_rules[0]
    assert rule.matches("file.read", {"file_paths": ["notes/report.md"]})
    assert not rule.matches("file.read", {"file_paths": "notes/other.md"})
    mcp_rule = ToolRiskSettings.model_validate({
        "default_project_rules": [{"capability_id": "mcp__Tệp thử__read"}],
    }).default_project_rules[0]
    assert mcp_rule.matches("mcp__Tệp thử__read", {})


@pytest_asyncio.fixture
async def uow_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(User(id="owner", email="owner@example.test", password_hash="fixture"))
            await db.flush()
            db.add(Organization(id="org", owner_id="owner", name="Example"))
            await db.flush()
            db.add(Project(id="project", user_id="owner", organization_id="org", name="Project"))
            await db.flush()
            db.add_all([
                Session(id="session", user_id="owner", organization_id="org", project_id="project"),
                Session(id="other-session", user_id="owner", organization_id="org"),
            ])
            await db.flush()
            directive = '@warn {"capability_id":"file.read","match_arguments":{"file_paths":"notes/report.md"}}'
            db.add_all([
                Message(session_id="session", turn_id="t1", role="user", sequence=1,
                        content={"type": "text", "data": directive}),
                Message(session_id="session", turn_id="t2", role="assistant", sequence=2,
                        content={"type": "text", "data": directive}),
                Message(session_id="session", turn_id="t3", role="user", sequence=3,
                        content=[{"type": "text", "text": directive}]),
                Message(session_id="session", turn_id="t4", role="user", sequence=4,
                        content={"type": "text", "data": directive}),
                Message(session_id="session", turn_id="t4", role="assistant", sequence=5,
                        content={"type": "text", "data": "Reading the next file."}),
                Message(session_id="session", turn_id="t4", role="tool", sequence=6,
                        content={"type": "text", "data": "First read complete."}),
                Message(session_id="session", turn_id="t5", role="user", sequence=7,
                        content={"type": "text", "data": "Read a file."}),
                Message(session_id="session", turn_id="t5", role="tool", sequence=8,
                        content={"type": "text", "data": directive}),
            ])

        @asynccontextmanager
        async def open_uow():
            async with sessions() as db:
                yield SimpleNamespace(
                    session=db, sessions=SessionRepository(db), projects=ProjectRepository(db),
                    agents=AgentRepository(db), commit=db.commit, rollback=db.rollback,
                )

        yield open_uow
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def mcp_warning_task(uow_factory):
    capability_id = "mcp__fixture__read"
    argument = "synthetic-report.md"
    prompt = "@warn " + json.dumps({
        "capability_id": capability_id, "match_arguments": {"path": argument},
    })
    async with uow_factory() as uow:
        uow.session.add_all([
            AgentSessionRecord(id="session", owner_user_id="owner"),
            AgentTaskRecord(id="task", session_id="session", created_by="owner",
                            assigned_agent_id="qa", status="RUNNING", input={"prompt": prompt}),
            AgentExecutionRecord(id="execution", task_id="task", session_id="session",
                                 agent_id="qa", correlation_id="qa", state="RUNNING"),
        ])
        await uow.commit()
    return capability_id, argument


@pytest.mark.asyncio
@pytest.mark.parametrize("authority_allowed", [True, False])
async def test_remote_mcp_task_warning_is_committed_before_transport_guard(
    uow_factory, mcp_warning_task, authority_allowed,
):
    capability_id, argument = mcp_warning_task
    invocation_id = "mcp-warning"

    store = SqlCapabilityInvocationStore(uow_factory)
    runtime = CapabilityRuntime(invocation_lifecycle=CapabilityInvocationLifecycle(store))
    runtime.tool_risk_warnings = ToolRiskWarningService(
        ToolRiskSettings.model_validate({
            "project_rules": {"project": [{"capability_id": capability_id}]},
            "session_rules": {"session": [{"capability_id": capability_id}]},
        }), uow_factory, event_bus=None,
    )
    expected_warning = {
        "object": "tool_risk_warning", "capability_id": capability_id,
        "invocation_id": invocation_id, "attempt": 1,
        "sources": ["project", "session", "prompt"],
    }
    observations = []
    effects = []

    async def read_warning():
        async with uow_factory() as uow:
            warnings = await uow.agents.list_owned_task_risk_warnings("task", "owner")
            return [warning.model_dump(mode="json") for warning in warnings]

    async def guard(invocation):
        observations.append(("guard", await read_warning()))
        if not authority_allowed:
            raise PermissionError("synthetic authority denial")

    async def invoke(envelope, *, timeout, before_send):
        # Observe the committed SQL through a fresh store before the transport
        # guard and before the fixture's only simulated effect.
        attempt, = await SqlCapabilityInvocationStore(uow_factory).list_attempts(invocation_id)
        observations.append(("transport", attempt.state.value,
                             attempt.metadata.get(TOOL_RISK_ATTEMPT_SOURCES)))
        await before_send(envelope)
        effects.append(envelope.payload["arguments"])
        return {"value": "fixture"}

    runtime.register_capability(RemoteClientDriver(
        CapabilityDefinition(id=capability_id, name="Read fixture", description="Synthetic MCP read",
                             effects={CapabilityEffect.READ}),
        SimpleNamespace(invoke=invoke), "test-connection",
    ))
    assert await read_warning() == []

    async def execute():
        return await runtime.execute_capability(
            capability_id, {"path": argument}, Identity(user_id="owner", auth_type="jwt"),
            session_id="session", execution_id="execution", caller_agent_execution_id="execution",
            invocation_id=invocation_id, connection_id="test-connection", initial_dispatch_guard=guard,
        )

    if authority_allowed:
        assert (await execute()).success
    else:
        with pytest.raises(CapabilityError) as denied:
            await execute()
        assert denied.value.code == "CAPABILITY_DISPATCH_AUTHORITY_LOST"

    assert observations == [
        ("transport", "RUNNING", expected_warning["sources"]),
        ("guard", [expected_warning]),
    ]
    assert effects == ([{"path": argument}] if authority_allowed else [])
    assert await read_warning() == [expected_warning]
    attempt, = await SqlCapabilityInvocationStore(uow_factory).list_attempts(invocation_id)
    assert attempt.state.value == ("COMPLETED" if authority_allowed else "FAILED")
    assert attempt.metadata[TOOL_RISK_ATTEMPT_SOURCES] == expected_warning["sources"]


@pytest.mark.asyncio
@pytest.mark.parametrize("lost_after_send", [False, True], ids=["before-send", "unknown-outcome"])
async def test_task_warning_persists_per_attempt_across_remote_connection_failure(
    uow_factory, mcp_warning_task, lost_after_send,
):
    capability_id, argument = mcp_warning_task
    invocation_id = "mcp-connection-failure"
    definition = CapabilityDefinition(
        id=capability_id, name=capability_id, description="Synthetic read fixture",
        effects={CapabilityEffect.READ}, idempotency=CapabilityIdempotency.NON_IDEMPOTENT,
    )
    catalog = CapabilityCatalog()
    catalog.register_definition(definition)
    client = CapabilityImplementation.from_definition(
        definition, implementation_id="fixture-client", location=CapabilityExecutionLocation.CLIENT,
        driver_kind="REMOTE_CLIENT", owner_type=CapabilityOwnerType.CLIENT,
        owner_id="owner", connection_id="test-connection",
    )
    server = CapabilityImplementation.from_definition(
        definition, implementation_id="fixture-server", location=CapabilityExecutionLocation.SERVER,
        driver_kind="PYTHON",
    )
    for implementation in (client, server):
        catalog.register_implementation(implementation)
        catalog.transition_implementation(implementation.implementation_id, CapabilityImplementationState.ENABLED)

    store = SqlCapabilityInvocationStore(uow_factory)
    observations = []
    effects = []
    sources = ["project", "session", "prompt"]

    async def warnings():
        async with uow_factory() as uow:
            return await uow.agents.list_owned_task_risk_warnings("task", "owner")

    async def observe(boundary, attempt_number):
        attempts = await SqlCapabilityInvocationStore(uow_factory).list_attempts(invocation_id)
        current, = [attempt for attempt in attempts if attempt.attempt_number == attempt_number]
        assert current.state.value == "RUNNING"
        assert current.metadata[TOOL_RISK_ATTEMPT_SOURCES] == sources
        assert [(warning.attempt, warning.sources) for warning in await warnings()] == [
            (number, sources) for number in range(1, attempt_number + 1)
        ]
        observations.append(boundary)

    async def guard(invocation):
        await observe("guard", invocation.attempt)

    async def invoke(envelope, *, timeout, before_send):
        await observe("remote", 1)
        if not lost_after_send:
            raise ConnectionStateError("Synthetic connection unavailable before send")
        await before_send(envelope)
        effects.append("remote")
        raise RemoteConnectionLost("test-connection", envelope.invocation_id)

    async def fallback(**arguments):
        await observe("fallback", 2)
        assert arguments == {"path": argument}
        effects.append("fallback")
        return "fixture"

    runtime = CapabilityRuntime(
        catalog=catalog,
        routing_policy=CapabilityRoutingPolicy(
            connection_availability=SimpleNamespace(is_active=lambda _: True),
        ),
        realtime=SimpleNamespace(invoke=invoke),
        invocation_lifecycle=CapabilityInvocationLifecycle(store),
    )
    runtime.driver_registry.bind(server.implementation_id, PythonCapabilityDriver(definition, fallback))
    runtime.tool_risk_warnings = ToolRiskWarningService(
        ToolRiskSettings.model_validate({
            "project_rules": {"project": [{"capability_id": capability_id}]},
            "session_rules": {"session": [{"capability_id": capability_id}]},
        }), uow_factory, event_bus=None,
    )

    async def execute():
        return await runtime.execute_capability(
            capability_id, {"path": argument}, Identity(user_id="owner", auth_type="jwt"),
            session_id="session", execution_id="execution", caller_agent_execution_id="execution",
            invocation_id=invocation_id, connection_id="test-connection", initial_dispatch_guard=guard,
            metadata={"max_attempts": 2},
        )

    assert await warnings() == []
    if lost_after_send:
        with pytest.raises(CapabilityError) as raised:
            await execute()
        assert raised.value.code == "REMOTE_OUTCOME_UNKNOWN" and not raised.value.retryable
        assert observations == ["remote", "guard"]
        assert effects == ["remote"]
        expected_states = ["FAILED"]
    else:
        result = await execute()
        assert result.success and result.output == "fixture"
        assert observations == ["remote", "guard", "fallback"]
        assert effects == ["fallback"]
        expected_states = ["FAILED", "COMPLETED"]

    attempts = await store.list_attempts(invocation_id)
    assert [attempt.state.value for attempt in attempts] == expected_states
    assert [(warning.attempt, warning.sources) for warning in await warnings()] == [
        (number, sources) for number in range(1, len(expected_states) + 1)
    ]
    persisted = await store.get(invocation_id)
    assert persisted.state.value == ("WAITING" if lost_after_send else "COMPLETED")
    assert persisted.remote_outcome_state is (
        RemoteOutcomeState.OUTCOME_UNKNOWN if lost_after_send else RemoteOutcomeState.NOT_DISPATCHED
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["approve", "deny", "cancel"])
async def test_task_warning_precedes_real_websocket_hitl(uow_factory, mcp_warning_task, decision):
    from cl.src.core.capability_dispatcher import CapabilityDispatcher
    from cl.src.core.capability_runtime import CapabilityRuntime as ClientCapabilities
    from cl.src.core.realtime_client import GatewayRealtimeClient
    from cl.src.hitl.hitl_manager import HITLManager
    from se.src.transport.gateway.authentication.dependency import get_websocket_identity
    from se.tests.e2e.test_phase6_10_true_websocket_agent_client_loop import (
        _build_gateway_app, _start_uvicorn, _stop_uvicorn,
    )

    capability_id, argument = mcp_warning_task
    invocation_id = "mcp-warning-real-ws"
    connection_id = "qa-risk-ws"
    identity = Identity(user_id="owner", session_id="session", auth_type="jwt")
    app, catalog, connections, _ = _build_gateway_app()
    app.dependency_overrides[get_websocket_identity] = lambda: identity
    store = SqlCapabilityInvocationStore(uow_factory)
    runtime = CapabilityRuntime(
        catalog=catalog,
        routing_policy=CapabilityRoutingPolicy(connection_availability=connections.registry),
        connection_registry=connections.registry, realtime=connections.realtime,
        invocation_lifecycle=CapabilityInvocationLifecycle(store),
    )
    runtime.tool_risk_warnings = ToolRiskWarningService(
        ToolRiskSettings.model_validate({
            "project_rules": {"project": [{"capability_id": capability_id}]},
            "session_rules": {"session": [{"capability_id": capability_id}]},
        }), uow_factory, event_bus=None,
    )
    expected_sources = ["project", "session", "prompt"]
    approvals, effects, received, guards = [], [], [], []
    waiting, release = threading.Event(), threading.Event()
    cancel_received = threading.Event()
    late_cancel_received = asyncio.Event()
    late_cancel_results = []
    handle_inbound = connections.realtime.handle_inbound

    async def observe_inbound(identifier, envelope):
        result = await handle_inbound(identifier, envelope)
        if envelope.type == "capability.cancelled" and envelope.invocation_id == invocation_id:
            late_cancel_results.append(result)
            late_cancel_received.set()
        return result

    connections.realtime.handle_inbound = observe_inbound

    async def assert_warning():
        attempt, = await SqlCapabilityInvocationStore(uow_factory).list_attempts(invocation_id)
        assert attempt.metadata[TOOL_RISK_ATTEMPT_SOURCES] == expected_sources
        async with uow_factory() as uow:
            warning, = await uow.agents.list_owned_task_risk_warnings("task", "owner")
        assert (warning.capability_id, warning.invocation_id, warning.attempt, warning.sources) == (
            capability_id, invocation_id, 1, expected_sources,
        )
        return attempt

    async def guard(invocation):
        assert (await assert_warning()).state.value == "RUNNING"
        guards.append(invocation.invocation_id)

    def approve(payload):
        approvals.append(dict(payload))
        waiting.set()
        return release.wait(timeout=10) and decision != "deny"

    def read_fixture(path, **kwargs):
        effects.append(path)
        return {"value": "fixture"}

    registry = SimpleNamespace(tools={capability_id: {
        "func": read_fixture,
        "metadata": {
            "name": capability_id, "description": "Synthetic MCP read fixture",
            "base_risk": "HIGH", "idempotency": "NON_IDEMPOTENT", "effects": ["READ"],
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}},
                           "required": ["path"]},
        },
    }})
    hitl = HITLManager()
    hitl.set_approval_callback(approve)
    server, server_task, port = await _start_uvicorn(app)
    dispatcher = realtime = execution = None
    try:
        dispatcher = CapabilityDispatcher(registry, None, hitl=hitl)

        def on_message(envelope):
            if envelope.get("type") == "capability.invoke":
                received.append(envelope.get("invocation_id"))
            client.handle_message(envelope)
            if envelope.get("type") == "capability.cancel" and envelope.get("invocation_id") == invocation_id:
                cancel_received.set()

        realtime = GatewayRealtimeClient(
            f"http://127.0.0.1:{port}", {"Authorization": "Bearer qa-fixture"},
            connection_id=connection_id, session_id="session", client_id="qa-risk-client",
            heartbeat_interval=60.0, on_message=on_message,
        )
        dispatcher.realtime = realtime
        client = ClientCapabilities(registry, realtime, client_id="qa-risk-client",
                                    owner_id="owner", dispatcher=dispatcher)
        assert (await asyncio.to_thread(realtime.connect, wait_timeout=5.0))["type"] == "connection.registered"
        assert (await asyncio.to_thread(client.register, timeout=5.0))["type"] == "capability.registered"
        async with uow_factory() as uow:
            assert await uow.agents.list_owned_task_risk_warnings("task", "owner") == []
        execution = asyncio.create_task(runtime.execute_capability(
            capability_id, {"path": argument}, identity, session_id="session", execution_id="execution",
            caller_agent_execution_id="execution", invocation_id=invocation_id,
            connection_id=connection_id, initial_dispatch_guard=guard, timeout_seconds=15,
        ))
        assert await asyncio.to_thread(waiting.wait, 5.0), "Client HITL callback was not reached"
        assert guards == received == [invocation_id]
        assert len(approvals) == 1 and approvals[0]["name"] == capability_id
        assert approvals[0]["risk_level"] == "HIGH" and argument in approvals[0]["args"]
        assert effects == [] and not execution.done()
        assert (await assert_warning()).state.value == "RUNNING"
        if decision == "cancel":
            execution.cancel()
            with pytest.raises(CapabilityError) as cancelled:
                await asyncio.wait_for(execution, timeout=5.0)
            assert cancelled.value.code == "CAPABILITY_CANCELLED" and not cancelled.value.retryable
            assert await asyncio.to_thread(cancel_received.wait, 5.0)
            assert effects == []
            assert (await assert_warning()).state.value == "CANCELLED"
            # A positive decision deliberately arrives after the cancellation.
            release.set()
            await asyncio.wait_for(late_cancel_received.wait(), timeout=5.0)
            assert late_cancel_results == [False]
            expected_state = "CANCELLED"
        elif decision == "approve":
            release.set()
            result = await asyncio.wait_for(execution, timeout=5.0)
            assert result.success and result.output == {"value": "fixture"}
            expected_state = "COMPLETED"
        else:
            release.set()
            with pytest.raises(CapabilityError) as denied:
                await asyncio.wait_for(execution, timeout=5.0)
            assert denied.value.code == "HITL_DENIED" and not denied.value.retryable
            expected_state = "FAILED"
        assert effects == ([argument] if decision == "approve" else [])
        assert guards == received == [invocation_id] and len(approvals) == 1
        assert (await assert_warning()).state.value == expected_state
        persisted = await store.get(invocation_id)
        assert persisted.state.value == expected_state
        if decision == "cancel":
            assert persisted.remote_outcome_state is RemoteOutcomeState.OUTCOME_UNKNOWN
        assert await connections.realtime.multiplexer.pending_count() == 0
    finally:
        release.set()
        try:
            if execution is not None:
                if not execution.done():
                    execution.cancel()
                await asyncio.gather(execution, return_exceptions=True)
            if realtime is not None:
                await asyncio.to_thread(realtime.close)
        finally:
            try:
                if dispatcher is not None:
                    dispatcher.shutdown()
            finally:
                await _stop_uvicorn(server, server_task)


@pytest.mark.asyncio
async def test_read_only_driver_warns_before_dispatch_with_the_persisted_project_and_prompt(uow_factory):
    observations = []

    class Bus:
        async def publish(self, event):
            observations.append(event)

    runtime = CapabilityRuntime()
    runtime.tool_risk_warnings = ToolRiskWarningService(
        ToolRiskSettings.model_validate({
            "project_rules": {"project": [{"capability_id": "file.read"}]},
            "session_rules": {"session": [{"capability_id": "file.read"}]},
        }),
        uow_factory,
        Bus(),
    )
    runtime.register_capability(PythonCapabilityDriver(
        CapabilityDefinition(
            id="file.read", name="Read files", description="Test read tool",
            effects={CapabilityEffect.READ},
        ),
        lambda **_: observations.append("driver") or {"result": "fixture"},
    ))

    async def call(session, turn):
        return await runtime.execute_capability(
            "file.read", {"file_paths": ["notes/general.md", "notes/report.md"]},
            Identity(user_id="owner", auth_type="jwt"),
            session_id=session, turn_id=turn, metadata={"project_id": "unrelated"},
        )

    for turn, sources in (
        ("t1", ["project", "session", "prompt"]),
        ("t2", ["project", "session"]),
        ("t3", ["project", "session", "prompt"]),
        ("t4", ["project", "session", "prompt"]),
        ("t5", ["project", "session"]),
        ("different-turn", ["project", "session"]),
    ):
        observations.clear()
        result = await call("session", turn)
        warning, dispatch = observations
        assert result.success and dispatch == "driver"
        assert warning.event_name == TOOL_RISK_WARNING_EVENT and warning.turn_id == turn
        assert warning.payload["warning"]["sources"] == sources
        assert "notes/report.md" not in str(warning.payload)

    observations.clear()
    assert (await call("other-session", "t1")).success
    assert observations == ["driver"]

    observations.clear()
    assert (await runtime.execute_capability(
        "file.read", {"file_paths": ["notes/report.md"]},
        Identity(user_id="owner", auth_type="jwt"),
        session_id="session", metadata={"turn_id": "t1"},
    )).success
    assert observations == ["driver"]


@pytest.mark.asyncio
async def test_guarded_read_warns_before_checking_authority_and_calling_driver(uow_factory):
    observations = []

    class Bus:
        async def publish(self, event):
            assert event.payload["warning"]["sources"] == ["project", "session", "prompt"]
            observations.append("warning")

    runtime = CapabilityRuntime()
    runtime.tool_risk_warnings = ToolRiskWarningService(
        ToolRiskSettings.model_validate({
            "project_rules": {"project": [{"capability_id": "file.read"}]},
            "session_rules": {"session": [{"capability_id": "file.read"}]},
        }),
        uow_factory,
        Bus(),
    )
    runtime.register_capability(PythonCapabilityDriver(
        CapabilityDefinition(id="file.read", name="Read files", description="Fixture",
                             effects={CapabilityEffect.READ}),
        lambda **_: observations.append("driver") or {"result": "fixture"},
    ))

    async def call(invocation_id, guard):
        return await runtime.execute_capability(
            "file.read", {"file_paths": ["notes/report.md"]},
            Identity(user_id="owner", auth_type="jwt"), session_id="session", turn_id="t1",
            invocation_id=invocation_id, initial_dispatch_guard=guard,
        )

    async def allow(invocation):
        assert invocation.capability_id == "file.read" and invocation.invocation_id == "allowed"
        observations.append("guard")

    assert (await call("allowed", allow)).success
    assert observations == ["warning", "guard", "driver"]
    observations.clear()

    async def expired(invocation):
        assert invocation.invocation_id == "expired"
        observations.append("guard")
        raise PermissionError("synthetic lease diagnostic")

    with pytest.raises(CapabilityError) as raised:
        await call("expired", expired)
    assert raised.value.code == "CAPABILITY_DISPATCH_AUTHORITY_LOST"
    assert "synthetic lease diagnostic" not in str(raised.value)
    assert observations == ["warning", "guard"]
    invocation = await runtime.invocation_lifecycle.store.get("expired")
    assert invocation.state.value == "FAILED"


@pytest.mark.asyncio
async def test_guarded_read_rejects_arguments_that_changed_before_dispatch():
    runtime = CapabilityRuntime()
    reads = []
    arguments = {"name": "first fixture"}

    class Risk:
        async def before_dispatch(self, *args, **kwargs):
            arguments["name"] = "new fixture"

    runtime.tool_risk_warnings = Risk()
    runtime.register_capability(PythonCapabilityDriver(
        CapabilityDefinition(id="synthetic.read", name="Read", description="Fixture",
                             effects={CapabilityEffect.READ}),
        lambda *, name: reads.append(name),
    ))

    async def checked(invocation):
        assert invocation.arguments == {"name": "first fixture"}

    with pytest.raises(CapabilityError) as denied:
        await runtime.execute_capability(
            "synthetic.read", arguments, Identity(user_id="owner", auth_type="jwt"),
            initial_dispatch_guard=checked,
        )
    assert denied.value.code == "CAPABILITY_DISPATCH_AUTHORITY_LOST"
    assert reads == []


@pytest.mark.asyncio
async def test_tool_risk_lookup_failure_stops_the_driver_with_a_public_safe_error():
    class Unavailable:
        async def before_dispatch(self, invocation, arguments, *, chat_turn_id, task_execution_id=None):
            raise RuntimeError("internal database detail")

    runtime = CapabilityRuntime()
    runtime.tool_risk_warnings = Unavailable()

    def unexpected_dispatch():
        pytest.fail("operation started before risk lookup completed")

    runtime.register_capability(PythonCapabilityDriver(
        CapabilityDefinition(
            id="probe.read", name="Read probe", description="Test read tool",
            effects={CapabilityEffect.READ},
        ),
        unexpected_dispatch,
    ))
    with pytest.raises(CapabilityError) as error:
        await runtime.execute_capability("probe.read", {}, Identity(user_id="owner", auth_type="jwt"))
    assert error.value.code == "TOOL_RISK_CHECK_UNAVAILABLE"
    assert "internal database detail" not in error.value.message


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["timeout", "cancel"])
async def test_interrupted_risk_lookup_keeps_a_remote_read_not_dispatched(interruption):
    entered = asyncio.Event()
    cancelled = asyncio.Event()
    release = asyncio.Event()
    sends = []

    async def before_dispatch(invocation, arguments, *, chat_turn_id, task_execution_id=None):
        entered.set()
        try:
            await release.wait()
        finally:
            cancelled.set()

    async def invoke(*args, **kwargs):
        sends.append(args)
        return {"value": "fixture"}

    runtime = CapabilityRuntime()
    runtime.tool_risk_warnings = SimpleNamespace(before_dispatch=before_dispatch)
    runtime.register_capability(RemoteClientDriver(
        CapabilityDefinition(
            id="remote.read", name="Remote read", description="Synthetic read tool",
            effects={CapabilityEffect.READ},
        ),
        SimpleNamespace(invoke=invoke),
        "test-connection",
    ))
    cancellation = asyncio.Event()
    task = asyncio.create_task(runtime.execute_capability(
        "remote.read", {}, Identity(user_id="owner", auth_type="jwt"),
        invocation_id="warning-interrupted", connection_id="test-connection",
        timeout_seconds=0.5 if interruption == "timeout" else 10,
        cancellation_event=cancellation,
    ))
    try:
        await asyncio.wait_for(entered.wait(), timeout=3)
        if interruption == "cancel":
            cancellation.set()
        done, _ = await asyncio.wait({task}, timeout=3)
        assert task in done, "risk lookup ignored invocation cancellation"
        with pytest.raises(CapabilityError) as error:
            task.result()
        assert cancelled.is_set()
        assert not sends
        stored = await runtime.invocation_lifecycle.store.get("warning-interrupted")
        assert stored.remote_outcome_state is RemoteOutcomeState.NOT_DISPATCHED
        if interruption == "timeout":
            assert error.value.code == "CAPABILITY_TIMEOUT" and error.value.retryable
        else:
            assert error.value.code == "CAPABILITY_CANCELLED"
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_personal_sse_warns_only_for_the_matching_owner_and_turn():
    bus = ManualStreamBus()
    kwargs = deps(bus)
    kwargs["identity"] = Identity(user_id="owner", auth_type="jwt")
    kwargs["container"].personal_agent_durability = True
    response = await chat_completions_proxy(StreamRequest(), **kwargs)
    stream = response.body_iterator
    assert await anext(stream) == ": ping\n\n"
    first = asyncio.create_task(anext(stream))
    try:
        for _ in range(40):
            if bus.ingress:
                break
            await asyncio.sleep(0)
        request = bus.ingress[0]
        warning = {
            "object": "tool_risk_warning", "capability_id": "file.read",
            "invocation_id": "invocation", "attempt": 1, "sources": ["project"],
        }
        for owner, turn in (
            ("foreign", request.turn_id), ("owner", "foreign-turn"), ("owner", request.turn_id),
        ):
            await bus.emit(
                TOOL_RISK_WARNING_EVENT, session_id=request.session_id, turn_id=turn,
                payload={"owner_user_id": owner, "warning": {**warning, "invocation_id": f"{owner}/{turn}"}},
            )
        frame = json.loads((await asyncio.wait_for(first, 2))[6:])
        assert frame["invocation_id"] == f"owner/{request.turn_id}"
        assert frame["sources"] == ["project"]

        await bus.emit("chat.output.committed", session_id=request.session_id, turn_id=request.turn_id, payload={})
        assert await asyncio.wait_for(anext(stream), 2) == "data: [DONE]\n\n"
    finally:
        if not first.done():
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
        await stream.aclose()
    assert not bus.handlers[TOOL_RISK_WARNING_EVENT]
