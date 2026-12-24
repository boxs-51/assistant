"""Renewable Task ToolCall accounting on an isolated database, with no tool effects."""
import asyncio
from contextlib import AsyncExitStack
from datetime import datetime, timedelta

import pytest
import pytest_asyncio

from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401 - register SQL relationships
from se.src.infrastructure.storage.repositories import agent as agent_repository
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_owned_runtime_handoff import activate, graph


@pytest_asyncio.fixture
async def remote_read_tool(tmp_path):
    from cl.src.core.client_invocation_ledger import ClientInvocationLedger
    from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
    from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
        CAPABILITY_ID,
        _build_gateway_app,
        _client_registry,
        _close_generation,
        _connect_client,
        _server_runtime,
        _start_uvicorn,
        _stop_uvicorn,
    )

    async with AsyncExitStack() as cleanup:
        async def start(owner_id, calls, approvals, approval_check, invocation_store, execution_mode):
            app, catalog, connections = _build_gateway_app(websocket_user_id=owner_id)
            server, server_task, port = await _start_uvicorn(app)
            cleanup.push_async_callback(_stop_uvicorn, server, server_task)

            def read(value, **kwargs):
                calls.append(value)
                return "synthetic result"

            registry = _client_registry(read, idempotency=CapabilityIdempotency.IDEMPOTENT)
            registry.tools[CAPABILITY_ID]["metadata"].update(
                base_risk="HIGH", effects=["READ"], execution_mode=execution_mode.value,
            )
            connection_id = "personal-fixture-remote-tool"
            client = await _connect_client(
                port=port, registry=registry, ledger=ClientInvocationLedger(tmp_path / "remote-client.sqlite3"),
                connection_id=connection_id, principal_id=owner_id,
            )
            cleanup.push_async_callback(_close_generation, client, shutdown_dispatcher=True)
            loop = asyncio.get_running_loop()

            def approve(_request):
                approvals.append(True)
                if approval_check is not None:
                    asyncio.run_coroutine_threadsafe(approval_check(), loop).result(timeout=10)
                return True

            client.dispatcher.local_executor.hitl.set_approval_callback(approve)
            capability, _ = _server_runtime(catalog, connections, store=invocation_store)
            return capability, CAPABILITY_ID, connection_id

        yield start


async def prepare_tool_batch(graph):
    service, store, context, activation = await activate(graph)
    fence = activation.renewable_lease.projection_fence(context.execution_id)
    iteration_id = f"{context.execution_id}:iteration:1"
    batch = [
        {"execution_id": context.execution_id, "tool_call_id": tool_id,
         "capability_id": "synthetic.read", "arguments": {"resource": resource}}
        for tool_id, resource in (("read-one", "fixture A"), ("read-two", "fixture B"))
    ]
    await store.save_iteration({
        "id": iteration_id, "execution_id": context.execution_id, "iteration": 1,
        "state": "WAITING_TOOL", "tool_call_ids": [call["tool_call_id"] for call in batch],
    }, fresh_lease=fence)
    for call in batch:
        await store.save_tool_call({**call, "iteration_id": iteration_id, "status": "PENDING",
                                    "invocation_id": f"fixture:{call['tool_call_id']}"}, fresh_lease=fence)
    return service, store, context, batch, {"task_projection_fence": fence, "iteration_id": iteration_id}


@pytest.mark.asyncio
async def test_active_task_accounts_saved_iteration_batch_once(graph):
    service, store, context, batch, authority = await prepare_tool_batch(graph)
    before = await service.get_budget(context.task_id)
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, batch, **authority)
    await store.require_owned_task_handoff(context, 2, authority["task_projection_fence"])
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, batch)
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, batch[:1], **authority)
    changed = [batch[0], {**batch[1], "arguments": {"resource": "new fixture selection"}}]
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, changed, **authority)
    assert (await service.get_budget(context.task_id)).model_dump() == before.model_dump()

    first = await service.reserve_tool_call_batch(context.task_id, batch, **authority)
    assert first.used_tool_calls == before.used_tool_calls + len(batch)
    assert (await service.reserve_tool_call_batch(context.task_id, batch, **authority)).model_dump() == first.model_dump()
    async with store.uow_factory() as uow:
        for call in batch:
            assert await uow.agents.get_task_budget_reservation(context.task_id, "TOOL_CALL", call["tool_call_id"])


