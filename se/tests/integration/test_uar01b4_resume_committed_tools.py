"""Leased Task resume with already committed Tool results."""
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import update

from se.src.domain.schemas.agent import AgentDefinition
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401 - register SQL relationships
from se.src.infrastructure.storage.models.sql.agent import (
    AgentIterationRecord,
    AgentToolCallRecord,
    AgentToolResultRecord,
)
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationRecord
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.runtimes.agent.contracts.resume import ResumeInvocationActionKind
from se.src.runtimes.agent.persistence import ExecutionConflictError
from se.src.runtimes.agent.resume_planning import AgentResumePlanningService
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
from se.src.runtimes.capability.contracts.implementation import (
    CapabilityExecutionLocation,
    CapabilityImplementation,
    CapabilityImplementationState,
    CapabilityOwnerType,
)
from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.connection.registry import ConnectionRegistry
from se.tests.integration.test_r7_f_resume_claim_atomicity import CAPABILITY, CLIENT, INVOCATION, K2, TOOL_CALL, _invocation_values
from se.tests.integration.test_uar01b3_descendant_waiting import active_descendant, checkpoint_for, graph, wait
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for


async def prepare_tool_resume(graph, *, terminal):
    service, store, lease, execution, identity = await active_descendant(graph, "fork", True)
    sessions, _, _ = graph
    values, checkpoint = checkpoint_for(execution)
    iteration_id = f"{execution.id}:iteration:1"
    ordered = ("already-committed", TOOL_CALL)
    checkpoint.update(iteration=1, transcript_snapshot=[{
        "role": "assistant", "content": "",
        "tool_calls": [{"id": call_id, "name": CAPABILITY, "arguments": {"value": "x"}} for call_id in ordered],
    }])
    invocation = {
        **_invocation_values(execution_id=execution.id),
        "owner_user_id": identity.user_id, "session_id": execution.session_id,
        "remote_outcome_state": "NOT_DISPATCHED",
    }
    tool_rows = [
        {"execution_id": execution.id, "iteration_id": iteration_id, "capability_id": CAPABILITY,
         "tool_call_id": call_id, "invocation_id": invocation_id}
        for call_id, invocation_id in zip(ordered, ("other-fixture-invocation", INVOCATION))
    ]
    async with sessions.begin() as session:
        session.add(AgentIterationRecord(id=iteration_id, execution_id=execution.id, iteration=1,
                                         state="WAITING_TOOL", tool_call_ids=list(ordered)))
        session.add(CapabilityInvocationRecord(**invocation))
        for item in tool_rows:
            session.add(AgentToolCallRecord(**item, id=f"call:{item['tool_call_id']}", arguments={"value": "x"},
                                           status="PENDING", extra_metadata={}))
        session.add(AgentToolResultRecord(**tool_rows[0], id="result:already-committed", success=True,
                                         output="first saved result", commit_state="COMMITTED"))
    await wait(service, lease, execution, values, checkpoint, pending_invocations=[{
        "ordinal": 1, "invocation_id": INVOCATION, "tool_call_id": TOOL_CALL, "capability_id": CAPABILITY,
    }])
    if terminal:
        async with sessions.begin() as session:
            await session.execute(update(CapabilityInvocationRecord).where(
                CapabilityInvocationRecord.invocation_id == INVOCATION,
            ).values(state="COMPLETED", wait_reason=None, remote_outcome_state="TERMINAL_COMMITTED",
                     revision=invocation["revision"] + 1, output="second saved result"))
            session.add(AgentToolResultRecord(**tool_rows[1], id="result:reconciled", success=True,
                                             output="second saved result", commit_state="COMMITTED"))

    connections = ConnectionRegistry()
    connections.register(execution.session_id, identity.user_id, metadata={"client_id": CLIENT}, connection_id=K2)
    connections.activate(K2)
    catalog = CapabilityCatalog()
    definition = catalog.register_definition(CapabilityDefinition(
        id=CAPABILITY, name="Read fixture", description="Synthetic read result", version="1.0",
    ))
    implementation = catalog.register_implementation(CapabilityImplementation.from_definition(
        definition, implementation_id=f"{K2}:{CAPABILITY}", location=CapabilityExecutionLocation.CLIENT,
        driver_kind="REMOTE_CLIENT", owner_type=CapabilityOwnerType.CLIENT, owner_id=identity.user_id, connection_id=K2,
    ))
    catalog.transition_implementation(implementation.implementation_id, CapabilityImplementationState.ENABLED)
    capability = CapabilityRuntime(
        catalog=catalog, connection_registry=connections,
        invocation_lifecycle=CapabilityInvocationLifecycle(SqlCapabilityInvocationStore(store.uow_factory)),
    )
    plan = await AgentResumePlanningService(store, capability).build_resume_plan(
        execution.id, checkpoint["checkpoint_id"], target_user_id=identity.user_id,
        target_client_id=CLIENT, target_connection_id=K2,
    )
    context = await store.prepare_resume_plan_context(
        plan, identity=identity,
        agent=AgentDefinition(name=plan.agent_id, goal="resume", instruction="canonical-system"),
    )
    spec = await spec_for(store, plan, owner=lease.owner_instance_id)
    return service, store, context, replace(spec, runner_principal_fingerprint=context.prepared_principal_fingerprint)


