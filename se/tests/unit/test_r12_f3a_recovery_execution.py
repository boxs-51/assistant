from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from se.src.domain.schemas.agent_execution import AgentExecutionLimits
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.contracts.context import AgentExecutionContext
from se.src.runtimes.agent.contracts.recovery import (
    RecoveryActivationResult,
    RecoveryContinuationAuthority,
    RecoveryInferenceDisposition,
    RecoveryInvocationAction,
    RecoveryPlan,
    recovery_plan_fingerprint,
)
from se.src.runtimes.agent.contracts.resume import (
    ResumeInvocationActionKind,
    ResumeTriggerType,
)
from se.src.runtimes.agent.contracts.tool import ToolExecutionResult
from se.src.runtimes.agent.persistence import ExecutionConflictError
from se.src.runtimes.agent.recovery_execution import (
    AgentRecoveryExecutionService,
    RecoveryExecutionError,
)
from se.src.runtimes.agent.tool_execution.coordinator import (
    AgentToolExecutionCoordinator,
)
from se.src.runtimes.context.memory_projection import AgentMemoryBinding
from se.src.runtimes.capability.contracts.definition import (
    CapabilityExecutionMode,
    CapabilityIdempotency,
    CapabilityKind,
)
from se.src.runtimes.capability.contracts.invocation import (
    CapabilityInvocationState,
    RemoteOutcomeState,
)


EXECUTION = "exec-r12-f3a"
SESSION = "session-r12-f3a"
AGENT = "agent-r12-f3a"
USER = "user-r12-f3a"
CLIENT = "client-r12-f3a"
OLD_CONNECTION = "conn-old-r12-f3a"
NEW_CONNECTION = "conn-new-r12-f3a"
INVOCATION = "inv-r12-f3a"
TOOL_CALL = "call-r12-f3a"
CAPABILITY = "tool.echo"
IMPLEMENTATION = "client:tool.echo"


class _InvocationStore:
    def __init__(self, invocation):
        self.invocation = invocation

    async def get(self, invocation_id):
        assert invocation_id == self.invocation.invocation_id
        return self.invocation


class _CapabilityRuntime:
    def __init__(
        self,
        invocation,
        *,
        implementation_id=IMPLEMENTATION,
        target_client_id=CLIENT,
    ):
        self.invocation = invocation
        self.invocation_lifecycle = SimpleNamespace(
            store=_InvocationStore(invocation)
        )
        self.tool_quota_service = None
        self._implementation_id = implementation_id
        self._target_client_id = target_client_id
        self.connection_registry = SimpleNamespace(
            get=lambda connection_id: SimpleNamespace(
                metadata={"client_id": self._target_client_id},
                connection_id=connection_id,
            )
        )

    def _resolve_continuation_target(
        self,
        invocation,
        *,
        target_connection_id,
    ):
        assert invocation.invocation_id == INVOCATION
        assert target_connection_id == NEW_CONNECTION
        return (
            object(),
            SimpleNamespace(implementation_id=self._implementation_id),
        )

    def _revalidate_continuation_target_at_dispatch(
        self,
        invocation,
        *,
        target_connection_id,
    ):
        assert invocation.invocation_id == INVOCATION
        assert target_connection_id == NEW_CONNECTION
        return SimpleNamespace(
            implementation_id=self._implementation_id,
        )



class _ContinuationExecutor:
    def __init__(self, *, invocation=None, before_guard=None):
        self.calls = []
        self.invocation = invocation
        self.before_guard = before_guard

    async def continue_invocation(
        self,
        context,
        action,
        *,
        continuation_dispatch_guard=None,
    ):
        invocation = self.invocation or _invocation()
        if self.before_guard is not None:
            self.before_guard()
        if continuation_dispatch_guard is not None:
            await continuation_dispatch_guard(
                invocation,
                IMPLEMENTATION,
                NEW_CONNECTION,
                OLD_CONNECTION,
            )
        self.calls.append(action)
        return ToolExecutionResult(
            execution_id=context.execution_id,
            iteration=context.iteration,
            invocation_id=action.invocation_id,
            tool_call_id=action.tool_call_id,
            capability_id=action.capability_id,
            success=True,
            output={"continued": True},
            metadata={"attempt": 1},
        )


