from __future__ import annotations

import hashlib
import math
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable, Mapping, Sequence
from uuid import uuid4

from sqlalchemy.exc import IntegrityError, OperationalError

from ...domain.schemas.agent_execution import AgentExecutionLimits
from ...domain.schemas.renewable_task_lease import RenewableTaskLease
from ...domain.schemas.task_budget import (
    TaskBudget,
    TaskBudgetLimits,
    TaskBudgetPolicy,
    TaskBudgetReservationKind,
    TaskBudgetState,
    normalize_task_budget_cost,
    task_budget_policy_fingerprint,
    task_budget_reservation_fingerprint as _reservation_fingerprint,
    renewable_resume_reservation_fingerprint,
)
from .contracts.fork import (
    ForkAdmission,
    ForkPlan,
    fork_plan_fingerprint,
    fork_runtime_seed_payload,
)
from .contracts.branch_resolution import (
    BranchDiscardResult,
    TaskAdoptionResult,
)
from .contracts.aggregate import (
    AggregateAdmission,
    aggregate_fingerprint,
    aggregate_plan_fingerprint,
)
from .contracts.retry import (
    RetryAdmission,
    RetryPlan,
    retry_plan_fingerprint,
    retry_value_fingerprint,
)
from .serialization import to_json_safe
from .safe_point_reconstruction import (
    SafePointReconstructionError,
    reconstruct_r7c_safe_point_in_uow,
    recovery_receipt_payload,
    recovery_safe_point_fingerprint,
)
from .waiting_checkpoint import (
    WaitingCheckpointConflictError,
    stage_waiting_checkpoint,
    verify_committed_waiting_checkpoint,
)


PERSONAL_SQLITE_ROOT_OWNER_KEY = "_personal_sqlite_root_owner"


class TaskBudgetError(RuntimeError):
    code = "TASK_BUDGET_ERROR"

    def __init__(self, message: str):
        super().__init__(f"{self.code}: {message}")


class TaskBudgetRequiredError(TaskBudgetError):
    code = "TASK_BUDGET_REQUIRED"


class TaskBudgetLegacyUninitializedError(TaskBudgetRequiredError):
    code = "TASK_BUDGET_LEGACY_UNINITIALIZED"


class TaskBudgetClosedError(TaskBudgetError):
    code = "TASK_BUDGET_CLOSED"


class TaskBudgetExceededError(TaskBudgetError):
    code = "TASK_BUDGET_EXCEEDED"


class TaskBudgetConflictError(TaskBudgetError):
    code = "TASK_BUDGET_CONFLICT"


class AgentSelectionConflictError(TaskBudgetConflictError):
    code = "AGENT_SELECTION_CONFLICT"


class TaskBudgetIncarnationChangedError(TaskBudgetConflictError):
    code = "USER_BUDGET_TASKBUDGET_INCARCATION_CHANGED"


class TaskBudgetLegacyBecameEnrolledError(TaskBudgetConflictError):
    code = "USER_BUDGET_LEGACY_TASK_BECAME_ENROLLED"


class TaskBudgetUnsupportedLegacyMirrorError(TaskBudgetError):
    code = "USER_BUDGET_UNSUPPORTED_LEGACY_MIRROR"


class _TaskActivationEligibilityError(TaskBudgetError):
    """Private TBO-2 activation denial with deterministic disposition code."""

    def __init__(self, code: str, task_id: str) -> None:
        self.code = str(code)
        super().__init__(
            f"AgentTask {task_id} is ineligible for new execution activation"
        )


class DelegationDepthExceededError(TaskBudgetError):
    code = "DELEGATION_DEPTH_EXCEEDED"


class AgentDelegationCycleError(TaskBudgetError):
    code = "AGENT_DELEGATION_CYCLE"


class ForkConsumeError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class ForkConsumeRejected(ForkConsumeError):
    pass


class ForkConsumeDeferred(ForkConsumeError):
    pass


class ForkConsumeConflict(ForkConsumeError):
    pass


class RetryConsumeError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class RetryConsumeRejected(RetryConsumeError):
    pass


class RetryConsumeDeferred(RetryConsumeError):
    pass


class RetryConsumeConflict(RetryConsumeError):
    pass


class BranchResolutionError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class AggregateAdmissionError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True, slots=True)
class DelegationAdmission:
    task_id: str
    parent_execution_id: str | None
    branch_id: str | None
    child_agent_id: str
    delegation_depth: int
    ancestor_execution_ids: tuple[str, ...]
    ancestor_agent_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class InitialExecutionAdmission:
    task_id: str
    branch_id: str
    branch_revision: int
    execution_id: str
    execution_revision: int
    lease: RenewableTaskLease | None = None
    already_admitted: bool = False


@dataclass(frozen=True, slots=True)
class RootExecutionAdmission(InitialExecutionAdmission):
    """The first execution, which also creates the root branch."""


_EXECUTION_JSON_FIELDS = frozenset({
    "request",
    "result",
    "context_state",
    "transcript",
    "inference_request",
    "inference_response",
})
_TASK_JSON_FIELDS = frozenset({"wait_reasons", "input", "output"})
_TASK_TERMINAL_STATES = frozenset({"COMPLETED", "FAILED", "CANCELLED"})


def _normalize_execution_store_values(
    values: dict[str, Any],
) -> dict[str, Any]:
    state = values.get("context_state")
    if isinstance(state, Mapping) and any(k in state for k in ("_uar_fresh_lease", "_uar_runner_claim", "_uar_runner_seed")):
        raise TaskBudgetConflictError("Fresh taskless lease provenance is reserved.")
    normalized = dict(values)
    for field in _EXECUTION_JSON_FIELDS:
        if field in normalized:
            normalized[field] = to_json_safe(
                normalized[field],
                path=f"agent_executions.{field}",
            )
    return normalized


def _normalize_task_store_values(
    values: dict[str, Any],
) -> dict[str, Any]:
    normalized = dict(values)
    for field in _TASK_JSON_FIELDS:
        if field in normalized:
            normalized[field] = to_json_safe(
                normalized[field],
                path=f"agent_tasks.{field}",
            )
    return normalized




def _root_branch_id(task_id: str) -> str:
    digest = hashlib.sha256(task_id.encode("utf-8")).hexdigest()[:40]
    return f"r8_root_{digest}"


def _budget_from_record(record) -> TaskBudget:
    limits = TaskBudgetLimits(
        max_total_executions=record.max_total_executions,
        max_active_executions=record.max_active_executions,
        max_active_branches=record.max_active_branches,
        max_parallel_agents=record.max_parallel_agents,
        max_total_tool_calls=record.max_total_tool_calls,
        max_total_inference_calls=record.max_total_inference_calls,
        max_total_tokens=record.max_total_tokens,
        max_total_cost_usd=record.max_total_cost_usd,
        max_delegation_depth=record.max_delegation_depth,
    )
    return TaskBudget(
        task_id=record.task_id,
        revision=record.revision,
        state=record.state,
        limits=limits,
        policy_version=record.policy_version,
        policy_fingerprint=record.policy_fingerprint,
        deny_recursive_agent_cycle=record.deny_recursive_agent_cycle,
        used_executions=record.used_executions,
        active_executions=record.active_executions,
        active_branches=record.active_branches,
        active_parallel_agents=record.active_parallel_agents,
        used_tool_calls=record.used_tool_calls,
        used_inference_calls=record.used_inference_calls,
        used_tokens=record.used_tokens,
        used_cost_usd=record.used_cost_usd,
        created_at=getattr(record, "created_at", None),
        updated_at=getattr(record, "updated_at", None),
        closed_at=getattr(record, "closed_at", None),
    )


async def reconcile_multibranch_task_activity_in_uow(
    uow,
    *,
    task_id: str,
    locked_task=None,
):
    """Derive only nonterminal R8 activity from OPEN branch heads.

    Returns None only when the AgentTask CAS loses and the caller should retry
    or roll back its surrounding authority transaction.
    """

    task = locked_task
    if task is None:
        task = await uow.agents.get_task_for_update(task_id)
    if task is None:
        raise TaskBudgetRequiredError(f"Unknown AgentTask: {task_id}")
    if str(task.id) != str(task_id):
        raise TaskBudgetConflictError(
            "Locked AgentTask does not match activity task_id."
        )
    current_task_state = str(task.status)
    if current_task_state in _TASK_TERMINAL_STATES:
        return task

    branches = await uow.agents.list_task_branches(task_id)
    if len(branches) <= 1:
        return task

    current_executions = []
    for branch in branches:
        if str(branch.resolution_state) != "OPEN":
            continue
        execution_id = branch.current_execution_id
        if execution_id is None:
            continue
        execution = await uow.agents.get_execution(execution_id)
        if (
            execution is None
            or execution.task_id != task_id
            or execution.branch_id != branch.branch_id
        ):
            raise TaskBudgetConflictError(
                "TaskBranch current_execution_id has invalid durable lineage."
            )
        current_executions.append(execution)

    target_state: str | None = None
    wait_reasons: list[str] = []
    if any(
        str(execution.state) in {"CREATED", "RUNNING"}
        for execution in current_executions
    ):
        target_state = "RUNNING"
    else:
        waiting_reasons: set[str] = set()
        for execution in current_executions:
            state = str(execution.state)
            if state not in {"WAITING", "WAITING_FOR_CONNECTION"}:
                continue
            reason = str(execution.wait_reason or "")
            if not reason and state == "WAITING_FOR_CONNECTION":
                reason = "CONNECTION"
            if reason:
                waiting_reasons.add(reason)
        if waiting_reasons:
            target_state = "WAITING"
            wait_reasons = sorted(waiting_reasons)

    # All OPEN branch heads terminal (or unresolved/missing heads): R9 owns
    # result resolution. Preserve the existing nonterminal Task + OPEN budget.
    if target_state is None:
        return task

    current_reasons = sorted(str(item) for item in (task.wait_reasons or []))
    if (
        current_task_state == target_state
        and current_reasons == wait_reasons
    ):
        return task

    updated = await uow.agents.compare_and_set_task_activity(
        task_id,
        int(task.revision),
        target_state=target_state,
        wait_reasons=wait_reasons,
    )
    return updated


async def prepare_resume_capacity_in_uow(
    uow,
    *,
    task_id: str,
    execution_id: str,
    source_revision: int,
    delegated: bool,
    renewable_lease: RenewableTaskLease | None = None,
    resume_claim_id: str | None = None,
) -> TaskBudget:
    """Stage R7-F resume capacity inside the caller's transaction.

    This primitive deliberately does not mutate AgentExecution and does not
    commit. The caller must couple the staged TaskBudget/reservation writes
    with its own WAITING -> RUNNING authority CAS.
    """

    if source_revision < 0:
        raise ValueError("source_revision must be non-negative")

    task = await uow.agents.get_task(task_id)
    if task is None:
        raise TaskBudgetRequiredError(f"Unknown AgentTask: {task_id}")
    if str(task.status) in _TASK_TERMINAL_STATES:
        raise TaskBudgetClosedError(
            f"Terminal AgentTask cannot resume execution: {task_id}"
        )

    budget_record = await uow.agents.get_task_budget(task_id)
    if budget_record is None:
        if await uow.agents.has_execution_for_task(task_id):
            raise TaskBudgetLegacyUninitializedError(
                "Task has durable execution history but no TaskBudget."
            )
        raise TaskBudgetRequiredError(f"TaskBudget missing: {task_id}")

    budget = _budget_from_record(budget_record)
    expected_generation = int(budget_record.incarnation_generation)
    if budget.state is not TaskBudgetState.OPEN:
        raise TaskBudgetClosedError(f"TaskBudget is CLOSED: {task_id}")

    reservation_key = f"{execution_id}:{source_revision}"
    payload = {
        "execution_id": execution_id,
        "source_revision": source_revision,
        "delegated": delegated,
    }
    if renewable_lease is not None:
        if (delegated != renewable_lease.delegated or renewable_lease.task_id != task_id
                or (renewable_lease.execution_id is not None and renewable_lease.execution_id != execution_id)
                or renewable_lease.task_budget_incarnation_generation != expected_generation
                or not resume_claim_id):
            raise TaskBudgetConflictError("Renewable resume capacity scope changed.")
        fingerprint = renewable_resume_reservation_fingerprint(
            execution_id, source_revision, renewable_lease, resume_claim_id)
    else:
        fingerprint = _reservation_fingerprint(
            TaskBudgetReservationKind.RESUME_EXECUTION, reservation_key, payload)
    existing = await uow.agents.get_task_budget_reservation(
        task_id,
        TaskBudgetReservationKind.RESUME_EXECUTION.value,
        reservation_key,
        expected_incarnation_generation=expected_generation,
    )
    if existing is not None:
        if existing.payload_fingerprint != fingerprint:
            raise TaskBudgetConflictError(
                "resume reservation_key was reused with a different payload"
            )
        raise TaskBudgetConflictError(
            "resume capacity reservation already exists before execution claim"
        )

    if budget.active_executions >= budget.limits.max_active_executions:
        raise TaskBudgetExceededError("max_active_executions reached")
    if (
        delegated
        and budget.active_parallel_agents >= budget.limits.max_parallel_agents
    ):
        raise TaskBudgetExceededError("max_parallel_agents reached")

    updated = await uow.agents.compare_and_set_task_budget(
        task_id,
        budget.revision,
        {
            "active_executions": budget.active_executions + 1,
            "active_parallel_agents": (
                budget.active_parallel_agents + 1
                if delegated
                else budget.active_parallel_agents
            ),
        },
        expected_incarnation_generation=expected_generation,
    )
    if updated is None:
        raise TaskBudgetConflictError(
            f"Stale TaskBudget revision during resume: {task_id}@{budget.revision}"
        )

    await uow.agents.save_task_budget_reservation(
        {
            "task_id": task_id,
            "kind": TaskBudgetReservationKind.RESUME_EXECUTION.value,
            "reservation_key": reservation_key,
            "payload_fingerprint": fingerprint,
            "task_budget_incarnation_generation": expected_generation,
        }
    )
    return _budget_from_record(updated)


