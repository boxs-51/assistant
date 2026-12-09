"""Renewable Task ToolCall accounting on an isolated database, with no tool effects."""
from datetime import datetime, timedelta

import pytest

from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401 - register SQL relationships
from se.src.infrastructure.storage.repositories import agent as agent_repository
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_owned_runtime_handoff import activate, graph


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
@pytest.mark.parametrize("mode", ["current", "current_root", "expired_after_accounting", "missing_receipt", "grant_revoked"])
async def test_owned_task_read_dispatch_proves_runner_and_saved_charge(graph, mode, monkeypatch):
    from sqlalchemy import update
    from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord
    from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
    from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
    from se.src.runtimes.agent.contracts import AgentLoopState, PolicyDecision
    from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceToolCall, InferenceToolDefinition
    from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
    from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
    from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityEffect
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver
    from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
    from se.src.runtimes.capability.runtime import CapabilityRuntime
    from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy, _ContextBuilder, _CountingInference
    from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import run, runtime
    from se.tests.integration.test_uar01b3_root_runtime import root_context

    from_root = mode in {"current_root", "grant_revoked"}
    authorized = mode in {"current", "current_root"}
    if from_root:
        service, store, context = await root_context(graph)
        activation = None
    else:
        service, store, context, activation = await activate(graph)
    before = await service.get_budget(context.task_id)
    calls = []
    assessed = []
    wire = SqlCapabilityInvocationStore(store.uow_factory)
    capability = CapabilityRuntime(invocation_lifecycle=CapabilityInvocationLifecycle(wire))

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
                "tools": (InferenceToolDefinition(name="synthetic.read", description="Fixture"),),
                "messages": (tuple(InferenceMessage.model_validate(item) for item in request.prior_messages)
                             if request.prior_messages else snapshot.messages),
            })

    class Inference(_CountingInference):
        async def complete(self, request):
            await request.context_pre_attempt_guard()
            response = await super().complete(request)
            if self.calls == 1:
                message = response.message.model_copy(update={"tool_calls": (
                    InferenceToolCall(id="task-read", name="synthetic.read", arguments={"resource": "fixture"}),
                )})
                return response.model_copy(update={"message": message})
            assert any(item.role == "tool" and "synthetic result" in str(item.content) for item in request.messages)
            return response

    class Risk:
        async def before_dispatch(self, invocation, *args, **kwargs):
            assessed.append(invocation.invocation_id)
            if mode == "expired_after_accounting":
                await _expire_renewable_fixture(store, context.execution_id)
            if mode == "grant_revoked":
                sessions, _, _ = graph
                async with sessions.begin() as session:
                    await session.execute(update(AgentSessionRecord).where(
                        AgentSessionRecord.id == context.session_id,
                    ).values(status="CANCELLED"))

    if mode == "missing_receipt":
        async def skip_fixture_reservation(*args, **kwargs):
            return before
        monkeypatch.setattr(service, "reserve_tool_call_batch", skip_fixture_reservation)

    capability.tool_risk_warnings = Risk()
    capability.register_capability(PythonCapabilityDriver(
        CapabilityDefinition(id="synthetic.read", name="Read fixture", description="Fixture",
                             effects={CapabilityEffect.READ}),
        lambda *, resource: calls.append(resource) or "synthetic result",
    ))
    policy = Policies()
    inference = Inference()
    agent = runtime(service, store, inference)
    agent._execution_policy = policy
    agent._context_builder = ContextBuilder()
    agent._tool_execution = AgentToolExecutionCoordinator(CapabilityToolExecutionAdapter(capability, policy, policy))
    agent._fresh_lease_interval_seconds = 60
    supervisor = AgentExecutionSupervisor()

    async def execute_task():
        if from_root:
            return await agent.run_owned_root_task(supervisor, context)
        return await run(supervisor, agent, context, activation)

    try:
        if authorized:
            result = await execute_task()
            assert result.state is AgentLoopState.COMPLETED
            assert calls == ["fixture"] and inference.calls == 2
            projection = await store.load_tool_result(context.execution_id, "task-read")
            assert projection.commit_state == "COMMITTED" and projection.output == "synthetic result"
        else:
            with pytest.raises(LeaseAuthorityConflictError, match="FRESH_LEASE_TOOL_FENCE_LOST"):
                await execute_task()
            assert calls == [] and inference.calls == 1
            assert await store.load_tool_result(context.execution_id, "task-read") is None
        assert len(assessed) == 1
        invocation = await wire.get(assessed[0])
        assert invocation.state.value == ("COMPLETED" if authorized else "FAILED")
        if not authorized:
            assert invocation.error["code"] == "CAPABILITY_DISPATCH_AUTHORITY_LOST"
        after = await service.get_budget(context.task_id)
        assert after.used_tool_calls == before.used_tool_calls + int(mode != "missing_receipt")
        assert after.active_executions == before.active_executions + int(from_root) - int(authorized)
    finally:
        await supervisor.shutdown()