class _Store:
    def __init__(
        self,
        *,
        fence_results=None,
        committed=None,
        claim=None,
        commit_on_save=True,
        fail_atomic_save=False,
        fail_atomic_promote=False,
    ):
        self.fence_results = list(fence_results or [])
        self.committed = dict(committed or {})
        self.claim = claim
        self.commit_on_save = commit_on_save
        self.fail_atomic_save = fail_atomic_save
        self.fail_atomic_promote = fail_atomic_promote
        self.fence_calls = []
        self.save_calls = []
        self.promote_calls = []

    async def load_resume_claim_by_request_id(self, resume_request_id):
        assert self.claim is not None
        assert resume_request_id == self.claim.resume_request_id
        return self.claim

    async def has_active_execution_lease_fence(self, execution_id, **kwargs):
        self.fence_calls.append((execution_id, kwargs))
        if self.fence_results:
            return self.fence_results.pop(0)
        return True

    async def load_tool_result(self, execution_id, tool_call_id):
        return self.committed.get(tool_call_id)

    async def save_tool_result(
        self,
        values,
        *,
        recovery_fence=None,
    ):
        assert recovery_fence is not None
        if self.fail_atomic_save:
            raise ExecutionConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
            )
        self.save_calls.append(dict(values))
        record = SimpleNamespace(
            **values,
            commit_state=(
                "COMMITTED" if self.commit_on_save else "PROVISIONAL"
            ),
        )
        self.committed[values["tool_call_id"]] = record
        return record

    async def load_committed_tool_result(
        self,
        execution_id,
        tool_call_id,
        *,
        recovery_fence=None,
    ):
        assert recovery_fence is not None
        self.promote_calls.append((execution_id, tool_call_id))
        if self.fail_atomic_promote:
            raise ExecutionConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
            )
        return self.committed.get(tool_call_id)


def _invocation():
    return SimpleNamespace(
        invocation_id=INVOCATION,
        execution_id=EXECUTION,
        tool_call_id=TOOL_CALL,
        capability_id=CAPABILITY,
        capability_version="1.0",
        kind=CapabilityKind.TOOL,
        execution_mode=CapabilityExecutionMode.ONE_SHOT,
        idempotency=CapabilityIdempotency.IDEMPOTENT,
        request_fingerprint="fp-r12-f3a",
        revision=7,
        state=CapabilityInvocationState.CREATED,
        remote_outcome_state=RemoteOutcomeState.NOT_DISPATCHED,
        origin_client_id=CLIENT,
        connection_id=OLD_CONNECTION,
        owner_user_id=USER,
        arguments={"value": "hello"},
        workflow_id=None,
        session_id=SESSION,
    )


def _action(*, kind=ResumeInvocationActionKind.DISPATCH_NOT_DISPATCHED):
    return RecoveryInvocationAction(
        invocation_id=INVOCATION,
        tool_call_id=TOOL_CALL,
        ordinal=0,
        capability_id=CAPABILITY,
        capability_version="1.0",
        request_fingerprint="fp-r12-f3a",
        kind=CapabilityKind.TOOL,
        execution_mode=CapabilityExecutionMode.ONE_SHOT,
        idempotency=CapabilityIdempotency.IDEMPOTENT,
        expected_invocation_revision=7,
        expected_invocation_state=CapabilityInvocationState.CREATED,
        expected_remote_outcome_state=RemoteOutcomeState.NOT_DISPATCHED,
        origin_client_id=CLIENT,
        origin_connection_id=OLD_CONNECTION,
        action=kind,
        continuation_authority=(
            None
            if kind is ResumeInvocationActionKind.REUSE_COMMITTED
            else RecoveryContinuationAuthority(
                target_client_id=CLIENT,
                target_connection_id=NEW_CONNECTION,
                implementation_id=IMPLEMENTATION,
            )
        ),
        tool_quota_authority=None,
    )


