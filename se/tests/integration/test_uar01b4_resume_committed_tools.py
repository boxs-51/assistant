"""Leased Task resume with already committed Tool results."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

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
from se.src.runtimes.capability.fingerprint import capability_request_fingerprint
from se.src.runtimes.connection.registry import ConnectionRegistry
from se.tests.integration.test_r7_f_resume_claim_atomicity import CAPABILITY, CLIENT, INVOCATION, K2, TOOL_CALL, _invocation_values
from se.tests.integration.test_uar01b3_descendant_waiting import active_descendant, checkpoint_for, graph, wait
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for


async def prepare_tool_resume(graph, *, terminal, admitted=None, agent=None):
    if admitted is None:
        admitted = await active_descendant(graph, "fork", True)
    service, store, lease, execution, identity = admitted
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
    invocation["request_fingerprint"] = capability_request_fingerprint(
        capability_id=CAPABILITY, capability_version="1.0",
        arguments={"value": "x"}, target=None,
    )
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
        agent=agent or AgentDefinition(name=plan.agent_id, goal="resume", instruction="canonical-system"),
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
    publish = AsyncMock(return_value=())
    agent = runtime(service, store, f7t_canonicalizer=SimpleNamespace(canonicalize_committed_result=publish))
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
        # The checkpoint is durable before ACK, and each saved SQL identity
        # has already been submitted to the shared publication hook.
        assert publish.call_args_list == [
            call(source_result_id="result:already-committed"),
            call(source_result_id="result:reconciled"),
        ]

    ack = AsyncMock(side_effect=check_ack)
    try:
        if terminal:
            assert (await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)).state is AgentLoopState.COMPLETED
            ack.assert_awaited_once()
            agent._execute_loop.assert_awaited_once()
            await asyncio.gather(*tuple(agent._f7t_publication_tasks))
            assert publish.await_args_list == publish.call_args_list
        else:
            with pytest.raises(ExecutionConflictError, match="saved Task quota receipt"):
                await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
            ack.assert_not_awaited()
            agent._execute_loop.assert_not_awaited()
            row = await store.load_execution(context.execution_id)
            assert row.state == "WAITING" and row.revision == spec.plan.expected_execution_revision + 2
            publish.assert_not_called()
        assert tools.mock_calls == []
        after = await service.get_budget(context.task_id)
        assert after.active_executions == before.active_executions
        assert after.active_parallel_agents == before.active_parallel_agents
        assert after.used_tool_calls == before.used_tool_calls
    finally:
        await supervisor.shutdown()
        await agent.quiesce_f7t_publication()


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


async def save_resume_receipt(graph, context):
    from se.src.domain.schemas.task_budget import (
        TaskBudgetReservationKind, task_budget_reservation_fingerprint,
    )
    from se.src.infrastructure.storage.models.sql.agent.task_budget import (
        TaskBudgetRecord, TaskBudgetReservationRecord,
    )
    sessions, _, _ = graph
    async with sessions.begin() as session:
        budget = await session.get(TaskBudgetRecord, context.task_id)
        assert budget is not None
        kind = TaskBudgetReservationKind.TOOL_CALL
        payload = {
            "execution_id": context.execution_id,
            "tool_call_id": TOOL_CALL, "capability_id": CAPABILITY,
            "arguments": {"value": "x"},
        }
        session.add(TaskBudgetReservationRecord(
            task_id=context.task_id, kind=kind.value, reservation_key=TOOL_CALL,
            task_budget_incarnation_generation=budget.incarnation_generation,
            payload_fingerprint=task_budget_reservation_fingerprint(kind, TOOL_CALL, payload),
        ))


@pytest.mark.asyncio
async def test_leased_resume_saved_receipt_never_accepts_uncommitted_continuation(graph):
    from se.src.runtimes.agent.contracts.tool import ToolExecutionResult
    from se.src.runtimes.agent.runtime import ResumeActivationError

    service, store, context, spec = await prepare_tool_resume(graph, terminal=False)
    await save_resume_receipt(graph, context)
    agent = runtime(service, store)
    agent._tool_execution = AsyncMock()
    agent._tool_execution.continue_invocations.return_value = (
        ToolExecutionResult(
            execution_id=context.execution_id, iteration=context.iteration,
            invocation_id=INVOCATION, tool_call_id=TOOL_CALL,
            capability_id=CAPABILITY, success=True, output="not committed",
        ),
    )
    agent._execute_loop = AsyncMock()
    ack = AsyncMock()
    supervisor = AgentExecutionSupervisor()
    before = await service.get_budget(context.task_id)
    try:
        with pytest.raises(ResumeActivationError, match="TERMINAL_COMMITTED") as raised:
            await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
        assert raised.value.code == "RESUME_ACTION_NOT_COMMITTED"
        ack.assert_not_awaited()
        agent._execute_loop.assert_not_awaited()
        agent._tool_execution.continue_invocations.assert_awaited_once()
        assert (await service.get_budget(context.task_id)).used_tool_calls == before.used_tool_calls
    finally:
        await supervisor.shutdown()


@pytest.mark.asyncio
async def test_leased_resume_dispatch_commits_before_ack(graph):
    from se.src.runtimes.agent.contracts.tool import ToolExecutionResult

    sessions, _, _ = graph
    service, store, context, spec = await prepare_tool_resume(graph, terminal=False)
    await save_resume_receipt(graph, context)
    publish = AsyncMock(return_value=())
    agent = runtime(service, store, f7t_canonicalizer=SimpleNamespace(canonicalize_committed_result=publish))
    tools = AsyncMock()
    seen = []

    async def continue_once(current_context, actions, **kwargs):
        assert len(actions) == 1
        assert kwargs["preserve_started_on_failure"] is True
        prepared = await kwargs["pre_dispatch_prepare"](actions[0])
        assert prepared == actions[0]
        current = await SqlCapabilityInvocationStore(store.uow_factory).get(INVOCATION)
        await kwargs["canonical_dispatch_guard"](
            actions[0], current, f"{K2}:{CAPABILITY}", K2, current.connection_id,
        )
        seen.append("send-authorized")
        async with sessions.begin() as session:
            await session.execute(update(CapabilityInvocationRecord).where(
                CapabilityInvocationRecord.invocation_id == INVOCATION,
            ).values(
                state="COMPLETED", wait_reason=None,
                remote_outcome_state="TERMINAL_COMMITTED",
                revision=current.revision + 1, output="continued saved R6 result",
            ))
        return (ToolExecutionResult(
            execution_id=context.execution_id, iteration=context.iteration,
            invocation_id=INVOCATION, tool_call_id=TOOL_CALL,
            capability_id=CAPABILITY, success=True,
            output="continued saved R6 result",
        ),)

    tools.continue_invocations.side_effect = continue_once
    agent._tool_execution = tools
    agent._execute_loop = AsyncMock(return_value=AgentExecutionResult(
        execution_id=context.execution_id, agent_id=context.agent_id,
        state=AgentLoopState.COMPLETED,
    ))
    supervisor = AgentExecutionSupervisor()
    before = await service.get_budget(context.task_id)

    async def check_ack(consumed):
        seen.append("ack")
        assert seen == ["send-authorized", "ack"]
        row = await store.load_execution(context.execution_id)
        assert row.revision == consumed.consumed_execution_revision
        adopted = [item for item in row.transcript if item["role"] == "tool"]
        assert [item["tool_call_id"] for item in adopted] == [
            "already-committed", TOOL_CALL,
        ]
        assert [item["content"] for item in adopted] == [
            "first saved result", "continued saved R6 result",
        ]
        committed = await store.load_committed_tool_result(
            context.execution_id, TOOL_CALL,
        )
        assert committed is not None and committed.commit_state == "COMMITTED"
        assert publish.call_args_list == [
            call(source_result_id=committed.id),
            call(source_result_id="result:already-committed"),
        ]

    ack = AsyncMock(side_effect=check_ack)
    try:
        result = await agent.run_owned_task_resume(
            supervisor, context, spec, on_ready=ack,
        )
        assert result.state is AgentLoopState.COMPLETED
        ack.assert_awaited_once()
        tools.continue_invocations.assert_awaited_once()
        agent._execute_loop.assert_awaited_once()
        await asyncio.gather(*tuple(agent._f7t_publication_tasks))
        assert publish.await_args_list == publish.call_args_list
        assert (await service.get_budget(context.task_id)).used_tool_calls == before.used_tool_calls
    finally:
        await supervisor.shutdown()
        await agent.quiesce_f7t_publication()


@pytest.mark.asyncio
async def test_leased_resume_send_fence_blocks_revoked_receipt(graph):
    from sqlalchemy import delete
    from se.src.infrastructure.storage.models.sql.agent.task_budget import TaskBudgetReservationRecord
    from se.src.runtimes.capability.contracts.error import CapabilityContinuationDispatchGuardError

    sessions, _, _ = graph
    service, store, context, spec = await prepare_tool_resume(graph, terminal=False)
    await save_resume_receipt(graph, context)
    agent = runtime(service, store)
    tools = AsyncMock()
    observed = []

    async def continue_with_receipt_revoked(current_context, actions, **kwargs):
        assert kwargs["preserve_started_on_failure"] is True
        await kwargs["pre_dispatch_prepare"](actions[0])
        observed.append("prepared")
        async with sessions.begin() as session:
            await session.execute(delete(TaskBudgetReservationRecord).where(
                TaskBudgetReservationRecord.task_id == context.task_id,
                TaskBudgetReservationRecord.kind == "TOOL_CALL",
                TaskBudgetReservationRecord.reservation_key == TOOL_CALL,
            ))
        current = await SqlCapabilityInvocationStore(store.uow_factory).get(INVOCATION)
        await kwargs["canonical_dispatch_guard"](
            actions[0], current, f"{K2}:{CAPABILITY}", K2, current.connection_id,
        )
        observed.append("physical-dispatch")
        raise AssertionError("Unreachable: revoked receipt must block send")

    tools.continue_invocations.side_effect = continue_with_receipt_revoked
    agent._tool_execution = tools
    agent._execute_loop = AsyncMock()
    ack = AsyncMock()
    supervisor = AgentExecutionSupervisor()
    before = await service.get_budget(context.task_id)
    try:
        with pytest.raises(CapabilityContinuationDispatchGuardError) as raised:
            await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
        assert raised.value.code == "LEASED_RESUME_TOOL_AUTHORITY_LOST"
        assert observed == ["prepared"]
        ack.assert_not_awaited()
        agent._execute_loop.assert_not_awaited()
        assert (await service.get_budget(context.task_id)).used_tool_calls == before.used_tool_calls
    finally:
        await supervisor.shutdown()


@pytest.mark.asyncio
async def test_leased_resume_send_fence_blocks_expired_lease(graph):
    from datetime import datetime, timedelta, timezone
    from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
    from se.src.infrastructure.storage.models.sql.agent import AgentExecutionRecord
    from se.src.runtimes.capability.contracts.error import CapabilityContinuationDispatchGuardError

    sessions, _, _ = graph
    service, store, context, spec = await prepare_tool_resume(graph, terminal=False)
    await save_resume_receipt(graph, context)
    agent = runtime(service, store)
    tools = AsyncMock()
    observed = []

    async def continue_after_lease_expiry(current_context, actions, **kwargs):
        await kwargs["pre_dispatch_prepare"](actions[0])
        observed.append("prepared")
        async with sessions.begin() as session:
            await session.execute(update(AgentExecutionRecord).where(
                AgentExecutionRecord.id == context.execution_id,
            ).values(lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        current = await SqlCapabilityInvocationStore(store.uow_factory).get(INVOCATION)
        with pytest.raises(CapabilityContinuationDispatchGuardError) as raised:
            await kwargs["canonical_dispatch_guard"](
                actions[0], current, f"{K2}:{CAPABILITY}", K2, current.connection_id,
            )
        assert raised.value.code == "LEASED_RESUME_TOOL_AUTHORITY_LOST"
        observed.append("send-blocked")
        raise raised.value

    tools.continue_invocations.side_effect = continue_after_lease_expiry
    agent._tool_execution = tools
    agent._execute_loop = AsyncMock()
    ack = AsyncMock()
    supervisor = AgentExecutionSupervisor()
    before = await service.get_budget(context.task_id)
    try:
        with pytest.raises((CapabilityContinuationDispatchGuardError, LeaseAuthorityConflictError)):
            await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
        assert observed == ["prepared", "send-blocked"]
        ack.assert_not_awaited()
        agent._execute_loop.assert_not_awaited()
        assert (await service.get_budget(context.task_id)).used_tool_calls == before.used_tool_calls
    finally:
        await supervisor.shutdown()