@pytest.mark.asyncio
@pytest.mark.parametrize("terminal", [True, False], ids=["committed", "dispatch-still-required"])
async def test_leased_resume_only_adopts_committed_tool_batch_before_ack(graph, terminal):
    service, store, context, spec = await prepare_tool_resume(graph, terminal=terminal)
    before = await service.get_budget(context.task_id)
    expected_action = ResumeInvocationActionKind.REUSE_COMMITTED if terminal else ResumeInvocationActionKind.DISPATCH_NOT_DISPATCHED
    assert [item.action for item in spec.plan.invocation_actions] == [expected_action]
    agent = runtime(service, store)
    tools = AsyncMock()
    agent._tool_execution = tools
    agent._execute_loop = AsyncMock(return_value=AgentExecutionResult(
        execution_id=context.execution_id, agent_id=context.agent_id, state=AgentLoopState.COMPLETED,
    ))
    supervisor = AgentExecutionSupervisor()

    async def check_ack(consumed):
        agent._execute_loop.assert_not_awaited()
        row = await store.load_execution(context.execution_id)
        assert row.revision == consumed.consumed_execution_revision and row.lease_generation == 2
        assert row.transcript == context.resume_transcript
        adopted = [item for item in context.resume_transcript if item["role"] == "tool"]
        assert [item["tool_call_id"] for item in adopted] == ["already-committed", TOOL_CALL]
        assert [item["content"] for item in adopted] == ["first saved result", "second saved result"]

    ack = AsyncMock(side_effect=check_ack)
    try:
        if terminal:
            assert (await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)).state is AgentLoopState.COMPLETED
            ack.assert_awaited_once()
            agent._execute_loop.assert_awaited_once()
        else:
            with pytest.raises(ExecutionConflictError, match="saved Task quota receipt"):
                await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
            ack.assert_not_awaited()
            agent._execute_loop.assert_not_awaited()
            row = await store.load_execution(context.execution_id)
            assert row.state == "WAITING" and row.revision == spec.plan.expected_execution_revision + 2
        assert tools.mock_calls == []
        after = await service.get_budget(context.task_id)
        assert after.active_executions == before.active_executions
        assert after.active_parallel_agents == before.active_parallel_agents
        assert after.used_tool_calls == before.used_tool_calls
    finally:
        await supervisor.shutdown()


@pytest.mark.asyncio
async def test_leased_resume_not_dispatched_fails_closed_without_saved_quota(graph):
    service, store, context, spec = await prepare_tool_resume(graph, terminal=False)
    agent = runtime(service, store)
    agent._tool_execution = AsyncMock()
    agent._execute_loop = AsyncMock()
    ack = AsyncMock()
    supervisor = AgentExecutionSupervisor()
    before = await service.get_budget(context.task_id)
    try:
        with pytest.raises(ExecutionConflictError, match="saved Task quota receipt"):
            await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
        ack.assert_not_awaited()
        agent._execute_loop.assert_not_awaited()
        agent._tool_execution.continue_invocations.assert_not_awaited()
        agent._tool_execution.execute_many.assert_not_awaited()
        after = await service.get_budget(context.task_id)
        assert after.used_tool_calls == before.used_tool_calls
    finally:
        await supervisor.shutdown()