def _plan(action):
    values = {
        "execution_id": EXECUTION,
        "checkpoint_id": "cp-r12-f3a",
        "expected_execution_revision": 4,
        "recovery_fingerprint": "recovery-fp-r12-f3a",
        "expected_unowned_lease_generation": 8,
        "checkpoint_origin_client_id": CLIENT,
        "checkpoint_origin_connection_id": OLD_CONNECTION,
        "agent_id": AGENT,
        "session_id": SESSION,
        "task_id": None,
        "task_revision": None,
        "branch_id": None,
        "branch_revision": None,
        "parent_execution_id": None,
        "retry_of_execution_id": None,
        "base_execution_id": None,
        "base_checkpoint_id": None,
        "resolved_recovery_principal": USER,
        "iteration": 1,
        "recovery_iteration_id": f"{EXECUTION}:iteration:1",
        "inference_request_id": None,
        "inference_disposition": RecoveryInferenceDisposition.NO_INFERENCE,
        "ordered_tool_call_ids": (TOOL_CALL,),
        "transcript_snapshot": (),
        "remaining_active_budget_seconds": 30.0,
        "wait_expires_at": None,
        "task_budget_incarnation_generation": None,
        "task_budget_revision": None,
        "target_trigger": ResumeTriggerType.SERVER_RECOVERY,
        "target_client_id": (
            CLIENT
            if action.action is not ResumeInvocationActionKind.REUSE_COMMITTED
            else None
        ),
        "target_connection_id": (
            NEW_CONNECTION
            if action.action is not ResumeInvocationActionKind.REUSE_COMMITTED
            else None
        ),
        "invocation_actions": (action,),
    }
    return RecoveryPlan(
        **values,
        plan_fingerprint=recovery_plan_fingerprint(
            {**values, "plan_fingerprint": ""}
        ),
    )


def _activation(plan):
    return RecoveryActivationResult(
        claim_id="claim-r12-f3a",
        resume_request_id="rr-r12-f3a",
        execution_id=EXECUTION,
        checkpoint_id=plan.checkpoint_id,
        source_execution_revision=plan.expected_execution_revision,
        consumed_execution_revision=plan.expected_execution_revision + 1,
        activation_owner_instance_id="worker-r12-f3a",
        lease_generation=plan.expected_unowned_lease_generation + 1,
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )


def _claim(plan, activation):
    activation_now = activation.lease_expires_at - timedelta(minutes=1)
    return SimpleNamespace(
        claim_id=activation.claim_id,
        resume_request_id=activation.resume_request_id,
        execution_id=plan.execution_id,
        checkpoint_id=plan.checkpoint_id,
        expected_execution_revision=plan.expected_execution_revision,
        plan_fingerprint=plan.plan_fingerprint,
        user_id=plan.resolved_recovery_principal,
        client_id=plan.target_client_id,
        connection_id=plan.target_connection_id,
        wait_reason="RECOVERY",
        trigger_type=ResumeTriggerType.SERVER_RECOVERY.value,
        state="CONSUMED",
        consumed_execution_revision=activation.consumed_execution_revision,
        metadata={
            "r12_f2_activation_handoff": {
                "version": 1,
                "kind": "SERVER_RECOVERY_ACTIVATION",
                "execution_id": plan.execution_id,
                "checkpoint_id": plan.checkpoint_id,
                "recovery_fingerprint": plan.recovery_fingerprint,
                "recovery_plan_fingerprint": plan.plan_fingerprint,
                "activation_owner_instance_id": (
                    activation.activation_owner_instance_id
                ),
                "activation_now_utc": activation_now.isoformat(),
                "lease_generation": activation.lease_generation,
                "lease_expires_at": activation.lease_expires_at.isoformat(),
                "consumed_execution_revision": (
                    activation.consumed_execution_revision
                ),
            }
        },
    )


def _context(plan, activation):
    context = AgentExecutionContext.create(
        execution_id=EXECUTION,
        agent_id=AGENT,
        session_id=SESSION,
        correlation_id="corr-r12-f3a",
        identity=Identity(
            user_id=USER,
            session_id=SESSION,
            auth_type="api_key",
            scopes={"*"},
        ),
        limits=AgentExecutionLimits(),
        connection_id=plan.target_connection_id,
        remaining_active_budget_seconds=30.0,
        activate_budget=False,
        metadata={
            "client_id": plan.target_client_id,
            "r12_recovery_plan_fingerprint": plan.plan_fingerprint,
        },
    )
    context.iteration = plan.iteration
    context.resume_revision = activation.consumed_execution_revision
    return context


def _committed_record(*, output=None):
    return SimpleNamespace(
        id=f"{EXECUTION}:{TOOL_CALL}",
        execution_id=EXECUTION,
        iteration_id=f"{EXECUTION}:iteration:1",
        invocation_id=INVOCATION,
        tool_call_id=TOOL_CALL,
        capability_id=CAPABILITY,
        success=True,
        output=output if output is not None else {"reused": True},
        error_code=None,
        error_message=None,
        retryable=False,
        extra_metadata={"attempt": 1},
        attempt=1,
        commit_state="COMMITTED",
    )