@pytest.mark.asyncio
async def test_expiry_before_tool_charge_commit_rolls_back_whole_batch(graph, monkeypatch):
    service, store, context, batch, authority = await prepare_tool_batch(graph)
    await store.require_owned_task_handoff(context, 2, authority["task_projection_fence"])
    source = await store.load_execution(context.execution_id)
    before = await service.get_budget(context.task_id)
    written = []
    original = agent_repository.AgentRepository.save_task_budget_reservation

    class ExpiredClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return source.lease_expires_at + timedelta(seconds=1)

    async def save_then_expire(repo, values):
        result = await original(repo, values)
        if values["kind"] == "TOOL_CALL":
            written.append(values["reservation_key"])
            if len(written) == len(batch):
                fixture.setattr(agent_repository, "datetime", ExpiredClock)
        return result

    with monkeypatch.context() as fixture:
        fixture.setattr(agent_repository.AgentRepository, "save_task_budget_reservation", save_then_expire)
        with pytest.raises(LeaseAuthorityConflictError):
            await service.reserve_tool_call_batch(context.task_id, batch, **authority)
    assert written == [call["tool_call_id"] for call in batch]
    assert (await service.get_budget(context.task_id)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        for call in batch:
            assert await uow.agents.get_task_budget_reservation(context.task_id, "TOOL_CALL", call["tool_call_id"]) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [
    "current", "current_root", "expired_after_accounting", "missing_receipt", "grant_revoked",
    "remote_root", "remote_grant_revoked", "remote_lease_expired",
])
async def test_owned_task_read_dispatch_proves_runner_and_saved_charge(graph, mode, monkeypatch, remote_read_tool):
    await _exercise_owned_read(graph, mode, monkeypatch, remote_read_tool, long_running=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [
    "current", "current_root", "expired_after_accounting", "missing_receipt", "grant_revoked",
    "remote_root", "remote_grant_revoked", "remote_lease_expired",
    "renew", "cancel", "lost", "changed_mode", "changed_kind",
    "removed", "replaced", "re_registered", "changed_idempotency",
    "catalog_current", "catalog_unbound", "catalog_disabled", "catalog_reenabled",
])
async def test_owned_long_running_tool(graph, mode, monkeypatch, remote_read_tool):
    await _exercise_owned_read(graph, mode, monkeypatch, remote_read_tool, long_running=True)


