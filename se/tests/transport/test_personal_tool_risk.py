import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from se.src.application.policy.tool_risk import ToolRiskWarningService
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.tool_risk import TOOL_RISK_WARNING_EVENT, ToolRiskSettings
from se.src.infrastructure.config.sources.env_loader import EnvLoader
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.chat_data.project import Project
from se.src.infrastructure.storage.models.sql.chat_data.session import Message, Session
from se.src.infrastructure.storage.models.sql.user_data.organization import Organization
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.repositories.chat_data.projects import ProjectRepository
from se.src.infrastructure.storage.repositories.chat_data.sessions import SessionRepository
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityEffect
from se.src.runtimes.capability.contracts.error import CapabilityError
from se.src.runtimes.capability.contracts.invocation import RemoteOutcomeState
from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver
from se.src.runtimes.capability.drivers.remote_client_driver import RemoteClientDriver
from se.src.runtimes.capability.runtime import CapabilityRuntime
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
            ])

        @asynccontextmanager
        async def open_uow():
            async with sessions() as db:
                yield SimpleNamespace(
                    session=db, sessions=SessionRepository(db), projects=ProjectRepository(db),
                )

        yield open_uow
    finally:
        await engine.dispose()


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