@pytest.mark.asyncio
async def test_r12_f3a_continues_same_invocation_and_projects_only_under_fence():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    store = _Store(claim=_claim(plan, activation))
    runtime = _CapabilityRuntime(_invocation())
    executor = _ContinuationExecutor()
    coordinator = AgentToolExecutionCoordinator(executor)
    service = AgentRecoveryExecutionService(store, runtime, coordinator)

    results = await service.execute_active_tool_batch(
        context,
        plan=plan,
        activation=activation,
    )

    assert len(executor.calls) == 1
    assert executor.calls[0].invocation_id == INVOCATION
    assert len(store.save_calls) == 1
    assert store.save_calls[0]["invocation_id"] == INVOCATION
    assert results[0].tool_call_id == TOOL_CALL
    assert results[0].output == {"continued": True}
    assert all(
        call[1]["expected_lease_expires_at"]
        == activation.lease_expires_at
        for call in store.fence_calls
    )


@pytest.mark.asyncio
async def test_r12_f3a_selected_memory_defers_before_tool_continuation():
    plan = _plan(_action())
    activation = _activation(plan)
    context = _context(plan, activation)
    context.input["_server_memory_binding"] = AgentMemoryBinding(
        owner_user_id=USER,
        session_id=SESSION,
        execution_id=EXECUTION,
        turn_id="qa-memory-turn",
        refs=[{"memory_id": "a" * 64, "expected_revision": 1}],
    ).model_dump(mode="json")
    store = _Store(claim=_claim(plan, activation))
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        _CapabilityRuntime(_invocation()),
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as denied:
        await service.execute_active_tool_batch(
            context, plan=plan, activation=activation,
        )

    assert denied.value.code == "RECOVERY_MEMORY_SELECTION_UNSUPPORTED"
    assert not denied.value.retryable
    assert not context.active_budget_running
    assert executor.calls == []
    assert store.save_calls == []
    assert store.promote_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_implementation_drift_causes_zero_external_dispatch():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    store = _Store(claim=_claim(plan, activation))
    runtime = _CapabilityRuntime(
        _invocation(),
        implementation_id="client:replacement",
    )
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_CONTINUATION_AFFINITY_CHANGED"
    assert executor.calls == []
    assert store.save_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_lease_loss_after_dispatch_preserves_r6_but_blocks_agent_projection():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    # Outer + per-slot + canonical dispatch fences pass. The exact
    # projection transaction then loses authority before any Agent write.
    store = _Store(
        fence_results=[True, True, True],
        claim=_claim(plan, activation),
        fail_atomic_save=True,
    )
    runtime = _CapabilityRuntime(_invocation())
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
    assert len(executor.calls) == 1
    assert store.save_calls == []
    assert store.promote_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_reuse_committed_is_read_only_and_never_dispatches():
    action = _action(kind=ResumeInvocationActionKind.REUSE_COMMITTED)
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    record = _committed_record()
    store = _Store(
        committed={TOOL_CALL: record},
        claim=_claim(plan, activation),
    )
    runtime = _CapabilityRuntime(_invocation())
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    results = await service.execute_active_tool_batch(
        context,
        plan=plan,
        activation=activation,
    )

    assert executor.calls == []
    assert store.save_calls == []
    assert store.promote_calls == []
    assert results[0].output == {"reused": True}