async def _exercise_owned_read(graph, mode, monkeypatch, remote_read_tool, *, long_running):
    from sqlalchemy import update
    from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord
    from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
    from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
    from se.src.runtimes.agent.contracts import AgentLoopState, PolicyDecision
    from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceToolCall, InferenceToolDefinition
    from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
    from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
    from se.src.runtimes.capability.contracts.definition import (
        CapabilityDefinition, CapabilityEffect, CapabilityExecutionMode, CapabilityIdempotency, CapabilityKind,
    )
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver
    from se.src.runtimes.capability.catalog import CapabilityCatalog
    from se.src.runtimes.capability.contracts.implementation import (
        CapabilityExecutionLocation, CapabilityImplementation, CapabilityImplementationState,
    )
    from se.src.runtimes.capability.policy import CapabilityRoutingPolicy
    from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
    from se.src.runtimes.capability.runtime import CapabilityRuntime
    from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy, _ContextBuilder, _CountingInference
    from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import run, runtime
    from se.tests.integration.test_uar01b3_root_runtime import root_context

    remote = mode in {"remote_root", "remote_grant_revoked", "remote_lease_expired"}
    from_root = remote or mode in {"current_root", "grant_revoked"}
    authorized = mode in {"current", "current_root", "remote_root", "renew", "catalog_current"}
    execution_mode = CapabilityExecutionMode.LONG_RUNNING if long_running else CapabilityExecutionMode.ONE_SHOT
    entered, renewed, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()
    if from_root:
        service, store, context = await root_context(graph)
        activation = None
    else:
        service, store, context, activation = await activate(graph)
    before = await service.get_budget(context.task_id)
    calls = []
    approvals = []
    assessed = []
    wire = SqlCapabilityInvocationStore(store.uow_factory)

    async def revoke_grant():
        sessions, _, _ = graph
        async with sessions.begin() as session:
            await session.execute(update(AgentSessionRecord).where(
                AgentSessionRecord.id == context.session_id,
            ).values(status="CANCELLED"))

    async def expire_lease():
        await _expire_renewable_fixture(store, context.execution_id)

    if remote:
        approval_check = {"remote_grant_revoked": revoke_grant, "remote_lease_expired": expire_lease}.get(mode)
        capability, tool_name, context.connection_id = await remote_read_tool(
            context.identity.user_id, calls, approvals, approval_check, wire, execution_mode,
        )
        arguments = {"value": "fixture"}
    else:
        capability = CapabilityRuntime(invocation_lifecycle=CapabilityInvocationLifecycle(wire))
        tool_name = "synthetic.read"
        arguments = {"resource": "fixture"}

        async def read(*, resource):
            assert len(assessed) == 1
            calls.append(resource)
            entered.set()
            try:
                if mode == "renew":
                    await asyncio.wait_for(renewed.wait(), 10)
                if mode in {"cancel", "lost"}:
                    await asyncio.Event().wait()
                return "synthetic result"
            finally:
                stopped.set()

        driver = PythonCapabilityDriver(
            CapabilityDefinition(id=tool_name, name="Read fixture", description="Fixture",
                                 effects={CapabilityEffect.READ}, execution_mode=execution_mode),
            read,
        )
        if mode.startswith("catalog_"):
            catalog = capability.catalog = CapabilityCatalog()
            capability.routing_policy = CapabilityRoutingPolicy()
            catalog.register_definition(driver.definition)
            implementation_id = "server:synthetic.read"
            catalog.register_implementation(CapabilityImplementation.from_definition(
                driver.definition, implementation_id=implementation_id,
                location=CapabilityExecutionLocation.SERVER, driver_kind="PYTHON",
            ))
            catalog.transition_implementation(implementation_id, CapabilityImplementationState.ENABLED)
            capability.driver_registry.bind(implementation_id, driver)
        else:
            capability.register_capability(driver)

    class Policies(_AllowPolicy):
        def check_tool_call(self, context, request):
            return PolicyDecision.ALLOW

        def is_visible(self, **scope):
            return True

        def authorize(self, **scope):
            return PolicyDecision.ALLOW

    class ContextBuilder(_ContextBuilder):
        async def build(self, context, request):
            snapshot = await super().build(context, request)
            return snapshot.model_copy(update={
                "tools": (InferenceToolDefinition(name=tool_name, description="Fixture"),),
                "messages": (tuple(InferenceMessage.model_validate(item) for item in request.prior_messages)
                             if request.prior_messages else snapshot.messages),
            })

    class Inference(_CountingInference):
        async def complete(self, request):
            await request.context_pre_attempt_guard()
            response = await super().complete(request)
            if self.calls == 1:
                message = response.message.model_copy(update={"tool_calls": (
                    InferenceToolCall(id="task-read", name=tool_name, arguments=arguments),
                )})
                return response.model_copy(update={"message": message})
            assert any(item.role == "tool" and "synthetic result" in str(item.content) for item in request.messages)
            return response

    class Risk:
        async def before_dispatch(self, invocation, *args, **kwargs):
            assessed.append(invocation.invocation_id)
            if mode == "expired_after_accounting":
                await expire_lease()
            if mode == "grant_revoked":
                await revoke_grant()
            if mode == "changed_mode":
                capability.registry.get_driver(tool_name).definition.execution_mode = CapabilityExecutionMode.ONE_SHOT
            if mode == "changed_kind":
                capability.registry.get_driver(tool_name).definition.kind = CapabilityKind.AGENT
            if mode == "changed_idempotency":
                capability.registry.get_driver(tool_name).definition.idempotency = CapabilityIdempotency.IDEMPOTENT
            if mode in {"removed", "replaced", "re_registered"}:
                old = capability.registry.unregister(tool_name)
                if mode == "replaced":
                    capability.register_capability(PythonCapabilityDriver(old.definition, read))
                if mode == "re_registered":
                    capability.register_capability(old.driver)
            if mode == "catalog_unbound":
                capability.driver_registry.unbind(implementation_id)
            if mode in {"catalog_disabled", "catalog_reenabled"}:
                catalog.transition_implementation(implementation_id, CapabilityImplementationState.DISABLED)
                if mode == "catalog_reenabled":
                    catalog.transition_implementation(implementation_id, CapabilityImplementationState.ENABLED)

    if mode == "missing_receipt":
        async def skip_fixture_reservation(*args, **kwargs):
            return before
        monkeypatch.setattr(service, "reserve_tool_call_batch", skip_fixture_reservation)

    capability.tool_risk_warnings = Risk()
    policy = Policies()
    inference = Inference()
    agent = runtime(service, store, inference)
    agent._execution_policy = policy
    agent._context_builder = ContextBuilder()
    agent._tool_execution = AgentToolExecutionCoordinator(CapabilityToolExecutionAdapter(capability, policy, policy))
    agent._fresh_lease_interval_seconds = 0.1 if mode in {"renew", "cancel", "lost"} else 60
    if mode == "renew":
        original = store.renew_fresh_execution_lease

        async def renew(*args, **kwargs):
            during_driver = entered.is_set() and not stopped.is_set()
            result = await original(*args, **kwargs)
            if during_driver:
                renewed.set()
            return result

        monkeypatch.setattr(store, "renew_fresh_execution_lease", renew)
    supervisor = AgentExecutionSupervisor()

    async def execute_task():
        if from_root:
            return await agent.run_owned_root_task(supervisor, context)
        return await run(supervisor, agent, context, activation)

    try:
        if mode in {"cancel", "lost"}:
            worker = asyncio.create_task(execute_task())
            started = asyncio.create_task(entered.wait())
            try:
                await asyncio.wait({worker, started}, timeout=15, return_when=asyncio.FIRST_COMPLETED)
                if worker.done():
                    await worker
                assert entered.is_set()
                if mode == "cancel":
                    await supervisor.cancel_execution(context.execution_id)
                    with pytest.raises(asyncio.CancelledError):
                        await worker
                else:
                    await expire_lease()
                    with pytest.raises(LeaseAuthorityConflictError):
                        await asyncio.wait_for(worker, 15)
                assert stopped.is_set() and calls == ["fixture"] and inference.calls == 1
                assert await store.load_tool_result(context.execution_id, "task-read") is None
                assert (await wire.get(assessed[0])).state.value == "CANCELLED"
                saved = await store.load_execution(context.execution_id)
                assert saved.state == ("CANCELLED" if mode == "cancel" else "RUNNING")
                after = await service.get_budget(context.task_id)
                assert after.active_executions == before.active_executions - int(mode == "cancel")
                assert after.used_tool_calls == before.used_tool_calls + 1
            finally:
                started.cancel()
                worker.cancel()
                await asyncio.gather(started, worker, return_exceptions=True)
            return
        if authorized:
            result = await execute_task()
            assert result.state is AgentLoopState.COMPLETED
            assert calls == ["fixture"] and inference.calls == 2
            if mode == "renew":
                assert renewed.is_set() and stopped.is_set()
            projection = await store.load_tool_result(context.execution_id, "task-read")
            assert projection.commit_state == "COMMITTED" and projection.output == "synthetic result"
        else:
            with pytest.raises(LeaseAuthorityConflictError, match="FRESH_LEASE_TOOL_FENCE_LOST"):
                await execute_task()
            assert calls == [] and inference.calls == 1
            assert await store.load_tool_result(context.execution_id, "task-read") is None
        assert len(assessed) == 1
        assert approvals == ([True] if remote else [])
        invocation = await wire.get(assessed[0])
        assert invocation.execution_mode is execution_mode
        assert invocation.state.value == ("COMPLETED" if authorized else "FAILED")
        if not authorized:
            assert invocation.error["code"] == "CAPABILITY_DISPATCH_AUTHORITY_LOST"
        after = await service.get_budget(context.task_id)
        assert after.used_tool_calls == before.used_tool_calls + int(mode != "missing_receipt")
        assert after.active_executions == before.active_executions + int(from_root) - int(authorized)
    finally:
        await supervisor.shutdown()