class TaskBudgetService:
    """Durable TaskBudget policy and transaction coordinator.

    R5-B exposes reservation primitives only.  R5-C is responsible for wiring
    them into AgentRuntime state transitions.
    """

    def __init__(
        self,
        uow_factory,
        *,
        default_limits: TaskBudgetLimits | None = None,
        default_policy: TaskBudgetPolicy | None = None,
        max_conflict_retries: int = 8,
        user_budget_dual_accounting=None,
        user_tool_quota_enabled: bool = False,
        user_inference_quota_enabled: bool = False,
        wall_clock: Callable[[], float] | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._default_limits = default_limits
        self._default_policy = default_policy
        self._max_conflict_retries = max(1, int(max_conflict_retries))
        self._user_budget_dual_accounting = user_budget_dual_accounting
        self._user_tool_quota_enabled = bool(user_tool_quota_enabled)
        self._user_inference_quota_enabled = bool(
            user_inference_quota_enabled
        )
        self._wall_clock = wall_clock or time.time
        self.personal_sqlite_process: tuple[str, str] | None = None

    @property
    def default_limits(self) -> TaskBudgetLimits | None:
        return self._default_limits

    @property
    def default_policy(self) -> TaskBudgetPolicy | None:
        return self._default_policy

    async def resolve_delegation_admission(
        self,
        task_id: str,
        *,
        parent_execution_id: str | None,
        child_agent_id: str,
    ) -> DelegationAdmission:
        """Derive delegation depth and Agent ancestry from durable lineage.

        Caller metadata is deliberately not accepted here.  R5-D treats
        AgentExecution.parent_execution_id + agent_id as the only ancestry
        authority that survives restart and multi-worker execution.
        """
        if not task_id:
            raise TaskBudgetRequiredError(
                "Delegated Agent execution requires a durable task_id."
            )
        if not child_agent_id:
            raise ValueError("child_agent_id must be non-empty")

        async with self._uow_factory() as uow:
            budget_record = await uow.agents.get_task_budget(task_id)
            if budget_record is None:
                if await uow.agents.has_execution_for_task(task_id):
                    raise TaskBudgetLegacyUninitializedError(
                        "Task has durable execution history but no TaskBudget."
                    )
                raise TaskBudgetRequiredError(
                    f"TaskBudget missing: {task_id}"
                )
            budget = _budget_from_record(budget_record)
            self._require_open(budget)

            if parent_execution_id is None:
                admission = DelegationAdmission(
                    task_id=task_id,
                    parent_execution_id=None,
                    branch_id=None,
                    child_agent_id=child_agent_id,
                    delegation_depth=0,
                    ancestor_execution_ids=(),
                    ancestor_agent_ids=(),
                )
                await uow.commit()
                return admission

            admission = await self._resolve_child_lineage(
                uow, task_id, budget, parent_execution_id, child_agent_id,
            )
            await uow.commit()
            return admission

    async def _resolve_child_lineage(self, uow, task_id, budget, parent_execution_id, child_agent_id):
        ancestor_execution_ids: list[str] = []
        ancestor_agent_ids: list[str] = []
        seen_execution_ids: set[str] = set()
        durable_branch_id: str | None = None
        current_execution_id: str | None = parent_execution_id

        while current_execution_id is not None:
            if current_execution_id in seen_execution_ids:
                raise TaskBudgetConflictError(
                    "Durable Agent delegation lineage contains an "
                    "execution-id cycle."
                )
            seen_execution_ids.add(current_execution_id)

            execution = await uow.agents.get_execution(
                current_execution_id
            )
            if execution is None:
                raise TaskBudgetConflictError(
                    "Delegation parent execution does not exist: "
                    f"{current_execution_id}"
                )
            if execution.task_id != task_id:
                raise TaskBudgetConflictError(
                    "Delegation parent belongs to a different AgentTask."
                )
            if not execution.branch_id:
                raise TaskBudgetConflictError(
                    "Delegation parent has no normalized TaskBranch."
                )
            if durable_branch_id is None:
                durable_branch_id = str(execution.branch_id)
            elif str(execution.branch_id) != durable_branch_id:
                raise TaskBudgetConflictError(
                    "Delegation ancestry crosses TaskBranch boundaries."
                )

            ancestor_execution_ids.append(execution.id)
            ancestor_agent_ids.append(execution.agent_id)

            # Every durable AgentExecution on this Task was admitted
            # through used_executions. Exceeding that count proves the
            # lineage graph is inconsistent even before a cycle repeats.
            if len(ancestor_execution_ids) > budget.used_executions:
                raise TaskBudgetConflictError(
                    "Durable Agent delegation lineage exceeds the "
                    "TaskBudget execution history."
                )

            current_execution_id = execution.parent_execution_id

        delegation_depth = len(ancestor_execution_ids)
        if (
            delegation_depth
            > budget.limits.max_delegation_depth
        ):
            raise DelegationDepthExceededError(
                f"delegation_depth={delegation_depth} exceeds "
                f"{budget.limits.max_delegation_depth}"
            )

        if (
            budget.deny_recursive_agent_cycle
            and child_agent_id in ancestor_agent_ids
        ):
            raise AgentDelegationCycleError(
                f"Agent '{child_agent_id}' already exists in durable "
                "delegation ancestry."
            )

        if durable_branch_id is None:
            raise TaskBudgetConflictError(
                "Delegated execution could not resolve durable branch."
            )
        branch = await uow.agents.get_task_branch(durable_branch_id)
        if (
            branch is None
            or branch.task_id != task_id
            or str(branch.resolution_state) != "OPEN"
        ):
            raise TaskBudgetConflictError(
                "Delegated execution requires an OPEN normalized "
                "TaskBranch."
            )

        return DelegationAdmission(
            task_id=task_id,
            parent_execution_id=parent_execution_id,
            branch_id=durable_branch_id,
            child_agent_id=child_agent_id,
            delegation_depth=delegation_depth,
            ancestor_execution_ids=tuple(ancestor_execution_ids),
            ancestor_agent_ids=tuple(ancestor_agent_ids),
        )


    async def create_task_with_budget(
        self,
        task_values: dict[str, Any],
        *,
        limits: TaskBudgetLimits | None = None,
        policy: TaskBudgetPolicy | None = None,
        identity=None,
        selection=None,
        selection_agent_digest: str | None = None,
        personal_agent_admission: bool = False,
    ):
        """Atomically persist one AgentTask, TaskBudget and optional UBQ binding."""
        task_id = str(task_values.get("id") or "")
        if not task_id:
            raise ValueError("task_values.id must be non-empty")
        limits = limits or self._default_limits
        policy = policy or self._default_policy
        if limits is None or policy is None:
            raise TaskBudgetRequiredError(
                "Task creation requires an application TaskBudget policy."
            )

        fingerprint = task_budget_policy_fingerprint(limits, policy)
        normalized_task = dict(task_values)
        for field in ("wait_reasons", "input", "output"):
            if field in normalized_task:
                normalized_task[field] = to_json_safe(
                    normalized_task[field],
                    path=f"agent_tasks.{field}",
                )

        dual = self._user_budget_dual_accounting
        async with self._uow_factory() as uow:
            parent_task_id = normalized_task.get("parent_task_id")
            if parent_task_id is not None:
                parent_task_id = str(parent_task_id)

            enrollment_resolution = None
            if dual is not None and dual.enabled:
                if identity is None:
                    raise TaskBudgetConflictError(
                        "UBQ-2 enrollment requires authenticated Identity."
                    )
                # SQLite UBQ authority requires BEGIN IMMEDIATE before the
                # first owner/policy/binding authority read.
                await uow.user_budgets.begin_write_intent()
                enrollment_resolution = await dual.prepare_enrollment_in_uow(
                    uow,
                    parent_task_id=parent_task_id,
                    identity=identity,
                )

            if personal_agent_admission and selection is None:
                from ...application.personal_agents import validate_owner_agent_configuration
                if (identity is None or identity.auth_type != "jwt" or not identity.user_id
                        or normalized_task.get("created_by") != identity.user_id):
                    raise PermissionError("Owner Task admission required.")
                row = await uow.agents.lock_new_personal_agent(
                    identity.user_id, normalized_task["assigned_agent_id"])
                await uow.agents.require_personal_session_member(
                    identity.user_id, normalized_task["session_id"], normalized_task["assigned_agent_id"])
                if row is not None:
                    canonical = validate_owner_agent_configuration(row, identity.user_id)
                    if canonical["canonical_digest"] != selection_agent_digest:
                        raise AgentSelectionConflictError("Loaded Agent differs from stored definition.")

            if selection is not None:
                from ...application.personal_agents import validate_owner_agent_configuration
                if (identity is None or identity.auth_type != "jwt" or not identity.user_id
                        or normalized_task.get("created_by") != identity.user_id
                        or parent_task_id is not None):
                    raise PermissionError("Owner root Task selection required.")
                row, target = await uow.agents.lock_selection_for_task(
                    identity.user_id, selection.selection_id,
                    normalized_task["session_id"], normalized_task["assigned_agent_id"])
                if not row.enabled:
                    raise PermissionError("Agent selection disabled.")
                if (row.revision != selection.expected_revision
                        or row.agent_id != normalized_task["assigned_agent_id"]):
                    raise AgentSelectionConflictError("Agent selection changed.")
                canonical = validate_owner_agent_configuration(target, identity.user_id)
                if canonical["canonical_digest"] != selection_agent_digest:
                    raise AgentSelectionConflictError("Loaded Agent differs from selected definition.")

            if parent_task_id is not None:
                parent = await uow.agents.lock_task_gc_serialization_fence(
                    parent_task_id
                )
                if parent is None:
                    raise TaskBudgetConflictError(
                        f"Parent AgentTask not found: {parent_task_id}"
                    )

            if await uow.agents.get_task(task_id) is not None:
                raise TaskBudgetConflictError(
                    f"AgentTask already exists: {task_id}"
                )

            task = await uow.agents.save_task(normalized_task)
            await uow.agents.save_task_budget(
                self._new_budget_values(
                    task_id,
                    limits,
                    policy,
                    fingerprint,
                )
            )
            if enrollment_resolution is not None:
                await dual.bind_prepared_task_in_uow(
                    uow,
                    task_id=task_id,
                    resolution=enrollment_resolution,
                )
            await uow.commit()
            return task

    @staticmethod
    async def _require_admitted_agent_in_uow(uow, task, owner_user_id, admitted_agent):
        """Validate a pinned physical Agent under the current Task/Owner fence."""
        from ...application.personal_agents import validate_owner_agent_configuration
        agent_id, digest, required = admitted_agent
        if not owner_user_id or task.assigned_agent_id != agent_id:
            raise PermissionError("Agent Task assignment changed.")
        row = await uow.agents.lock_admitted_personal_agent(owner_user_id, agent_id)
        if row is None and required:
            raise PermissionError("Admitted Agent unavailable.")
        if row is not None and validate_owner_agent_configuration(
            row, owner_user_id
        )["canonical_digest"] != digest:
            raise PermissionError("Admitted Agent definition changed.")
        await uow.agents.require_personal_session_member(
            owner_user_id, task.session_id, agent_id)

    async def transition_task(
        self,
        task_id: str,
        *,
        allowed_source_states: Sequence[str],
        target_state: str,
        values: dict[str, Any] | None = None,
        owner_user_id: str | None = None,
        admitted_agent: tuple[str, str, bool] | None = None,
    ):
        """CAS one nonterminal AgentTask while TaskBudget remains OPEN.

        If a concurrent terminal transition already won, return that durable
        winner unchanged so stale completion/start logic cannot resurrect it.
        """
        target_state = str(target_state)
        if target_state in _TASK_TERMINAL_STATES:
            raise ValueError(
                "terminal target requires terminalize_task()"
            )
        allowed = {str(item) for item in allowed_source_states}
        if not allowed:
            raise ValueError("allowed_source_states must not be empty")
        normalized = _normalize_task_store_values(values or {})
        normalized["status"] = target_state

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    if owner_user_id is None:
                        task = await uow.agents.get_task_for_update(task_id)
                    else:
                        await uow.agents.lock_task_gc_serialization_fence(task_id)
                        task = await uow.agents.get_owned_task_for_update(task_id, owner_user_id)
                        if not owner_user_id or task is None:
                            raise PermissionError("Agent task access denied.")
                    if task is None:
                        raise TaskBudgetRequiredError(
                            f"Unknown AgentTask: {task_id}"
                        )
                    current_state = str(task.status)
                    if current_state in _TASK_TERMINAL_STATES:
                        await uow.commit()
                        return task

                    budget_record = await uow.agents.get_task_budget_for_update(
                        task_id
                    )
                    if budget_record is None:
                        if await uow.agents.has_execution_for_task(task_id):
                            raise TaskBudgetLegacyUninitializedError(
                                "Task has durable execution history but no "
                                "TaskBudget."
                            )
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    budget = _budget_from_record(budget_record)
                    self._require_open(budget)

                    if current_state not in allowed and current_state != target_state:
                        raise TaskBudgetConflictError(
                            f"AgentTask {task_id} is {current_state}, "
                            f"expected one of {sorted(allowed)}"
                        )

                    # TBO-2 new-Execution activation eligibility is authoritative
                    # only at the locked durable ASSIGNED -> RUNNING seam.
                    # Preserve an idempotent RUNNING winner before consulting
                    # horizon policy so an already-activated Task is never
                    # retroactively denied.
                    if target_state == "RUNNING" and current_state == target_state:
                        if owner_user_id is not None:
                            raise ValueError("Agent task is already running.")
                        await uow.commit()
                        return task

                    if current_state == "ASSIGNED" and target_state == "RUNNING":
                        if admitted_agent is not None:
                            await self._require_admitted_agent_in_uow(
                                uow, task, owner_user_id, admitted_agent)
                            if await uow.agents.has_execution_for_task(task_id):
                                raise ValueError("Task already has execution history; use recovery.")
                        now = float(self._wall_clock())
                        task_horizon_at = getattr(task, "task_horizon_at", None)
                        if (
                            task_horizon_at is not None
                            and now >= float(task_horizon_at)
                        ):
                            raise _TaskActivationEligibilityError(
                                "TASK_HORIZON_EXPIRED",
                                task_id,
                            )
                        review_horizon_at = getattr(
                            task,
                            "review_horizon_at",
                            None,
                        )
                        if (
                            review_horizon_at is not None
                            and now >= float(review_horizon_at)
                        ):
                            raise _TaskActivationEligibilityError(
                                "REVIEW_REQUIRED",
                                task_id,
                            )

                    if target_state == "WAITING":
                        branches = await uow.agents.list_task_branches(task_id)
                        if len(branches) > 1:
                            aggregate = (
                                await reconcile_multibranch_task_activity_in_uow(
                                    uow,
                                    task_id=task_id,
                                    locked_task=task,
                                )
                            )
                            if aggregate is None:
                                await uow.rollback()
                                continue
                            await uow.commit()
                            return aggregate

                    if current_state == target_state:
                        await uow.commit()
                        return task

                    updated = await uow.agents.compare_and_set_task(
                        task_id,
                        task.revision,
                        normalized,
                    )
                    if updated is None:
                        await uow.rollback()
                        continue
                    await uow.commit()
                    return updated
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            f"AgentTask CAS conflicts exhausted for {task_id}"
        )

    async def terminalize_task(
        self,
        task_id: str,
        *,
        allowed_source_states: Sequence[str],
        target_state: str,
        values: dict[str, Any] | None = None,
    ):
        """Atomically terminalize AgentTask, TaskBudget and resumability."""

        target_state = str(target_state)
        if target_state not in _TASK_TERMINAL_STATES:
            raise ValueError(
                "target_state must be COMPLETED, FAILED or CANCELLED"
            )
        allowed = {str(item) for item in allowed_source_states}
        if not allowed:
            raise ValueError("allowed_source_states must not be empty")
        normalized = _normalize_task_store_values(values or {})
        normalized["status"] = target_state

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    # P1G serialization order starts with a real Task writer
                    # fence.  SQLite obtains it through the repository no-op
                    # UPDATE; row-locking dialects use the existing FOR UPDATE.
                    task = await uow.agents.lock_task_gc_serialization_fence(
                        task_id
                    )
                    if task is None:
                        raise TaskBudgetRequiredError(
                            f"Unknown AgentTask: {task_id}"
                        )
                    budget_record = await uow.agents.get_task_budget_for_update(
                        task_id
                    )
                    if budget_record is None:
                        if await uow.agents.has_execution_for_task(task_id):
                            raise TaskBudgetLegacyUninitializedError(
                                "Task has durable execution history but no "
                                "TaskBudget."
                            )
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    budget = _budget_from_record(budget_record)
                    expected_generation = int(
                        budget_record.incarnation_generation
                    )
                    current_state = str(task.status)
                    now_utc = datetime.now(timezone.utc)

                    if current_state in _TASK_TERMINAL_STATES:
                        if budget.state is TaskBudgetState.OPEN:
                            closed = (
                                await uow.agents.compare_and_set_task_budget(
                                    task_id,
                                    budget.revision,
                                    {
                                        "state": TaskBudgetState.CLOSED.value,
                                        "closed_at": now_utc,
                                    },
                                    expected_incarnation_generation=(
                                        expected_generation
                                    ),
                                )
                            )
                            if closed is None:
                                await uow.rollback()
                                continue
                        # Do not reinterpret repeated terminalization as a
                        # historical orphan-claim cleanup pass.
                        await uow.commit()
                        return task

                    if budget.state is not TaskBudgetState.OPEN:
                        raise TaskBudgetConflictError(
                            "Nonterminal AgentTask has CLOSED TaskBudget."
                        )

                    branches = await uow.agents.list_task_branches(task_id)
                    if len(branches) > 1:
                        aggregate = (
                            await reconcile_multibranch_task_activity_in_uow(
                                uow,
                                task_id=task_id,
                                locked_task=task,
                            )
                        )
                        if aggregate is None:
                            await uow.rollback()
                            continue
                        await uow.commit()
                        return aggregate

                    if current_state not in allowed:
                        raise TaskBudgetConflictError(
                            f"AgentTask {task_id} is {current_state}, "
                            f"expected one of {sorted(allowed)}"
                        )

                    claims = (
                        await uow.agents
                        .list_created_resume_claims_for_task_for_update(task_id)
                    )
                    updated_task = await uow.agents.compare_and_set_task(
                        task_id,
                        task.revision,
                        normalized,
                    )
                    if updated_task is None:
                        await uow.rollback()
                        continue

                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            task_id,
                            budget.revision,
                            {
                                "state": TaskBudgetState.CLOSED.value,
                                "closed_at": now_utc,
                            },
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    claim_conflict = False
                    for claim in claims:
                        changed = await uow.agents.compare_and_set_resume_claim(
                            claim.claim_id,
                            int(claim.revision),
                            "CREATED",
                            {
                                "state": "REJECTED",
                                "rejection_code": "TASK_RESOLVED",
                                "rejected_at": now_utc,
                            },
                        )
                        if changed is None:
                            claim_conflict = True
                            break
                    if claim_conflict:
                        await uow.rollback()
                        continue

                    await uow.commit()
                    return updated_task
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            f"AgentTask/TaskBudget terminal CAS conflicts exhausted for "
            f"{task_id}"
        )
    async def _load_interrupted_personal_root(self, uow, task_id, branch):
        if branch is None or not branch.current_execution_id:
            return None
        execution = await uow.agents.get_execution_for_update(branch.current_execution_id)
        if (execution is None or execution.task_id != task_id
                or execution.branch_id != branch.branch_id
                or execution.parent_execution_id is not None
                or execution.retry_of_execution_id is not None
                or execution.base_execution_id is not None
                or execution.current_checkpoint_id is not None
                or execution.owner_instance_id is not None
                or execution.lease_generation != 0
                or execution.state != "RUNNING" or execution.revision != 1):
            return None
        previous = (execution.context_state or {}).get(PERSONAL_SQLITE_ROOT_OWNER_KEY)
        profile, current = self.personal_sqlite_process
        if (isinstance(previous, list) and len(previous) == 2
                and previous[0] == profile and isinstance(previous[1], str)
                and len(previous[1]) == 32 and previous[1] != current):
            return execution
        return None

    async def cancel_task(
        self,
        task_id: str,
        *,
        values: dict[str, Any] | None = None,
        owner_user_id: str | None = None,
    ):
        """Cancel Task authority and release provably inactive executions."""

        normalized = _normalize_task_store_values(values or {})
        normalized["status"] = "CANCELLED"

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    # Frozen P1G/R8 order:
                    # Task writer fence -> TaskBudget -> sorted Branches ->
                    # relevant Executions -> CREATED claims -> CAS mutations.
                    task = await uow.agents.lock_task_gc_serialization_fence(
                        task_id
                    )
                    if owner_user_id is not None:
                        if not owner_user_id or await uow.agents.get_owned_task_for_update(
                            task_id, owner_user_id
                        ) is None:
                            raise PermissionError("Agent task access denied.")
                    if task is None:
                        raise TaskBudgetRequiredError(
                            f"Unknown AgentTask: {task_id}"
                        )
                    budget_record = await uow.agents.get_task_budget_for_update(
                        task_id
                    )
                    if budget_record is None:
                        if await uow.agents.has_execution_for_task(task_id):
                            raise TaskBudgetLegacyUninitializedError(
                                "Task has durable execution history but no "
                                "TaskBudget."
                            )
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    budget = _budget_from_record(budget_record)
                    expected_generation = int(
                        budget_record.incarnation_generation
                    )
                    current_state = str(task.status)

                    # A different terminal winner remains authoritative.
                    if (
                        current_state in _TASK_TERMINAL_STATES
                        and current_state != "CANCELLED"
                    ):
                        if budget.state is TaskBudgetState.OPEN:
                            closed = await uow.agents.compare_and_set_task_budget(
                                task_id,
                                budget.revision,
                                {
                                    "state": TaskBudgetState.CLOSED.value,
                                    "closed_at": datetime.now(timezone.utc),
                                },
                                expected_incarnation_generation=expected_generation,
                            )
                            if closed is None:
                                await uow.rollback()
                                continue
                        await uow.commit()
                        return task

                    if (
                        current_state not in _TASK_TERMINAL_STATES
                        and current_state
                        not in {"ASSIGNED", "RUNNING", "WAITING"}
                    ):
                        raise TaskBudgetConflictError(
                            f"AgentTask {task_id} is {current_state}, "
                            "expected ASSIGNED/RUNNING/WAITING."
                        )
                    if (
                        current_state != "CANCELLED"
                        and budget.state is not TaskBudgetState.OPEN
                    ):
                        raise TaskBudgetConflictError(
                            "Nonterminal AgentTask has CLOSED TaskBudget."
                        )

                    now_utc = datetime.now(timezone.utc)
                    cancelled_forks = 0
                    cancelled_retries = 0
                    cancelled_aggregates = 0
                    cancelled_delegated = 0

                    # Lock every TaskBranch once, in canonical branch_id order,
                    # before reading admission-backed execution authority.
                    locked_branches = (
                        await uow.agents.list_task_branches_for_update(task_id)
                    )
                    branch_map = {
                        item.branch_id: item for item in locked_branches
                    }
                    interrupted_root = None
                    if (owner_user_id and self.personal_sqlite_process is not None
                            and current_state in {"RUNNING", "CANCELLED"}):
                        interrupted_root = await self._load_interrupted_personal_root(
                            uow, task_id, branch_map.get(_root_branch_id(task_id))
                        )

                    fork_candidates = []
                    receipts = await uow.agents.list_task_fork_admissions(
                        task_id
                    )
                    for receipt in receipts:
                        branch = branch_map.get(receipt.branch_id)
                        execution = await uow.agents.get_execution_for_update(
                            receipt.execution_id
                        )
                        if branch is None or execution is None:
                            raise TaskBudgetConflictError(
                                "ForkAdmission durable graph is incomplete "
                                f"for {receipt.execution_id}."
                            )

                        exact_preactivation = (
                            branch.task_id == task_id
                            and branch.current_execution_id
                            == receipt.execution_id
                            and receipt.source_branch_id
                            == branch.parent_branch_id
                            and receipt.source_execution_id
                            == branch.base_execution_id
                            and receipt.source_checkpoint_id
                            == branch.base_checkpoint_id
                            and execution.task_id == task_id
                            and execution.branch_id == receipt.branch_id
                            and execution.base_execution_id
                            == receipt.source_execution_id
                            and execution.base_checkpoint_id
                            == receipt.source_checkpoint_id
                            and execution.retry_of_execution_id is None
                            and str(execution.state) == "RUNNING"
                            and int(execution.revision) == 1
                            and execution.current_checkpoint_id is None
                            and execution.bound_client_id is None
                            and execution.bound_connection_id is None
                        )
                        if exact_preactivation:
                            fork_candidates.append((receipt, execution))

                    retry_candidates = []
                    retry_receipts = (
                        await uow.agents.list_task_retry_admissions(task_id)
                    )
                    for receipt in retry_receipts:
                        branch = branch_map.get(receipt.branch_id)
                        execution = await uow.agents.get_execution_for_update(
                            receipt.execution_id
                        )
                        if branch is None or execution is None:
                            raise TaskBudgetConflictError(
                                "RetryAdmission durable graph is incomplete "
                                f"for {receipt.execution_id}."
                            )
                        exact_preactivation = (
                            branch.task_id == task_id
                            and branch.current_execution_id
                            == receipt.execution_id
                            and execution.task_id == task_id
                            and execution.branch_id == receipt.branch_id
                            and execution.retry_of_execution_id
                            == receipt.source_execution_id
                            and str(execution.state) == "RUNNING"
                            and int(execution.revision) == 1
                            and execution.current_checkpoint_id is None
                            and execution.bound_client_id is None
                            and execution.bound_connection_id is None
                        )
                        if exact_preactivation:
                            retry_candidates.append((receipt, execution))

                    aggregate_candidates = []
                    aggregate_receipts = (
                        await uow.agents.list_task_aggregate_admissions(task_id)
                    )
                    for receipt in aggregate_receipts:
                        branch = branch_map.get(receipt.target_branch_id)
                        execution = await uow.agents.get_execution_for_update(
                            receipt.execution_id
                        )
                        if branch is None or execution is None:
                            raise TaskBudgetConflictError(
                                "AggregateAdmission durable graph is incomplete "
                                f"for {receipt.execution_id}."
                            )
                        exact_preactivation = (
                            branch.task_id == task_id
                            and branch.current_execution_id
                            == receipt.execution_id
                            and execution.task_id == task_id
                            and execution.branch_id
                            == receipt.target_branch_id
                            and execution.retry_of_execution_id is None
                            and str(execution.state) == "RUNNING"
                            and int(execution.revision) == 1
                            and execution.current_checkpoint_id is None
                            and execution.bound_client_id is None
                            and execution.bound_connection_id is None
                        )
                        if exact_preactivation:
                            aggregate_candidates.append((receipt, execution))

                    # All Task/Budget/Branch/Execution authority has now been
                    # read. Scan CREATED claims before the first mutation.
                    claims = ()
                    if current_state != "CANCELLED":
                        claims = (
                            await uow.agents
                            .list_created_resume_claims_for_task_for_update(
                                task_id
                            )
                        )

                    if interrupted_root is not None:
                        cancelled = await uow.agents.compare_and_set_execution(
                            interrupted_root.id,
                            interrupted_root.revision,
                            {
                                "state": "CANCELLED",
                                "error": "PERSONAL_ROOT_INTERRUPTED",
                                "completed_at": now_utc,
                            },
                        )
                        if cancelled is None:
                            await uow.rollback()
                            continue

                    for receipt, execution in fork_candidates:
                        cancelled = (
                            await uow.agents
                            .compare_and_set_fork_preactivation_cancel(
                                execution.id,
                                task_id=task_id,
                                branch_id=receipt.branch_id,
                                base_execution_id=receipt.source_execution_id,
                                base_checkpoint_id=receipt.source_checkpoint_id,
                                completed_at=now_utc,
                            )
                        )
                        if cancelled is None:
                            continue
                        cancelled_forks += 1
                        if execution.parent_execution_id is not None:
                            cancelled_delegated += 1

                    for receipt, execution in retry_candidates:
                        cancelled = (
                            await uow.agents
                            .compare_and_set_retry_preactivation_cancel(
                                execution.id,
                                task_id=task_id,
                                branch_id=receipt.branch_id,
                                source_execution_id=(
                                    receipt.source_execution_id
                                ),
                                completed_at=now_utc,
                            )
                        )
                        if cancelled is None:
                            continue
                        cancelled_retries += 1
                        if execution.parent_execution_id is not None:
                            cancelled_delegated += 1

                    for _receipt, execution in aggregate_candidates:
                        cancelled = await uow.agents.compare_and_set_execution(
                            execution.id,
                            1,
                            {
                                "state": "CANCELLED",
                                "wait_reason": None,
                                "wait_expires_at": None,
                                "error": (
                                    "TASK_CANCELLED_BEFORE_AGGREGATE_ACTIVATION"
                                ),
                                "completed_at": now_utc,
                            },
                        )
                        if cancelled is None:
                            continue
                        cancelled_aggregates += 1
                        if execution.parent_execution_id is not None:
                            cancelled_delegated += 1

                    cancelled_dormant = (
                        cancelled_forks
                        + cancelled_retries
                        + cancelled_aggregates
                    )
                    released_executions = cancelled_dormant + (interrupted_root is not None)
                    if budget.active_executions < released_executions:
                        raise TaskBudgetConflictError(
                            "Execution cancellation would underflow "
                            "active_executions."
                        )
                    if (
                        budget.active_parallel_agents
                        < cancelled_delegated
                    ):
                        raise TaskBudgetConflictError(
                            "Fork cancellation would underflow "
                            "active_parallel_agents."
                        )

                    updated_task = task
                    if current_state != "CANCELLED":
                        updated_task = await uow.agents.compare_and_set_task(
                            task_id,
                            task.revision,
                            normalized,
                        )
                        if updated_task is None:
                            await uow.rollback()
                            continue

                    budget_values = {
                        "state": TaskBudgetState.CLOSED.value,
                        "closed_at": (
                            budget.closed_at
                            if budget.closed_at is not None
                            else now_utc
                        ),
                        "active_executions": (
                            budget.active_executions - released_executions
                        ),
                        "active_parallel_agents": (
                            budget.active_parallel_agents
                            - cancelled_delegated
                        ),
                    }
                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            task_id,
                            budget.revision,
                            budget_values,
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    claim_conflict = False
                    for claim in claims:
                        changed = await uow.agents.compare_and_set_resume_claim(
                            claim.claim_id,
                            int(claim.revision),
                            "CREATED",
                            {
                                "state": "REJECTED",
                                "rejection_code": "TASK_RESOLVED",
                                "rejected_at": now_utc,
                            },
                        )
                        if changed is None:
                            claim_conflict = True
                            break
                    if claim_conflict:
                        await uow.rollback()
                        continue

                    await uow.commit()
                    return updated_task
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            f"AgentTask cancellation conflicts exhausted for {task_id}"
        )
    async def discard_branch(
        self,
        task_id: str,
        branch_id: str,
        *,
        target_user_id: str,
        require_active_owner: bool = False,
    ) -> BranchDiscardResult:
        """Atomically resolve one non-final OPEN branch as DISCARDED."""

        if not task_id or not branch_id or not target_user_id:
            raise BranchResolutionError(
                "BRANCH_RESOLUTION_CONFLICT",
                "Task, branch and principal identifiers are required.",
            )
        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    task = await uow.agents.lock_task_gc_serialization_fence(
                        task_id
                    )
                    if require_active_owner and await uow.agents.get_owned_task_for_update(
                        task_id, target_user_id
                    ) is None:
                        raise PermissionError("Agent task access denied.")
                    budget = await uow.agents.get_task_budget_for_update(task_id)
                    branches = await uow.agents.list_task_branches_for_update(
                        task_id
                    )
                    selected = next(
                        (item for item in branches if item.branch_id == branch_id),
                        None,
                    )
                    if task is None or budget is None or selected is None:
                        raise BranchResolutionError(
                            "BRANCH_RESOLUTION_CONFLICT",
                            "Task, budget or selected branch is missing.",
                        )
                    if str(task.created_by) != target_user_id:
                        raise BranchResolutionError(
                            "BRANCH_RESOLUTION_CONFLICT",
                            "Authenticated principal does not own the Task.",
                        )
                    state = str(selected.resolution_state)
                    if state == "DISCARDED":
                        result = BranchDiscardResult(
                            task_id=task_id,
                            branch_id=branch_id,
                            branch_revision=int(selected.revision),
                            task_budget_revision=int(budget.revision),
                        )
                        await uow.commit()
                        return result
                    if state != "OPEN":
                        raise BranchResolutionError(
                            "BRANCH_NOT_OPEN",
                            f"TaskBranch is already {state}.",
                        )
                    if str(task.status) in _TASK_TERMINAL_STATES or str(budget.state) != "OPEN":
                        raise BranchResolutionError(
                            "TASK_ALREADY_RESOLVED",
                            "Terminal Task authority forbids branch DISCARD.",
                        )
                    open_branches = [
                        item
                        for item in branches
                        if str(item.resolution_state) == "OPEN"
                    ]
                    if len(open_branches) <= 1:
                        raise BranchResolutionError(
                            "BRANCH_DISCARD_LAST_OPEN_FORBIDDEN",
                            "The final OPEN branch cannot be discarded.",
                        )
                    if int(budget.active_branches) != len(open_branches):
                        raise BranchResolutionError(
                            "BRANCH_RESOLUTION_CONFLICT",
                            "TaskBudget active_branches differs from branch authority.",
                        )

                    # DISCARD must revoke any dormant execution authority before
                    # the branch stops participating in Task activity. Active
                    # RUNNING/WAITING owners are rejected fail-closed; only an
                    # immutable admission-backed RUNNING@1 preactivation may be
                    # cancelled in this same Task/Budget/Branch transaction.
                    release_active = 0
                    release_parallel = 0
                    if selected.current_execution_id is not None:
                        execution = await uow.agents.get_execution_for_update(
                            selected.current_execution_id
                        )
                        if (
                            execution is None
                            or execution.task_id != task_id
                            or execution.branch_id != branch_id
                        ):
                            raise BranchResolutionError(
                                "BRANCH_RESOLUTION_CONFLICT",
                                "TaskBranch current execution has invalid lineage.",
                            )
                        execution_state = str(execution.state)
                        if execution_state in {
                            "COMPLETED",
                            "FAILED",
                            "CANCELLED",
                            "TIMEOUT",
                        }:
                            pass
                        elif (
                            execution_state == "RUNNING"
                            and int(execution.revision) == 1
                        ):
                            fork_receipt = (
                                await uow.agents
                                .get_task_fork_admission_by_execution(execution.id)
                            )
                            retry_receipt = (
                                await uow.agents
                                .get_task_retry_admission_by_execution(execution.id)
                            )
                            aggregate_receipt = (
                                await uow.agents
                                .get_task_aggregate_admission_by_execution(execution.id)
                            )
                            matching_receipts = 0
                            if (
                                fork_receipt is not None
                                and fork_receipt.task_id == task_id
                                and fork_receipt.branch_id == branch_id
                                and fork_receipt.execution_id == execution.id
                            ):
                                matching_receipts += 1
                            if (
                                retry_receipt is not None
                                and retry_receipt.task_id == task_id
                                and retry_receipt.branch_id == branch_id
                                and retry_receipt.execution_id == execution.id
                            ):
                                matching_receipts += 1
                            if (
                                aggregate_receipt is not None
                                and aggregate_receipt.task_id == task_id
                                and aggregate_receipt.target_branch_id == branch_id
                                and aggregate_receipt.execution_id == execution.id
                            ):
                                matching_receipts += 1
                            if (
                                matching_receipts != 1
                                or execution.current_checkpoint_id is not None
                                or execution.bound_client_id is not None
                                or execution.bound_connection_id is not None
                            ):
                                raise BranchResolutionError(
                                    "BRANCH_EXECUTION_ACTIVE",
                                    "Branch execution is not a dormant admitted preactivation.",
                                )
                            cancelled = await uow.agents.compare_and_set_execution(
                                execution.id,
                                1,
                                {
                                    "state": "CANCELLED",
                                    "wait_reason": None,
                                    "wait_expires_at": None,
                                    "error": (
                                        "BRANCH_DISCARDED_BEFORE_ACTIVATION"
                                    ),
                                    "completed_at": datetime.now(timezone.utc),
                                },
                            )
                            if cancelled is None:
                                await uow.rollback()
                                continue
                            release_active = 1
                            if execution.parent_execution_id is not None:
                                release_parallel = 1
                        else:
                            raise BranchResolutionError(
                                "BRANCH_EXECUTION_ACTIVE",
                                "RUNNING/WAITING branch execution must settle before DISCARD.",
                            )

                    if int(budget.active_executions) < release_active:
                        raise BranchResolutionError(
                            "BRANCH_RESOLUTION_CONFLICT",
                            "DISCARD would underflow active_executions.",
                        )
                    if int(budget.active_parallel_agents) < release_parallel:
                        raise BranchResolutionError(
                            "BRANCH_RESOLUTION_CONFLICT",
                            "DISCARD would underflow active_parallel_agents.",
                        )

                    changed = await uow.agents.compare_and_set_task_branch(
                        branch_id,
                        int(selected.revision),
                        {"resolution_state": "DISCARDED"},
                    )
                    if changed is None:
                        await uow.rollback()
                        continue
                    updated_budget = await uow.agents.compare_and_set_task_budget(
                        task_id,
                        int(budget.revision),
                        {
                            "active_branches": int(budget.active_branches) - 1,
                            "active_executions": (
                                int(budget.active_executions) - release_active
                            ),
                            "active_parallel_agents": (
                                int(budget.active_parallel_agents)
                                - release_parallel
                            ),
                        },
                        expected_incarnation_generation=int(
                            budget.incarnation_generation
                        ),
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue
                    result = BranchDiscardResult(
                        task_id=task_id,
                        branch_id=branch_id,
                        branch_revision=int(changed.revision),
                        task_budget_revision=int(updated_budget.revision),
                    )
                    await uow.commit()
                    return result
            except OperationalError as exc:
                if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                    continue
                raise
        raise BranchResolutionError(
            "BRANCH_RESOLUTION_CONFLICT",
            f"DISCARD conflicts exhausted for {task_id}/{branch_id}.",
        )

    async def adopt_branch(
        self,
        task_id: str,
        branch_id: str,
        *,
        target_user_id: str,
        require_active_owner: bool = False,
    ) -> TaskAdoptionResult:
        """Commit the sole Task result authority and invalidate resumability."""

        if not task_id or not branch_id or not target_user_id:
            raise BranchResolutionError(
                "TASK_RESOLUTION_CONFLICT",
                "Task, branch and principal identifiers are required.",
            )
        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    # Frozen R9 order: Task -> Budget -> sorted Branches ->
                    # selected Execution -> CREATED claims -> CAS mutations.
                    task = await uow.agents.lock_task_gc_serialization_fence(
                        task_id
                    )
                    if require_active_owner and await uow.agents.get_owned_task_for_update(
                        task_id, target_user_id
                    ) is None:
                        raise PermissionError("Agent task access denied.")
                    budget = await uow.agents.get_task_budget_for_update(task_id)
                    branches = await uow.agents.list_task_branches_for_update(
                        task_id
                    )
                    selected = next(
                        (item for item in branches if item.branch_id == branch_id),
                        None,
                    )
                    if task is None or budget is None or selected is None:
                        raise BranchResolutionError(
                            "TASK_RESOLUTION_CONFLICT",
                            "Task, budget or selected branch is missing.",
                        )
                    if str(task.created_by) != target_user_id:
                        raise BranchResolutionError(
                            "TASK_RESOLUTION_CONFLICT",
                            "Authenticated principal does not own the Task.",
                        )
                    selected_state = str(selected.resolution_state)
                    if str(task.status) in _TASK_TERMINAL_STATES:
                        if (
                            str(task.status) == "COMPLETED"
                            and selected_state == "ADOPTED"
                            and selected.current_execution_id is not None
                        ):
                            result = TaskAdoptionResult(
                                task_id=task_id,
                                task_revision=int(task.revision),
                                selected_branch_id=branch_id,
                                selected_execution_id=selected.current_execution_id,
                                task_budget_revision=int(budget.revision),
                                superseded_branch_ids=tuple(
                                    item.branch_id
                                    for item in branches
                                    if str(item.resolution_state) == "SUPERSEDED"
                                ),
                                rejected_resume_claim_ids=(),
                            )
                            await uow.commit()
                            return result
                        raise BranchResolutionError(
                            "TASK_ALREADY_RESOLVED",
                            f"Task is already {task.status}.",
                        )
                    if str(budget.state) != "OPEN":
                        raise BranchResolutionError(
                            "TASK_RESOLUTION_CONFLICT",
                            "Nonterminal Task has a CLOSED TaskBudget.",
                        )
                    if selected_state != "OPEN":
                        raise BranchResolutionError(
                            "BRANCH_NOT_OPEN",
                            f"Selected TaskBranch is already {selected_state}.",
                        )
                    if selected.current_execution_id is None:
                        raise BranchResolutionError(
                            "BRANCH_RESULT_NOT_COMPLETED",
                            "Selected branch has no current execution.",
                        )
                    open_branches = [
                        item
                        for item in branches
                        if str(item.resolution_state) == "OPEN"
                    ]
                    if int(budget.active_branches) != len(open_branches):
                        raise BranchResolutionError(
                            "TASK_RESOLUTION_CONFLICT",
                            "TaskBudget active_branches differs from branch authority.",
                        )

                    # Lock every current OPEN-branch execution after all Branch
                    # rows, in deterministic execution-id order.  ADOPT may
                    # detach an already-owned RUNNING@2+ loser and let it
                    # controlled-complete, but it must never strand an
                    # admission-backed RUNNING@1 that has no runtime owner.
                    current_execution_ids = sorted(
                        {
                            str(item.current_execution_id)
                            for item in open_branches
                            if item.current_execution_id is not None
                        }
                    )
                    locked_executions = {}
                    for current_execution_id in current_execution_ids:
                        locked_executions[current_execution_id] = (
                            await uow.agents.get_execution_for_update(
                                current_execution_id
                            )
                        )

                    execution = locked_executions.get(
                        str(selected.current_execution_id)
                    )
                    if (
                        execution is None
                        or execution.task_id != task_id
                        or execution.branch_id != branch_id
                        or str(execution.state) != "COMPLETED"
                        or execution.result is None
                    ):
                        raise BranchResolutionError(
                            "BRANCH_RESULT_NOT_COMPLETED",
                            "Selected current execution has no durable COMPLETED result.",
                        )

                    now_utc = datetime.now(timezone.utc)
                    release_active = 0
                    release_parallel = 0
                    loser_preactivations = []
                    for loser in open_branches:
                        if loser.branch_id == branch_id:
                            continue
                        loser_execution_id = loser.current_execution_id
                        if loser_execution_id is None:
                            continue
                        loser_execution = locked_executions.get(
                            str(loser_execution_id)
                        )
                        if (
                            loser_execution is None
                            or loser_execution.task_id != task_id
                            or loser_execution.branch_id != loser.branch_id
                        ):
                            raise BranchResolutionError(
                                "TASK_RESOLUTION_CONFLICT",
                                "Loser branch current execution has invalid lineage.",
                            )
                        if not (
                            str(loser_execution.state) == "RUNNING"
                            and int(loser_execution.revision) == 1
                        ):
                            continue

                        fork_receipt = (
                            await uow.agents.get_task_fork_admission_by_execution(
                                loser_execution.id
                            )
                        )
                        retry_receipt = (
                            await uow.agents.get_task_retry_admission_by_execution(
                                loser_execution.id
                            )
                        )
                        aggregate_receipt = (
                            await uow.agents
                            .get_task_aggregate_admission_by_execution(
                                loser_execution.id
                            )
                        )
                        matching_receipts = 0
                        if (
                            fork_receipt is not None
                            and fork_receipt.task_id == task_id
                            and fork_receipt.branch_id == loser.branch_id
                            and fork_receipt.execution_id == loser_execution.id
                        ):
                            matching_receipts += 1
                        if (
                            retry_receipt is not None
                            and retry_receipt.task_id == task_id
                            and retry_receipt.branch_id == loser.branch_id
                            and retry_receipt.execution_id == loser_execution.id
                        ):
                            matching_receipts += 1
                        if (
                            aggregate_receipt is not None
                            and aggregate_receipt.task_id == task_id
                            and aggregate_receipt.target_branch_id
                            == loser.branch_id
                            and aggregate_receipt.execution_id
                            == loser_execution.id
                        ):
                            matching_receipts += 1

                        if matching_receipts == 0:
                            # RUNNING@1 is also used by pre-R9/root lifecycles.
                            # Without immutable admission provenance R9 has no
                            # authority to cancel that owner.
                            continue
                        if (
                            matching_receipts != 1
                            or loser_execution.current_checkpoint_id is not None
                            or loser_execution.bound_client_id is not None
                            or loser_execution.bound_connection_id is not None
                        ):
                            raise BranchResolutionError(
                                "TASK_RESOLUTION_CONFLICT",
                                "Admission-backed loser RUNNING@1 execution "
                                "has ambiguous or activated authority.",
                            )
                        loser_preactivations.append(loser_execution)

                    # All relevant Execution authority is read before CREATED
                    # claims; all mutations begin only after this scan.
                    claims = (
                        await uow.agents
                        .list_created_resume_claims_for_task_for_update(
                            task_id
                        )
                    )

                    preactivation_conflict = False
                    for loser_execution in loser_preactivations:
                        cancelled = await uow.agents.compare_and_set_execution(
                            loser_execution.id,
                            1,
                            {
                                "state": "CANCELLED",
                                "wait_reason": None,
                                "wait_expires_at": None,
                                "error": "TASK_ADOPTED_BEFORE_ACTIVATION",
                                "completed_at": now_utc,
                            },
                        )
                        if cancelled is None:
                            preactivation_conflict = True
                            break
                        release_active += 1
                        if loser_execution.parent_execution_id is not None:
                            release_parallel += 1
                    if preactivation_conflict:
                        await uow.rollback()
                        continue
                    if int(budget.active_executions) < release_active:
                        raise BranchResolutionError(
                            "TASK_RESOLUTION_CONFLICT",
                            "ADOPT would underflow active_executions.",
                        )
                    if (
                        int(budget.active_parallel_agents)
                        < release_parallel
                    ):
                        raise BranchResolutionError(
                            "TASK_RESOLUTION_CONFLICT",
                            "ADOPT would underflow active_parallel_agents.",
                        )

                    updated_task = await uow.agents.compare_and_set_task(
                        task_id,
                        int(task.revision),
                        {
                            "status": "COMPLETED",
                            "wait_reasons": [],
                            "output": to_json_safe(
                                dict(execution.result),
                                path="agent_tasks.output",
                            ),
                            "error": None,
                        },
                    )
                    if updated_task is None:
                        await uow.rollback()
                        continue
                    updated_budget = await uow.agents.compare_and_set_task_budget(
                        task_id,
                        int(budget.revision),
                        {
                            "state": "CLOSED",
                            "closed_at": now_utc,
                            "active_branches": 0,
                            "active_executions": (
                                int(budget.active_executions) - release_active
                            ),
                            "active_parallel_agents": (
                                int(budget.active_parallel_agents)
                                - release_parallel
                            ),
                        },
                        expected_incarnation_generation=int(
                            budget.incarnation_generation
                        ),
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue
                    superseded: list[str] = []
                    branch_conflict = False
                    for item in open_branches:
                        target = "ADOPTED" if item.branch_id == branch_id else "SUPERSEDED"
                        changed = await uow.agents.compare_and_set_task_branch(
                            item.branch_id,
                            int(item.revision),
                            {"resolution_state": target},
                        )
                        if changed is None:
                            branch_conflict = True
                            break
                        if target == "SUPERSEDED":
                            superseded.append(item.branch_id)
                    if branch_conflict:
                        await uow.rollback()
                        continue
                    rejected: list[str] = []
                    claim_conflict = False
                    for claim in claims:
                        changed = await uow.agents.compare_and_set_resume_claim(
                            claim.claim_id,
                            int(claim.revision),
                            "CREATED",
                            {
                                "state": "REJECTED",
                                "rejection_code": "TASK_RESOLVED",
                                "rejected_at": now_utc,
                            },
                        )
                        if changed is None:
                            claim_conflict = True
                            break
                        rejected.append(claim.claim_id)
                    if claim_conflict:
                        await uow.rollback()
                        continue
                    result = TaskAdoptionResult(
                        task_id=task_id,
                        task_revision=int(updated_task.revision),
                        selected_branch_id=branch_id,
                        selected_execution_id=execution.id,
                        task_budget_revision=int(updated_budget.revision),
                        superseded_branch_ids=tuple(superseded),
                        rejected_resume_claim_ids=tuple(rejected),
                    )
                    await uow.commit()
                    return result
            except OperationalError as exc:
                if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                    continue
                raise
        raise BranchResolutionError(
            "TASK_RESOLUTION_CONFLICT",
            f"ADOPT conflicts exhausted for {task_id}/{branch_id}.",
        )

    async def aggregate_branches(
        self,
        task_id: str,
        *,
        aggregate_request_id: str,
        target_branch_id: str,
        source_branch_ids: Sequence[str],
        target_user_id: str,
        require_active_owner: bool = False,
    ) -> AggregateAdmission:
        """Atomically admit one explicit aggregate execution; never ADOPT."""

        ordered_ids = tuple(str(item) for item in source_branch_ids)
        if (
            not task_id
            or not aggregate_request_id
            or not target_branch_id
            or not target_user_id
            or len(ordered_ids) < 2
            or len(set(ordered_ids)) != len(ordered_ids)
            or target_branch_id not in ordered_ids
        ):
            raise AggregateAdmissionError(
                "AGGREGATE_INPUT_CONFLICT",
                "AGGREGATE requires a target included in at least two unique ordered sources.",
            )
        execution_id = f"r9_aggregate_{uuid4().hex}"
        admitted_at = datetime.now(timezone.utc)
        expected_task_budget_incarnation_generation: int | None = None
        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    if require_active_owner:
                        await uow.agents.lock_task_gc_serialization_fence(task_id)
                        task = await uow.agents.get_owned_task_for_update(task_id, target_user_id)
                        if task is None:
                            raise PermissionError("Agent task access denied.")
                    else:
                        task = await uow.agents.get_task_for_update(task_id)
                    budget = await uow.agents.get_task_budget_for_update(task_id)
                    if budget is not None:
                        actual_generation = int(budget.incarnation_generation)
                        if expected_task_budget_incarnation_generation is None:
                            expected_task_budget_incarnation_generation = (
                                actual_generation
                            )
                        elif (
                            actual_generation
                            != expected_task_budget_incarnation_generation
                        ):
                            raise AggregateAdmissionError(
                                "AGGREGATE_TASK_BUDGET_INCARCATION_CHANGED",
                                "TaskBudget incarnation changed during AGGREGATE.",
                            )
                    branches = await uow.agents.list_task_branches_for_update(
                        task_id
                    )
                    branch_map = {item.branch_id: item for item in branches}
                    receipt = await uow.agents.get_task_aggregate_admission(
                        task_id, aggregate_request_id
                    )
                    if receipt is not None:
                        committed_ids = tuple(
                            str(item["branch_id"])
                            for item in receipt.source_branch_snapshots
                        )
                        if (
                            receipt.target_branch_id != target_branch_id
                            or committed_ids != ordered_ids
                            or receipt.created_by != target_user_id
                        ):
                            raise AggregateAdmissionError(
                                "AGGREGATE_REQUEST_CONFLICT",
                                "aggregate_request_id already committed with different semantics.",
                            )
                        execution = await uow.agents.get_execution(
                            receipt.execution_id
                        )
                        target = branch_map.get(receipt.target_branch_id)
                        if execution is None or target is None or execution.task_id != task_id:
                            raise AggregateAdmissionError(
                                "AGGREGATE_INPUT_CONFLICT",
                                "Committed aggregate durable graph is incomplete.",
                            )
                        result = AggregateAdmission(
                            task_id=task_id,
                            aggregate_request_id=aggregate_request_id,
                            plan_fingerprint=receipt.plan_fingerprint,
                            runtime_seed_fingerprint=(
                                receipt.runtime_seed_fingerprint
                            ),
                            target_branch_id=receipt.target_branch_id,
                            branch_revision=int(target.revision),
                            execution_id=receipt.execution_id,
                            execution_revision=int(execution.revision),
                            source_branch_ids=committed_ids,
                            task_revision=int(task.revision),
                            task_budget_revision=int(budget.revision),
                        )
                        await uow.commit()
                        return result
                    if task is None or budget is None:
                        raise AggregateAdmissionError(
                            "AGGREGATE_INPUT_CONFLICT",
                            "Task or TaskBudget is missing.",
                        )
                    assert expected_task_budget_incarnation_generation is not None
                    if str(task.created_by) != target_user_id:
                        raise AggregateAdmissionError(
                            "AGGREGATE_INPUT_CONFLICT",
                            "Authenticated principal does not own the Task.",
                        )
                    if str(task.status) in _TASK_TERMINAL_STATES or str(budget.state) != "OPEN":
                        raise AggregateAdmissionError(
                            "TASK_ALREADY_RESOLVED",
                            "Terminal Task authority forbids AGGREGATE.",
                        )
                    selected_branches = [branch_map.get(item) for item in ordered_ids]
                    if any(item is None for item in selected_branches):
                        raise AggregateAdmissionError(
                            "AGGREGATE_INPUT_CONFLICT",
                            "An aggregate source branch is missing.",
                        )
                    if any(
                        str(item.resolution_state) != "OPEN"
                        or item.current_execution_id is None
                        for item in selected_branches
                    ):
                        raise AggregateAdmissionError(
                            "AGGREGATE_INPUT_CONFLICT",
                            "Every aggregate source must be an OPEN branch with a current execution.",
                        )
                    execution_ids = sorted(
                        str(item.current_execution_id)
                        for item in selected_branches
                    )
                    execution_map = {}
                    for current_id in execution_ids:
                        execution_map[current_id] = (
                            await uow.agents.get_execution_for_update(current_id)
                        )
                    source_executions = [
                        execution_map[str(item.current_execution_id)]
                        for item in selected_branches
                    ]
                    if any(
                        item is None
                        or item.task_id != task_id
                        or item.branch_id != branch.branch_id
                        or str(item.state) != "COMPLETED"
                        or item.result is None
                        for branch, item in zip(
                            selected_branches, source_executions
                        )
                    ):
                        raise AggregateAdmissionError(
                            "AGGREGATE_INPUT_CONFLICT",
                            "Every aggregate source head must have a durable COMPLETED result.",
                        )
                    if (
                        int(budget.used_executions)
                        >= int(budget.max_total_executions)
                        or int(budget.active_executions)
                        >= int(budget.max_active_executions)
                    ):
                        raise AggregateAdmissionError(
                            "AGGREGATE_BUDGET_EXCEEDED",
                            "TaskBudget execution capacity is exhausted.",
                        )
                    target_branch = branch_map[target_branch_id]
                    target_execution = execution_map[
                        str(target_branch.current_execution_id)
                    ]
                    delegated = target_execution.parent_execution_id is not None
                    if delegated and int(budget.active_parallel_agents) >= int(
                        budget.max_parallel_agents
                    ):
                        raise AggregateAdmissionError(
                            "AGGREGATE_BUDGET_EXCEEDED",
                            "TaskBudget parallel-Agent capacity is exhausted.",
                        )
                    branch_snapshots = [
                        {
                            "branch_id": branch.branch_id,
                            "revision": int(branch.revision),
                            "resolution_state": str(branch.resolution_state),
                            "current_execution_id": branch.current_execution_id,
                        }
                        for branch in selected_branches
                    ]
                    result_fingerprints = [
                        aggregate_fingerprint(dict(item.result))
                        for item in source_executions
                    ]
                    execution_snapshots = [
                        {
                            "execution_id": item.id,
                            "revision": int(item.revision),
                            "state": str(item.state),
                            "result_fingerprint": fingerprint,
                        }
                        for item, fingerprint in zip(
                            source_executions, result_fingerprints
                        )
                    ]
                    for source, proof in zip(source_executions, execution_snapshots):
                        if "_uar_fresh_lease" in (source.context_state or {}):
                            await uow.agents.require_released_task_source(source)
                            proof["source_context_fingerprint"] = aggregate_fingerprint(
                                dict(source.context_state))
                    target_context_state = dict(
                        target_execution.context_state or {}
                    )
                    # Only the validated durable source is copied, never caller authority.
                    target_context_state.pop("_uar_fresh_lease", None)
                    if "limits" not in target_context_state:
                        fork_receipt = (
                            await uow.agents
                            .get_task_fork_admission_by_execution(
                                target_execution.id
                            )
                        )
                        seed = (
                            dict(fork_receipt.runtime_seed_json or {})
                            if fork_receipt is not None
                            else {}
                        )
                        if seed:
                            target_context_state = {
                                "request_id": seed.get("request_id"),
                                "workflow_id": seed.get("workflow_id"),
                                "metadata": dict(seed.get("metadata") or {}),
                                "causation_id": seed.get("causation_id"),
                                "trace_id": seed.get("trace_id"),
                                "limits": dict(seed.get("limits") or {}),
                            }
                    try:
                        limits = AgentExecutionLimits.model_validate(
                            target_context_state["limits"]
                        )
                        fresh_budget = float(limits.timeout_seconds)
                    except Exception as exc:
                        raise AggregateAdmissionError(
                            "AGGREGATE_INPUT_CONFLICT",
                            "Target branch has no valid durable runtime seed.",
                        ) from exc
                    aggregate_request = {
                        "aggregate_request_id": aggregate_request_id,
                        "target_branch_id": target_branch_id,
                        "source_results": [
                            {
                                "branch_id": branch.branch_id,
                                "execution_id": execution.id,
                                "result": dict(execution.result),
                            }
                            for branch, execution in zip(
                                selected_branches, source_executions
                            )
                        ],
                    }
                    runtime_seed_fingerprint = aggregate_fingerprint(
                        {
                            "context_state": target_context_state,
                            "request": aggregate_request,
                            "fresh_active_budget_seconds": fresh_budget,
                        }
                    )
                    plan_fingerprint = aggregate_plan_fingerprint(
                        task_id=task_id,
                        target_branch_id=target_branch_id,
                        source_branch_snapshots=branch_snapshots,
                        source_execution_snapshots=execution_snapshots,
                        result_fingerprints=result_fingerprints,
                        runtime_seed_fingerprint=runtime_seed_fingerprint,
                        created_by=target_user_id,
                    )
                    execution_values = _normalize_execution_store_values(
                        {
                            "id": execution_id,
                            "session_id": str(task.session_id),
                            "agent_id": target_execution.agent_id,
                            "task_id": task_id,
                            "branch_id": target_branch_id,
                            "parent_execution_id": (
                                target_execution.parent_execution_id
                            ),
                            "retry_of_execution_id": None,
                            "base_execution_id": target_execution.id,
                            "base_checkpoint_id": (
                                target_execution.current_checkpoint_id
                            ),
                            "correlation_id": target_execution.correlation_id,
                            "state": "RUNNING",
                            "wait_reason": None,
                            "revision": 1,
                            "current_checkpoint_id": None,
                            "bound_client_id": None,
                            "bound_connection_id": None,
                            "remaining_active_budget_seconds": fresh_budget,
                            "wait_expires_at": None,
                            "request": aggregate_request,
                            "result": None,
                            "context_state": target_context_state,
                            "transcript": list(
                                target_execution.transcript or []
                            ),
                            "inference_request": None,
                            "inference_response": None,
                            "error": None,
                            "started_at": admitted_at,
                            "completed_at": None,
                        }
                    )
                    updated_task = await uow.agents.compare_and_set_task(
                        task_id,
                        int(task.revision),
                        {"status": "RUNNING", "wait_reasons": []},
                    )
                    if updated_task is None:
                        await uow.rollback()
                        continue
                    budget_updates = {
                        "used_executions": int(budget.used_executions) + 1,
                        "active_executions": int(budget.active_executions) + 1,
                    }
                    if delegated:
                        budget_updates["active_parallel_agents"] = (
                            int(budget.active_parallel_agents) + 1
                        )
                    updated_budget = await uow.agents.compare_and_set_task_budget(
                        task_id,
                        int(budget.revision),
                        budget_updates,
                        expected_incarnation_generation=(
                            expected_task_budget_incarnation_generation
                        ),
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue
                    await uow.agents.save_execution(execution_values)
                    updated_branch = await uow.agents.compare_and_set_task_branch(
                        target_branch_id,
                        int(target_branch.revision),
                        {"current_execution_id": execution_id},
                    )
                    if updated_branch is None:
                        await uow.rollback()
                        continue
                    reservation_payload = {
                        "aggregate_request_id": aggregate_request_id,
                        "execution_id": execution_id,
                        "plan_fingerprint": plan_fingerprint,
                    }
                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind": TaskBudgetReservationKind.NEW_EXECUTION.value,
                            "reservation_key": execution_id,
                            "payload_fingerprint": _reservation_fingerprint(
                                TaskBudgetReservationKind.NEW_EXECUTION,
                                execution_id,
                                reservation_payload,
                            ),
                            "task_budget_incarnation_generation": (
                                expected_task_budget_incarnation_generation
                            ),
                        }
                    )
                    await uow.agents.save_task_aggregate_admission(
                        {
                            "task_id": task_id,
                            "aggregate_request_id": aggregate_request_id,
                            "plan_fingerprint": plan_fingerprint,
                            "runtime_seed_fingerprint": (
                                runtime_seed_fingerprint
                            ),
                            "target_branch_id": target_branch_id,
                            "execution_id": execution_id,
                            "source_branch_snapshots": branch_snapshots,
                            "source_execution_snapshots": execution_snapshots,
                            "result_fingerprints": result_fingerprints,
                            "created_by": target_user_id,
                        }
                    )
                    result = AggregateAdmission(
                        task_id=task_id,
                        aggregate_request_id=aggregate_request_id,
                        plan_fingerprint=plan_fingerprint,
                        runtime_seed_fingerprint=runtime_seed_fingerprint,
                        target_branch_id=target_branch_id,
                        branch_revision=int(updated_branch.revision),
                        execution_id=execution_id,
                        execution_revision=1,
                        source_branch_ids=ordered_ids,
                        task_revision=int(updated_task.revision),
                        task_budget_revision=int(updated_budget.revision),
                    )
                    await uow.commit()
                    return result
            except IntegrityError:
                continue
            except OperationalError as exc:
                if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                    continue
                raise
        raise AggregateAdmissionError(
            "AGGREGATE_REQUEST_CONFLICT",
            f"AGGREGATE conflicts exhausted for {task_id}.",
        )

    @staticmethod
    def _retry_consume_error(exc: Exception) -> RetryConsumeError:
        from .retry_planning import RetryPlanDeferred

        code = str(getattr(exc, "code", "RETRY_CONSUME_CONFLICT"))
        message = str(exc)
        if isinstance(exc, RetryPlanDeferred):
            return RetryConsumeDeferred(code, message)
        if code == "RETRY_PLAN_FINGERPRINT_INVALID":
            return RetryConsumeRejected(code, message)
        if any(
            token in code
            for token in (
                "CONFLICT",
                "STALE",
                "CHANGED",
                "NOT_CURRENT",
            )
        ):
            return RetryConsumeConflict(code, message)
        return RetryConsumeRejected(code, message)

    async def _replay_retry_admission_in_uow(
        self,
        uow,
        *,
        plan: RetryPlan,
        receipt,
    ) -> RetryAdmission:
        if (
            receipt.plan_fingerprint != plan.plan_fingerprint
            or receipt.branch_id != plan.branch_id
            or receipt.source_execution_id != plan.source_execution_id
            or receipt.source_checkpoint_id != plan.source_checkpoint_id
            or receipt.created_by != plan.target_user_id
        ):
            raise RetryConsumeConflict(
                "RETRY_REQUEST_CONFLICT",
                "retry_request_id already committed with different semantics.",
            )

        task = await uow.agents.get_task(plan.task_id)
        budget = await uow.agents.get_task_budget(plan.task_id)
        branch = await uow.agents.get_task_branch(receipt.branch_id)
        source = await uow.agents.get_execution(receipt.source_execution_id)
        execution = await uow.agents.get_execution(receipt.execution_id)
        reservation = await uow.agents.get_task_budget_reservation(
            plan.task_id,
            TaskBudgetReservationKind.NEW_EXECUTION.value,
            receipt.execution_id,
            expected_incarnation_generation=(
                plan.expected_task_budget_incarnation_generation
            ),
        )

        expected_base_checkpoint_id = (
            plan.source_checkpoint_id
            if plan.source_checkpoint_id is not None
            else plan.base_checkpoint_id
        )
        corrupt = (
            task is None
            or budget is None
            or branch is None
            or source is None
            or execution is None
            or reservation is None
            or int(budget.incarnation_generation)
            != int(plan.expected_task_budget_incarnation_generation)
            or branch.task_id != plan.task_id
            or source.task_id != plan.task_id
            or source.branch_id != plan.branch_id
            or execution.task_id != plan.task_id
            or execution.branch_id != plan.branch_id
            or execution.retry_of_execution_id != plan.source_execution_id
            or execution.parent_execution_id != plan.parent_execution_id
            or execution.base_execution_id != plan.base_execution_id
            or execution.base_checkpoint_id != expected_base_checkpoint_id
            or (
                plan.source_checkpoint_id is not None
                and retry_value_fingerprint(
                    list(execution.transcript or [])
                )
                != plan.source_checkpoint_transcript_fingerprint
            )
            or retry_value_fingerprint(
                dict(execution.request or {})
            ) != plan.request_fingerprint
        )
        if corrupt:
            raise RetryConsumeConflict(
                "RETRY_ADMISSION_CORRUPT",
                "Committed RetryAdmission no longer matches durable outputs.",
            )

        return RetryAdmission(
            task_id=plan.task_id,
            retry_request_id=plan.retry_request_id,
            plan_fingerprint=plan.plan_fingerprint,
            branch_id=receipt.branch_id,
            branch_revision=int(branch.revision),
            source_execution_id=receipt.source_execution_id,
            source_checkpoint_id=receipt.source_checkpoint_id,
            execution_id=receipt.execution_id,
            execution_revision=int(execution.revision),
            task_revision=int(task.revision),
            task_budget_revision=int(budget.revision),
        )

    async def _probe_retry_replay(
        self,
        plan: RetryPlan,
        *,
        require_active_owner: bool = False,
    ) -> RetryAdmission | None:
        async with self._uow_factory() as uow:
            if require_active_owner:
                await uow.agents.lock_task_gc_serialization_fence(plan.task_id)
                if await uow.agents.get_owned_task_for_update(
                    plan.task_id, plan.target_user_id
                ) is None:
                    raise PermissionError("Agent task access denied.")
            receipt = await uow.agents.get_task_retry_admission(
                plan.task_id,
                plan.retry_request_id,
            )
            if receipt is None:
                await uow.commit()
                return None
            admission = await self._replay_retry_admission_in_uow(
                uow,
                plan=plan,
                receipt=receipt,
            )
            await uow.commit()
            return admission

    async def consume_retry_plan(
        self,
        plan: RetryPlan,
        *,
        require_active_owner: bool = False,
    ) -> RetryAdmission:
        """Atomically admit one same-Branch retry without starting runtime."""

        from .retry_planning import (
            RetryPlanDeferred,
            RetryPlanRejected,
            revalidate_retry_plan_in_uow,
        )

        if retry_plan_fingerprint(plan) != plan.plan_fingerprint:
            raise RetryConsumeRejected(
                "RETRY_PLAN_FINGERPRINT_INVALID",
                "RetryPlan semantic fingerprint no longer matches its payload.",
            )

        execution_id = f"r9_retry_{uuid4().hex}"
        started_at = datetime.now(timezone.utc)

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    if require_active_owner:
                        await uow.agents.lock_task_gc_serialization_fence(plan.task_id)
                        if await uow.agents.get_owned_task_for_update(
                            plan.task_id, plan.target_user_id
                        ) is None:
                            raise PermissionError("Agent task access denied.")
                    receipt = await uow.agents.get_task_retry_admission(
                        plan.task_id,
                        plan.retry_request_id,
                    )
                    if receipt is not None:
                        admission = await self._replay_retry_admission_in_uow(
                            uow,
                            plan=plan,
                            receipt=receipt,
                        )
                        await uow.commit()
                        return admission

                    try:
                        snapshot = await revalidate_retry_plan_in_uow(
                            uow,
                            plan,
                        )
                    except (RetryPlanRejected, RetryPlanDeferred) as exc:
                        await uow.rollback()
                        replay = await self._probe_retry_replay(plan, require_active_owner=require_active_owner)
                        if replay is not None:
                            return replay
                        raise self._retry_consume_error(exc) from exc

                    source = snapshot.execution
                    delegated = snapshot.delegated
                    retry_context_state = dict(snapshot.runtime_context_state)
                    if "_uar_fresh_lease" in (source.context_state or {}):
                        await uow.agents.require_released_task_source(source)
                        retry_context_state.pop("_uar_fresh_lease")
                    retry_base_checkpoint_id = (
                        plan.source_checkpoint_id
                        if plan.source_checkpoint_id is not None
                        else plan.base_checkpoint_id
                    )
                    normalized_execution_values = (
                        _normalize_execution_store_values(
                            {
                                "id": execution_id,
                                "session_id": plan.session_id,
                                "agent_id": plan.source_agent_id,
                                "task_id": plan.task_id,
                                "branch_id": plan.branch_id,
                                "parent_execution_id":
                                    plan.parent_execution_id,
                                "retry_of_execution_id":
                                    plan.source_execution_id,
                                "base_execution_id":
                                    plan.base_execution_id,
                                "base_checkpoint_id":
                                    retry_base_checkpoint_id,
                                "correlation_id": plan.correlation_id,
                                "state": "RUNNING",
                                "wait_reason": None,
                                "revision": 1,
                                "current_checkpoint_id": None,
                                "bound_client_id": None,
                                "bound_connection_id": None,
                                "remaining_active_budget_seconds":
                                    plan.fresh_active_budget_seconds,
                                "wait_expires_at": None,
                                "request": dict(source.request or {}),
                                "result": None,
                                # R9-C reconstructs the runtime only from
                                # committed admission outputs.  Copy the
                                # terminal source seed instead of consulting
                                # process memory after commit/restart.
                                "context_state": retry_context_state,
                                "transcript": (
                                    [
                                        item.model_dump(mode="json")
                                        for item in (
                                            snapshot.checkpoint_transcript or ()
                                        )
                                    ]
                                    if snapshot.checkpoint is not None
                                    else list(source.transcript or [])
                                ),
                                "inference_request": None,
                                "inference_response": None,
                                "error": None,
                                "started_at": started_at,
                                "completed_at": None,
                            }
                        )
                    )
                    reservation_execution_values = to_json_safe(
                        normalized_execution_values,
                        path="task_budget.retry_execution_reservation",
                    )
                    execution_payload = {
                        "retry_request_id": plan.retry_request_id,
                        "plan_fingerprint": plan.plan_fingerprint,
                        "source_execution_id": plan.source_execution_id,
                        "execution_id": execution_id,
                        "execution_values": reservation_execution_values,
                        "delegated": delegated,
                    }
                    execution_fingerprint = _reservation_fingerprint(
                        TaskBudgetReservationKind.NEW_EXECUTION,
                        execution_id,
                        execution_payload,
                    )

                    # Same-Branch RETRY changes the branch-head activity graph.
                    # Bump Task revision even if visible status stays RUNNING.
                    updated_task = await uow.agents.compare_and_set_task(
                        plan.task_id,
                        plan.expected_task_revision,
                        {
                            "status": "RUNNING",
                            "wait_reasons": [],
                        },
                    )
                    if updated_task is None:
                        await uow.rollback()
                        continue

                    budget = snapshot.budget
                    budget_updates = {
                        "used_executions":
                            int(budget.used_executions) + 1,
                        "active_executions":
                            int(budget.active_executions) + 1,
                    }
                    if delegated:
                        budget_updates["active_parallel_agents"] = (
                            int(budget.active_parallel_agents) + 1
                        )
                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            plan.task_id,
                            plan.expected_task_budget_revision,
                            budget_updates,
                            expected_incarnation_generation=(
                                plan.expected_task_budget_incarnation_generation
                            ),
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    await uow.agents.save_execution(
                        normalized_execution_values
                    )
                    branch = await uow.agents.compare_and_set_task_branch(
                        plan.branch_id,
                        plan.expected_branch_revision,
                        {"current_execution_id": execution_id},
                    )
                    if branch is None:
                        await uow.rollback()
                        continue

                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": plan.task_id,
                            "kind":
                                TaskBudgetReservationKind.NEW_EXECUTION.value,
                            "reservation_key": execution_id,
                            "payload_fingerprint": execution_fingerprint,
                            "task_budget_incarnation_generation": (
                                plan.expected_task_budget_incarnation_generation
                            ),
                        }
                    )
                    await uow.agents.save_task_retry_admission(
                        {
                            "task_id": plan.task_id,
                            "retry_request_id": plan.retry_request_id,
                            "plan_fingerprint": plan.plan_fingerprint,
                            "branch_id": plan.branch_id,
                            "source_execution_id":
                                plan.source_execution_id,
                            "source_checkpoint_id":
                                plan.source_checkpoint_id,
                            "execution_id": execution_id,
                            "created_by": plan.target_user_id,
                        }
                    )

                    await uow.commit()
                    return RetryAdmission(
                        task_id=plan.task_id,
                        retry_request_id=plan.retry_request_id,
                        plan_fingerprint=plan.plan_fingerprint,
                        branch_id=plan.branch_id,
                        branch_revision=int(branch.revision),
                        source_execution_id=plan.source_execution_id,
                        source_checkpoint_id=plan.source_checkpoint_id,
                        execution_id=execution_id,
                        execution_revision=1,
                        task_revision=int(updated_task.revision),
                        task_budget_revision=int(updated_budget.revision),
                    )
            except IntegrityError:
                replay = await self._probe_retry_replay(plan, require_active_owner=require_active_owner)
                if replay is not None:
                    return replay
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    replay = await self._probe_retry_replay(plan, require_active_owner=require_active_owner)
                    if replay is not None:
                        return replay
                    continue
                raise

        replay = await self._probe_retry_replay(plan, require_active_owner=require_active_owner)
        if replay is not None:
            return replay
        raise RetryConsumeConflict(
            "RETRY_CONSUME_CONFLICT",
            f"Atomic RETRY consume conflicts exhausted for {plan.task_id}.",
        )

    @staticmethod
    def _fork_consume_error(exc: Exception) -> ForkConsumeError:
        from .fork_planning import ForkPlanDeferred

        code = str(getattr(exc, "code", "FORK_CONSUME_CONFLICT"))
        message = str(exc)
        if isinstance(exc, ForkPlanDeferred):
            return ForkConsumeDeferred(code, message)
        if code == "FORK_PLAN_FINGERPRINT_INVALID":
            return ForkConsumeRejected(code, message)
        if any(
            token in code
            for token in (
                "CONFLICT",
                "STALE",
                "CHANGED",
            )
        ):
            return ForkConsumeConflict(code, message)
        return ForkConsumeRejected(code, message)

    async def _replay_fork_admission_in_uow(
        self,
        uow,
        *,
        plan: ForkPlan,
        receipt,
    ) -> ForkAdmission:
        if (
            receipt.plan_fingerprint != plan.plan_fingerprint
            or receipt.source_branch_id != plan.source_branch_id
            or receipt.source_execution_id != plan.source_execution_id
            or receipt.source_checkpoint_id != plan.source_checkpoint_id
            or receipt.created_by != plan.target_user_id
            or receipt.runtime_seed_json != fork_runtime_seed_payload(
                plan.runtime_seed
            )
            or receipt.runtime_seed_fingerprint
            != plan.runtime_seed_fingerprint
        ):
            raise ForkConsumeConflict(
                "FORK_REQUEST_SEMANTIC_CONFLICT",
                "fork_request_id already committed with different semantics.",
            )

        branch = await uow.agents.get_task_branch(receipt.branch_id)
        context = await uow.agents.get_task_branch_context(receipt.branch_id)
        execution = await uow.agents.get_execution(receipt.execution_id)
        branch_reservation = await uow.agents.get_task_budget_reservation(
            plan.task_id,
            TaskBudgetReservationKind.BRANCH.value,
            receipt.branch_id,
            expected_incarnation_generation=(
                plan.expected_task_budget_incarnation_generation
            ),
        )
        execution_reservation = await uow.agents.get_task_budget_reservation(
            plan.task_id,
            TaskBudgetReservationKind.NEW_EXECUTION.value,
            receipt.execution_id,
            expected_incarnation_generation=(
                plan.expected_task_budget_incarnation_generation
            ),
        )
        task = await uow.agents.get_task(plan.task_id)
        budget = await uow.agents.get_task_budget(plan.task_id)

        corrupt = (
            branch is None
            or context is None
            or execution is None
            or branch_reservation is None
            or execution_reservation is None
            or task is None
            or budget is None
            or int(budget.incarnation_generation)
            != int(plan.expected_task_budget_incarnation_generation)
            or branch.task_id != plan.task_id
            or branch.parent_branch_id != receipt.source_branch_id
            or branch.base_execution_id != receipt.source_execution_id
            or branch.base_checkpoint_id != receipt.source_checkpoint_id
            or execution.task_id != plan.task_id
            or execution.branch_id != receipt.branch_id
            or execution.base_execution_id != receipt.source_execution_id
            or execution.base_checkpoint_id != receipt.source_checkpoint_id
            or execution.retry_of_execution_id is not None
        )
        if corrupt:
            raise ForkConsumeConflict(
                "FORK_ADMISSION_CORRUPT",
                "Committed ForkAdmission no longer matches durable outputs.",
            )

        return ForkAdmission(
            task_id=plan.task_id,
            fork_request_id=plan.fork_request_id,
            plan_fingerprint=plan.plan_fingerprint,
            branch_id=receipt.branch_id,
            branch_revision=int(branch.revision),
            execution_id=receipt.execution_id,
            execution_revision=int(execution.revision),
            task_revision=int(task.revision),
            task_budget_revision=int(budget.revision),
        )

    async def _probe_fork_replay(
        self,
        plan: ForkPlan,
        *,
        require_active_owner: bool = False,
    ) -> ForkAdmission | None:
        async with self._uow_factory() as uow:
            if require_active_owner:
                await uow.agents.lock_task_gc_serialization_fence(plan.task_id)
                if await uow.agents.get_owned_task_for_update(
                    plan.task_id, plan.target_user_id
                ) is None:
                    raise PermissionError("Agent task access denied.")
            receipt = await uow.agents.get_task_fork_admission(
                plan.task_id,
                plan.fork_request_id,
            )
            if receipt is None:
                await uow.commit()
                return None
            admission = await self._replay_fork_admission_in_uow(
                uow,
                plan=plan,
                receipt=receipt,
            )
            await uow.commit()
            return admission

    async def consume_fork_plan(
        self,
        plan: ForkPlan,
        *,
        require_active_owner: bool = False,
    ) -> ForkAdmission:
        """Atomically consume one R8-C ForkPlan into durable R8-D authority.

        This method creates persistence only. It does not start AgentRuntime,
        expose transport/API state, or seed R8-E branch runtime context.
        """
        from .fork_planning import (
            ForkPlanDeferred,
            ForkPlanRejected,
            revalidate_fork_plan_in_uow,
        )

        if fork_plan_fingerprint(plan) != plan.plan_fingerprint:
            raise ForkConsumeRejected(
                "FORK_PLAN_FINGERPRINT_INVALID",
                "ForkPlan semantic fingerprint no longer matches its payload.",
            )

        branch_id = f"r8_fork_{uuid4().hex}"
        execution_id = f"r8_exec_{uuid4().hex}"
        started_at = datetime.now(timezone.utc)

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    if require_active_owner:
                        await uow.agents.lock_task_gc_serialization_fence(plan.task_id)
                        if await uow.agents.get_owned_task_for_update(
                            plan.task_id, plan.target_user_id
                        ) is None:
                            raise PermissionError("Agent task access denied.")
                    receipt = await uow.agents.get_task_fork_admission(
                        plan.task_id,
                        plan.fork_request_id,
                    )
                    if receipt is not None:
                        admission = await self._replay_fork_admission_in_uow(
                            uow,
                            plan=plan,
                            receipt=receipt,
                        )
                        await uow.commit()
                        return admission

                    try:
                        snapshot = await revalidate_fork_plan_in_uow(
                            uow,
                            plan,
                        )
                    except (ForkPlanRejected, ForkPlanDeferred) as exc:
                        await uow.rollback()
                        replay = await self._probe_fork_replay(plan, require_active_owner=require_active_owner)
                        if replay is not None:
                            return replay
                        raise self._fork_consume_error(exc) from exc

                    source = snapshot.execution
                    delegated = snapshot.delegated
                    if "_uar_fresh_lease" in (source.context_state or {}):
                        await uow.agents.require_released_task_source(source)

                    normalized_execution_values = (
                        _normalize_execution_store_values(
                            {
                                "id": execution_id,
                                "session_id": plan.session_id,
                                "agent_id": plan.source_agent_id,
                                "task_id": plan.task_id,
                                "branch_id": branch_id,
                                "parent_execution_id":
                                    source.parent_execution_id,
                                "retry_of_execution_id": None,
                                "base_execution_id":
                                    plan.source_execution_id,
                                "base_checkpoint_id":
                                    plan.source_checkpoint_id,
                                "correlation_id": plan.correlation_id,
                                "state": "RUNNING",
                                "wait_reason": None,
                                "revision": 1,
                                "current_checkpoint_id": None,
                                "bound_client_id": None,
                                "bound_connection_id": None,
                                "remaining_active_budget_seconds":
                                    source.remaining_active_budget_seconds,
                                "wait_expires_at": None,
                                "request": dict(source.request or {}),
                                "result": None,
                                "error": None,
                                "started_at": started_at,
                            }
                        )
                    )
                    reservation_execution_values = to_json_safe(
                        normalized_execution_values,
                        path="task_budget.fork_execution_reservation",
                    )

                    branch_payload = {
                        "fork_request_id": plan.fork_request_id,
                        "plan_fingerprint": plan.plan_fingerprint,
                        "parent_branch_id": plan.source_branch_id,
                        "base_execution_id": plan.source_execution_id,
                        "base_checkpoint_id": plan.source_checkpoint_id,
                    }
                    branch_fingerprint = _reservation_fingerprint(
                        TaskBudgetReservationKind.BRANCH,
                        branch_id,
                        branch_payload,
                    )

                    execution_payload = {
                        "fork_request_id": plan.fork_request_id,
                        "plan_fingerprint": plan.plan_fingerprint,
                        "execution_id": execution_id,
                        "execution_values": reservation_execution_values,
                        "delegated": delegated,
                    }
                    execution_fingerprint = _reservation_fingerprint(
                        TaskBudgetReservationKind.NEW_EXECUTION,
                        execution_id,
                        execution_payload,
                    )

                    # FORK changes the durable branch-head activity graph.
                    # Always advance the Task activity epoch, even when the
                    # visible state remains RUNNING. This is the dialect-
                    # independent serialization backstop for SQLite, where
                    # SELECT FOR UPDATE does not provide row-level fencing.
                    updated_task = await uow.agents.compare_and_set_task(
                        plan.task_id,
                        plan.expected_task_revision,
                        {
                            "status": "RUNNING",
                            "wait_reasons": [],
                        },
                    )
                    if updated_task is None:
                        await uow.rollback()
                        continue
                    task_revision = int(updated_task.revision)

                    budget = snapshot.budget
                    budget_updates = {
                        "active_branches":
                            int(budget.active_branches) + 1,
                        "used_executions":
                            int(budget.used_executions) + 1,
                        "active_executions":
                            int(budget.active_executions) + 1,
                    }
                    if delegated:
                        budget_updates["active_parallel_agents"] = (
                            int(budget.active_parallel_agents) + 1
                        )

                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            plan.task_id,
                            plan.expected_task_budget_revision,
                            budget_updates,
                            expected_incarnation_generation=(
                                plan.expected_task_budget_incarnation_generation
                            ),
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    await uow.agents.save_execution(
                        normalized_execution_values
                    )
                    branch = await uow.agents.save_task_branch(
                        {
                            "branch_id": branch_id,
                            "task_id": plan.task_id,
                            "parent_branch_id": plan.source_branch_id,
                            "base_execution_id":
                                plan.source_execution_id,
                            "base_checkpoint_id":
                                plan.source_checkpoint_id,
                            "current_execution_id": execution_id,
                            "resolution_state": "OPEN",
                            "revision": 0,
                            "created_by": plan.target_user_id,
                            "reason": "R8_FORK",
                        }
                    )
                    await uow.agents.save_task_branch_context(
                        {
                            "branch_id": branch_id,
                            "revision": 0,
                            "overlay_messages": [
                                dict(item)
                                for item in plan.overlay_messages
                            ],
                        }
                    )
                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": plan.task_id,
                            "kind":
                                TaskBudgetReservationKind.BRANCH.value,
                            "reservation_key": branch_id,
                            "payload_fingerprint": branch_fingerprint,
                            "task_budget_incarnation_generation": (
                                plan.expected_task_budget_incarnation_generation
                            ),
                        }
                    )
                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": plan.task_id,
                            "kind":
                                TaskBudgetReservationKind.NEW_EXECUTION.value,
                            "reservation_key": execution_id,
                            "payload_fingerprint": execution_fingerprint,
                            "task_budget_incarnation_generation": (
                                plan.expected_task_budget_incarnation_generation
                            ),
                        }
                    )
                    await uow.agents.save_task_fork_admission(
                        {
                            "task_id": plan.task_id,
                            "fork_request_id": plan.fork_request_id,
                            "plan_fingerprint":
                                plan.plan_fingerprint,
                            "runtime_seed_json": fork_runtime_seed_payload(
                                plan.runtime_seed
                            ),
                            "runtime_seed_fingerprint":
                                plan.runtime_seed_fingerprint,
                            "source_branch_id":
                                plan.source_branch_id,
                            "source_execution_id":
                                plan.source_execution_id,
                            "source_checkpoint_id":
                                plan.source_checkpoint_id,
                            "branch_id": branch_id,
                            "execution_id": execution_id,
                            "created_by": plan.target_user_id,
                        }
                    )

                    await uow.commit()
                    return ForkAdmission(
                        task_id=plan.task_id,
                        fork_request_id=plan.fork_request_id,
                        plan_fingerprint=plan.plan_fingerprint,
                        branch_id=branch_id,
                        branch_revision=int(branch.revision),
                        execution_id=execution_id,
                        execution_revision=1,
                        task_revision=task_revision,
                        task_budget_revision=int(updated_budget.revision),
                    )
            except IntegrityError:
                replay = await self._probe_fork_replay(plan, require_active_owner=require_active_owner)
                if replay is not None:
                    return replay
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    replay = await self._probe_fork_replay(plan, require_active_owner=require_active_owner)
                    if replay is not None:
                        return replay
                    continue
                raise

        replay = await self._probe_fork_replay(plan, require_active_owner=require_active_owner)
        if replay is not None:
            return replay
        raise ForkConsumeConflict(
            "FORK_CONSUME_CONFLICT",
            f"Atomic FORK consume conflicts exhausted for {plan.task_id}.",
        )

    async def start_root_task_scoped_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        execution_values: dict[str, Any],
        owner_user_id: str | None = None,
        admitted_agent: tuple[str, str, bool] | None = None,
        lease_owner_instance_id: str | None = None,
        lease_seconds: float | None = None,
        principal_fingerprint: str | None = None,
        grant_scope: tuple[Any, str] | None = None,
    ) -> RootExecutionAdmission:
        """Atomically admit the one first root Branch + RUNNING execution.

        This is deliberately narrower than general Branch/FORK admission.
        It is valid only for a pristine Task that won the R5-E RUNNING Task
        transition and has no prior TaskBranch or execution history.
        """
        renewable = lease_owner_instance_id is not None or lease_seconds is not None
        if renewable and (
            not isinstance(lease_owner_instance_id, str) or not lease_owner_instance_id.strip()
            or isinstance(lease_seconds, bool) or not isinstance(lease_seconds, (int, float))
            or not math.isfinite(lease_seconds) or lease_seconds <= 0
        ):
            raise ValueError("Renewable root admission requires a trusted owner and positive duration.")
        if grant_scope is not None and (not renewable or not owner_user_id or not principal_fingerprint):
            raise ValueError("Grant epoch requires a runtime renewable root admission.")
        if (execution_values.get("owner_instance_id") is not None
                or execution_values.get("lease_expires_at") is not None
                or execution_values.get("lease_generation", 0) != 0):
            raise TaskBudgetConflictError("Execution admission cannot supply lease authority.")
        if execution_values.get("id") != execution_id:
            raise ValueError("execution_values.id must match execution_id")
        if execution_values.get("task_id") != task_id:
            raise ValueError("execution_values.task_id must match task_id")
        if execution_values.get("state") != "RUNNING":
            raise ValueError(
                "root execution admission must insert RUNNING state"
            )
        if execution_values.get("revision") != 1:
            raise ValueError(
                "root execution admission must insert revision=1"
            )
        for field in (
            "parent_execution_id",
            "retry_of_execution_id",
            "base_execution_id",
            "base_checkpoint_id",
        ):
            if execution_values.get(field) is not None:
                raise TaskBudgetConflictError(
                    f"first root execution requires {field}=NULL"
                )
        if execution_values.get("branch_id") is not None:
            raise TaskBudgetConflictError(
                "first root execution must not supply branch authority"
            )

        branch_id = _root_branch_id(task_id)
        normalized_execution_values = _normalize_execution_store_values(
            {
                **execution_values,
                "branch_id": branch_id,
            }
        )
        reservation_execution_values = to_json_safe(
            normalized_execution_values,
            path="task_budget.execution_reservation",
        )
        execution_payload = {
            "execution_id": execution_id,
            "execution_values": reservation_execution_values,
            "delegated": False,
            "delegation_depth": 0,
        }
        if renewable:
            execution_payload["renewable_lease"] = {
                "owner_instance_id": lease_owner_instance_id, "lease_seconds": float(lease_seconds),
            }
            if principal_fingerprint is not None:
                execution_payload["runner_principal_fingerprint"] = principal_fingerprint
        execution_fingerprint = _reservation_fingerprint(
            TaskBudgetReservationKind.NEW_EXECUTION,
            execution_id,
            execution_payload,
        )
        branch_fingerprint = _reservation_fingerprint(
            TaskBudgetReservationKind.BRANCH,
            branch_id,
            {},
        )

        expected_generation: int | None = None
        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    if renewable or owner_user_id is not None:
                        await uow.agents.lock_task_gc_serialization_fence(task_id)
                    grant_epoch = grant_organization_id = None
                    if grant_scope is not None:
                        authority, organization_id = grant_scope
                        witness = await authority.lock_current(uow=uow, user_id=owner_user_id,
                            organization_id=organization_id, agent_id=execution_values.get("agent_id"))
                        grant_epoch = witness.epoch
                        grant_organization_id = witness.organization_id
                        execution_fingerprint = _reservation_fingerprint(
                            TaskBudgetReservationKind.NEW_EXECUTION, execution_id,
                            {**execution_payload, "grant_epoch": grant_epoch,
                             "grant_organization_id": grant_organization_id})
                    if owner_user_id is not None:
                        task = await uow.agents.get_owned_task_for_update(task_id, owner_user_id)
                        if not owner_user_id or task is None:
                            raise PermissionError("Agent task access denied.")
                        if (task.assigned_agent_id != execution_values.get("agent_id")
                                or task.session_id != execution_values.get("session_id")):
                            raise PermissionError("Agent Task assignment changed.")
                        if admitted_agent is not None:
                            await self._require_admitted_agent_in_uow(
                                uow, task, owner_user_id, admitted_agent)
                    budget_record = await uow.agents.get_task_budget(task_id)
                    if budget_record is None:
                        if await uow.agents.has_execution_for_task(task_id):
                            raise TaskBudgetLegacyUninitializedError(
                                "Task has durable execution history but no TaskBudget."
                            )
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    actual_generation = int(
                        budget_record.incarnation_generation
                    )
                    if expected_generation is None:
                        expected_generation = actual_generation
                    elif actual_generation != expected_generation:
                        raise TaskBudgetIncarnationChangedError(
                            "TaskBudget incarnation changed during root admission"
                        )

                    existing_branch = await uow.agents.get_task_branch(
                        branch_id
                    )
                    existing_execution = await uow.agents.get_execution(
                        execution_id
                    )
                    existing_branch_reservation = (
                        await uow.agents.get_task_budget_reservation(
                            task_id,
                            TaskBudgetReservationKind.BRANCH.value,
                            branch_id,
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    existing_execution_reservation = (
                        await uow.agents.get_task_budget_reservation(
                            task_id,
                            TaskBudgetReservationKind.NEW_EXECUTION.value,
                            execution_id,
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    any_existing = any(
                        item is not None
                        for item in (
                            existing_branch,
                            existing_execution,
                            existing_branch_reservation,
                            existing_execution_reservation,
                        )
                    )
                    if any_existing:
                        if (
                            existing_branch is not None
                            and existing_branch.current_execution_id
                            not in (None, execution_id)
                        ):
                            raise TaskBudgetConflictError(
                                "Task already has a normalized TaskBranch; "
                                "second top-level execution is not R8-B root "
                                "admission."
                            )
                        if not all(
                            item is not None
                            for item in (
                                existing_branch,
                                existing_execution,
                                existing_branch_reservation,
                                existing_execution_reservation,
                            )
                        ):
                            raise TaskBudgetConflictError(
                                "Partial root admission state already exists."
                            )
                        self._verify_reservation(
                            existing_branch_reservation,
                            branch_fingerprint,
                        )
                        self._verify_reservation(
                            existing_execution_reservation,
                            execution_fingerprint,
                        )
                        if (
                            existing_branch.task_id != task_id
                            or str(existing_branch.resolution_state) != "OPEN"
                            or existing_branch.current_execution_id
                            != execution_id
                        ):
                            raise TaskBudgetConflictError(
                                "Root TaskBranch belongs to a different "
                                "durable admission."
                            )
                        if (
                            existing_execution.task_id != task_id
                            or existing_execution.branch_id != branch_id
                            or existing_execution.parent_execution_id
                            is not None
                            or int(existing_execution.revision) < 1
                        ):
                            raise TaskBudgetConflictError(
                                "Root AgentExecution does not match the "
                                "durable root admission."
                            )
                        if renewable:
                            expected_lease = RenewableTaskLease(
                                lease_owner_instance_id, 1, task_id, branch_id, expected_generation,
                                grant_epoch=grant_epoch, grant_organization_id=grant_organization_id)
                            state = existing_execution.context_state or {}
                            if state.get("_uar_fresh_lease") != expected_lease.marker():
                                raise TaskBudgetConflictError("Root lease admission provenance changed.")
                        await uow.commit()
                        return RootExecutionAdmission(
                            task_id=task_id,
                            branch_id=branch_id,
                            branch_revision=int(existing_branch.revision),
                            execution_id=execution_id,
                            execution_revision=int(
                                existing_execution.revision
                            ),
                            already_admitted=renewable,
                        )

                    task = await uow.agents.get_task(task_id)
                    if task is None:
                        raise TaskBudgetRequiredError(
                            f"Unknown AgentTask: {task_id}"
                        )

                    budget = _budget_from_record(budget_record)
                    self._require_open(budget)

                    if str(task.status) != "RUNNING":
                        raise TaskBudgetConflictError(
                            f"Root execution admission requires RUNNING Task, "
                            f"got {task.status}"
                        )

                    branches = await uow.agents.list_task_branches(task_id)
                    if branches:
                        raise TaskBudgetConflictError(
                            "Task already has a normalized TaskBranch; "
                            "second top-level execution is not R8-B root "
                            "admission."
                        )
                    if await uow.agents.has_execution_for_task(task_id):
                        raise TaskBudgetConflictError(
                            "Task already has AgentExecution history; "
                            "first-root admission is no longer valid."
                        )

                    if (
                        budget.active_branches
                        >= budget.limits.max_active_branches
                    ):
                        raise TaskBudgetExceededError(
                            "max_active_branches reached"
                        )
                    if (
                        budget.used_executions
                        >= budget.limits.max_total_executions
                    ):
                        raise TaskBudgetExceededError(
                            "max_total_executions reached"
                        )
                    if (
                        budget.active_executions
                        >= budget.limits.max_active_executions
                    ):
                        raise TaskBudgetExceededError(
                            "max_active_executions reached"
                        )

                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            task_id,
                            budget.revision,
                            {
                                "active_branches":
                                    budget.active_branches + 1,
                                "used_executions":
                                    budget.used_executions + 1,
                                "active_executions":
                                    budget.active_executions + 1,
                            },
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind": TaskBudgetReservationKind.BRANCH.value,
                            "reservation_key": branch_id,
                            "payload_fingerprint": branch_fingerprint,
                            "task_budget_incarnation_generation": expected_generation,
                        }
                    )
                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind":
                                TaskBudgetReservationKind.NEW_EXECUTION.value,
                            "reservation_key": execution_id,
                            "payload_fingerprint": execution_fingerprint,
                            "task_budget_incarnation_generation": expected_generation,
                        }
                    )
                    lease = None
                    if renewable:
                        if (task.session_id != normalized_execution_values["session_id"]
                                or task.assigned_agent_id != normalized_execution_values["agent_id"]):
                            raise TaskBudgetConflictError("Task lease assignment changed.")
                        lease = RenewableTaskLease(
                            lease_owner_instance_id, 1, task_id, branch_id, expected_generation,
                                grant_epoch=grant_epoch, grant_organization_id=grant_organization_id)
                        await uow.agents.save_renewable_root_execution(
                            normalized_execution_values, lease=lease, lease_seconds=lease_seconds, principal_fingerprint=principal_fingerprint)
                    else:
                        await uow.agents.save_execution(normalized_execution_values)
                    branch = await uow.agents.save_task_branch(
                        {
                            "branch_id": branch_id,
                            "task_id": task_id,
                            "parent_branch_id": None,
                            "base_execution_id": None,
                            "base_checkpoint_id": None,
                            "current_execution_id": execution_id,
                            "resolution_state": "OPEN",
                            "revision": 0,
                            "created_by": str(task.created_by),
                            "reason": "R8_ROOT_FIRST_EXECUTION",
                        }
                    )
                    await uow.agents.save_task_branch_context(
                        {
                            "branch_id": branch_id,
                            "revision": 0,
                            "overlay_messages": [],
                        }
                    )
                    if lease is not None:
                        await uow.agents.lock_renewable_task_execution_lease(
                            execution_id, **lease.fence())
                    await uow.commit()
                    return RootExecutionAdmission(
                        task_id=task_id,
                        branch_id=branch_id,
                        branch_revision=int(branch.revision),
                        execution_id=execution_id,
                        execution_revision=1,
                        lease=lease,
                    )
            except IntegrityError:
                # Reservation/branch uniqueness is the durable race fence.
                # Re-read on the next iteration to distinguish idempotent
                # same-execution replay from a competing root winner.
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            f"Root execution admission conflicts exhausted for {task_id}"
        )

    async def start_task_scoped_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        execution_values: dict[str, Any],
        delegation_depth: int = 0,
    ) -> int:
        """Atomically admit one task-scoped RUNNING execution.

        Top-level pristine executions are routed through the R8-B root
        admission transaction. Delegated child executions stay in the same
        normalized Branch and consume only NEW_EXECUTION capacity.
        """
        if execution_values.get("state") != "RUNNING":
            raise ValueError(
                "task-scoped execution admission must insert RUNNING state"
            )
        if execution_values.get("revision") != 1:
            raise ValueError(
                "task-scoped execution admission must insert revision=1"
            )
        if execution_values.get("parent_execution_id") is None:
            if execution_values.get("branch_id") is not None:
                raise TaskBudgetConflictError(
                    "new top-level execution on an existing branch is outside "
                    "R8-B; retry/fork authority is not implemented"
                )
            admission = await self.start_root_task_scoped_execution(
                task_id,
                execution_id=execution_id,
                execution_values=execution_values,
            )
            return admission.execution_revision

        await self.reserve_new_execution(
            task_id,
            execution_id=execution_id,
            execution_values=execution_values,
            delegation_depth=delegation_depth,
        )
        return 1

    async def resume_task_scoped_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        source_revision: int,
        transition_values: dict[str, Any],
        delegated: bool,
    ) -> int:
        """Atomically WAITING -> RUNNING and reacquire active capacity."""
        if transition_values.get("state") != "RUNNING":
            raise ValueError("resume transition must target RUNNING")

        def mutate(budget: TaskBudget) -> dict[str, Any]:
            self._require_open(budget)
            if budget.active_executions >= budget.limits.max_active_executions:
                raise TaskBudgetExceededError("max_active_executions reached")
            if (
                delegated
                and budget.active_parallel_agents
                >= budget.limits.max_parallel_agents
            ):
                raise TaskBudgetExceededError("max_parallel_agents reached")
            return {
                "active_executions": budget.active_executions + 1,
                "active_parallel_agents": (
                    budget.active_parallel_agents + 1
                    if delegated
                    else budget.active_parallel_agents
                ),
            }

        return await self._transition_execution_with_budget(
            task_id=task_id,
            execution_id=execution_id,
            source_revision=source_revision,
            expected_state="WAITING",
            transition_values=transition_values,
            kind=TaskBudgetReservationKind.RESUME_EXECUTION,
            reservation_key=f"{execution_id}:{source_revision}",
            reservation_payload={
                "execution_id": execution_id,
                "source_revision": source_revision,
                "delegated": delegated,
            },
            mutate_budget=mutate,
        )

    async def expire_task_scoped_waiting_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        source_revision: int,
        transition_values: dict[str, Any],
    ) -> int | None:
        """Atomically WAITING -> TIMEOUT with R8 multi-branch activity.

        WAITING already released active execution capacity, so this transition
        is deliberately TaskBudget-accounting neutral. The Task row is the
        serialization authority and the execution timeout plus aggregate Task
        projection commit together.
        """

        if str(transition_values.get("state") or "") != "TIMEOUT":
            raise ValueError("waiting expiry transition must target TIMEOUT")
        normalized = _normalize_execution_store_values(transition_values)

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    task = await uow.agents.get_task_for_update(task_id)
                    if task is None:
                        raise TaskBudgetRequiredError(
                            f"Unknown AgentTask: {task_id}"
                        )

                    execution = await uow.agents.get_execution(execution_id)
                    if execution is None:
                        raise TaskBudgetConflictError(
                            f"Unknown AgentExecution: {execution_id}"
                        )
                    if execution.task_id != task_id:
                        raise TaskBudgetConflictError(
                            "AgentExecution belongs to a different AgentTask."
                        )
                    if (
                        str(execution.state) != "WAITING"
                        or int(execution.revision) != int(source_revision)
                    ):
                        await uow.commit()
                        return None

                    updated = await uow.agents.compare_and_set_execution(
                        execution_id,
                        source_revision,
                        normalized,
                    )
                    if updated is None:
                        await uow.rollback()
                        return None

                    activity = await reconcile_multibranch_task_activity_in_uow(
                        uow,
                        task_id=task_id,
                        locked_task=task,
                    )
                    if activity is None:
                        # The timeout mutation is part of this same UoW, so an
                        # activity race rolls it back before retry.
                        await uow.rollback()
                        continue

                    await uow.commit()
                    return source_revision + 1
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            "Task-scoped WAITING expiry activity conflicts exhausted for "
            f"{task_id}/{execution_id}@{source_revision}"
        )

    async def recover_task_scoped_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        observed_owner_instance_id: str,
        observed_lease_generation: int,
        observed_lease_expires_at: datetime,
        takeover_now_utc: datetime,
        observed_revision: int | None = None,
    ) -> int:
        """Atomically publish a task-scoped stale RUNNING recovery safe point."""

        if not task_id or not execution_id:
            raise ValueError("task_id and execution_id must be non-empty")
        if (
            not isinstance(observed_owner_instance_id, str)
            or not observed_owner_instance_id.strip()
        ):
            raise ValueError(
                "observed_owner_instance_id must be a non-empty string"
            )
        if (
            isinstance(observed_lease_generation, bool)
            or not isinstance(observed_lease_generation, int)
            or observed_lease_generation <= 0
        ):
            raise ValueError(
                "observed_lease_generation must be a positive integer"
            )
        for field, value in (
            ("observed_lease_expires_at", observed_lease_expires_at),
            ("takeover_now_utc", takeover_now_utc),
        ):
            if (
                not isinstance(value, datetime)
                or value.tzinfo is None
                or value.utcoffset() != timedelta(0)
            ):
                raise ValueError(
                    f"{field} must be a timezone-aware UTC datetime"
                )
        if observed_revision is not None and (
            isinstance(observed_revision, bool)
            or not isinstance(observed_revision, int)
            or observed_revision < 0
        ):
            raise ValueError("observed_revision must be a non-negative integer")

        expected_generation: int | None = None
        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    execution = await uow.agents.get_execution(execution_id)
                    if (
                        execution is None
                        or str(execution.task_id or "") != str(task_id)
                    ):
                        raise TaskBudgetConflictError(
                            f"Unknown task-scoped execution: {execution_id}"
                        )

                    budget_record = await uow.agents.get_task_budget(task_id)
                    if budget_record is None:
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    actual_generation = int(
                        budget_record.incarnation_generation
                    )
                    if expected_generation is None:
                        expected_generation = actual_generation
                    elif actual_generation != expected_generation:
                        raise TaskBudgetIncarnationChangedError(
                            "TaskBudget incarnation changed during recovery"
                        )

                    delegated = execution.parent_execution_id is not None
                    current_state = str(execution.state)
                    current_revision = int(execution.revision)

                    # Exact uncertain-commit replay.  The reservation key stays
                    # the inherited R5/R7 execution_id:target_revision identity.
                    if (
                        current_state == "WAITING"
                        and str(execution.wait_reason) == "RECOVERY"
                        and execution.owner_instance_id is None
                        and execution.lease_expires_at is None
                        and int(execution.lease_generation)
                        == observed_lease_generation + 1
                        and (
                            observed_revision is None
                            or current_revision == observed_revision + 1
                        )
                    ):
                        target_revision = current_revision
                        source_revision = target_revision - 1
                        checkpoint_id = (
                            f"{execution_id}:checkpoint:{target_revision}"
                        )
                        if execution.current_checkpoint_id != checkpoint_id:
                            raise TaskBudgetConflictError(
                                "Committed recovery does not point at the "
                                "deterministic checkpoint."
                            )
                        payload = recovery_receipt_payload(
                            execution_id=execution_id,
                            source_revision=source_revision,
                            target_revision=target_revision,
                            checkpoint_id=checkpoint_id,
                            observed_owner_instance_id=(
                                observed_owner_instance_id
                            ),
                            observed_lease_generation=(
                                observed_lease_generation
                            ),
                            observed_lease_expires_at=(
                                observed_lease_expires_at
                            ),
                            takeover_now_utc=takeover_now_utc,
                        )
                        committed_checkpoint = await uow.agents.get_execution_checkpoint(checkpoint_id)
                        committed_receipt = dict(
                            (getattr(committed_checkpoint, "metadata_json", None) or {})
                            .get("r12_recovery_receipt") or {}
                        )
                        source = (execution.context_state or {}).get("_uar_recovery_source")
                        marked = committed_receipt.get("marked_source_lease")
                        if marked is not None or source is not None:
                            if (not isinstance(source, dict)
                                    or marked != source.get("source_lease")
                                    or source.get("source_revision") != source_revision):
                                raise TaskBudgetConflictError(
                                    "Committed marked recovery source identity changed."
                                )
                            payload["marked_source_lease"] = marked
                        checkpoint_fingerprint = (
                            recovery_safe_point_fingerprint(payload)
                        )
                        reservation_payload = {
                            **payload,
                            "delegated": delegated,
                        }
                        reservation_key = (
                            f"{execution_id}:{target_revision}"
                        )
                        reservation_fingerprint = _reservation_fingerprint(
                            TaskBudgetReservationKind.RELEASE_EXECUTION,
                            reservation_key,
                            reservation_payload,
                        )
                        reservation = (
                            await uow.agents.get_task_budget_reservation(
                                task_id,
                                TaskBudgetReservationKind.RELEASE_EXECUTION.value,
                                reservation_key,
                                expected_incarnation_generation=(
                                    expected_generation
                                ),
                            )
                        )
                        if reservation is None:
                            raise TaskBudgetConflictError(
                                "Committed recovery has no canonical "
                                "RELEASE_EXECUTION reservation."
                            )
                        self._verify_reservation(
                            reservation,
                            reservation_fingerprint,
                        )
                        checkpoint = (
                            await uow.agents.get_execution_checkpoint(
                                checkpoint_id
                            )
                        )
                        if (
                            checkpoint is None
                            or checkpoint.execution_id != execution_id
                            or int(checkpoint.execution_revision)
                            != target_revision
                            or checkpoint.wait_reason != "RECOVERY"
                            or dict(checkpoint.metadata_json or {}).get(
                                "r12_recovery_fingerprint"
                            )
                            != checkpoint_fingerprint
                        ):
                            raise TaskBudgetConflictError(
                                "Committed recovery checkpoint does not "
                                "match the frozen receipt."
                            )
                        await uow.commit()
                        return target_revision

                    durable_expiry = execution.lease_expires_at
                    if durable_expiry is not None:
                        if durable_expiry.tzinfo is None:
                            durable_expiry = durable_expiry.replace(
                                tzinfo=timezone.utc
                            )
                        else:
                            durable_expiry = durable_expiry.astimezone(
                                timezone.utc
                            )
                    if (
                        current_state != "RUNNING"
                        or execution.owner_instance_id
                        != observed_owner_instance_id
                        or int(execution.lease_generation)
                        != observed_lease_generation
                        or durable_expiry != observed_lease_expires_at
                        or durable_expiry is None
                        or durable_expiry > takeover_now_utc
                        or (
                            observed_revision is not None
                            and current_revision != observed_revision
                        )
                    ):
                        raise TaskBudgetConflictError(
                            "Execution no longer matches the exact expired "
                            "lease receipt."
                        )

                    # B5: bind the old renewable marker to the R12-E
                    # recovery receipt before any TaskBudget or checkpoint write.
                    marked_lease = await uow.agents.arm_expired_marked_task_recovery(
                        execution_id,
                        observed_owner_instance_id=observed_owner_instance_id,
                        observed_lease_generation=observed_lease_generation,
                        observed_lease_expires_at=observed_lease_expires_at,
                        takeover_now_utc=takeover_now_utc,
                    )
                    source_revision = current_revision
                    target_revision = source_revision + 1
                    checkpoint_id = (
                        f"{execution_id}:checkpoint:{target_revision}"
                    )
                    payload = recovery_receipt_payload(
                        execution_id=execution_id,
                        source_revision=source_revision,
                        target_revision=target_revision,
                        checkpoint_id=checkpoint_id,
                        observed_owner_instance_id=observed_owner_instance_id,
                        observed_lease_generation=observed_lease_generation,
                        observed_lease_expires_at=(
                            observed_lease_expires_at
                        ),
                        takeover_now_utc=takeover_now_utc,
                    )
                    if marked_lease is not None:
                        payload["marked_source_lease"] = marked_lease.marker()
                    checkpoint_fingerprint = (
                        recovery_safe_point_fingerprint(payload)
                    )
                    reservation_payload = {
                        **payload,
                        "delegated": delegated,
                    }
                    reservation_key = f"{execution_id}:{target_revision}"
                    reservation_fingerprint = _reservation_fingerprint(
                        TaskBudgetReservationKind.RELEASE_EXECUTION,
                        reservation_key,
                        reservation_payload,
                    )

                    existing = (
                        await uow.agents.get_task_budget_reservation(
                            task_id,
                            TaskBudgetReservationKind.RELEASE_EXECUTION.value,
                            reservation_key,
                            expected_incarnation_generation=(
                                expected_generation
                            ),
                        )
                    )
                    if existing is not None:
                        self._verify_reservation(
                            existing,
                            reservation_fingerprint,
                        )
                        # A reservation without the complete recovery safe
                        # point is a partial durable state and must fail closed.
                        raise TaskBudgetConflictError(
                            "Recovery RELEASE_EXECUTION reservation exists "
                            "without an idempotently provable WAITING winner."
                        )

                    try:
                        safe_point = (
                            await reconstruct_r7c_safe_point_in_uow(
                                uow,
                                execution,
                                require_pending_invocation_authority=True,
                            )
                        )
                    except SafePointReconstructionError as exc:
                        raise TaskBudgetConflictError(str(exc)) from exc

                    budget = _budget_from_record(budget_record)
                    if budget.active_executions <= 0:
                        raise TaskBudgetConflictError(
                            "active_executions is already zero"
                        )
                    if delegated and budget.active_parallel_agents <= 0:
                        raise TaskBudgetConflictError(
                            "active_parallel_agents is already zero"
                        )
                    budget_updates = {
                        "active_executions": budget.active_executions - 1,
                        "active_parallel_agents": (
                            budget.active_parallel_agents - 1
                            if delegated
                            else budget.active_parallel_agents
                        ),
                    }
                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            task_id,
                            budget.revision,
                            budget_updates,
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    checkpoint_values = {
                        "checkpoint_id": checkpoint_id,
                        "execution_id": execution_id,
                        "execution_revision": target_revision,
                        "session_id": execution.session_id,
                        "task_id": execution.task_id,
                        "branch_id": execution.branch_id,
                        "iteration": safe_point.iteration_number,
                        "wait_reason": "RECOVERY",
                        "remaining_active_budget_seconds": (
                            execution.remaining_active_budget_seconds
                        ),
                        "wait_expires_at": None,
                        "origin_client_id": execution.bound_client_id,
                        "origin_connection_id": (
                            execution.bound_connection_id
                        ),
                        "transcript_snapshot": list(
                            safe_point.transcript_snapshot
                        ),
                        "metadata_json": {
                            "r12_recovery_fingerprint": (
                                checkpoint_fingerprint
                            ),
                            "r12_recovery_receipt": payload,
                            "r12_recovery_iteration_id": (
                                safe_point.iteration_id
                            ),
                            "r12_recovery_active_tool_call_ids": [
                                str(item.tool_call_id)
                                for item in safe_point.ordered_tool_calls
                            ],
                        },
                    }
                    transition_values = {
                        "state": "WAITING",
                        "wait_reason": "RECOVERY",
                        "wait_expires_at": None,
                        "remaining_active_budget_seconds": (
                            execution.remaining_active_budget_seconds
                        ),
                        "bound_connection_id": None,
                        "completed_at": None,
                    }
                    try:
                        staged_values = await stage_waiting_checkpoint(
                            uow,
                            execution=execution,
                            source_revision=source_revision,
                            transition_values=transition_values,
                            checkpoint_values=checkpoint_values,
                            pending_invocations=(
                                safe_point.ordered_pending_invocations
                            ),
                        )
                    except WaitingCheckpointConflictError as exc:
                        raise TaskBudgetConflictError(str(exc)) from exc

                    recovered = (
                        await uow.agents.compare_and_set_recovery_waiting_execution(
                            execution_id,
                            source_revision,
                            observed_owner_instance_id=(
                                observed_owner_instance_id
                            ),
                            observed_lease_generation=(
                                observed_lease_generation
                            ),
                            observed_lease_expires_at=(
                                observed_lease_expires_at
                            ),
                            takeover_now_utc=takeover_now_utc,
                            values=staged_values,
                        )
                    )
                    if recovered is None:
                        await uow.rollback()
                        continue

                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind": (
                                TaskBudgetReservationKind.RELEASE_EXECUTION.value
                            ),
                            "reservation_key": reservation_key,
                            "payload_fingerprint": reservation_fingerprint,
                            "task_budget_incarnation_generation": (
                                expected_generation
                            ),
                        }
                    )
                    await uow.commit()
                    return target_revision
            except IntegrityError:
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            "Task-scoped recovery conflicts exhausted for "
            f"{task_id}/{execution_id}"
        )

    async def fail_unrecoverable_task_scoped_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        source_revision: int,
        observed_owner_instance_id: str,
        observed_lease_generation: int,
        observed_lease_expires_at: datetime,
        takeover_now_utc: datetime,
        reason_code: str,
    ) -> int:
        """Atomically fail one exact stale task execution and release capacity."""

        if not task_id or not execution_id:
            raise ValueError("task_id and execution_id must be non-empty")
        if isinstance(source_revision, bool) or not isinstance(
            source_revision, int
        ) or source_revision < 0:
            raise ValueError("source_revision must be a non-negative integer")
        if (
            not isinstance(reason_code, str)
            or not reason_code
            or not reason_code.replace("_", "").isalnum()
        ):
            raise ValueError("reason_code must be a non-empty token")
        if (
            not isinstance(observed_owner_instance_id, str)
            or not observed_owner_instance_id.strip()
        ):
            raise ValueError(
                "observed_owner_instance_id must be a non-empty string"
            )
        if (
            isinstance(observed_lease_generation, bool)
            or not isinstance(observed_lease_generation, int)
            or observed_lease_generation <= 0
        ):
            raise ValueError(
                "observed_lease_generation must be a positive integer"
            )
        for field, value in (
            ("observed_lease_expires_at", observed_lease_expires_at),
            ("takeover_now_utc", takeover_now_utc),
        ):
            if (
                not isinstance(value, datetime)
                or value.tzinfo is None
                or value.utcoffset() != timedelta(0)
            ):
                raise ValueError(
                    f"{field} must be a timezone-aware UTC datetime"
                )

        target_revision = source_revision + 1
        expected_error = (
            "R12_STALE_RECOVERY_UNRECOVERABLE:"
            f"{reason_code}"
        )
        expected_generation: int | None = None

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    execution = await uow.agents.get_execution(execution_id)
                    if (
                        execution is None
                        or str(execution.task_id or "") != str(task_id)
                    ):
                        raise TaskBudgetConflictError(
                            f"Unknown task-scoped execution: {execution_id}"
                        )

                    state = getattr(execution, "context_state", None)
                    if isinstance(state, Mapping) and "_uar_fresh_lease" in state:
                        terminal = await uow.agents.fail_expired_renewable_task_execution(
                            execution_id, task_id=task_id, source_revision=source_revision,
                            observed_owner_instance_id=observed_owner_instance_id,
                            observed_lease_generation=observed_lease_generation,
                            observed_lease_expires_at=observed_lease_expires_at,
                            takeover_now_utc=takeover_now_utc, reason_code=reason_code,
                        )
                        await uow.commit()
                        return terminal.revision

                    budget_record = await uow.agents.get_task_budget(task_id)
                    if budget_record is None:
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    actual_generation = int(
                        budget_record.incarnation_generation
                    )
                    if expected_generation is None:
                        expected_generation = actual_generation
                    elif actual_generation != expected_generation:
                        raise TaskBudgetIncarnationChangedError(
                            "TaskBudget incarnation changed during stale failure"
                        )

                    delegated = execution.parent_execution_id is not None
                    receipt_payload = {
                        "execution_id": str(execution_id),
                        "source_revision": int(source_revision),
                        "target_revision": int(target_revision),
                        "target_state": "FAILED",
                        "reason_code": str(reason_code),
                        "observed_owner_instance_id": str(
                            observed_owner_instance_id
                        ),
                        "observed_lease_generation": int(
                            observed_lease_generation
                        ),
                        "observed_lease_expires_at": (
                            observed_lease_expires_at.isoformat()
                        ),
                        "takeover_now_utc": takeover_now_utc.isoformat(),
                        "delegated": delegated,
                    }
                    reservation_key = (
                        f"{execution_id}:{target_revision}"
                    )
                    reservation_fingerprint = _reservation_fingerprint(
                        TaskBudgetReservationKind.RELEASE_EXECUTION,
                        reservation_key,
                        receipt_payload,
                    )

                    if (
                        str(execution.state) == "FAILED"
                        and int(execution.revision) == target_revision
                        and str(execution.error or "") == expected_error
                        and execution.owner_instance_id is None
                        and execution.lease_expires_at is None
                        and int(execution.lease_generation)
                        == observed_lease_generation + 1
                    ):
                        reservation = (
                            await uow.agents.get_task_budget_reservation(
                                task_id,
                                TaskBudgetReservationKind.RELEASE_EXECUTION.value,
                                reservation_key,
                                expected_incarnation_generation=(
                                    expected_generation
                                ),
                            )
                        )
                        if reservation is None:
                            raise TaskBudgetConflictError(
                                "Committed stale failure has no canonical "
                                "RELEASE_EXECUTION reservation."
                            )
                        self._verify_reservation(
                            reservation,
                            reservation_fingerprint,
                        )
                        await uow.commit()
                        return target_revision

                    durable_expiry = execution.lease_expires_at
                    if durable_expiry is not None:
                        if durable_expiry.tzinfo is None:
                            durable_expiry = durable_expiry.replace(
                                tzinfo=timezone.utc
                            )
                        else:
                            durable_expiry = durable_expiry.astimezone(
                                timezone.utc
                            )
                    if (
                        str(execution.state) != "RUNNING"
                        or int(execution.revision) != source_revision
                        or execution.owner_instance_id
                        != observed_owner_instance_id
                        or int(execution.lease_generation)
                        != observed_lease_generation
                        or durable_expiry != observed_lease_expires_at
                        or durable_expiry is None
                        or durable_expiry > takeover_now_utc
                    ):
                        raise TaskBudgetConflictError(
                            "Execution no longer matches the exact expired "
                            "lease receipt."
                        )

                    existing = (
                        await uow.agents.get_task_budget_reservation(
                            task_id,
                            TaskBudgetReservationKind.RELEASE_EXECUTION.value,
                            reservation_key,
                            expected_incarnation_generation=(
                                expected_generation
                            ),
                        )
                    )
                    if existing is not None:
                        self._verify_reservation(
                            existing,
                            reservation_fingerprint,
                        )
                        raise TaskBudgetConflictError(
                            "Stale failure RELEASE_EXECUTION reservation exists "
                            "without an idempotently provable FAILED winner."
                        )

                    budget = _budget_from_record(budget_record)
                    if budget.active_executions <= 0:
                        raise TaskBudgetConflictError(
                            "active_executions is already zero"
                        )
                    if delegated and budget.active_parallel_agents <= 0:
                        raise TaskBudgetConflictError(
                            "active_parallel_agents is already zero"
                        )
                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            task_id,
                            budget.revision,
                            {
                                "active_executions": (
                                    budget.active_executions - 1
                                ),
                                "active_parallel_agents": (
                                    budget.active_parallel_agents - 1
                                    if delegated
                                    else budget.active_parallel_agents
                                ),
                            },
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    terminal = (
                        await uow.agents
                        .compare_and_set_expired_execution_terminal(
                            execution_id,
                            source_revision,
                            observed_owner_instance_id=(
                                observed_owner_instance_id
                            ),
                            observed_lease_generation=(
                                observed_lease_generation
                            ),
                            observed_lease_expires_at=(
                                observed_lease_expires_at
                            ),
                            takeover_now_utc=takeover_now_utc,
                            reason_code=reason_code,
                        )
                    )
                    if terminal is None:
                        await uow.rollback()
                        continue

                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind": (
                                TaskBudgetReservationKind.RELEASE_EXECUTION.value
                            ),
                            "reservation_key": reservation_key,
                            "payload_fingerprint": reservation_fingerprint,
                            "task_budget_incarnation_generation": (
                                expected_generation
                            ),
                        }
                    )
                    await uow.commit()
                    return target_revision
            except IntegrityError:
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            "Task-scoped stale failure conflicts exhausted for "
            f"{task_id}/{execution_id}"
        )


    async def finish_task_scoped_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        source_revision: int,
        transition_values: dict[str, Any],
        delegated: bool,
        checkpoint_values: dict[str, Any] | None = None,
        pending_invocations: Sequence[dict[str, Any]] = (),
        recovery_fence: Mapping[str, Any] | None = None,
        expected_incarnation_generation: int | None = None,
        renewable_lease: RenewableTaskLease | None = None,
        publication_guard=None,
    ) -> int:
        """Atomically release one RUNNING execution's active capacity."""
        target_state = str(transition_values.get("state") or "")
        if target_state not in {
            "WAITING",
            "COMPLETED",
            "FAILED",
            "CANCELLED",
            "TIMEOUT",
        }:
            raise ValueError(
                "finish transition must target WAITING or a terminal state"
            )

        target_revision = source_revision + 1
        if target_state != "WAITING" and checkpoint_values is not None:
            raise ValueError(
                "checkpoint_values are only valid for WAITING transitions"
            )

        if publication_guard is not None and renewable_lease is None:
            raise ValueError("Task publication requires renewable lease.")
        if renewable_lease is not None:
            if (not isinstance(renewable_lease, RenewableTaskLease)
                    or renewable_lease.task_id != task_id
                    or delegated != renewable_lease.delegated
                    or recovery_fence is not None
                    or expected_incarnation_generation not in (
                        None, renewable_lease.task_budget_incarnation_generation)
                    or (target_state == "WAITING") != (checkpoint_values is not None)
                    or (checkpoint_values is None and pending_invocations)):
                raise TaskBudgetConflictError("Invalid renewable Task finish authority.")
            return await self._finish_renewable_task(
                execution_id, source_revision, transition_values, renewable_lease,
                checkpoint_values, pending_invocations, publication_guard=publication_guard)

        def mutate(budget: TaskBudget) -> dict[str, Any]:
            if budget.active_executions <= 0:
                raise TaskBudgetConflictError(
                    "active_executions is already zero"
                )
            if delegated and budget.active_parallel_agents <= 0:
                raise TaskBudgetConflictError(
                    "active_parallel_agents is already zero"
                )
            return {
                "active_executions": budget.active_executions - 1,
                "active_parallel_agents": (
                    budget.active_parallel_agents - 1
                    if delegated
                    else budget.active_parallel_agents
                ),
            }

        return await self._transition_execution_with_budget(
            task_id=task_id,
            execution_id=execution_id,
            source_revision=source_revision,
            expected_state="RUNNING",
            transition_values=transition_values,
            kind=TaskBudgetReservationKind.RELEASE_EXECUTION,
            reservation_key=f"{execution_id}:{target_revision}",
            reservation_payload={
                "execution_id": execution_id,
                "target_revision": target_revision,
                "target_state": target_state,
                "delegated": delegated,
                "checkpoint_id": (
                    str(checkpoint_values.get("checkpoint_id"))
                    if checkpoint_values is not None
                    else None
                ),
                "pending_invocations": [
                    {
                        "ordinal": int(item["ordinal"]),
                        "invocation_id": str(item["invocation_id"]),
                        "tool_call_id": str(item["tool_call_id"]),
                        "capability_id": str(item["capability_id"]),
                    }
                    for item in pending_invocations
                ],
            },
            mutate_budget=mutate,
            checkpoint_values=checkpoint_values,
            pending_invocations=pending_invocations,
            recovery_fence=recovery_fence,
            expected_incarnation_generation=(
                expected_incarnation_generation
            ),
        )

    async def _finish_renewable_task(self, execution_id, source_revision, values, lease,
                                     checkpoint_values, pending_invocations, *, publication_guard=None):
        """Exact release receipt, scoped Task lease, one SQL transaction."""
        normalized = _normalize_execution_store_values(values)
        key = f"{execution_id}:{source_revision + 1}"
        fingerprint = _reservation_fingerprint(
            TaskBudgetReservationKind.RELEASE_EXECUTION, key,
            {"renewable_lease": lease.marker(), "transition": normalized,
             "checkpoint": checkpoint_values, "pending_invocations": list(pending_invocations)})
        async with self._uow_factory() as uow:
            execution, budget = await uow.agents.lock_renewable_task_finish(execution_id, lease)
            receipt = await uow.agents.get_task_budget_reservation(
                lease.task_id, "RELEASE_EXECUTION", key,
                expected_incarnation_generation=lease.task_budget_incarnation_generation)
            if receipt is not None:
                if publication_guard is not None:
                    await publication_guard(uow, execution, "finish", normalized)
                self._verify_reservation(receipt, fingerprint)
                if (execution.revision != source_revision + 1
                        or execution.state != normalized["state"]
                        or execution.owner_instance_id is not None or execution.lease_expires_at is not None):
                    raise TaskBudgetConflictError("Renewable Task release receipt no longer matches.")
                if checkpoint_values is not None:
                    await verify_committed_waiting_checkpoint(
                        uow, execution=execution, source_revision=source_revision,
                        checkpoint_values=checkpoint_values, pending_invocations=pending_invocations)
                await uow.commit()
                return source_revision + 1
            if execution.state != "RUNNING" or execution.revision != source_revision:
                raise TaskBudgetConflictError("Renewable Task release source changed.")
            if checkpoint_values is not None:
                normalized = await stage_waiting_checkpoint(
                    uow, execution=execution, source_revision=source_revision,
                    transition_values=normalized, checkpoint_values=checkpoint_values,
                    pending_invocations=pending_invocations, fresh_lease=lease.projection_fence(execution_id))
            if publication_guard is not None:
                await publication_guard(uow, execution, "finish", normalized)
            await uow.agents.finish_renewable_task_execution(
                execution_id, source_revision, normalized, lease=lease, fingerprint=fingerprint)
            await uow.commit()
            return source_revision + 1

    async def reserve_tool_call_batch(
        self,
        task_id: str,
        calls: Sequence[dict[str, Any]],
        *,
        task_projection_fence: Mapping[str, Any] | None = None,
        iteration_id: str | None = None,
    ) -> TaskBudget:
        """Atomically reserve all not-yet-reserved logical tool calls."""
        if (task_projection_fence is not None or iteration_id is not None) and (
            not isinstance(task_projection_fence, Mapping)
            or not isinstance(iteration_id, str) or not iteration_id
        ):
            raise TaskBudgetConflictError("INVALID_RENEWABLE_TOOL_ACCOUNTING_AUTHORITY")

        normalized: list[tuple[str, dict[str, Any], str, str]] = []
        seen: dict[str, str] = {}
        for raw in calls:
            payload = to_json_safe(
                dict(raw),
                path="task_budget.tool_call",
            )
            key = str(payload.get("tool_call_id") or "")
            if not key:
                raise ValueError("tool_call_id must be non-empty")
            capability_id = str(payload.get("capability_id") or "")
            fingerprint = _reservation_fingerprint(
                TaskBudgetReservationKind.TOOL_CALL,
                key,
                payload,
            )
            prior = seen.get(key)
            if prior is not None:
                if prior != fingerprint:
                    raise TaskBudgetConflictError(
                        "tool_call_id was reused with a different payload"
                    )
                continue
            seen[key] = fingerprint
            normalized.append(
                (key, payload, fingerprint, capability_id)
            )

        if not normalized:
            raise ValueError("calls must not be empty")
        payloads = [payload for _, payload, _, _ in normalized]

        dual = self._user_budget_dual_accounting
        binding, preflight_generation = (
            await self._preflight_resource_accounting(task_id)
            if dual is not None
            else (None, None)
        )
        if binding is not None and any(
            not capability_id
            for _key, _payload, _fingerprint, capability_id in normalized
        ):
            raise TaskBudgetUnsupportedLegacyMirrorError(
                "enrolled tool call requires canonical capability_id"
            )

        expected_generation = preflight_generation
        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    if binding is not None:
                        await uow.user_budgets.begin_write_intent()
                        current_binding = (
                            await uow.user_budgets.get_task_binding(task_id)
                        )
                        if current_binding is None:
                            raise TaskBudgetConflictError(
                                "USER_BUDGET_BINDING_DRIFT: "
                                "enrolled Task binding disappeared"
                            )
                        dual.require_same_binding(
                            binding,
                            current_binding,
                        )
                    elif dual is not None:
                        current_binding = (
                            await uow.user_budgets.get_task_binding(task_id)
                        )
                        if current_binding is not None:
                            raise TaskBudgetLegacyBecameEnrolledError(
                                "legacy tool batch observed a durable UBQ binding"
                            )

                    if task_projection_fence is not None:
                        await uow.agents.lock_task_tool_accounting(
                            task_id, task_projection_fence, iteration_id, payloads,
                        )
                    else:
                        guard = getattr(uow.agents, "require_unmarked_tool_accounting", None)
                        if callable(guard):
                            await guard(task_id, payloads)

                    budget_record = await uow.agents.get_task_budget(task_id)
                    if budget_record is None:
                        if await uow.agents.has_execution_for_task(task_id):
                            raise TaskBudgetLegacyUninitializedError(
                                "Task has durable execution history but no "
                                "TaskBudget."
                            )
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )

                    actual_generation = int(
                        budget_record.incarnation_generation
                    )
                    if expected_generation is None:
                        expected_generation = actual_generation
                    elif actual_generation != int(expected_generation):
                        raise TaskBudgetIncarnationChangedError(
                            "TaskBudget incarnation changed during tool batch"
                        )

                    budget = _budget_from_record(budget_record)
                    missing: list[
                        tuple[str, dict[str, Any], str, str]
                    ] = []

                    for (
                        key,
                        payload,
                        fingerprint,
                        capability_id,
                    ) in normalized:
                        existing = (
                            await uow.agents.get_task_budget_reservation(
                                task_id,
                                TaskBudgetReservationKind.TOOL_CALL.value,
                                key,
                                expected_incarnation_generation=(
                                    expected_generation
                                ),
                            )
                        )
                        if existing is None:
                            missing.append(
                                (
                                    key,
                                    payload,
                                    fingerprint,
                                    capability_id,
                                )
                            )
                            continue

                        self._verify_reservation(existing, fingerprint)
                        if (
                            binding is not None
                            and not self._user_tool_quota_enabled
                        ):
                            await dual.require_mirror_replay_in_uow(
                                uow,
                                binding=binding,
                                task_budget_kind=(
                                    TaskBudgetReservationKind.TOOL_CALL.value
                                ),
                                reservation_key=key,
                                source_payload_fingerprint=fingerprint,
                                dimensions=dual.tool_call_dimensions(
                                    capability_id
                                ),
                            )

                    if not missing:
                        if task_projection_fence is not None:
                            await uow.agents.lock_task_tool_accounting(
                                task_id, task_projection_fence, iteration_id, payloads,
                            )
                        await uow.commit()
                        return budget

                    self._require_open(budget)
                    proposed = budget.used_tool_calls + len(missing)
                    if self._user_tool_quota_enabled:
                        proposed = min(
                            proposed,
                            budget.limits.max_total_tool_calls,
                        )
                    elif proposed > budget.limits.max_total_tool_calls:
                        raise TaskBudgetExceededError(
                            "max_total_tool_calls exceeded"
                        )

                    updated = await uow.agents.compare_and_set_task_budget(
                        task_id,
                        budget.revision,
                        {"used_tool_calls": proposed},
                        expected_incarnation_generation=expected_generation,
                    )
                    if updated is None:
                        await uow.rollback()
                        continue

                    for (
                        key,
                        _payload,
                        fingerprint,
                        capability_id,
                    ) in missing:
                        await uow.agents.save_task_budget_reservation(
                            {
                                "task_id": task_id,
                                "kind": (
                                    TaskBudgetReservationKind.TOOL_CALL.value
                                ),
                                "reservation_key": key,
                                "payload_fingerprint": fingerprint,
                                "task_budget_incarnation_generation": (
                                    expected_generation
                                ),
                            }
                        )
                        if (
                            binding is not None
                            and not self._user_tool_quota_enabled
                        ):
                            await dual.mirror_resource_in_uow(
                                uow,
                                binding=binding,
                                task_budget_kind=(
                                    TaskBudgetReservationKind.TOOL_CALL.value
                                ),
                                reservation_key=key,
                                source_payload_fingerprint=fingerprint,
                                dimensions=dual.tool_call_dimensions(
                                    capability_id
                                ),
                            )

                    result = _budget_from_record(updated)
                    if task_projection_fence is not None:
                        await uow.agents.lock_task_tool_accounting(
                            task_id, task_projection_fence, iteration_id, payloads,
                        )
                    await uow.commit()
                    return result
            except IntegrityError:
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise
            except Exception as exc:
                if dual is not None and dual.is_retryable_error(exc):
                    continue
                raise

        raise TaskBudgetConflictError(
            f"Tool-call reservation conflicts exhausted for {task_id}"
        )

    async def reconcile_multibranch_task_activity(
        self,
        task_id: str,
    ):
        """Retry/rederive the minimal R8 multi-branch Task activity projection."""

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    task = await uow.agents.get_task_for_update(task_id)
                    if task is None:
                        raise TaskBudgetRequiredError(
                            f"Unknown AgentTask: {task_id}"
                        )
                    updated = await reconcile_multibranch_task_activity_in_uow(
                        uow,
                        task_id=task_id,
                        locked_task=task,
                    )
                    if updated is None:
                        await uow.rollback()
                        continue
                    await uow.commit()
                    return updated
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            f"Task activity CAS conflicts exhausted for {task_id}"
        )

    async def get_budget(self, task_id: str) -> TaskBudget | None:
        async with self._uow_factory() as uow:
            record = await uow.agents.get_task_budget(task_id)
            if record is None:
                await uow.commit()
                return None
            budget = _budget_from_record(record)
            await uow.commit()
            return budget

    async def ensure_budget(
        self,
        task_id: str,
        limits: TaskBudgetLimits,
        policy: TaskBudgetPolicy | None = None,
    ) -> TaskBudget:
        policy = policy or TaskBudgetPolicy()
        fingerprint = task_budget_policy_fingerprint(limits, policy)

        try:
            async with self._uow_factory() as uow:
                existing = await uow.agents.get_task_budget(task_id)
                if existing is not None:
                    budget = _budget_from_record(existing)
                    self._require_same_policy(
                        budget,
                        policy,
                        fingerprint,
                    )
                    await uow.commit()
                    return budget

                task = await uow.agents.get_task(task_id)
                if task is None:
                    raise TaskBudgetRequiredError(
                        f"Unknown AgentTask: {task_id}"
                    )
                if str(task.status) in {"COMPLETED", "CANCELLED"}:
                    raise TaskBudgetClosedError(
                        f"Terminal AgentTask cannot initialize budget: {task_id}"
                    )
                if await uow.agents.has_execution_for_task(task_id):
                    raise TaskBudgetLegacyUninitializedError(
                        "Task has durable execution history but no TaskBudget; "
                        "usage cannot be reconstructed safely."
                    )

                record = await uow.agents.save_task_budget(
                    self._new_budget_values(
                        task_id,
                        limits,
                        policy,
                        fingerprint,
                    )
                )
                budget = _budget_from_record(record)
                await uow.commit()
                return budget
        except IntegrityError:
            # Concurrent pristine initialization: reload the winner and verify
            # that the immutable policy is identical.
            async with self._uow_factory() as uow:
                existing = await uow.agents.get_task_budget(task_id)
                if existing is None:
                    raise TaskBudgetConflictError(
                        f"Concurrent TaskBudget initialization lost: {task_id}"
                    )
                budget = _budget_from_record(existing)
                self._require_same_policy(
                    budget,
                    policy,
                    fingerprint,
                )
                await uow.commit()
                return budget

    async def start_owned_child(
        self, store, parent, parent_fence, invocation, iteration_id, child, values,
        *, lease_seconds, catalog, principal_fingerprint,
    ):
        """Charge one supervised child in the transaction proving its parent ToolCall."""
        from ..capability.contracts.definition import CapabilityKind, CapabilityExecutionMode
        from ..capability.contracts.invocation import CapabilityInvocationState

        task_id = parent.task_id
        if (not task_id or child.task_id != task_id or child.branch_id != parent.branch_id
                or child.session_id != parent.session_id or child.parent_execution_id != parent.execution_id
                or child.identity != parent.identity or child.identity.auth_type != "jwt"
                or child.agent is None or child.agent.name != child.agent_id
                or child.agent_id != invocation.capability_id or child.input != invocation.arguments
                or child.causation_id != invocation.invocation_id or not child.causation_id
                or invocation.kind is not CapabilityKind.AGENT
                or invocation.execution_mode is not CapabilityExecutionMode.LONG_RUNNING
                or invocation.state is not CapabilityInvocationState.RUNNING or invocation.attempt != 1):
            raise TaskBudgetConflictError("Child delegation scope changed.")
        normalized = _normalize_execution_store_values(values)
        async with self._uow_factory() as uow:
            if catalog is not None:
                # Disable affects new admissions, never a child already committed.
                await uow.agents.lock_task_gc_serialization_fence(task_id)
                await uow.agents.lock_new_personal_agent(child.identity.user_id, child.agent_id)
            row, call = await store.lock_fresh_tool_dispatch(
                uow, parent, invocation, iteration_id=iteration_id, fresh_lease=parent_fence, catalog=catalog,
            )
            if (call.status != "PENDING" or await uow.agents.get_tool_result(row.id, call.tool_call_id)
                    or normalized["request"] != call.arguments):
                raise TaskBudgetConflictError("Child ToolCall is no longer pending.")
            record = await uow.agents.get_task_budget_for_update(task_id)
            budget = _budget_from_record(record)
            lineage = await self._resolve_child_lineage(uow, task_id, budget, row.id, child.agent_id)
            if lineage.branch_id != child.branch_id:
                raise TaskBudgetConflictError("Delegated branch changed.")
            changes = self._new_execution_charge(budget, lineage.delegation_depth, True)
            branch = await uow.agents.get_task_branch_for_update(parent.branch_id)
            grant = await store._lock_renewable_activation_grant(uow, child, catalog)
            proof = {
                "parent_fence": parent_fence, "parent_revision": row.revision,
                "branch_head": branch.current_execution_id, "iteration_id": iteration_id,
                "tool_call_id": call.tool_call_id, "invocation_id": call.invocation_id,
                "child_agent_id": child.agent_id,
            }
            kind = TaskBudgetReservationKind.NEW_EXECUTION
            fingerprint = _reservation_fingerprint(kind, child.execution_id, proof)
            generation = record.incarnation_generation
            lease = RenewableTaskLease(
                row.owner_instance_id, 1, task_id, branch.branch_id, generation, activation_kind="CHILD",
                execution_id=child.execution_id, parent_execution_id=row.id,
                admission_fingerprint=fingerprint, parent_branch_id=branch.parent_branch_id,
                grant_epoch=grant.epoch if grant else None,
                grant_organization_id=grant.organization_id if grant else None,
            )
            updated = await uow.agents.compare_and_set_task_budget(
                task_id, budget.revision, changes, expected_incarnation_generation=generation,
            )
            if updated is None:
                raise TaskBudgetConflictError("Child budget revision changed.")
            child_row = await uow.agents.insert_renewable_child(
                normalized, lease=lease, proof=proof, lease_seconds=lease_seconds,
                principal_fingerprint=principal_fingerprint,
            )
            await uow.agents.save_task_budget_reservation({
                "task_id": task_id, "kind": kind.value, "reservation_key": child.execution_id,
                "payload_fingerprint": fingerprint, "task_budget_incarnation_generation": generation,
            })
            await store._require_live_task_runner_grant_in_uow(uow, child_row, child, catalog)
            parent.ensure_active()
            child.ensure_active()
            store._require_projection_lease_now(row, parent_fence)
            await uow.commit()
            return InitialExecutionAdmission(task_id, branch.branch_id, branch.revision, child.execution_id, 1, lease)

    def _new_execution_charge(self, budget, delegation_depth, delegated):
        self._require_open(budget)
        if delegation_depth > budget.limits.max_delegation_depth:
            raise DelegationDepthExceededError(
                f"delegation_depth={delegation_depth} exceeds "
                f"{budget.limits.max_delegation_depth}"
            )
        if budget.used_executions >= budget.limits.max_total_executions:
            raise TaskBudgetExceededError("max_total_executions reached")
        if budget.active_executions >= budget.limits.max_active_executions:
            raise TaskBudgetExceededError("max_active_executions reached")
        if (
            delegated
            and budget.active_parallel_agents
            >= budget.limits.max_parallel_agents
        ):
            raise TaskBudgetExceededError("max_parallel_agents reached")
        return {
            "used_executions": budget.used_executions + 1,
            "active_executions": budget.active_executions + 1,
            "active_parallel_agents": (
                budget.active_parallel_agents + 1
                if delegated
                else budget.active_parallel_agents
            ),
        }

    async def reserve_new_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        execution_values: dict[str, Any],
        delegation_depth: int = 0,
    ) -> TaskBudget:
        if delegation_depth < 0:
            raise ValueError("delegation_depth must be non-negative")
        if execution_values.get("id") != execution_id:
            raise ValueError("execution_values.id must match execution_id")
        if execution_values.get("task_id") != task_id:
            raise ValueError("execution_values.task_id must match task_id")
        normalized_execution_values = _normalize_execution_store_values(
            execution_values
        )
        reservation_execution_values = to_json_safe(
            normalized_execution_values,
            path="task_budget.execution_reservation",
        )
        delegated = (
            normalized_execution_values.get("parent_execution_id")
            is not None
        )

        def mutate(budget: TaskBudget) -> dict[str, Any]:
            return self._new_execution_charge(budget, delegation_depth, delegated)

        async def validate_delegated_branch(uow) -> None:
            if not delegated:
                return
            branch_id = normalized_execution_values.get("branch_id")
            parent_execution_id = normalized_execution_values.get(
                "parent_execution_id"
            )
            if not branch_id:
                raise TaskBudgetConflictError(
                    "Delegated execution requires durable branch_id."
                )
            branch = await uow.agents.get_task_branch(str(branch_id))
            if (
                branch is None
                or branch.task_id != task_id
                or str(branch.resolution_state) != "OPEN"
            ):
                raise TaskBudgetConflictError(
                    "Delegated execution requires an OPEN TaskBranch owned "
                    "by the same AgentTask."
                )
            parent = await uow.agents.get_execution(
                str(parent_execution_id)
            )
            if (
                parent is None
                or parent.task_id != task_id
                or parent.branch_id != branch_id
            ):
                raise TaskBudgetConflictError(
                    "Delegated execution parent must belong to the same "
                    "TaskBranch."
                )
            # Legacy admission carries no parent runner, ToolCall or lease proof.
            # Check both first admission and idempotent replay in this UoW.
            state = getattr(parent, "context_state", None)
            if isinstance(state, Mapping) and "_uar_fresh_lease" in state:
                raise TaskBudgetConflictError(
                    "Delegation from a renewable parent requires owned admission."
                )

        async def side_effect(uow):
            await validate_delegated_branch(uow)
            existing = await uow.agents.get_execution(execution_id)
            if existing is not None:
                raise TaskBudgetConflictError(
                    "Execution exists without matching TaskBudget reservation."
                )
            await uow.agents.save_execution(normalized_execution_values)

        async def verify_idempotent(uow):
            await validate_delegated_branch(uow)
            existing = await uow.agents.get_execution(execution_id)
            if (
                existing is None
                or existing.task_id != task_id
                or (
                    delegated
                    and existing.branch_id
                    != normalized_execution_values.get("branch_id")
                )
            ):
                raise TaskBudgetConflictError(
                    "Idempotent execution reservation has no matching execution."
                )

        return await self._mutate_with_reservation(
            task_id,
            TaskBudgetReservationKind.NEW_EXECUTION,
            execution_id,
            {
                "execution_id": execution_id,
                "execution_values": reservation_execution_values,
                "delegated": delegated,
                "delegation_depth": delegation_depth,
            },
            mutate,
            side_effect=side_effect,
            verify_idempotent=verify_idempotent,
        )

    async def reserve_resume_slot(
        self,
        task_id: str,
        *,
        execution_id: str,
        source_revision: int,
        delegated: bool,
    ) -> TaskBudget:
        if source_revision < 0:
            raise ValueError("source_revision must be non-negative")
        key = f"{execution_id}:{source_revision}"

        def mutate(budget: TaskBudget) -> dict[str, Any]:
            self._require_open(budget)
            if budget.active_executions >= budget.limits.max_active_executions:
                raise TaskBudgetExceededError("max_active_executions reached")
            if (
                delegated
                and budget.active_parallel_agents
                >= budget.limits.max_parallel_agents
            ):
                raise TaskBudgetExceededError("max_parallel_agents reached")
            return {
                "active_executions": budget.active_executions + 1,
                "active_parallel_agents": (
                    budget.active_parallel_agents + 1
                    if delegated
                    else budget.active_parallel_agents
                ),
            }

        return await self._mutate_with_reservation(
            task_id,
            TaskBudgetReservationKind.RESUME_EXECUTION,
            key,
            {"execution_id": execution_id, "delegated": delegated},
            mutate,
        )

    async def release_active_execution(
        self,
        task_id: str,
        *,
        execution_id: str,
        target_revision: int,
        delegated: bool,
    ) -> TaskBudget:
        if target_revision < 0:
            raise ValueError("target_revision must be non-negative")
        key = f"{execution_id}:{target_revision}"

        def mutate(budget: TaskBudget) -> dict[str, Any]:
            if budget.active_executions <= 0:
                raise TaskBudgetConflictError(
                    "active_executions is already zero"
                )
            if delegated and budget.active_parallel_agents <= 0:
                raise TaskBudgetConflictError(
                    "active_parallel_agents is already zero"
                )
            return {
                "active_executions": budget.active_executions - 1,
                "active_parallel_agents": (
                    budget.active_parallel_agents - 1
                    if delegated
                    else budget.active_parallel_agents
                ),
            }

        return await self._mutate_with_reservation(
            task_id,
            TaskBudgetReservationKind.RELEASE_EXECUTION,
            key,
            {"execution_id": execution_id, "delegated": delegated},
            mutate,
        )

    async def _preflight_resource_accounting(
        self,
        task_id: str,
    ):
        dual = self._user_budget_dual_accounting
        if dual is None:
            return None, None

        # Phase A is deliberately read-only.  It decides only whether this
        # concrete Task was enrolled when created and, for legacy Tasks,
        # captures the exact TaskBudget incarnation that the logical call owns.
        async with self._uow_factory() as uow:
            binding_row = await uow.user_budgets.get_task_binding(task_id)
            if binding_row is not None:
                snapshot = dual.binding_snapshot(binding_row)
                await uow.commit()
                return snapshot, None

            budget_record = await uow.agents.get_task_budget(task_id)
            if budget_record is None:
                if await uow.agents.has_execution_for_task(task_id):
                    raise TaskBudgetLegacyUninitializedError(
                        "Task has durable execution history but no TaskBudget."
                    )
                raise TaskBudgetRequiredError(
                    f"TaskBudget missing: {task_id}"
                )
            generation = int(budget_record.incarnation_generation)
            await uow.commit()
            return None, generation

    async def _mutate_enrolled_resource(
        self,
        task_id: str,
        binding,
        kind: TaskBudgetReservationKind,
        reservation_key: str,
        payload: dict[str, Any],
        mutate: Callable[[TaskBudget], dict[str, Any]],
        dimensions,
    ) -> TaskBudget:
        dual = self._user_budget_dual_accounting
        if dual is None:
            raise TaskBudgetConflictError(
                "enrolled resource mutation has no UBQ application authority"
            )
        if not reservation_key:
            raise ValueError("reservation_key must be non-empty")

        dimensions = tuple(dimensions)
        fingerprint = _reservation_fingerprint(
            kind,
            reservation_key,
            payload,
        )

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    # Phase B uses a fresh UoW.  SQLite must acquire UBQ write
                    # intent before *any* authority read in this transaction.
                    await uow.user_budgets.begin_write_intent()
                    await self._lock_renewable_accounting(uow, task_id, kind, reservation_key, None, None)

                    current_binding = await uow.user_budgets.get_task_binding(
                        task_id
                    )
                    if current_binding is None:
                        raise TaskBudgetConflictError(
                            "USER_BUDGET_BINDING_DRIFT: enrolled Task binding disappeared"
                        )
                    dual.require_same_binding(binding, current_binding)

                    budget_record = await uow.agents.get_task_budget(task_id)
                    if budget_record is None:
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    generation = int(
                        budget_record.incarnation_generation
                    )

                    existing = await uow.agents.get_task_budget_reservation(
                        task_id,
                        kind.value,
                        reservation_key,
                        expected_incarnation_generation=generation,
                    )
                    if existing is not None:
                        self._verify_reservation(existing, fingerprint)
                        # Replay verification is intentionally before any
                        # ACTIVE-window lookup/rollover.
                        await dual.require_mirror_replay_in_uow(
                            uow,
                            binding=binding,
                            task_budget_kind=kind.value,
                            reservation_key=reservation_key,
                            source_payload_fingerprint=fingerprint,
                            dimensions=dimensions,
                        )
                        result = _budget_from_record(budget_record)
                        await uow.commit()
                        return result

                    budget = _budget_from_record(budget_record)
                    values = mutate(budget)
                    updated = await uow.agents.compare_and_set_task_budget(
                        task_id,
                        budget.revision,
                        values,
                        expected_incarnation_generation=generation,
                    )
                    if updated is None:
                        await uow.rollback()
                        continue

                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind": kind.value,
                            "reservation_key": reservation_key,
                            "payload_fingerprint": fingerprint,
                            "task_budget_incarnation_generation": generation,
                        }
                    )
                    await dual.mirror_resource_in_uow(
                        uow,
                        binding=binding,
                        task_budget_kind=kind.value,
                        reservation_key=reservation_key,
                        source_payload_fingerprint=fingerprint,
                        dimensions=dimensions,
                    )
                    result = _budget_from_record(updated)
                    await uow.commit()
                    return result
            except IntegrityError:
                # A concurrent exact winner is observed through replay on the
                # next fresh transaction.  Any partial local work rolled back.
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise
            except Exception as exc:
                if dual.is_retryable_error(exc):
                    continue
                raise

        raise TaskBudgetConflictError(
            f"UBQ-2 resource accounting conflicts exhausted for {task_id}"
        )

    async def _mutate_resource_with_reservation(
        self,
        task_id: str,
        kind: TaskBudgetReservationKind,
        reservation_key: str,
        payload: dict[str, Any],
        mutate: Callable[[TaskBudget], dict[str, Any]],
        dimensions,
    ) -> TaskBudget:
        binding, expected_generation = (
            await self._preflight_resource_accounting(task_id)
        )
        if binding is not None:
            return await self._mutate_enrolled_resource(
                task_id,
                binding,
                kind,
                reservation_key,
                payload,
                mutate,
                dimensions,
            )
        return await self._mutate_with_reservation(
            task_id,
            kind,
            reservation_key,
            payload,
            mutate,
            expected_incarnation_generation=expected_generation,
            require_legacy_unbound=(
                self._user_budget_dual_accounting is not None
            ),
        )

    async def reserve_tool_calls(
        self,
        task_id: str,
        *,
        reservation_key: str,
        count: int,
    ) -> TaskBudget:
        if count <= 0:
            raise ValueError("count must be positive")

        binding, expected_generation = (
            await self._preflight_resource_accounting(task_id)
        )
        if binding is not None:
            raise TaskBudgetUnsupportedLegacyMirrorError(
                "enrolled Task requires per-call canonical capability_id"
            )

        def mutate(budget: TaskBudget) -> dict[str, Any]:
            self._require_open(budget)
            proposed = budget.used_tool_calls + count
            if proposed > budget.limits.max_total_tool_calls:
                raise TaskBudgetExceededError("max_total_tool_calls exceeded")
            return {"used_tool_calls": proposed}

        return await self._mutate_with_reservation(
            task_id,
            TaskBudgetReservationKind.TOOL_CALL,
            reservation_key,
            {"count": count},
            mutate,
            expected_incarnation_generation=expected_generation,
            require_legacy_unbound=(
                self._user_budget_dual_accounting is not None
            ),
        )

    async def reserve_inference(
        self,
        task_id: str,
        *,
        request_id: str,
        recovery_execution_id: str | None = None,
        recovery_fence: Mapping[str, Any] | None = None,
        expected_incarnation_generation: int | None = None,
        task_projection_fence: Mapping[str, Any] | None = None,
        iteration_id: str | None = None,
    ) -> TaskBudget:
        def mutate(budget: TaskBudget) -> dict[str, Any]:
            self._require_open(budget)
            if self._user_inference_quota_enabled:
                return {
                    "used_inference_calls": min(
                        budget.used_inference_calls + 1,
                        budget.limits.max_total_inference_calls,
                    )
                }
            if (
                budget.used_inference_calls
                >= budget.limits.max_total_inference_calls
            ):
                raise TaskBudgetExceededError(
                    "max_total_inference_calls reached"
                )
            if (
                budget.limits.max_total_tokens is not None
                and budget.used_tokens >= budget.limits.max_total_tokens
            ):
                raise TaskBudgetExceededError("max_total_tokens reached")
            if (
                budget.limits.max_total_cost_usd is not None
                and budget.used_cost_usd
                >= budget.limits.max_total_cost_usd
            ):
                raise TaskBudgetExceededError("max_total_cost_usd reached")
            return {
                "used_inference_calls": budget.used_inference_calls + 1
            }

        recovery_kwargs = {
            "recovery_execution_id": recovery_execution_id,
            "recovery_fence": recovery_fence,
            "expected_incarnation_generation": (
                expected_incarnation_generation
            ),
            "task_projection_fence": task_projection_fence,
            "iteration_id": iteration_id,
        }
        if self._user_inference_quota_enabled:
            # UBQ-4 is the renewable resource authority. TaskBudget preserves
            # only the saturated compatibility counter and exact idempotent
            # reservation; it does not independently reject on resource limits
            # or mint a second UBQ-2 resource mirror.
            return await self._mutate_with_reservation(
                task_id,
                TaskBudgetReservationKind.INFERENCE,
                request_id,
                {},
                mutate,
                **recovery_kwargs,
            )

        dual = self._user_budget_dual_accounting
        dimensions = (
            ()
            if dual is None
            else dual.inference_dimensions()
        )
        if dual is None:
            return await self._mutate_with_reservation(
                task_id,
                TaskBudgetReservationKind.INFERENCE,
                request_id,
                {},
                mutate,
                **recovery_kwargs,
            )
        if task_projection_fence is not None or iteration_id is not None:
            raise TaskBudgetConflictError("RENEWABLE_TASK_DUAL_ACCOUNTING_UNSUPPORTED")
        if recovery_fence is not None:
            # F3-B must never bypass exact R12 authority through the legacy
            # dual-accounting path. Canonical UBQ-4 production uses the branch
            # above; historical dual mode fails closed for recovered inference.
            raise TaskBudgetConflictError(
                "RECOVERY_TASK_BUDGET_DUAL_ACCOUNTING_UNSUPPORTED"
            )
        return await self._mutate_resource_with_reservation(
            task_id,
            TaskBudgetReservationKind.INFERENCE,
            request_id,
            {},
            mutate,
            dimensions,
        )

    async def account_usage(
        self,
        task_id: str,
        *,
        usage_key: str,
        tokens: int = 0,
        cost_usd: Decimal | int | float | str = Decimal("0"),
        recovery_execution_id: str | None = None,
        recovery_fence: Mapping[str, Any] | None = None,
        expected_incarnation_generation: int | None = None,
        task_projection_fence: Mapping[str, Any] | None = None,
        iteration_id: str | None = None,
    ) -> TaskBudget:
        if tokens < 0:
            raise ValueError("tokens must be non-negative")
        normalized_cost = normalize_task_budget_cost(cost_usd)
        if normalized_cost < 0:
            raise ValueError("cost_usd must be non-negative")

        def mutate(budget: TaskBudget) -> dict[str, Any]:
            return {
                "used_tokens": budget.used_tokens + tokens,
                "used_cost_usd": normalize_task_budget_cost(
                    budget.used_cost_usd + normalized_cost
                ),
            }

        payload = {
            "tokens": tokens,
            "cost_usd": str(normalized_cost),
        }
        recovery_kwargs = {
            "recovery_execution_id": recovery_execution_id,
            "recovery_fence": recovery_fence,
            "expected_incarnation_generation": (
                expected_incarnation_generation
            ),
            "task_projection_fence": task_projection_fence,
            "iteration_id": iteration_id,
        }
        if self._user_inference_quota_enabled:
            # Post-cutover USAGE remains a TaskBudget compatibility/read-model
            # record only. UBQ-4 settlement already owns user token/cost usage.
            return await self._mutate_with_reservation(
                task_id,
                TaskBudgetReservationKind.USAGE,
                usage_key,
                payload,
                mutate,
                **recovery_kwargs,
            )

        dual = self._user_budget_dual_accounting
        if dual is None:
            return await self._mutate_with_reservation(
                task_id,
                TaskBudgetReservationKind.USAGE,
                usage_key,
                payload,
                mutate,
                **recovery_kwargs,
            )
        if task_projection_fence is not None or iteration_id is not None:
            raise TaskBudgetConflictError("RENEWABLE_TASK_DUAL_ACCOUNTING_UNSUPPORTED")
        if recovery_fence is not None:
            raise TaskBudgetConflictError(
                "RECOVERY_TASK_BUDGET_DUAL_ACCOUNTING_UNSUPPORTED"
            )
        return await self._mutate_resource_with_reservation(
            task_id,
            TaskBudgetReservationKind.USAGE,
            usage_key,
            payload,
            mutate,
            dual.usage_dimensions(
                tokens=tokens,
                cost_usd=normalized_cost,
            ),
        )

    async def reserve_branch_slot(
        self,
        task_id: str,
        *,
        reservation_key: str,
    ) -> TaskBudget:
        def mutate(budget: TaskBudget) -> dict[str, Any]:
            self._require_open(budget)
            if budget.active_branches >= budget.limits.max_active_branches:
                raise TaskBudgetExceededError("max_active_branches reached")
            return {"active_branches": budget.active_branches + 1}

        return await self._mutate_with_reservation(
            task_id,
            TaskBudgetReservationKind.BRANCH,
            reservation_key,
            {},
            mutate,
        )

    async def release_branch_slot(
        self,
        task_id: str,
        *,
        reservation_key: str,
    ) -> TaskBudget:
        def mutate(budget: TaskBudget) -> dict[str, Any]:
            if budget.active_branches <= 0:
                raise TaskBudgetConflictError(
                    "active_branches is already zero"
                )
            return {"active_branches": budget.active_branches - 1}

        return await self._mutate_with_reservation(
            task_id,
            TaskBudgetReservationKind.RELEASE_BRANCH,
            reservation_key,
            {},
            mutate,
        )

    async def close(self, task_id: str) -> TaskBudget:
        for _ in range(self._max_conflict_retries):
            async with self._uow_factory() as uow:
                record = await uow.agents.get_task_budget(task_id)
                if record is None:
                    raise TaskBudgetRequiredError(
                        f"TaskBudget missing: {task_id}"
                    )
                budget = _budget_from_record(record)
                if budget.state is TaskBudgetState.CLOSED:
                    await uow.commit()
                    return budget
                updated = await uow.agents.compare_and_set_task_budget(
                    task_id,
                    budget.revision,
                    {
                        "state": TaskBudgetState.CLOSED.value,
                        "closed_at": datetime.now(timezone.utc),
                    },
                    expected_incarnation_generation=int(
                        record.incarnation_generation
                    ),
                )
                if updated is None:
                    await uow.rollback()
                    continue
                result = _budget_from_record(updated)
                await uow.commit()
                return result
        raise TaskBudgetConflictError(
            f"Could not close TaskBudget after CAS conflicts: {task_id}"
        )

    @staticmethod
    def _validate_recovery_mutation_authority(
        recovery_execution_id: str | None,
        recovery_fence: Mapping[str, Any] | None,
        expected_incarnation_generation: int | None,
    ) -> None:
        supplied = (
            recovery_execution_id is not None
            or recovery_fence is not None
        )
        if not supplied:
            return
        if (
            not str(recovery_execution_id or "").strip()
            or recovery_fence is None
            or isinstance(expected_incarnation_generation, bool)
            or not isinstance(expected_incarnation_generation, int)
            or expected_incarnation_generation <= 0
        ):
            raise TaskBudgetConflictError(
                "RECOVERY_TASK_BUDGET_AUTHORITY_INCOMPLETE"
            )

    @staticmethod
    def _require_recovery_mutation_fence_now(
        execution,
        *,
        task_id: str,
        recovery_fence: Mapping[str, Any],
    ) -> None:
        owner = str(
            recovery_fence.get("owner_instance_id") or ""
        ).strip()
        try:
            generation = int(recovery_fence["lease_generation"])
        except (KeyError, TypeError, ValueError) as exc:
            raise TaskBudgetConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
            ) from exc
        expected_expiry = recovery_fence.get("lease_expires_at")
        if (
            not isinstance(expected_expiry, datetime)
            or expected_expiry.tzinfo is None
        ):
            raise TaskBudgetConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
            )
        expected_expiry = expected_expiry.astimezone(timezone.utc)

        durable_expiry = (
            getattr(execution, "lease_expires_at", None)
            if execution is not None
            else None
        )
        if isinstance(durable_expiry, datetime):
            durable_expiry = (
                durable_expiry.replace(tzinfo=timezone.utc)
                if durable_expiry.tzinfo is None
                else durable_expiry.astimezone(timezone.utc)
            )
        if (
            execution is None
            or str(getattr(execution, "task_id", "") or "") != str(task_id)
            or str(getattr(execution, "state", "")) != "RUNNING"
            or str(getattr(execution, "owner_instance_id", "") or "") != owner
            or int(getattr(execution, "lease_generation", -1)) != generation
            or durable_expiry != expected_expiry
            or durable_expiry is None
            or durable_expiry <= datetime.now(timezone.utc)
        ):
            raise TaskBudgetConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
            )

    async def _lock_recovery_mutation_fence_in_uow(
        self,
        uow,
        *,
        task_id: str,
        execution_id: str,
        recovery_fence: Mapping[str, Any],
    ):
        execution = await uow.agents.get_execution_for_update(execution_id)
        self._require_recovery_mutation_fence_now(
            execution,
            task_id=task_id,
            recovery_fence=recovery_fence,
        )
        return execution

    async def _lock_renewable_accounting(self, uow, task_id, kind, key, fence, iteration_id):
        if fence is None:
            if kind in (TaskBudgetReservationKind.INFERENCE, TaskBudgetReservationKind.USAGE):
                guard = getattr(uow.agents, "require_unmarked_inference_accounting", None)
                if callable(guard):
                    await guard(task_id, key)
            return
        await uow.agents.lock_task_inference_accounting(task_id, fence, iteration_id, key)
        if kind is TaskBudgetReservationKind.USAGE:
            generation = fence["task_lease"]["task_budget_incarnation_generation"]
            receipt = await uow.agents.get_task_budget_reservation(
                task_id, TaskBudgetReservationKind.INFERENCE.value, key,
                expected_incarnation_generation=generation)
            expected = _reservation_fingerprint(TaskBudgetReservationKind.INFERENCE, key,
                {"task_projection_fence": fence, "iteration_id": iteration_id})
            if receipt is None or receipt.payload_fingerprint != expected:
                raise TaskBudgetConflictError("RENEWABLE_INFERENCE_RECEIPT_REQUIRED")

    async def _mutate_with_reservation(
        self,
        task_id: str,
        kind: TaskBudgetReservationKind,
        reservation_key: str,
        payload: dict[str, Any],
        mutate: Callable[[TaskBudget], dict[str, Any]],
        *,
        side_effect=None,
        verify_idempotent=None,
        expected_incarnation_generation: int | None = None,
        require_legacy_unbound: bool = False,
        recovery_execution_id: str | None = None,
        recovery_fence: Mapping[str, Any] | None = None,
        task_projection_fence: Mapping[str, Any] | None = None,
        iteration_id: str | None = None,
    ) -> TaskBudget:
        if not reservation_key:
            raise ValueError("reservation_key must be non-empty")
        self._validate_recovery_mutation_authority(
            recovery_execution_id,
            recovery_fence,
            expected_incarnation_generation,
        )
        if task_projection_fence is not None or iteration_id is not None:
            if (kind not in (TaskBudgetReservationKind.INFERENCE, TaskBudgetReservationKind.USAGE)
                    or recovery_fence is not None or recovery_execution_id is not None
                    or not isinstance(task_projection_fence, Mapping)
                    or not isinstance(iteration_id, str) or not iteration_id):
                raise TaskBudgetConflictError("INVALID_RENEWABLE_ACCOUNTING_AUTHORITY")
            try:
                lease = RenewableTaskLease(**task_projection_fence["task_lease"])
                canonical = lease.projection_fence(task_projection_fence["execution_id"])
            except (TypeError, KeyError, ValueError) as exc:
                raise TaskBudgetConflictError("INVALID_RENEWABLE_ACCOUNTING_AUTHORITY") from exc
            if (canonical != task_projection_fence or lease.task_id != task_id
                    or expected_incarnation_generation not in (None, lease.task_budget_incarnation_generation)):
                raise TaskBudgetConflictError("INVALID_RENEWABLE_ACCOUNTING_AUTHORITY")
            task_projection_fence = canonical
            expected_incarnation_generation = lease.task_budget_incarnation_generation
            payload = {**payload, "task_projection_fence": canonical, "iteration_id": iteration_id}
        fingerprint = _reservation_fingerprint(
            kind,
            reservation_key,
            payload,
        )
        expected_generation = expected_incarnation_generation

        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    locked_recovery_execution = None
                    await self._lock_renewable_accounting(uow, task_id, kind, reservation_key, task_projection_fence, iteration_id)
                    if recovery_fence is not None:
                        assert recovery_execution_id is not None
                        locked_recovery_execution = (
                            await self._lock_recovery_mutation_fence_in_uow(
                                uow,
                                task_id=task_id,
                                execution_id=recovery_execution_id,
                                recovery_fence=recovery_fence,
                            )
                        )
                    if (
                        require_legacy_unbound
                        and self._user_budget_dual_accounting is not None
                    ):
                        binding = await uow.user_budgets.get_task_binding(task_id)
                        if binding is not None:
                            raise TaskBudgetLegacyBecameEnrolledError(
                                "legacy resource call observed a durable UBQ binding"
                            )

                    budget_record = await uow.agents.get_task_budget(task_id)
                    if budget_record is None:
                        if await uow.agents.has_execution_for_task(task_id):
                            raise TaskBudgetLegacyUninitializedError(
                                "Task has durable execution history but no "
                                "TaskBudget."
                            )
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )

                    actual_generation = int(
                        budget_record.incarnation_generation
                    )
                    if expected_generation is None:
                        expected_generation = actual_generation
                    elif actual_generation != int(expected_generation):
                        raise TaskBudgetIncarnationChangedError(
                            "TaskBudget incarnation changed during logical operation"
                        )

                    existing = await uow.agents.get_task_budget_reservation(
                        task_id,
                        kind.value,
                        reservation_key,
                        expected_incarnation_generation=expected_generation,
                    )
                    if existing is not None:
                        self._verify_reservation(existing, fingerprint)
                        if verify_idempotent is not None:
                            await verify_idempotent(uow)
                        if recovery_fence is not None:
                            self._require_recovery_mutation_fence_now(
                                locked_recovery_execution,
                                task_id=task_id,
                                recovery_fence=recovery_fence,
                            )
                        budget = _budget_from_record(budget_record)
                        await self._lock_renewable_accounting(uow, task_id, kind, reservation_key, task_projection_fence, iteration_id)
                        await uow.commit()
                        return budget

                    budget = _budget_from_record(budget_record)
                    values = mutate(budget)
                    if recovery_fence is not None:
                        self._require_recovery_mutation_fence_now(
                            locked_recovery_execution,
                            task_id=task_id,
                            recovery_fence=recovery_fence,
                        )
                    updated = await uow.agents.compare_and_set_task_budget(
                        task_id,
                        budget.revision,
                        values,
                        expected_incarnation_generation=expected_generation,
                    )
                    if updated is None:
                        await uow.rollback()
                        continue

                    if side_effect is not None:
                        await side_effect(uow)

                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind": kind.value,
                            "reservation_key": reservation_key,
                            "payload_fingerprint": fingerprint,
                            "task_budget_incarnation_generation": (
                                expected_generation
                            ),
                        }
                    )
                    result = _budget_from_record(updated)
                    await self._lock_renewable_accounting(uow, task_id, kind, reservation_key, task_projection_fence, iteration_id)
                    await uow.commit()
                    return result
            except IntegrityError:
                if expected_generation is None:
                    continue
                recovered = await self._load_idempotent(
                    task_id,
                    kind,
                    reservation_key,
                    fingerprint,
                    verify_idempotent=verify_idempotent,
                    expected_incarnation_generation=expected_generation,
                    require_legacy_unbound=require_legacy_unbound,
                    recovery_execution_id=recovery_execution_id,
                    recovery_fence=recovery_fence,
                    task_projection_fence=task_projection_fence, iteration_id=iteration_id,
                )
                if recovered is not None:
                    return recovered
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            f"TaskBudget CAS conflicts exhausted for {task_id}"
        )

    async def _transition_execution_with_budget(
        self,
        *,
        task_id: str,
        execution_id: str,
        source_revision: int,
        expected_state: str,
        transition_values: dict[str, Any],
        kind: TaskBudgetReservationKind,
        reservation_key: str,
        reservation_payload: dict[str, Any],
        mutate_budget: Callable[[TaskBudget], dict[str, Any]],
        checkpoint_values: dict[str, Any] | None = None,
        pending_invocations: Sequence[dict[str, Any]] = (),
        recovery_fence: Mapping[str, Any] | None = None,
        expected_incarnation_generation: int | None = None,
    ) -> int:
        if source_revision < 0:
            raise ValueError("source_revision must be non-negative")
        self._validate_recovery_mutation_authority(
            execution_id if recovery_fence is not None else None,
            recovery_fence,
            expected_incarnation_generation,
        )
        target_revision = source_revision + 1
        normalized_values = _normalize_execution_store_values(
            transition_values
        )
        # The durable transition key/revision/state are the semantic
        # idempotency identity. Volatile timestamps/result payload fields are
        # intentionally excluded so a retry after an uncertain commit can
        # observe the first committed transition instead of conflicting on
        # a newly generated timestamp.
        fingerprint = _reservation_fingerprint(
            kind,
            reservation_key,
            reservation_payload,
        )

        expected_generation: int | None = (
            expected_incarnation_generation
        )
        for _ in range(self._max_conflict_retries):
            try:
                async with self._uow_factory() as uow:
                    locked_recovery_execution = None
                    if recovery_fence is not None:
                        locked_recovery_execution = (
                            await self._lock_recovery_mutation_fence_in_uow(
                                uow,
                                task_id=task_id,
                                execution_id=execution_id,
                                recovery_fence=recovery_fence,
                            )
                        )
                    else:
                        lock = getattr(uow.agents, "lock_execution_mutation", None)
                        locked_execution = (await lock(execution_id) if callable(lock)
                                            else await uow.agents.get_execution(execution_id))
                        if locked_execution is not None and (
                            getattr(locked_execution, "owner_instance_id", None) is not None
                            or getattr(locked_execution, "lease_expires_at", None) is not None
                        ):
                            raise TaskBudgetConflictError(
                                "Task execution lease requires exact recovery authority.")
                    budget_record = await uow.agents.get_task_budget(task_id)
                    if budget_record is None:
                        if await uow.agents.has_execution_for_task(task_id):
                            raise TaskBudgetLegacyUninitializedError(
                                "Task has durable execution history but no TaskBudget."
                            )
                        raise TaskBudgetRequiredError(
                            f"TaskBudget missing: {task_id}"
                        )
                    actual_generation = int(
                        budget_record.incarnation_generation
                    )
                    if expected_generation is None:
                        expected_generation = actual_generation
                    elif actual_generation != expected_generation:
                        raise TaskBudgetIncarnationChangedError(
                            "TaskBudget incarnation changed during execution transition"
                        )

                    existing_reservation = (
                        await uow.agents.get_task_budget_reservation(
                            task_id,
                            kind.value,
                            reservation_key,
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    if existing_reservation is not None:
                        self._verify_reservation(
                            existing_reservation,
                            fingerprint,
                        )
                        if recovery_fence is not None:
                            self._require_recovery_mutation_fence_now(
                                locked_recovery_execution,
                                task_id=task_id,
                                recovery_fence=recovery_fence,
                            )
                            execution = locked_recovery_execution
                        else:
                            execution = locked_execution
                        if (
                            execution is None
                            or execution.task_id != task_id
                            or execution.revision < target_revision
                        ):
                            raise TaskBudgetConflictError(
                                "Durable transition reservation has no "
                                "matching AgentExecution."
                            )
                        if checkpoint_values is not None:
                            await verify_committed_waiting_checkpoint(
                                uow,
                                execution=execution,
                                source_revision=source_revision,
                                checkpoint_values=checkpoint_values,
                                pending_invocations=pending_invocations,
                            )
                        await uow.commit()
                        return target_revision

                    execution = (
                        locked_recovery_execution
                        if recovery_fence is not None
                        else locked_execution
                    )
                    if execution is None or execution.task_id != task_id:
                        raise TaskBudgetConflictError(
                            f"Unknown task-scoped execution: {execution_id}"
                        )
                    if execution.revision != source_revision:
                        raise TaskBudgetConflictError(
                            "Stale AgentExecution revision: "
                            f"{execution_id}@{source_revision}"
                        )
                    if str(execution.state) != expected_state:
                        raise TaskBudgetConflictError(
                            f"AgentExecution {execution_id} is "
                            f"{execution.state}, expected {expected_state}"
                        )

                    budget = _budget_from_record(budget_record)
                    budget_values = mutate_budget(budget)
                    if recovery_fence is not None:
                        self._require_recovery_mutation_fence_now(
                            locked_recovery_execution,
                            task_id=task_id,
                            recovery_fence=recovery_fence,
                        )

                    updated_budget = (
                        await uow.agents.compare_and_set_task_budget(
                            task_id,
                            budget.revision,
                            budget_values,
                            expected_incarnation_generation=expected_generation,
                        )
                    )
                    if updated_budget is None:
                        await uow.rollback()
                        continue

                    execution_values = normalized_values
                    if checkpoint_values is not None:
                        execution_values = await stage_waiting_checkpoint(
                            uow,
                            execution=execution,
                            source_revision=source_revision,
                            transition_values=normalized_values,
                            checkpoint_values=checkpoint_values,
                            pending_invocations=pending_invocations,
                        )

                    if recovery_fence is not None:
                        self._require_recovery_mutation_fence_now(
                            locked_recovery_execution,
                            task_id=task_id,
                            recovery_fence=recovery_fence,
                        )
                    updated_execution = (
                        await uow.agents.compare_and_set_execution(
                            execution_id,
                            source_revision,
                            execution_values,
                        )
                    )
                    if updated_execution is None:
                        await uow.rollback()
                        raise TaskBudgetConflictError(
                            "AgentExecution CAS lost during TaskBudget "
                            "transition."
                        )

                    await uow.agents.save_task_budget_reservation(
                        {
                            "task_id": task_id,
                            "kind": kind.value,
                            "reservation_key": reservation_key,
                            "payload_fingerprint": fingerprint,
                            "task_budget_incarnation_generation": (
                                expected_generation
                            ),
                        }
                    )
                    await uow.commit()
                    return target_revision
            except IntegrityError:
                # Reservation uniqueness is the durable idempotency fence.
                # A concurrent winner is observed on the next iteration.
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise TaskBudgetConflictError(
            f"Execution/TaskBudget transition conflicts exhausted for "
            f"{execution_id}"
        )

    async def _load_idempotent(
        self,
        task_id: str,
        kind: TaskBudgetReservationKind,
        reservation_key: str,
        fingerprint: str,
        *,
        verify_idempotent=None,
        expected_incarnation_generation: int,
        require_legacy_unbound: bool = False,
        recovery_execution_id: str | None = None,
        recovery_fence: Mapping[str, Any] | None = None,
        task_projection_fence: Mapping[str, Any] | None = None,
        iteration_id: str | None = None,
    ) -> TaskBudget | None:
        self._validate_recovery_mutation_authority(
            recovery_execution_id,
            recovery_fence,
            expected_incarnation_generation,
        )
        async with self._uow_factory() as uow:
            locked_recovery_execution = None
            await self._lock_renewable_accounting(uow, task_id, kind, reservation_key, task_projection_fence, iteration_id)
            if recovery_fence is not None:
                assert recovery_execution_id is not None
                locked_recovery_execution = (
                    await self._lock_recovery_mutation_fence_in_uow(
                        uow,
                        task_id=task_id,
                        execution_id=recovery_execution_id,
                        recovery_fence=recovery_fence,
                    )
                )
            if (
                require_legacy_unbound
                and self._user_budget_dual_accounting is not None
            ):
                binding = await uow.user_budgets.get_task_binding(task_id)
                if binding is not None:
                    raise TaskBudgetLegacyBecameEnrolledError(
                        "legacy replay observed a durable UBQ binding"
                    )

            budget_record = await uow.agents.get_task_budget(task_id)
            if budget_record is None:
                raise TaskBudgetRequiredError(
                    f"TaskBudget missing: {task_id}"
                )
            if int(budget_record.incarnation_generation) != int(
                expected_incarnation_generation
            ):
                raise TaskBudgetIncarnationChangedError(
                    "TaskBudget incarnation changed during idempotent recovery"
                )

            existing = await uow.agents.get_task_budget_reservation(
                task_id,
                kind.value,
                reservation_key,
                expected_incarnation_generation=(
                    expected_incarnation_generation
                ),
            )
            if existing is None:
                await uow.commit()
                return None
            self._verify_reservation(existing, fingerprint)
            if verify_idempotent is not None:
                await verify_idempotent(uow)
            if recovery_fence is not None:
                self._require_recovery_mutation_fence_now(
                    locked_recovery_execution,
                    task_id=task_id,
                    recovery_fence=recovery_fence,
                )
            budget = _budget_from_record(budget_record)
            await self._lock_renewable_accounting(uow, task_id, kind, reservation_key, task_projection_fence, iteration_id)
            await uow.commit()
            return budget

    @staticmethod
    def _verify_reservation(record, fingerprint: str) -> None:
        if record.payload_fingerprint != fingerprint:
            raise TaskBudgetConflictError(
                "reservation_key was reused with a different payload"
            )

    @staticmethod
    def _require_open(budget: TaskBudget) -> None:
        if budget.state is not TaskBudgetState.OPEN:
            raise TaskBudgetClosedError(
                f"TaskBudget is CLOSED: {budget.task_id}"
            )

    @staticmethod
    def _require_same_policy(
        budget: TaskBudget,
        policy: TaskBudgetPolicy,
        fingerprint: str,
    ) -> None:
        if (
            budget.policy_version != policy.version
            or budget.policy_fingerprint != fingerprint
            or budget.deny_recursive_agent_cycle
            != policy.deny_recursive_agent_cycle
        ):
            raise TaskBudgetConflictError(
                "existing TaskBudget policy/limits are immutable"
            )

    @staticmethod
    def _new_budget_values(
        task_id: str,
        limits: TaskBudgetLimits,
        policy: TaskBudgetPolicy,
        fingerprint: str,
    ) -> dict[str, Any]:
        return {
            "task_id": task_id,
            "revision": 0,
            "state": TaskBudgetState.OPEN.value,
            "max_total_executions": limits.max_total_executions,
            "max_active_executions": limits.max_active_executions,
            "max_active_branches": limits.max_active_branches,
            "max_parallel_agents": limits.max_parallel_agents,
            "max_total_tool_calls": limits.max_total_tool_calls,
            "max_total_inference_calls": limits.max_total_inference_calls,
            "max_total_tokens": limits.max_total_tokens,
            "max_total_cost_usd": limits.max_total_cost_usd,
            "max_delegation_depth": limits.max_delegation_depth,
            "policy_version": policy.version,
            "policy_fingerprint": fingerprint,
            "deny_recursive_agent_cycle": policy.deny_recursive_agent_cycle,
            "used_executions": 0,
            "active_executions": 0,
            "active_branches": 0,
            "active_parallel_agents": 0,
            "used_tool_calls": 0,
            "used_inference_calls": 0,
            "used_tokens": 0,
            "used_cost_usd": Decimal("0"),
            "closed_at": None,
        }


__all__ = [
    "AgentDelegationCycleError",
    "DelegationDepthExceededError",
    "DelegationAdmission",
    "RootExecutionAdmission",
    "ForkConsumeError",
    "ForkConsumeRejected",
    "ForkConsumeDeferred",
    "ForkConsumeConflict",
    "RetryConsumeError",
    "RetryConsumeRejected",
    "RetryConsumeDeferred",
    "RetryConsumeConflict",
    "BranchResolutionError",
    "BranchDiscardResult",
    "TaskAdoptionResult",
    "AggregateAdmission",
    "AggregateAdmissionError",
    "TaskBudgetClosedError",
    "TaskBudgetConflictError",
    "TaskBudgetError",
    "TaskBudgetExceededError",
    "TaskBudgetLegacyUninitializedError",
    "TaskBudgetRequiredError",
    "TaskBudgetService",
    "prepare_resume_capacity_in_uow",
]