@pytest.mark.asyncio
async def test_r12_f3a_stale_consumed_handoff_causes_zero_external_dispatch():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    claim = _claim(plan, activation)
    claim.metadata["r12_f2_activation_handoff"]["lease_generation"] += 1
    store = _Store(claim=claim)
    runtime = _CapabilityRuntime(_invocation())
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "STALE_RECOVERY_ACTIVATION"
    assert executor.calls == []
    assert store.save_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_initial_fence_loss_causes_zero_external_dispatch():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    store = _Store(
        fence_results=[False],
        claim=_claim(plan, activation),
    )
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        _CapabilityRuntime(_invocation()),
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
    assert executor.calls == []
    assert store.save_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_target_client_drift_causes_zero_external_dispatch():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    store = _Store(claim=_claim(plan, activation))
    executor = _ContinuationExecutor()
    runtime = _CapabilityRuntime(
        _invocation(),
        target_client_id="client-replacement",
    )
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_CONTINUATION_AFFINITY_CHANGED"
    assert executor.calls == []
    assert store.save_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_recovery_only_kind_drift_causes_zero_external_dispatch():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    invocation = _invocation()
    invocation.kind = CapabilityKind.SKILL
    store = _Store(claim=_claim(plan, activation))
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        _CapabilityRuntime(invocation),
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_CONTINUATION_IDENTITY_CHANGED"
    assert executor.calls == []
    assert store.save_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_noncommitted_projection_fails_closed():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    store = _Store(
        claim=_claim(plan, activation),
        commit_on_save=False,
    )
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        _CapabilityRuntime(_invocation()),
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_TOOL_RESULT_NOT_COMMITTED"
    assert len(executor.calls) == 1
    assert len(store.save_calls) == 1
    assert store.committed[TOOL_CALL].commit_state == "PROVISIONAL"


@pytest.mark.asyncio
async def test_r12_f3a_returns_complete_reuse_batch_in_plan_order():
    base = _action(kind=ResumeInvocationActionKind.REUSE_COMMITTED)
    action_a = replace(
        base,
        invocation_id="inv-a",
        tool_call_id="call-a",
        ordinal=0,
    )
    action_b = replace(
        base,
        invocation_id="inv-b",
        tool_call_id="call-b",
        ordinal=1,
    )
    initial = _plan(action_a)
    plan = replace(
        initial,
        ordered_tool_call_ids=("call-a", "call-b"),
        invocation_actions=(action_a, action_b),
        plan_fingerprint="",
    )
    plan = replace(
        plan,
        plan_fingerprint=recovery_plan_fingerprint(plan),
    )
    activation = _activation(plan)
    context = _context(plan, activation)

    record_a = _committed_record(output={"slot": "a"})
    record_a.invocation_id = "inv-a"
    record_a.tool_call_id = "call-a"
    record_a.id = f"{EXECUTION}:call-a"
    record_b = _committed_record(output={"slot": "b"})
    record_b.invocation_id = "inv-b"
    record_b.tool_call_id = "call-b"
    record_b.id = f"{EXECUTION}:call-b"

    store = _Store(
        committed={
            "call-b": record_b,
            "call-a": record_a,
        },
        claim=_claim(plan, activation),
    )
    executor = _ContinuationExecutor()
    service = AgentRecoveryExecutionService(
        store,
        _CapabilityRuntime(_invocation()),
        AgentToolExecutionCoordinator(executor),
    )

    results = await service.execute_active_tool_batch(
        context,
        plan=plan,
        activation=activation,
    )

    assert executor.calls == []
    assert store.save_calls == []
    assert tuple(item.tool_call_id for item in results) == (
        "call-a",
        "call-b",
    )
    assert tuple(item.output["slot"] for item in results) == ("a", "b")


@pytest.mark.asyncio
async def test_r12_f3a_lease_loss_after_outer_prepare_before_driver_is_zero_dispatch():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    # Initial + outer per-slot proof pass; canonical physical-boundary proof loses.
    store = _Store(
        fence_results=[True, True, False],
        claim=_claim(plan, activation),
    )
    runtime = _CapabilityRuntime(_invocation())
    executor = _ContinuationExecutor(invocation=runtime.invocation)
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
    assert executor.calls == []
    assert store.save_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_implementation_replacement_after_outer_prepare_is_zero_dispatch():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    store = _Store(claim=_claim(plan, activation))
    runtime = _CapabilityRuntime(_invocation())

    def replace_implementation():
        runtime._implementation_id = "client:replacement-after-prepare"

    executor = _ContinuationExecutor(
        invocation=runtime.invocation,
        before_guard=replace_implementation,
    )
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_CONTINUATION_AFFINITY_CHANGED"
    assert executor.calls == []
    assert store.save_calls == []


@pytest.mark.asyncio
async def test_r12_f3a_atomic_promotion_fence_blocks_stale_model_consumable_result():
    action = _action()
    plan = _plan(action)
    activation = _activation(plan)
    context = _context(plan, activation)
    store = _Store(
        claim=_claim(plan, activation),
        commit_on_save=False,
        fail_atomic_promote=True,
    )
    runtime = _CapabilityRuntime(_invocation())
    executor = _ContinuationExecutor(invocation=runtime.invocation)
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError) as exc_info:
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert exc_info.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
    assert len(executor.calls) == 1
    assert len(store.save_calls) == 1
    assert store.committed[TOOL_CALL].commit_state == "PROVISIONAL"



@pytest.mark.asyncio
async def test_r12_f3a_two_slot_canonical_failure_blocks_all_agent_projection():
    base = _action()
    action_a = replace(
        base,
        invocation_id="inv-a",
        tool_call_id="call-a",
        ordinal=0,
        request_fingerprint="fp-a",
    )
    action_b = replace(
        base,
        invocation_id="inv-b",
        tool_call_id="call-b",
        ordinal=1,
        request_fingerprint="fp-b",
    )
    initial = _plan(action_a)
    plan = replace(
        initial,
        ordered_tool_call_ids=("call-a", "call-b"),
        invocation_actions=(action_a, action_b),
        plan_fingerprint="",
    )
    plan = replace(
        plan,
        plan_fingerprint=recovery_plan_fingerprint(plan),
    )
    activation = _activation(plan)
    context = _context(plan, activation)

    def invocation_for(action):
        value = _invocation()
        value.invocation_id = action.invocation_id
        value.tool_call_id = action.tool_call_id
        value.request_fingerprint = action.request_fingerprint
        return value

    invocations = {
        "inv-a": invocation_for(action_a),
        "inv-b": invocation_for(action_b),
    }

    class MappingInvocationStore:
        async def get(self, invocation_id):
            return invocations.get(invocation_id)

    class MappingCapabilityRuntime:
        def __init__(self):
            self.invocation_lifecycle = SimpleNamespace(
                store=MappingInvocationStore()
            )
            self.tool_quota_service = None
            self.connection_registry = SimpleNamespace(
                get=lambda connection_id: SimpleNamespace(
                    metadata={"client_id": CLIENT},
                    connection_id=connection_id,
                )
            )

        def _resolve_continuation_target(
            self,
            invocation,
            *,
            target_connection_id,
        ):
            assert target_connection_id == NEW_CONNECTION
            return (
                object(),
                SimpleNamespace(implementation_id=IMPLEMENTATION),
            )

        def _revalidate_continuation_target_at_dispatch(
            self,
            invocation,
            *,
            target_connection_id,
        ):
            assert target_connection_id == NEW_CONNECTION
            return SimpleNamespace(implementation_id=IMPLEMENTATION)

    a_inside_continuation = asyncio.Event()
    release_a = asyncio.Event()

    class BarrierExecutor:
        def __init__(self):
            self.external_send_calls = []

        async def continue_invocation(
            self,
            current_context,
            action,
            *,
            continuation_dispatch_guard=None,
        ):
            invocation = invocations[action.invocation_id]
            assert continuation_dispatch_guard is not None

            if action.invocation_id == "inv-a":
                a_inside_continuation.set()
                await release_a.wait()
                await continuation_dispatch_guard(
                    invocation,
                    IMPLEMENTATION,
                    NEW_CONNECTION,
                    OLD_CONNECTION,
                )
            else:
                await a_inside_continuation.wait()
                try:
                    await continuation_dispatch_guard(
                        invocation,
                        "client:replacement",
                        NEW_CONNECTION,
                        OLD_CONNECTION,
                    )
                finally:
                    release_a.set()

            self.external_send_calls.append(action.invocation_id)
            return ToolExecutionResult(
                execution_id=current_context.execution_id,
                iteration=current_context.iteration,
                invocation_id=action.invocation_id,
                tool_call_id=action.tool_call_id,
                capability_id=action.capability_id,
                success=True,
                output={"sent": True},
                metadata={"attempt": 1},
            )

    store = _Store(claim=_claim(plan, activation))
    runtime = MappingCapabilityRuntime()
    executor = BarrierExecutor()
    service = AgentRecoveryExecutionService(
        store,
        runtime,
        AgentToolExecutionCoordinator(executor),
    )

    with pytest.raises(RecoveryExecutionError):
        await service.execute_active_tool_batch(
            context,
            plan=plan,
            activation=activation,
        )

    assert executor.external_send_calls == []
    assert store.save_calls == []
    assert store.promote_calls == []
