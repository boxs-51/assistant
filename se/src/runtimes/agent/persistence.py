from dataclasses import replace
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Dict, List, Mapping, Optional
import uuid

from sqlalchemy.exc import IntegrityError, OperationalError

from ...domain.schemas.agent_execution import AgentExecutionLimits
from ...domain.schemas.identity import Identity
from ...domain.schemas.renewable_task_lease import RenewableTaskLease, runner_principal_fingerprint
from ...domain.schemas.task_budget import TaskBudgetReservationKind, task_budget_reservation_fingerprint
from ...infrastructure.storage.repositories.agent import AgentRepository, LeaseAuthorityConflictError
from ...infrastructure.storage.repositories.capability_invocations import (
    CapabilityInvocationRepository,
    terminal_tool_projection,
)
from ...infrastructure.storage.transcript_representation import (
    canonical_transcript_messages,
)
from ..capability.contracts.definition import CapabilityIdempotency
from ..capability.contracts.invocation import (
    CapabilityInvocation,
    CapabilityInvocationState,
    CapabilityWaitReason,
    RemoteOutcomeState,
    TERMINAL_INVOCATION_STATES,
)
from ..capability.fingerprint import capability_request_fingerprint
from ..capability.contracts.target import coerce_capability_target
from .contracts.clock import ExecutionClock
from .contracts.context import AgentExecutionContext
from .contracts.aggregate import (
    AggregateActivationResult,
    AggregateExecutionBootstrap,
    aggregate_fingerprint,
    aggregate_plan_fingerprint,
)
from .contracts.fork import (
    ForkActivationResult,
    ForkAdmission,
    ForkExecutionBootstrap,
    ForkReplayResult,
    ForkRuntimeSeed,
    fork_overlay_fingerprint,
    fork_request_fingerprint,
    fork_runtime_seed_fingerprint,
    fork_runtime_seed_payload,
    fork_transcript_fingerprint,
)
from .contracts.inference import InferenceMessage, InferenceUsage
from .contracts.recovery import (
    RecoveryActivationResult,
    RecoveryActivationSpec,
    RecoveryPlan,
    recovery_plan_fingerprint,
)
from .contracts.resume import (
    CheckpointPendingInvocation,
    DurableExecutionCheckpoint,
    ResumeClaim,
    ResumeClaimConsumeResult,
    ResumeClaimConsumeSpec,
    ResumeClaimIntent,
    ResumeClaimState,
    ResumeInvocationActionKind,
    ResumePlan,
    ResumeTriggerType,
    normalize_resume_trigger_type,
    resume_plan_fingerprint,
)
from .contracts.retry import (
    RetryActivationResult,
    RetryAdmission,
    RetryExecutionBootstrap,
    RetryReplayResult,
    retry_value_fingerprint,
)
from .resume_claim import ResumeClaimDeferred, ResumeClaimError, ResumeClaimRejected
from .serialization import to_json_safe
from .safe_point_reconstruction import (
    SafePointReconstructionError,
    reconstruct_r7c_safe_point_in_uow,
    recovery_receipt_payload,
    recovery_safe_point_fingerprint,
)
from .task_budget import (
    prepare_resume_capacity_in_uow,
    reconcile_multibranch_task_activity_in_uow,
)
from .waiting_checkpoint import (
    WaitingCheckpointConflictError,
    stage_waiting_checkpoint,
    validate_checkpoint_parent_lineage_in_uow,
    verify_committed_waiting_checkpoint,
)
from .waiting_ticket import build_waiting_ticket_payload
from .checkpoint_transcript import (
    CheckpointTranscriptMaterializationError,
    materialize_checkpoint_transcript_in_uow,
)
from .checkpoint_transcript_writer import write_transcript_representation_in_uow
from .checkpoint_backfill import (
    CheckpointBackfillResult,
    backfill_legacy_inline_checkpoints_in_uow,
)


_EXECUTION_JSON_FIELDS = frozenset({
    "request",
    "result",
    "context_state",
    "transcript",
    "inference_request",
    "inference_response",
})
_TASK_JSON_FIELDS = frozenset({"wait_reasons", "input", "output"})
_BRANCH_CONTEXT_JSON_FIELDS = frozenset({"overlay_messages"})
_MESSAGE_JSON_FIELDS = frozenset({"payload"})
_ITERATION_JSON_FIELDS = frozenset({
    "tool_call_ids",
    "transcript",
    "inference_request",
    "inference_response",
})
_TOOL_CALL_JSON_FIELDS = frozenset({"arguments", "extra_metadata"})
_TOOL_RESULT_JSON_FIELDS = frozenset({"output", "extra_metadata"})
_H1A_TERMINAL_RECEIPT_CONTEXT_KEY = "r12_h1a_terminal_receipt_v1"


def _normalize_json_fields(
    values: Dict[str, Any],
    fields: frozenset[str],
    *,
    path: str,
) -> Dict[str, Any]:
    normalized = dict(values)
    for field in fields:
        if field in normalized:
            normalized[field] = to_json_safe(
                normalized[field],
                path=f"{path}.{field}",
            )
    return normalized


class ExecutionConflictError(RuntimeError):
    """A durable execution create or revision compare-and-set lost a race."""


class TaskConflictError(RuntimeError):
    """A durable AgentTask revision compare-and-set lost a race."""


class TaskBudgetConflictError(RuntimeError):
    """A durable TaskBudget revision compare-and-set lost a race."""


class BranchConflictError(RuntimeError):
    """A durable TaskBranch or BranchContext revision CAS lost a race."""


class ForkControlError(RuntimeError):
    """R8-F durable replay/activation authority error."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        self.code = code
        self.retryable = retryable
        super().__init__(f"{code}: {message}")


class RetryControlError(RuntimeError):
    """R9-C durable replay/activation authority error."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        self.code = code
        self.retryable = retryable
        super().__init__(f"{code}: {message}")


class AggregateControlError(RuntimeError):
    """R9-F durable replay/activation authority error."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        self.code = code
        self.retryable = retryable
        super().__init__(f"{code}: {message}")


def _utc_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _utc_now() -> datetime:
    """Authoritative wall-clock instant for mutation-boundary lease checks."""

    return datetime.now(timezone.utc)


async def _retry_source_context_state_in_uow(uow, execution) -> dict[str, Any]:
    from .retry_planning import _needs_fork_retry_seed, _retry_context_from_fork_seed

    state = getattr(execution, "context_state", None)
    marked = isinstance(state, Mapping) and "_uar_fresh_lease" in state
    if marked:
        await uow.agents.require_released_task_source(execution)
    if _needs_fork_retry_seed(state):
        receipt = await uow.agents.get_task_fork_admission_by_execution(execution.id)
        state = _retry_context_from_fork_seed(state, receipt)
    seed = dict(state or {})
    if marked:
        seed.pop("_uar_fresh_lease")
    return seed


async def _load_aggregate_source_executions_in_uow(
    uow,
    receipt,
    *,
    task_id: str,
    for_update: bool,
    preloaded_execution_map: Mapping[str, Any] | None = None,
):
    """Re-prove immutable AGGREGATE source/result provenance."""

    branch_snapshots = list(receipt.source_branch_snapshots or [])
    execution_snapshots = list(receipt.source_execution_snapshots or [])
    result_fingerprints = list(receipt.result_fingerprints or [])
    if (
        len(branch_snapshots) < 2
        or len(branch_snapshots) != len(execution_snapshots)
        or len(branch_snapshots) != len(result_fingerprints)
    ):
        raise AggregateControlError(
            "AGGREGATE_ADMISSION_CORRUPT",
            "Aggregate provenance arrays are missing or misaligned.",
        )

    try:
        execution_ids = [
            str(item["execution_id"]) for item in execution_snapshots
        ]
        branch_ids = [
            str(item["branch_id"]) for item in branch_snapshots
        ]
    except Exception as exc:
        raise AggregateControlError(
            "AGGREGATE_ADMISSION_CORRUPT",
            "Aggregate provenance snapshot shape is invalid.",
        ) from exc

    execution_map = dict(preloaded_execution_map or {})
    if not execution_map:
        loader = (
            uow.agents.get_execution_for_update
            if for_update
            else uow.agents.get_execution
        )
        for execution_id in sorted(execution_ids):
            execution_map[execution_id] = await loader(execution_id)
    elif set(execution_map) != set(execution_ids):
        raise AggregateControlError(
            "AGGREGATE_ADMISSION_CORRUPT",
            "Prelocked aggregate source set differs from admission provenance.",
        )

    ordered = []
    for index, (
        branch_snapshot,
        execution_snapshot,
        result_fingerprint,
    ) in enumerate(
        zip(
            branch_snapshots,
            execution_snapshots,
            result_fingerprints,
        )
    ):
        execution_id = execution_ids[index]
        branch_id = branch_ids[index]
        execution = execution_map.get(execution_id)
        snapshot_state = str(execution_snapshot.get("state", ""))
        snapshot_result_fingerprint = str(
            execution_snapshot.get("result_fingerprint", "")
        )
        if (
            execution is None
            or execution.task_id != task_id
            or execution.branch_id != branch_id
            or snapshot_state != "COMPLETED"
            or str(execution.state) != "COMPLETED"
            or int(execution.revision)
            != int(execution_snapshot.get("revision", -1))
            or execution.result is None
            or snapshot_result_fingerprint != str(result_fingerprint)
            or aggregate_fingerprint(dict(execution.result))
            != str(result_fingerprint)
        ):
            raise AggregateControlError(
                "AGGREGATE_PROVENANCE_CHANGED",
                "Aggregate source execution/result differs from immutable "
                "admission provenance.",
            )
        state = getattr(execution, "context_state", None)
        proof = execution_snapshot.get("source_context_fingerprint")
        if isinstance(state, Mapping) and "_uar_fresh_lease" in state:
            await uow.agents.require_released_task_source(execution)
            if proof != aggregate_fingerprint(dict(state)):
                raise AggregateControlError(
                    "AGGREGATE_PROVENANCE_CHANGED",
                    "Marked aggregate source context differs from admission provenance.",
                )
        elif proof is not None:
            raise AggregateControlError(
                "AGGREGATE_PROVENANCE_CHANGED",
                "Marked aggregate source context is missing.",
            )
        ordered.append(execution)
    return tuple(ordered)


_TASK_TERMINAL_STATES = frozenset({"COMPLETED", "FAILED", "CANCELLED"})


class DurableAgentStore:
    """Adapter that persists multi-agent records through the existing UoW."""

    def __init__(self, uow_factory, *, allow_sqlite_fixture_runner=False, recovery_catalog=None):
        self.uow_factory = uow_factory
        self._allow_sqlite_fixture_runner = allow_sqlite_fixture_runner is True
        self.recovery_catalog = recovery_catalog
        self._delegated_waiters = {}

    def subscribe_delegated_waits(self, owner, client, session, wake):
        """Local scheduling hint only. Gateway must reprove the socket and SQL chain."""
        scope = owner, client, session
        waiters = self._delegated_waiters.setdefault(scope, set())
        waiters.add(wake)

        def unsubscribe():
            waiters.discard(wake)
            if not waiters and self._delegated_waiters.get(scope) is waiters:
                self._delegated_waiters.pop(scope)

        return unsubscribe

    def notify_delegated_wait(self, owner, client, session, task_id):
        for wake in self._delegated_waiters.get((owner, client, session), ()):
            wake(task_id)

    async def _lock_recovery_grant(self, uow, row, lease, *, principal=None, context=None):
        """Hold the original CR-02 witness through the recovery transaction."""
        if lease is None or lease.grant_epoch is None:
            return
        from ...application.personal_agents import (
            canonical_agent_values, validate_owner_agent_configuration,
        )
        from ...application.policy.chat_grant_epoch import ChatGrantEpochAuthority

        catalog = self.recovery_catalog
        try:
            if catalog is None or not lease.grant_organization_id:
                raise PermissionError
            definition = catalog.get_definition(row.agent_id)
            metadata = definition.metadata or {}
            owner = metadata.get("caller_owner_user_id")
            if (not owner or (principal is not None and owner != principal)
                    or not metadata.get("required_permissions")
                    or metadata.get("kind") != "AGENT"):
                raise PermissionError
            witness = await ChatGrantEpochAuthority(catalog=catalog).lock_current(
                uow=uow, user_id=owner, organization_id=lease.grant_organization_id,
                agent_id=row.agent_id,
            )
            if (witness.epoch != lease.grant_epoch or witness.user_id != owner
                    or witness.agent_id != row.agent_id
                    or witness.organization_id != lease.grant_organization_id):
                raise PermissionError
            task = await uow.agents.get_owned_task_for_update(row.task_id, owner)
            if (task is None or task.session_id != row.session_id
                    or task.status in _TASK_TERMINAL_STATES):
                raise PermissionError
            physical = await uow.agents.lock_admitted_personal_agent(owner, row.agent_id)
            if physical is None:
                raise PermissionError
            canonical = validate_owner_agent_configuration(physical, owner)
            if metadata.get("agent") != canonical["definition_json"]:
                raise PermissionError
            await uow.agents.require_personal_session_member(owner, row.session_id, row.agent_id)
            if context is not None and (
                context.identity.auth_type != "jwt" or context.identity.user_id != owner
                or context.identity.organization_id != witness.organization_id
                or context.agent_id != row.agent_id or context.execution_id != row.id
                or context.task_id != row.task_id or context.session_id != row.session_id
                or context.agent is None
                or canonical_agent_values(context.agent, owner)["canonical_digest"]
                != canonical["canonical_digest"]
            ):
                raise PermissionError
            return witness
        except (PermissionError, ValueError, KeyError, RuntimeError, TypeError, AttributeError) as exc:
            raise LeaseAuthorityConflictError(
                "RECOVERY_GRANT_REPROOF_REQUIRED", "Recovery grant unavailable.",
            ) from exc

    async def create_session(self, session_id: str, owner_user_id: str, agent_ids: List[str], *, personal_agent_digests=None):
        async with self.uow_factory() as uow:
            if personal_agent_digests is not None:
                from ...application.personal_agents import validate_owner_agent_configuration
                if not agent_ids:
                    await uow.agents.lock_personal_agent_owner(owner_user_id)
                for agent_id in sorted(set(agent_ids)):
                    row = await uow.agents.lock_new_personal_agent(owner_user_id, agent_id)
                    if row is not None:
                        canonical = validate_owner_agent_configuration(row, owner_user_id)
                        if canonical["canonical_digest"] != personal_agent_digests[agent_id]:
                            raise PermissionError("Loaded Agent differs from stored definition.")
            record = await uow.agents.create_session(session_id, owner_user_id, agent_ids)
            await uow.commit()
            return record

    async def load_owned_session(self, session_id: str, owner_user_id: str):
        async with self.uow_factory() as uow:
            row = await uow.agents.get_owned_session(session_id, owner_user_id)
            if row is None:
                return None
            return row, await uow.agents.list_members(session_id)

    async def list_personal_session_messages(self, session_id: str, owner_user_id: str):
        async with self.uow_factory() as uow:
            if await uow.agents.get_owned_session(session_id, owner_user_id) is None:
                raise PermissionError("Agent session access denied.")
            return await uow.agents.list_owned_session_messages(session_id, owner_user_id)

    async def save_personal_session_message(self, owner_user_id: str, values: dict):
        values = _normalize_json_fields(values, _MESSAGE_JSON_FIELDS, path="agent_messages")
        async with self.uow_factory() as uow:
            row = await uow.agents.lock_owned_session(values["session_id"], owner_user_id)
            if row.status != "ACTIVE" or values["sender_id"] != owner_user_id:
                raise PermissionError("Agent session message denied.")
            recipient = values.get("recipient_id")
            if recipient is not None:
                await uow.agents.require_personal_session_member(
                    owner_user_id, row.id, recipient)
            record = await uow.agents.save_message(values)
            await uow.commit()
            return record

    async def close_personal_session(self, session_id: str, owner_user_id: str):
        async with self.uow_factory() as uow:
            row = await uow.agents.close_owned_session(session_id, owner_user_id)
            members = await uow.agents.list_members(session_id)
            await uow.commit()
            return row, members

    async def add_personal_session_agent(self, session_id: str, owner_user_id: str,
                                         agent_id: str, digest: str):
        from ...application.personal_agents import validate_owner_agent_configuration
        async with self.uow_factory() as uow:
            row = await uow.agents.lock_new_personal_agent(owner_user_id, agent_id)
            if row is not None:
                canonical = validate_owner_agent_configuration(row, owner_user_id)
                if canonical["canonical_digest"] != digest:
                    raise PermissionError("Loaded Agent differs from stored definition.")
            await uow.agents.add_owned_session_member(owner_user_id, session_id, agent_id)
            await uow.commit()

    async def save_message(self, values: Dict[str, Any]):
        values = _normalize_json_fields(
            values, _MESSAGE_JSON_FIELDS, path="agent_messages"
        )
        async with self.uow_factory() as uow:
            record = await uow.agents.save_message(values)
            await uow.commit()
            return record

    async def save_task(self, values: Dict[str, Any]):
        values = _normalize_json_fields(
            values, _TASK_JSON_FIELDS, path="agent_tasks"
        )
        async with self.uow_factory() as uow:
            record = await uow.agents.save_task(values)
            await uow.commit()
            return record

    async def load_task(self, task_id: str):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_task(task_id)
            await uow.commit()
            return record

    async def load_owned_task(self, task_id: str, owner_user_id: str):
        async with self.uow_factory() as uow:
            return await uow.agents.get_owned_task(task_id, owner_user_id)

    async def list_owned_task_summaries(self, owner_user_id: str):
        async with self.uow_factory() as uow:
            return await uow.agents.list_owned_task_summaries(owner_user_id)

    async def list_owned_task_risk_warnings(self, task_id: str, owner_user_id: str):
        async with self.uow_factory() as uow:
            return await uow.agents.list_owned_task_risk_warnings(task_id, owner_user_id)

    async def compare_and_set_task(
        self,
        task_id: str,
        expected_revision: int,
        values: Dict[str, Any],
    ):
        values = _normalize_json_fields(
            values, _TASK_JSON_FIELDS, path="agent_tasks"
        )
        async with self.uow_factory() as uow:
            record = await uow.agents.compare_and_set_task(
                task_id,
                expected_revision,
                values,
            )
            if record is None:
                raise TaskConflictError(
                    f"Stale AgentTask revision: {task_id}@{expected_revision}"
                )
            await uow.commit()
            return record

    async def save_task_branch(self, values: Dict[str, Any]):
        async with self.uow_factory() as uow:
            record = await uow.agents.save_task_branch(dict(values))
            await uow.commit()
            return record

    async def load_task_branch(self, branch_id: str):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_task_branch(branch_id)
            await uow.commit()
            return record

    async def list_task_branches(self, task_id: str):
        async with self.uow_factory() as uow:
            records = await uow.agents.list_task_branches(task_id)
            await uow.commit()
            return records

    async def compare_and_set_task_branch(
        self,
        branch_id: str,
        expected_revision: int,
        values: Dict[str, Any],
    ):
        async with self.uow_factory() as uow:
            record = await uow.agents.compare_and_set_task_branch(
                branch_id,
                expected_revision,
                dict(values),
            )
            if record is None:
                raise BranchConflictError(
                    f"Stale TaskBranch revision: "
                    f"{branch_id}@{expected_revision}"
                )
            await uow.commit()
            return record

    async def save_task_branch_context(self, values: Dict[str, Any]):
        normalized = _normalize_json_fields(
            values,
            _BRANCH_CONTEXT_JSON_FIELDS,
            path="agent_task_branch_contexts",
        )
        async with self.uow_factory() as uow:
            record = await uow.agents.save_task_branch_context(normalized)
            await uow.commit()
            return record

    async def load_task_branch_context(self, branch_id: str):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_task_branch_context(branch_id)
            await uow.commit()
            return record

    async def compare_and_set_task_branch_context(
        self,
        branch_id: str,
        expected_revision: int,
        overlay_messages: List[Dict[str, Any]],
    ):
        normalized = _normalize_json_fields(
            {"overlay_messages": overlay_messages},
            _BRANCH_CONTEXT_JSON_FIELDS,
            path="agent_task_branch_contexts",
        )
        async with self.uow_factory() as uow:
            record = await uow.agents.compare_and_set_task_branch_context(
                branch_id,
                expected_revision,
                normalized["overlay_messages"],
            )
            if record is None:
                raise BranchConflictError(
                    f"Stale TaskBranchContext revision: "
                    f"{branch_id}@{expected_revision}"
                )
            await uow.commit()
            return record

    async def load_fork_replay(
        self,
        *,
        task_id: str,
        fork_request_id: str,
        source_branch_id: str,
        source_execution_id: str,
        source_checkpoint_id: str,
        target_user_id: str,
        require_active_owner: bool = False,
        overlay_messages,
    ) -> ForkReplayResult | None:
        """Replay one committed FORK without requiring the source to stay current."""

        async with self.uow_factory() as uow:
            if require_active_owner:
                await uow.agents.lock_task_gc_serialization_fence(task_id)
                if await uow.agents.get_owned_task_for_update(
                    task_id, target_user_id
                ) is None:
                    raise PermissionError("Agent task access denied.")
            receipt = await uow.agents.get_task_fork_admission(
                task_id,
                fork_request_id,
            )
            if receipt is None:
                await uow.commit()
                return None

            task = await uow.agents.get_task(task_id)
            branch = await uow.agents.get_task_branch(receipt.branch_id)
            branch_context = await uow.agents.get_task_branch_context(
                receipt.branch_id
            )
            execution = await uow.agents.get_execution(receipt.execution_id)
            budget = await uow.agents.get_task_budget(task_id)

            if task is None or branch is None or branch_context is None or execution is None or budget is None:
                raise ForkControlError(
                    "FORK_ADMISSION_CORRUPT",
                    "Committed ForkAdmission durable graph is incomplete.",
                )
            if str(task.created_by) != str(target_user_id):
                raise ForkControlError(
                    "FORK_FOREIGN_PRINCIPAL",
                    "Authenticated principal does not own the AgentTask.",
                )
            if (
                receipt.source_branch_id != source_branch_id
                or receipt.source_execution_id != source_execution_id
                or receipt.source_checkpoint_id != source_checkpoint_id
            ):
                raise ForkControlError(
                    "FORK_REQUEST_SEMANTIC_CONFLICT",
                    "fork_request_id was reused with different source semantics.",
                )
            if (
                receipt.task_id != task_id
                or receipt.created_by != target_user_id
                or branch.task_id != task_id
                or branch.branch_id != receipt.branch_id
                or branch.parent_branch_id != receipt.source_branch_id
                or branch.base_execution_id != receipt.source_execution_id
                or branch.base_checkpoint_id != receipt.source_checkpoint_id
                or execution.id != receipt.execution_id
                or execution.task_id != task_id
                or execution.branch_id != receipt.branch_id
                or execution.base_execution_id != receipt.source_execution_id
                or execution.base_checkpoint_id != receipt.source_checkpoint_id
                or execution.retry_of_execution_id is not None
            ):
                raise ForkControlError(
                    "FORK_ADMISSION_CORRUPT",
                    "Committed ForkAdmission no longer matches Branch/Execution lineage.",
                )

            try:
                seed_payload = fork_runtime_seed_payload(
                    receipt.runtime_seed_json or {}
                )
                if (
                    receipt.runtime_seed_fingerprint is None
                    or fork_runtime_seed_fingerprint(seed_payload)
                    != receipt.runtime_seed_fingerprint
                ):
                    raise ValueError("runtime seed fingerprint mismatch")
                seed = ForkRuntimeSeed(**seed_payload)
                requested_overlay_fingerprint = fork_overlay_fingerprint(
                    list(overlay_messages or [])
                )
                durable_overlay_fingerprint = fork_overlay_fingerprint(
                    list(branch_context.overlay_messages or [])
                )
            except Exception as exc:
                raise ForkControlError(
                    "FORK_ADMISSION_CORRUPT",
                    "Committed FORK runtime/overlay evidence is invalid.",
                ) from exc

            if requested_overlay_fingerprint != seed.overlay_fingerprint:
                raise ForkControlError(
                    "FORK_REQUEST_SEMANTIC_CONFLICT",
                    "fork_request_id was reused with a different overlay.",
                )
            if (
                durable_overlay_fingerprint != seed.overlay_fingerprint
                or int(branch_context.revision)
                != int(seed.branch_context_revision)
            ):
                raise ForkControlError(
                    "FORK_ADMISSION_CORRUPT",
                    "BranchContext differs from immutable ForkAdmission evidence.",
                )

            admission = ForkAdmission(
                task_id=task_id,
                fork_request_id=fork_request_id,
                plan_fingerprint=receipt.plan_fingerprint,
                branch_id=receipt.branch_id,
                branch_revision=int(branch.revision),
                execution_id=receipt.execution_id,
                execution_revision=int(execution.revision),
                task_revision=int(task.revision),
                task_budget_revision=int(budget.revision),
            )
            result = ForkReplayResult(
                admission=admission,
                execution_state=str(execution.state),
                execution_revision=int(execution.revision),
            )
            await uow.commit()
            return result

    async def prepare_aggregate_execution_context(
        self,
        execution_id: str,
        *,
        identity: Identity,
        agent,
        clock: ExecutionClock | None = None,
    ) -> AggregateExecutionBootstrap:
        """Reconstruct one admitted AGGREGATE without acquiring runtime authority."""

        def fail(code: str, message: str):
            raise AggregateControlError(code, message)

        principal = str(identity.user_id or "")
        if not principal:
            fail(
                "AGGREGATE_FOREIGN_PRINCIPAL",
                "Authenticated principal is required.",
            )

        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(execution_id)
            if execution is None:
                fail(
                    "AGGREGATE_EXECUTION_NOT_FOUND",
                    "Aggregate execution does not exist.",
                )
            if (
                str(execution.state) != "RUNNING"
                or int(execution.revision) != 1
                or execution.current_checkpoint_id is not None
                or execution.task_id is None
                or execution.branch_id is None
                or execution.base_execution_id is None
                or execution.retry_of_execution_id is not None
                or execution.bound_client_id is not None
                or execution.bound_connection_id is not None
            ):
                fail(
                    "AGGREGATE_EXECUTION_LINEAGE_CONFLICT",
                    "Execution is not an unactivated R9-F aggregate output.",
                )

            receipt = await uow.agents.get_task_aggregate_admission_by_execution(
                execution_id
            )
            task = await uow.agents.get_task(execution.task_id)
            branch = await uow.agents.get_task_branch(execution.branch_id)
            if any(item is None for item in (receipt, task, branch)):
                fail(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate durable graph is incomplete.",
                )
            if (
                str(task.created_by) != principal
                or receipt.created_by != principal
            ):
                fail(
                    "AGGREGATE_FOREIGN_PRINCIPAL",
                    "Authenticated principal does not own this aggregate Task.",
                )
            if str(task.status) in _TASK_TERMINAL_STATES:
                fail(
                    "AGGREGATE_TASK_TERMINAL",
                    "Terminal AgentTask cannot activate AGGREGATE.",
                )
            if (
                receipt.task_id != execution.task_id
                or receipt.target_branch_id != execution.branch_id
                or receipt.execution_id != execution.id
                or branch.task_id != execution.task_id
                or str(branch.resolution_state) != "OPEN"
                or branch.current_execution_id != execution.id
            ):
                fail(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate receipt, TaskBranch and execution disagree.",
                )

            source_executions = (
                await _load_aggregate_source_executions_in_uow(
                    uow,
                    receipt,
                    task_id=execution.task_id,
                    for_update=False,
                )
            )
            branch_snapshots = list(receipt.source_branch_snapshots or [])
            execution_snapshots = list(
                receipt.source_execution_snapshots or []
            )
            result_fingerprints = list(receipt.result_fingerprints or [])
            target_index = next(
                (
                    index
                    for index, item in enumerate(branch_snapshots)
                    if str(item.get("branch_id"))
                    == receipt.target_branch_id
                ),
                None,
            )
            if target_index is None:
                fail(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate target is absent from source provenance.",
                )
            target_source = source_executions[target_index]
            if (
                execution.base_execution_id != target_source.id
                or execution.base_checkpoint_id
                != target_source.current_checkpoint_id
                or execution.parent_execution_id
                != target_source.parent_execution_id
                or execution.agent_id != target_source.agent_id
                or execution.session_id != target_source.session_id
                or execution.correlation_id != target_source.correlation_id
                or list(execution.transcript or [])
                != list(target_source.transcript or [])
            ):
                fail(
                    "AGGREGATE_PROVENANCE_CHANGED",
                    "Aggregate target lineage differs from admitted source.",
                )

            expected_request = {
                "aggregate_request_id": receipt.aggregate_request_id,
                "target_branch_id": receipt.target_branch_id,
                "source_results": [
                    {
                        "branch_id": str(branch_snapshot["branch_id"]),
                        "execution_id": source_execution.id,
                        "result": dict(source_execution.result),
                    }
                    for branch_snapshot, source_execution in zip(
                        branch_snapshots,
                        source_executions,
                    )
                ],
            }
            if aggregate_fingerprint(dict(execution.request or {})) != (
                aggregate_fingerprint(expected_request)
            ):
                fail(
                    "AGGREGATE_PROVENANCE_CHANGED",
                    "Aggregate execution request differs from immutable provenance.",
                )

            state = dict(execution.context_state or {})
            try:
                limits = AgentExecutionLimits.model_validate(state["limits"])
                fresh_budget = float(limits.timeout_seconds)
            except Exception as exc:
                raise AggregateControlError(
                    "AGGREGATE_RUNTIME_CONTEXT_INCOMPLETE",
                    "Aggregate execution has no valid durable limits.",
                ) from exc
            remaining = execution.remaining_active_budget_seconds
            if (
                remaining is None
                or not math.isfinite(float(remaining))
                or float(remaining) <= 0
                or float(remaining) != fresh_budget
            ):
                fail(
                    "AGGREGATE_RUNTIME_CONTEXT_INCOMPLETE",
                    "Aggregate execution has invalid active budget.",
                )

            runtime_seed_fingerprint = aggregate_fingerprint(
                {
                    "context_state": state,
                    "request": expected_request,
                    "fresh_active_budget_seconds": fresh_budget,
                }
            )
            plan_fingerprint = aggregate_plan_fingerprint(
                task_id=execution.task_id,
                target_branch_id=receipt.target_branch_id,
                source_branch_snapshots=branch_snapshots,
                source_execution_snapshots=execution_snapshots,
                result_fingerprints=result_fingerprints,
                runtime_seed_fingerprint=runtime_seed_fingerprint,
                created_by=receipt.created_by,
            )
            if (
                runtime_seed_fingerprint
                != receipt.runtime_seed_fingerprint
                or plan_fingerprint != receipt.plan_fingerprint
            ):
                fail(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate immutable fingerprints no longer match provenance.",
                )

            if (
                agent is None
                or getattr(agent, "name", None) != execution.agent_id
            ):
                fail(
                    "AGGREGATE_EXECUTION_LINEAGE_CONFLICT",
                    "Current AgentDefinition does not match aggregate execution.",
                )

            metadata = dict(state.get("metadata") or {})
            for key in (
                "client_id",
                "connection_id",
                "origin_client_id",
                "origin_connection_id",
                "routing_connection_id",
            ):
                metadata.pop(key, None)

            context = AgentExecutionContext.create(
                execution_id=execution.id,
                agent_id=execution.agent_id,
                session_id=execution.session_id,
                correlation_id=execution.correlation_id,
                identity=identity,
                limits=limits,
                request_id=state.get("request_id"),
                task_id=execution.task_id,
                branch_id=execution.branch_id,
                parent_execution_id=execution.parent_execution_id,
                retry_of_execution_id=None,
                base_execution_id=execution.base_execution_id,
                base_checkpoint_id=execution.base_checkpoint_id,
                workflow_id=state.get("workflow_id"),
                connection_id=None,
                agent=agent,
                input=expected_request,
                metadata=metadata,
                causation_id=state.get("causation_id"),
                trace_id=state.get("trace_id"),
                branch_base_transcript=[
                    dict(item) for item in (execution.transcript or [])
                ],
                branch_runtime_seed_fingerprint=(
                    receipt.runtime_seed_fingerprint
                ),
                remaining_active_budget_seconds=float(remaining),
                wait_expires_at=None,
                clock=clock,
                activate_budget=False,
            )
            context.validate_context_seed()
            result = AggregateExecutionBootstrap(
                execution_id=execution.id,
                expected_execution_revision=1,
                task_id=execution.task_id,
                target_branch_id=execution.branch_id,
                aggregate_request_id=receipt.aggregate_request_id,
                plan_fingerprint=receipt.plan_fingerprint,
                runtime_seed_fingerprint=receipt.runtime_seed_fingerprint,
                context=context,
                runner_principal_fingerprint=runner_principal_fingerprint(context.agent, context.identity),
            )
            await uow.commit()
            return result

    async def activate_aggregate_execution(
        self,
        bootstrap: AggregateExecutionBootstrap,
        *,
        identity: Identity,
        require_active_owner: bool = False,
        now_utc: datetime | None = None,
        lease_owner_instance_id: str | None = None,
        lease_seconds: float | None = None,
        sql_only_publication: bool = False,
        catalog=None,
    ) -> AggregateActivationResult:
        """Atomically acquire the single R9-F aggregate activation winner."""

        if int(bootstrap.expected_execution_revision) != 1:
            raise AggregateControlError(
                "AGGREGATE_ACTIVATION_CONFLICT",
                "Aggregate bootstrap is not preactivation revision 1.",
            )
        principal = str(identity.user_id or "")
        context = bootstrap.context
        if (
            not principal
            or context.execution_id != bootstrap.execution_id
            or context.task_id != bootstrap.task_id
            or context.branch_id != bootstrap.target_branch_id
            or context.retry_of_execution_id is not None
            or context.base_execution_id is None
            or context.branch_runtime_seed_fingerprint
            != bootstrap.runtime_seed_fingerprint
            or context.connection_id is not None
            or context.active_budget_running
        ):
            raise AggregateControlError(
                "AGGREGATE_ACTIVATION_CONTEXT_CONFLICT",
                "Aggregate bootstrap differs from immutable handoff identity.",
            )

        renewable = lease_owner_instance_id is not None or lease_seconds is not None
        if renewable:
            if (bootstrap.runner_principal_fingerprint != runner_principal_fingerprint(context.agent, context.identity)
                    or bootstrap.runner_principal_fingerprint != runner_principal_fingerprint(context.agent, identity)):
                raise LeaseAuthorityConflictError("LEASE_HANDOFF_PRINCIPAL_CHANGED", "Prepared AgentDefinition or identity changed.")
            if not isinstance(lease_owner_instance_id, str) or not lease_owner_instance_id.strip():
                raise ValueError("Renewable activation owner must be non-empty.")
            self._validate_fresh_lease_duration(lease_seconds)
        activated_at = _utc_datetime(now_utc) or datetime.now(timezone.utc)
        async with self.uow_factory() as uow:
            if sql_only_publication and (not renewable or require_active_owner
                    or not self._allow_sqlite_fixture_runner
                    or uow.session.get_bind().dialect.name != "sqlite"):
                raise LeaseAuthorityConflictError("LEASE_SQL_ONLY_PUBLICATION_DENIED",
                    "SQL-only descendant publication requires explicit isolated fixture authority.")
            # Frozen R9 order:
            # Task -> TaskBudget -> target Branch -> source Executions(sorted)
            # -> immutable receipt -> aggregate Execution CAS.
            if renewable or require_active_owner:
                await uow.agents.lock_task_gc_serialization_fence(bootstrap.task_id)
            grant = await self._lock_renewable_activation_grant(uow, context, catalog) if renewable else None
            if require_active_owner:
                task = await uow.agents.get_owned_task_for_update(bootstrap.task_id, principal)
                if task is None:
                    raise PermissionError("Agent task access denied.")
            else:
                task = await uow.agents.get_task_for_update(bootstrap.task_id)
            budget = await uow.agents.get_task_budget_for_update(
                bootstrap.task_id
            )
            branch = await uow.agents.get_task_branch_for_update(
                bootstrap.target_branch_id
            )

            try:
                source_results = list(
                    dict(context.input or {})["source_results"]
                )
                source_execution_ids = [
                    str(item["execution_id"]) for item in source_results
                ]
            except Exception as exc:
                raise AggregateControlError(
                    "AGGREGATE_ACTIVATION_CONTEXT_CONFLICT",
                    "Aggregate bootstrap has invalid source-result identity.",
                ) from exc

            # Lock every participating AgentExecution in deterministic id order
            # before reading the immutable AggregateAdmission receipt.
            locked_executions = {}
            for execution_id in sorted(
                set(source_execution_ids) | {bootstrap.execution_id}
            ):
                locked_executions[execution_id] = (
                    await uow.agents.get_execution_for_update(execution_id)
                )
            if any(item is None for item in locked_executions.values()):
                raise AggregateControlError(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate activation execution graph is incomplete.",
                )

            receipt = await uow.agents.get_task_aggregate_admission_by_execution(
                bootstrap.execution_id
            )
            if any(item is None for item in (task, budget, branch, receipt)):
                raise AggregateControlError(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate activation durable graph is incomplete.",
                )
            if (
                str(task.created_by) != principal
                or receipt.created_by != principal
            ):
                raise AggregateControlError(
                    "AGGREGATE_FOREIGN_PRINCIPAL",
                    "Authenticated principal does not own aggregate Task.",
                )
            if str(task.status) in _TASK_TERMINAL_STATES:
                raise AggregateControlError(
                    "AGGREGATE_TASK_TERMINAL",
                    "Terminal AgentTask cannot activate AGGREGATE.",
                )
            if str(task.status) != "RUNNING":
                raise AggregateControlError(
                    "AGGREGATE_TASK_CONFLICT",
                    "AGGREGATE activation requires RUNNING Task authority.",
                    retryable=True,
                )
            if str(budget.state) != "OPEN":
                raise AggregateControlError(
                    "AGGREGATE_TASK_TERMINAL",
                    "CLOSED TaskBudget cannot activate AGGREGATE.",
                )
            if (
                receipt.task_id != bootstrap.task_id
                or receipt.target_branch_id != bootstrap.target_branch_id
                or receipt.execution_id != bootstrap.execution_id
                or receipt.aggregate_request_id
                != bootstrap.aggregate_request_id
                or receipt.plan_fingerprint != bootstrap.plan_fingerprint
                or receipt.runtime_seed_fingerprint
                != bootstrap.runtime_seed_fingerprint
                or branch.task_id != bootstrap.task_id
                or str(branch.resolution_state) != "OPEN"
                or branch.current_execution_id != bootstrap.execution_id
            ):
                raise AggregateControlError(
                    "AGGREGATE_ACTIVATION_CONFLICT",
                    "Aggregate authority changed before activation.",
                    retryable=True,
                )

            source_executions = (
                await _load_aggregate_source_executions_in_uow(
                    uow,
                    receipt,
                    task_id=bootstrap.task_id,
                    for_update=False,
                    preloaded_execution_map={
                        execution_id: locked_executions[execution_id]
                        for execution_id in source_execution_ids
                    },
                )
            )
            branch_snapshots = list(receipt.source_branch_snapshots or [])
            execution_snapshots = list(
                receipt.source_execution_snapshots or []
            )
            result_fingerprints = list(receipt.result_fingerprints or [])
            target_index = next(
                (
                    index
                    for index, item in enumerate(branch_snapshots)
                    if str(item.get("branch_id"))
                    == bootstrap.target_branch_id
                ),
                None,
            )
            if target_index is None:
                raise AggregateControlError(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate target is absent from source provenance.",
                )
            target_source = source_executions[target_index]
            execution = locked_executions[bootstrap.execution_id]

            expected_request = {
                "aggregate_request_id": receipt.aggregate_request_id,
                "target_branch_id": receipt.target_branch_id,
                "source_results": [
                    {
                        "branch_id": str(branch_snapshot["branch_id"]),
                        "execution_id": source_execution.id,
                        "result": dict(source_execution.result),
                    }
                    for branch_snapshot, source_execution in zip(
                        branch_snapshots,
                        source_executions,
                    )
                ],
            }
            state = dict(execution.context_state or {})
            try:
                limits = AgentExecutionLimits.model_validate(state["limits"])
                fresh_budget = float(limits.timeout_seconds)
            except Exception as exc:
                raise AggregateControlError(
                    "AGGREGATE_RUNTIME_CONTEXT_INCOMPLETE",
                    "Aggregate execution has no valid durable limits.",
                ) from exc
            remaining = execution.remaining_active_budget_seconds
            runtime_seed_fingerprint = aggregate_fingerprint(
                {
                    "context_state": state,
                    "request": expected_request,
                    "fresh_active_budget_seconds": fresh_budget,
                }
            )
            plan_fingerprint = aggregate_plan_fingerprint(
                task_id=bootstrap.task_id,
                target_branch_id=receipt.target_branch_id,
                source_branch_snapshots=branch_snapshots,
                source_execution_snapshots=execution_snapshots,
                result_fingerprints=result_fingerprints,
                runtime_seed_fingerprint=runtime_seed_fingerprint,
                created_by=receipt.created_by,
            )
            if (
                str(execution.state) != "RUNNING"
                or int(execution.revision) != 1
                or execution.task_id != bootstrap.task_id
                or execution.branch_id != bootstrap.target_branch_id
                or execution.base_execution_id != target_source.id
                or execution.base_checkpoint_id
                != target_source.current_checkpoint_id
                or execution.parent_execution_id
                != target_source.parent_execution_id
                or execution.retry_of_execution_id is not None
                or execution.current_checkpoint_id is not None
                or execution.bound_client_id is not None
                or execution.bound_connection_id is not None
                or remaining is None
                or float(remaining)
                != float(context.remaining_active_budget_seconds)
                or float(remaining) != fresh_budget
                or aggregate_fingerprint(dict(execution.request or {}))
                != aggregate_fingerprint(expected_request)
                or runtime_seed_fingerprint
                != receipt.runtime_seed_fingerprint
                or plan_fingerprint != receipt.plan_fingerprint
            ):
                raise AggregateControlError(
                    "AGGREGATE_ACTIVATION_CONTEXT_CONFLICT",
                    "Aggregate execution/context no longer matches admission.",
                )

            activated = await uow.agents.compare_and_set_aggregate_activation(
                bootstrap.execution_id,
                task_id=bootstrap.task_id,
                branch_id=bootstrap.target_branch_id,
                base_execution_id=target_source.id,
                base_checkpoint_id=target_source.current_checkpoint_id,
                started_at=activated_at,
                **({"lease_owner_instance_id": lease_owner_instance_id,
                    "lease_seconds": lease_seconds, "principal_fingerprint": (None if sql_only_publication else bootstrap.runner_principal_fingerprint),
                    "grant_epoch": grant.epoch if grant else None,
                    "grant_organization_id": grant.organization_id if grant else None} if renewable else {}),
            )
            if activated is None:
                await uow.rollback()
                raise AggregateControlError(
                    "AGGREGATE_ACTIVATION_CONFLICT",
                    "Aggregate activation CAS lost.",
                    retryable=True,
                )
            lease = None
            if renewable:
                lease = RenewableTaskLease(**activated.context_state["_uar_fresh_lease"])
                await uow.agents.lock_renewable_task_execution_lease(bootstrap.execution_id, **lease.fence())
            result = AggregateActivationResult(
                task_id=bootstrap.task_id,
                target_branch_id=bootstrap.target_branch_id,
                execution_id=bootstrap.execution_id,
                source_execution_revision=1,
                activated_execution_revision=2,
                remaining_active_budget_seconds=float(remaining),
                renewable_lease=lease,
            )
            await uow.commit()
            return result

    async def load_retry_replay(
        self,
        *,
        task_id: str,
        retry_request_id: str,
        branch_id: str,
        source_execution_id: str,
        source_checkpoint_id: str | None,
        target_user_id: str,
        require_active_owner: bool = False,
    ) -> RetryReplayResult | None:
        """Replay one committed RETRY without requiring a stale source head."""

        async with self.uow_factory() as uow:
            if require_active_owner:
                await uow.agents.lock_task_gc_serialization_fence(task_id)
                if await uow.agents.get_owned_task_for_update(
                    task_id, target_user_id
                ) is None:
                    raise PermissionError("Agent task access denied.")
            receipt = await uow.agents.get_task_retry_admission(
                task_id, retry_request_id
            )
            if receipt is None:
                await uow.commit()
                return None
            task = await uow.agents.get_task(task_id)
            branch = await uow.agents.get_task_branch(receipt.branch_id)
            source = await uow.agents.get_execution(
                receipt.source_execution_id
            )
            execution = await uow.agents.get_execution(receipt.execution_id)
            budget = await uow.agents.get_task_budget(task_id)
            if any(
                item is None
                for item in (task, branch, source, execution, budget)
            ):
                raise RetryControlError(
                    "RETRY_ADMISSION_CORRUPT",
                    "Committed RetryAdmission durable graph is incomplete.",
                )
            if str(task.created_by) != str(target_user_id):
                raise RetryControlError(
                    "RETRY_FOREIGN_PRINCIPAL",
                    "Authenticated principal does not own the AgentTask.",
                )
            source_context_state = await _retry_source_context_state_in_uow(
                uow, source
            )
            replay_seed = dict(execution.context_state or {})
            if "_uar_fresh_lease" in replay_seed:
                await uow.agents.require_retry_replay_lease(execution, receipt, budget)
                # Identity-only replay compares the admitted business seed,
                # not server-owned execution authority added at activation.
                for key in ("_uar_fresh_lease", "_uar_runner_seed", "_uar_runner_claim"):
                    replay_seed.pop(key, None)
            canonical_checkpoint_transcript = None
            if receipt.source_checkpoint_id is not None:
                checkpoint = await uow.agents.get_execution_checkpoint(
                    receipt.source_checkpoint_id
                )
                if (
                    checkpoint is None
                    or checkpoint.execution_id != source.id
                    or checkpoint.task_id != task_id
                    or checkpoint.branch_id != branch_id
                    or source.current_checkpoint_id
                    != receipt.source_checkpoint_id
                ):
                    raise RetryControlError(
                        "RETRY_ADMISSION_CORRUPT",
                        "Retry checkpoint durable lineage is incomplete.",
                    )
                from .retry_planning import (
                    RetryPlanError,
                    _load_retry_safe_checkpoint_transcript_in_uow,
                )
                try:
                    canonical_checkpoint_transcript = (
                        await _load_retry_safe_checkpoint_transcript_in_uow(
                            uow,
                            source.id,
                            checkpoint,
                        )
                    )
                except RetryPlanError as exc:
                    raise RetryControlError(
                        "RETRY_ADMISSION_CORRUPT",
                        f"Retry checkpoint safety proof failed: {exc}",
                    ) from exc

            expected_base_checkpoint_id = (
                receipt.source_checkpoint_id
                if receipt.source_checkpoint_id is not None
                else source.base_checkpoint_id
            )
            if (
                receipt.branch_id != branch_id
                or receipt.source_execution_id != source_execution_id
                or receipt.source_checkpoint_id != source_checkpoint_id
                or receipt.created_by != target_user_id
            ):
                raise RetryControlError(
                    "RETRY_REQUEST_CONFLICT",
                    "retry_request_id was reused with different semantics.",
                )
            if (
                branch.task_id != task_id
                or source.task_id != task_id
                or source.branch_id != branch_id
                or execution.task_id != task_id
                or execution.branch_id != branch_id
                or execution.retry_of_execution_id != source_execution_id
                or execution.base_checkpoint_id
                != expected_base_checkpoint_id
                or (
                    canonical_checkpoint_transcript is not None
                    and list(execution.transcript or [])
                    != [
                        item.model_dump(mode="json")
                        for item in canonical_checkpoint_transcript
                    ]
                )
                or retry_value_fingerprint(dict(execution.request or {}))
                != retry_value_fingerprint(dict(source.request or {}))
                or retry_value_fingerprint(replay_seed)
                != retry_value_fingerprint(source_context_state)
            ):
                raise RetryControlError(
                    "RETRY_ADMISSION_CORRUPT",
                    "Committed RetryAdmission no longer matches durable lineage.",
                )
            admission = RetryAdmission(
                task_id=task_id,
                retry_request_id=retry_request_id,
                plan_fingerprint=receipt.plan_fingerprint,
                branch_id=receipt.branch_id,
                branch_revision=int(branch.revision),
                source_execution_id=receipt.source_execution_id,
                source_checkpoint_id=receipt.source_checkpoint_id,
                execution_id=receipt.execution_id,
                execution_revision=int(execution.revision),
                task_revision=int(task.revision),
                task_budget_revision=int(budget.revision),
            )
            result = RetryReplayResult(
                admission=admission,
                execution_state=str(execution.state),
                execution_revision=int(execution.revision),
            )
            await uow.commit()
            return result

    async def prepare_retry_execution_context(
        self,
        execution_id: str,
        *,
        identity: Identity,
        agent,
        clock: ExecutionClock | None = None,
    ) -> RetryExecutionBootstrap:
        """Reconstruct an admitted retry after any process restart."""

        def fail(code: str, message: str):
            raise RetryControlError(code, message)

        principal = str(identity.user_id or "")
        if not principal:
            fail("RETRY_FOREIGN_PRINCIPAL", "Authenticated principal is required.")
        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(execution_id)
            if execution is None:
                fail("RETRY_EXECUTION_NOT_FOUND", "Retry execution does not exist.")
            if int(execution.revision) > 1:
                fail(
                    "RETRY_EXECUTION_ALREADY_ACTIVATED",
                    "Retry execution is no longer RUNNING@1 preactivation authority.",
                )
            if (
                str(execution.state) != "RUNNING"
                or int(execution.revision) != 1
                or execution.current_checkpoint_id is not None
                or execution.task_id is None
                or execution.branch_id is None
                or execution.retry_of_execution_id is None
                or execution.bound_client_id is not None
                or execution.bound_connection_id is not None
            ):
                fail(
                    "RETRY_EXECUTION_LINEAGE_CONFLICT",
                    "Execution is not an unactivated R9-B retry output.",
                )
            receipt = await uow.agents.get_task_retry_admission_by_execution(
                execution_id
            )
            task = await uow.agents.get_task(execution.task_id)
            branch = await uow.agents.get_task_branch(execution.branch_id)
            source = await uow.agents.get_execution(
                execution.retry_of_execution_id
            )
            if any(item is None for item in (receipt, task, branch, source)):
                fail(
                    "RETRY_ADMISSION_CORRUPT",
                    "Retry admission durable graph is incomplete.",
                )
            if str(task.created_by) != principal or receipt.created_by != principal:
                fail(
                    "RETRY_FOREIGN_PRINCIPAL",
                    "Authenticated principal does not own this retry.",
                )
            if (
                receipt.task_id != execution.task_id
                or receipt.branch_id != execution.branch_id
                or receipt.source_execution_id != execution.retry_of_execution_id
                or receipt.execution_id != execution.id
                or branch.task_id != execution.task_id
                or branch.current_execution_id != execution.id
                or str(branch.resolution_state) != "OPEN"
                or source.task_id != execution.task_id
                or source.branch_id != execution.branch_id
                or str(source.state) not in {"FAILED", "TIMEOUT"}
            ):
                fail(
                    "RETRY_ADMISSION_CORRUPT",
                    "Retry receipt, branch, source and execution disagree.",
                )
            source_context_state = await _retry_source_context_state_in_uow(
                uow, source
            )
            canonical_checkpoint_transcript = None
            if receipt.source_checkpoint_id is not None:
                checkpoint = await uow.agents.get_execution_checkpoint(
                    receipt.source_checkpoint_id
                )
                if (
                    checkpoint is None
                    or checkpoint.execution_id != source.id
                    or checkpoint.task_id != execution.task_id
                    or checkpoint.branch_id != execution.branch_id
                    or source.current_checkpoint_id
                    != receipt.source_checkpoint_id
                    or execution.base_checkpoint_id
                    != receipt.source_checkpoint_id
                ):
                    fail(
                        "RETRY_ADMISSION_CORRUPT",
                        "Retry checkpoint durable lineage is incomplete.",
                    )
                from .retry_planning import (
                    RetryPlanError,
                    _load_retry_safe_checkpoint_transcript_in_uow,
                )
                try:
                    canonical_checkpoint_transcript = (
                        await _load_retry_safe_checkpoint_transcript_in_uow(
                            uow,
                            source.id,
                            checkpoint,
                        )
                    )
                except RetryPlanError as exc:
                    raise RetryControlError(
                        "RETRY_ADMISSION_CORRUPT",
                        f"Retry checkpoint safety proof failed: {exc}",
                    ) from exc
                canonical_payload = [
                    item.model_dump(mode="json")
                    for item in canonical_checkpoint_transcript
                ]
                if list(execution.transcript or []) != canonical_payload:
                    fail(
                        "RETRY_RUNTIME_CONTEXT_CONFLICT",
                        "Retry transcript differs from canonical COMMITTED "
                        "checkpoint projection.",
                    )

            if retry_value_fingerprint(dict(execution.request or {})) != (
                retry_value_fingerprint(dict(source.request or {}))
            ) or retry_value_fingerprint(dict(execution.context_state or {})) != (
                retry_value_fingerprint(source_context_state)
            ):
                fail(
                    "RETRY_RUNTIME_CONTEXT_CONFLICT",
                    "Retry runtime seed differs from the terminal source.",
                )
            state = dict(execution.context_state or {})
            try:
                limits = AgentExecutionLimits.model_validate(state["limits"])
            except Exception as exc:
                raise RetryControlError(
                    "RETRY_RUNTIME_CONTEXT_INCOMPLETE",
                    "Retry execution has no valid durable limits.",
                ) from exc
            remaining = execution.remaining_active_budget_seconds
            if remaining is None or not math.isfinite(float(remaining)) or float(remaining) <= 0:
                fail(
                    "RETRY_RUNTIME_CONTEXT_INCOMPLETE",
                    "Retry execution has no valid active budget.",
                )
            if agent is None or getattr(agent, "name", None) != execution.agent_id:
                fail(
                    "RETRY_EXECUTION_LINEAGE_CONFLICT",
                    "Current AgentDefinition does not match retry execution agent.",
                )
            metadata = dict(state.get("metadata") or {})
            for key in (
                "client_id",
                "connection_id",
                "origin_client_id",
                "origin_connection_id",
                "routing_connection_id",
            ):
                metadata.pop(key, None)
            transcript = [dict(item) for item in (execution.transcript or [])]
            context = AgentExecutionContext.create(
                execution_id=execution.id,
                agent_id=execution.agent_id,
                session_id=execution.session_id,
                correlation_id=execution.correlation_id,
                identity=identity,
                limits=limits,
                request_id=state.get("request_id"),
                task_id=execution.task_id,
                branch_id=execution.branch_id,
                parent_execution_id=execution.parent_execution_id,
                retry_of_execution_id=execution.retry_of_execution_id,
                base_execution_id=execution.base_execution_id,
                base_checkpoint_id=execution.base_checkpoint_id,
                workflow_id=state.get("workflow_id"),
                connection_id=None,
                agent=agent,
                input=dict(execution.request or {}),
                metadata=metadata,
                causation_id=state.get("causation_id"),
                trace_id=state.get("trace_id"),
                branch_base_transcript=transcript,
                branch_runtime_seed_fingerprint=receipt.plan_fingerprint,
                remaining_active_budget_seconds=float(remaining),
                wait_expires_at=None,
                clock=clock,
                activate_budget=False,
            )
            context.validate_context_seed()
            result = RetryExecutionBootstrap(
                execution_id=execution.id,
                expected_execution_revision=1,
                task_id=execution.task_id,
                branch_id=execution.branch_id,
                retry_request_id=receipt.retry_request_id,
                plan_fingerprint=receipt.plan_fingerprint,
                context=context,
                runner_principal_fingerprint=runner_principal_fingerprint(context.agent, context.identity),
            )
            await uow.commit()
            return result

    async def activate_retry_execution(
        self,
        bootstrap: RetryExecutionBootstrap,
        *,
        identity: Identity,
        require_active_owner: bool = False,
        now_utc: datetime | None = None,
        lease_owner_instance_id: str | None = None,
        lease_seconds: float | None = None,
        sql_only_publication: bool = False,
        catalog=None,
    ) -> RetryActivationResult:
        """Atomically acquire the single R9-C retry activation winner."""

        if int(bootstrap.expected_execution_revision) != 1:
            raise RetryControlError(
                "RETRY_ACTIVATION_CONFLICT",
                "Retry bootstrap is not preactivation revision 1.",
            )
        principal = str(identity.user_id or "")
        context = bootstrap.context
        if (
            not principal
            or context.execution_id != bootstrap.execution_id
            or context.task_id != bootstrap.task_id
            or context.branch_id != bootstrap.branch_id
            or context.retry_of_execution_id is None
            or context.branch_runtime_seed_fingerprint
            != bootstrap.plan_fingerprint
            or context.connection_id is not None
            or context.active_budget_running
        ):
            raise RetryControlError(
                "RETRY_ACTIVATION_CONTEXT_CONFLICT",
                "Retry bootstrap context differs from immutable handoff identity.",
            )
        renewable = lease_owner_instance_id is not None or lease_seconds is not None
        if renewable:
            if (bootstrap.runner_principal_fingerprint != runner_principal_fingerprint(context.agent, context.identity)
                    or bootstrap.runner_principal_fingerprint != runner_principal_fingerprint(context.agent, identity)):
                raise LeaseAuthorityConflictError("LEASE_HANDOFF_PRINCIPAL_CHANGED", "Prepared AgentDefinition or identity changed.")
            if not isinstance(lease_owner_instance_id, str) or not lease_owner_instance_id.strip():
                raise ValueError("Renewable activation owner must be non-empty.")
            self._validate_fresh_lease_duration(lease_seconds)
        activated_at = _utc_datetime(now_utc) or datetime.now(timezone.utc)
        async with self.uow_factory() as uow:
            if sql_only_publication and (not renewable or require_active_owner
                    or not self._allow_sqlite_fixture_runner
                    or uow.session.get_bind().dialect.name != "sqlite"):
                raise LeaseAuthorityConflictError("LEASE_SQL_ONLY_PUBLICATION_DENIED",
                    "SQL-only descendant publication requires explicit isolated fixture authority.")
            # R9 lock order: Task -> Budget -> Branch -> source Execution ->
            # immutable receipt -> retry Execution CAS.
            if renewable or require_active_owner:
                await uow.agents.lock_task_gc_serialization_fence(bootstrap.task_id)
            grant = await self._lock_renewable_activation_grant(uow, context, catalog) if renewable else None
            if require_active_owner:
                task = await uow.agents.get_owned_task_for_update(bootstrap.task_id, principal)
                if task is None:
                    raise PermissionError("Agent task access denied.")
            else:
                task = await uow.agents.get_task_for_update(bootstrap.task_id)
            budget = await uow.agents.get_task_budget_for_update(bootstrap.task_id)
            branch = await uow.agents.get_task_branch_for_update(
                bootstrap.branch_id
            )
            source = await uow.agents.get_execution_for_update(
                context.retry_of_execution_id
            )
            receipt = await uow.agents.get_task_retry_admission_by_execution(
                bootstrap.execution_id
            )
            execution = await uow.agents.get_execution(bootstrap.execution_id)
            if any(
                item is None
                for item in (task, budget, branch, source, receipt, execution)
            ):
                raise RetryControlError(
                    "RETRY_ADMISSION_CORRUPT",
                    "Retry activation durable graph is incomplete.",
                )
            if str(task.created_by) != principal or receipt.created_by != principal:
                raise RetryControlError(
                    "RETRY_FOREIGN_PRINCIPAL",
                    "Authenticated principal does not own the retry Task.",
                )
            if str(task.status) in _TASK_TERMINAL_STATES:
                raise RetryControlError(
                    "RETRY_TASK_TERMINAL",
                    "Terminal AgentTask cannot activate a retry.",
                )
            if str(budget.state) != "OPEN":
                raise RetryControlError(
                    "RETRY_TASK_TERMINAL",
                    "CLOSED TaskBudget cannot activate a retry.",
                )
            if (
                receipt.task_id != bootstrap.task_id
                or receipt.branch_id != bootstrap.branch_id
                or receipt.execution_id != bootstrap.execution_id
                or receipt.retry_request_id != bootstrap.retry_request_id
                or receipt.plan_fingerprint != bootstrap.plan_fingerprint
                or receipt.source_execution_id != context.retry_of_execution_id
                or branch.task_id != bootstrap.task_id
                or str(branch.resolution_state) != "OPEN"
                or branch.current_execution_id != bootstrap.execution_id
                or source.task_id != bootstrap.task_id
                or source.branch_id != bootstrap.branch_id
                or str(source.state) not in {"FAILED", "TIMEOUT"}
            ):
                raise RetryControlError(
                    "RETRY_ACTIVATION_CONFLICT",
                    "Retry authority changed before activation.",
                    retryable=True,
                )
            remaining = execution.remaining_active_budget_seconds
            if (
                str(execution.state) != "RUNNING"
                or int(execution.revision) != 1
                or execution.retry_of_execution_id != source.id
                or execution.current_checkpoint_id is not None
                or execution.bound_client_id is not None
                or execution.bound_connection_id is not None
                or remaining is None
                or context.remaining_active_budget_seconds is None
                or float(remaining) != float(context.remaining_active_budget_seconds)
                or retry_value_fingerprint(dict(execution.request or {}))
                != retry_value_fingerprint(dict(context.input or {}))
            ):
                raise RetryControlError(
                    "RETRY_ACTIVATION_CONTEXT_CONFLICT",
                    "Retry Execution/context no longer matches committed admission.",
                )
            if "_uar_fresh_lease" in (source.context_state or {}):
                expected_seed = await _retry_source_context_state_in_uow(uow, source)
                if retry_value_fingerprint(dict(execution.context_state or {})) != retry_value_fingerprint(expected_seed):
                    raise RetryControlError(
                        "RETRY_ACTIVATION_CONTEXT_CONFLICT",
                        "Marked retry source seed changed before activation.",
                    )
            activated = await uow.agents.compare_and_set_retry_activation(
                bootstrap.execution_id,
                task_id=bootstrap.task_id,
                branch_id=bootstrap.branch_id,
                source_execution_id=source.id,
                started_at=activated_at,
                **({"lease_owner_instance_id": lease_owner_instance_id,
                    "lease_seconds": lease_seconds, "principal_fingerprint": (None if sql_only_publication else bootstrap.runner_principal_fingerprint),
                    "grant_epoch": grant.epoch if grant else None,
                    "grant_organization_id": grant.organization_id if grant else None} if renewable else {}),
            )
            if activated is None:
                await uow.rollback()
                raise RetryControlError(
                    "RETRY_ACTIVATION_CONFLICT",
                    "Retry activation CAS lost.",
                    retryable=True,
                )
            lease = None
            if renewable:
                lease = RenewableTaskLease(**activated.context_state["_uar_fresh_lease"])
                await uow.agents.lock_renewable_task_execution_lease(bootstrap.execution_id, **lease.fence())
            result = RetryActivationResult(
                task_id=bootstrap.task_id,
                branch_id=bootstrap.branch_id,
                execution_id=bootstrap.execution_id,
                source_execution_revision=1,
                activated_execution_revision=2,
                remaining_active_budget_seconds=float(remaining),
                renewable_lease=lease,
            )
            await uow.commit()
            return result

    async def activate_fork_execution(
        self,
        bootstrap: ForkExecutionBootstrap,
        *,
        identity: Identity,
        require_active_owner: bool = False,
        now_utc: datetime | None = None,
        lease_owner_instance_id: str | None = None,
        lease_seconds: float | None = None,
        sql_only_publication: bool = False,
        catalog=None,
    ) -> ForkActivationResult:
        """Atomically acquire R8-F RUNNING@1 -> RUNNING@2 authority."""

        if int(bootstrap.expected_execution_revision) != 1:
            raise ForkControlError(
                "FORK_ACTIVATION_CONFLICT",
                "Fork bootstrap is not preactivation revision 1.",
            )
        principal = str(identity.user_id or "")
        if not principal:
            raise ForkControlError(
                "FORK_FOREIGN_PRINCIPAL",
                "Authenticated principal is required for FORK activation.",
            )

        context = bootstrap.context
        if (
            context.execution_id != bootstrap.execution_id
            or context.task_id != bootstrap.task_id
            or context.branch_id != bootstrap.branch_id
            or context.branch_runtime_seed_fingerprint
            != bootstrap.runtime_seed_fingerprint
            or context.connection_id is not None
            or context.active_budget_running
        ):
            raise ForkControlError(
                "FORK_ACTIVATION_CONTEXT_CONFLICT",
                "Fork bootstrap context differs from immutable handoff identity.",
            )

        renewable = lease_owner_instance_id is not None or lease_seconds is not None
        if renewable:
            if (bootstrap.runner_principal_fingerprint != runner_principal_fingerprint(context.agent, context.identity)
                    or bootstrap.runner_principal_fingerprint != runner_principal_fingerprint(context.agent, identity)):
                raise LeaseAuthorityConflictError("LEASE_HANDOFF_PRINCIPAL_CHANGED", "Prepared AgentDefinition or identity changed.")
            if not isinstance(lease_owner_instance_id, str) or not lease_owner_instance_id.strip():
                raise ValueError("Renewable activation owner must be non-empty.")
            self._validate_fresh_lease_duration(lease_seconds)
        activated_at = _utc_datetime(now_utc) or datetime.now(timezone.utc)

        async with self.uow_factory() as uow:
            if sql_only_publication and (not renewable or require_active_owner
                    or not self._allow_sqlite_fixture_runner
                    or uow.session.get_bind().dialect.name != "sqlite"):
                raise LeaseAuthorityConflictError("LEASE_SQL_ONLY_PUBLICATION_DENIED",
                    "SQL-only descendant publication requires explicit isolated fixture authority.")
            # Mandatory lock order frozen by R8-F:
            # Task -> TaskBudget -> Branch -> BranchContext -> immutable receipt -> E2 CAS.
            if renewable or require_active_owner:
                await uow.agents.lock_task_gc_serialization_fence(bootstrap.task_id)
            grant = await self._lock_renewable_activation_grant(uow, context, catalog) if renewable else None
            if require_active_owner:
                task = await uow.agents.get_owned_task_for_update(bootstrap.task_id, principal)
                if task is None:
                    raise PermissionError("Agent task access denied.")
            else:
                task = await uow.agents.get_task_for_update(bootstrap.task_id)
            if task is None:
                raise ForkControlError(
                    "FORK_TASK_NOT_FOUND",
                    "Fork AgentTask no longer exists.",
                )
            budget = await uow.agents.get_task_budget_for_update(
                bootstrap.task_id
            )
            branch = await uow.agents.get_task_branch_for_update(
                bootstrap.branch_id
            )
            branch_context = await uow.agents.get_task_branch_context_for_update(
                bootstrap.branch_id
            )
            receipt = await uow.agents.get_task_fork_admission_by_execution(
                bootstrap.execution_id
            )
            execution = await uow.agents.get_execution(
                bootstrap.execution_id
            )

            if str(task.created_by) != principal:
                raise ForkControlError(
                    "FORK_FOREIGN_PRINCIPAL",
                    "Authenticated principal does not own the AgentTask.",
                )
            if str(task.status) in _TASK_TERMINAL_STATES:
                raise ForkControlError(
                    "FORK_TASK_TERMINAL",
                    "Terminal AgentTask cannot activate a fork execution.",
                )
            if str(task.status) != "RUNNING":
                raise ForkControlError(
                    "FORK_TASK_CONFLICT",
                    "Fork activation requires the AgentTask to be RUNNING.",
                    retryable=True,
                )
            if budget is None or str(budget.state) != "OPEN":
                raise ForkControlError(
                    "FORK_TASK_BUDGET_CLOSED",
                    "TaskBudget is not OPEN for fork activation.",
                )
            if branch is None or branch_context is None or receipt is None or execution is None:
                raise ForkControlError(
                    "FORK_ADMISSION_CORRUPT",
                    "Fork activation durable graph is incomplete.",
                )

            if (
                receipt.task_id != bootstrap.task_id
                or receipt.branch_id != bootstrap.branch_id
                or receipt.execution_id != bootstrap.execution_id
                or receipt.fork_request_id != bootstrap.fork_request_id
                or receipt.plan_fingerprint != bootstrap.plan_fingerprint
                or receipt.runtime_seed_fingerprint
                != bootstrap.runtime_seed_fingerprint
                or receipt.created_by != principal
            ):
                raise ForkControlError(
                    "FORK_ADMISSION_CORRUPT",
                    "ForkAdmission differs from the R8-E bootstrap.",
                )
            if (
                branch.task_id != bootstrap.task_id
                or str(branch.resolution_state) != "OPEN"
                or branch.current_execution_id != bootstrap.execution_id
                or branch.parent_branch_id != receipt.source_branch_id
                or branch.base_execution_id != receipt.source_execution_id
                or branch.base_checkpoint_id != receipt.source_checkpoint_id
            ):
                raise ForkControlError(
                    "FORK_BRANCH_CONFLICT",
                    "TaskBranch authority changed before activation.",
                )

            try:
                seed_payload = fork_runtime_seed_payload(
                    receipt.runtime_seed_json or {}
                )
                if (
                    receipt.runtime_seed_fingerprint is None
                    or fork_runtime_seed_fingerprint(seed_payload)
                    != receipt.runtime_seed_fingerprint
                ):
                    raise ValueError("runtime seed fingerprint mismatch")
                seed = ForkRuntimeSeed(**seed_payload)
                overlay = [
                    InferenceMessage.model_validate(item)
                    for item in (branch_context.overlay_messages or [])
                ]
                branch_transcript = [
                    InferenceMessage.model_validate(item)
                    for item in (context.branch_base_transcript or [])
                ]
            except Exception as exc:
                raise ForkControlError(
                    "FORK_RUNTIME_SEED_INVALID",
                    "Fork runtime/bootstrap evidence is invalid.",
                ) from exc

            if (
                int(branch_context.revision)
                != int(bootstrap.branch_context_revision)
                or int(branch_context.revision)
                != int(seed.branch_context_revision)
                or fork_overlay_fingerprint(
                    [item.model_dump(mode="json") for item in overlay]
                )
                != seed.overlay_fingerprint
            ):
                raise ForkControlError(
                    "FORK_BRANCH_CONTEXT_CHANGED",
                    "BranchContext changed before fork activation.",
                )

            overlay_count = len(overlay)
            if overlay_count:
                base_messages = branch_transcript[:-overlay_count]
                overlay_tail = branch_transcript[-overlay_count:]
            else:
                base_messages = branch_transcript
                overlay_tail = []
            if (
                fork_transcript_fingerprint(base_messages)
                != seed.base_transcript_fingerprint
                or [
                    item.model_dump(mode="json") for item in overlay_tail
                ]
                != [item.model_dump(mode="json") for item in overlay]
            ):
                raise ForkControlError(
                    "FORK_ACTIVATION_CONTEXT_CONFLICT",
                    "Fork bootstrap transcript differs from immutable seed.",
                )

            remaining = getattr(
                execution,
                "remaining_active_budget_seconds",
                None,
            )
            context_remaining = context.remaining_active_budget_seconds
            if (
                str(execution.state) != "RUNNING"
                or int(execution.revision) != 1
                or execution.current_checkpoint_id is not None
                or execution.task_id != bootstrap.task_id
                or execution.branch_id != bootstrap.branch_id
                or execution.base_execution_id != receipt.source_execution_id
                or execution.base_checkpoint_id != receipt.source_checkpoint_id
                or execution.retry_of_execution_id is not None
                or execution.bound_client_id is not None
                or execution.bound_connection_id is not None
                or execution.session_id != context.session_id
                or execution.agent_id != context.agent_id
                or execution.correlation_id != context.correlation_id
                or fork_request_fingerprint(dict(execution.request or {}))
                != seed.request_fingerprint
                or remaining is None
                or not math.isfinite(float(remaining))
                or float(remaining)
                != float(seed.remaining_active_budget_seconds)
                or context_remaining is None
                or float(context_remaining)
                != float(seed.remaining_active_budget_seconds)
                or context.limits.model_dump(mode="json") != dict(seed.limits)
                or dict(context.metadata) != dict(seed.metadata)
                or context.request_id != seed.request_id
                or context.workflow_id != seed.workflow_id
                or context.causation_id != seed.causation_id
                or context.trace_id != seed.trace_id
            ):
                raise ForkControlError(
                    "FORK_ACTIVATION_CONTEXT_CONFLICT",
                    "Fork Execution/context no longer matches immutable runtime seed.",
                )

            activated = await uow.agents.compare_and_set_fork_activation(
                bootstrap.execution_id,
                task_id=bootstrap.task_id,
                branch_id=bootstrap.branch_id,
                base_execution_id=receipt.source_execution_id,
                base_checkpoint_id=receipt.source_checkpoint_id,
                started_at=activated_at,
                **({"lease_owner_instance_id": lease_owner_instance_id,
                    "lease_seconds": lease_seconds, "principal_fingerprint": (None if sql_only_publication else bootstrap.runner_principal_fingerprint),
                    "grant_epoch": grant.epoch if grant else None,
                    "grant_organization_id": grant.organization_id if grant else None} if renewable else {}),
            )
            if activated is None:
                await uow.rollback()
                raise ForkControlError(
                    "FORK_ACTIVATION_CONFLICT",
                    "Fork activation CAS lost.",
                    retryable=True,
                )

            lease = None
            if renewable:
                lease = RenewableTaskLease(**activated.context_state["_uar_fresh_lease"])
                await uow.agents.lock_renewable_task_execution_lease(bootstrap.execution_id, **lease.fence())
            result = ForkActivationResult(
                task_id=bootstrap.task_id,
                branch_id=bootstrap.branch_id,
                execution_id=bootstrap.execution_id,
                source_execution_revision=1,
                activated_execution_revision=2,
                remaining_active_budget_seconds=float(remaining),
                renewable_lease=lease,
            )
            await uow.commit()
            return result

    async def save_task_budget(self, values: Dict[str, Any]):
        async with self.uow_factory() as uow:
            record = await uow.agents.save_task_budget(values)
            await uow.commit()
            return record

    async def load_task_budget(self, task_id: str):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_task_budget(task_id)
            await uow.commit()
            return record

    async def compare_and_set_task_budget(
        self,
        task_id: str,
        expected_revision: int,
        values: Dict[str, Any],
        *,
        expected_incarnation_generation: int | None = None,
    ):
        async with self.uow_factory() as uow:
            record = await uow.agents.compare_and_set_task_budget(
                task_id,
                expected_revision,
                values,
                expected_incarnation_generation=(
                    expected_incarnation_generation
                ),
            )
            if record is None:
                raise TaskBudgetConflictError(
                    f"Stale TaskBudget revision: "
                    f"{task_id}@{expected_revision}"
                )
            await uow.commit()
            return record

    async def load_task_budget_reservation(
        self,
        task_id: str,
        kind: str,
        reservation_key: str,
        *,
        expected_incarnation_generation: int | None = None,
    ):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_task_budget_reservation(
                task_id,
                kind,
                reservation_key,
                expected_incarnation_generation=(
                    expected_incarnation_generation
                ),
            )
            await uow.commit()
            return record

    async def task_has_execution_history(self, task_id: str) -> bool:
        async with self.uow_factory() as uow:
            found = await uow.agents.has_execution_for_task(task_id)
            await uow.commit()
            return found

    async def save_execution(self, values: Dict[str, Any]):
        self._reject_fresh_provenance_input(values)
        return await self._save_execution(values)

    async def _save_execution(self, values: Dict[str, Any], *, fresh_lease=None):
        values = _normalize_json_fields(
            values, _EXECUTION_JSON_FIELDS, path="agent_executions"
        )
        context_state = values.get("context_state")
        if (
            isinstance(context_state, dict)
            and "continuation" in context_state
        ):
            raise ExecutionConflictError(
                "LEGACY_CONTINUATION_READ_ONLY: "
                "new AgentExecution rows cannot write legacy continuation JSON."
            )
        async with self.uow_factory() as uow:
            record = await uow.agents.save_execution(values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            await uow.commit()
            return record

    @staticmethod
    def _validate_fresh_lease_duration(lease_seconds):
        if (isinstance(lease_seconds, bool) or not isinstance(lease_seconds, (int, float))
                or not math.isfinite(lease_seconds) or lease_seconds <= 0):
            raise ValueError("lease_seconds must be finite and positive")

    async def create_leased_taskless_execution(
        self, values: Dict[str, Any], *, owner_instance_id: str, lease_seconds: float,
    ):
        """Insert a fresh root taskless RUNNING execution and lease atomically."""
        allowed = {"id", "session_id", "agent_id", "correlation_id", "request",
                   "context_state", "remaining_active_budget_seconds"}
        if set(values) - allowed:
            raise ValueError("Fresh taskless execution contains unsupported fields.")
        if not isinstance(owner_instance_id, str) or not owner_instance_id.strip():
            raise ValueError("owner_instance_id must be a non-empty string")
        self._validate_fresh_lease_duration(lease_seconds)
        for key in ("id", "session_id", "agent_id", "correlation_id"):
            if not isinstance(values.get(key), str) or not values[key].strip():
                raise ValueError(f"{key} must be a non-empty string")
        context_state = values.get("context_state")
        if context_state is None:
            context_state = {}
        if not isinstance(context_state, Mapping) or "_uar_fresh_lease" in context_state:
            raise ValueError("Fresh lease provenance is server-owned.")
        now = _utc_now()
        try:
            return await self._save_execution({
                **values, "state": "RUNNING", "revision": 1,
                "context_state": {**context_state, "_uar_fresh_lease": {
                    "owner_instance_id": owner_instance_id, "lease_generation": 1}},
                "owner_instance_id": owner_instance_id, "lease_generation": 1,
                "lease_expires_at": now + timedelta(seconds=lease_seconds),
                "started_at": now,
            }, fresh_lease={"owner_instance_id": owner_instance_id, "lease_generation": 1})
        except IntegrityError:
            if await self.load_execution(values["id"]) is not None:
                raise LeaseAuthorityConflictError(
                    "LEASE_ACQUIRE_REJECTED", "Execution already exists."
                ) from None
            raise

    @staticmethod
    def _reject_fresh_provenance_input(values):
        state = values.get("context_state")
        if isinstance(state, Mapping) and any(k in state for k in ("_uar_runner_claim", "_uar_runner_seed")):
            raise LeaseAuthorityConflictError(
                "LEASE_HANDOFF_RESERVED", "Task runner claim is server-owned.")
        if isinstance(state, Mapping) and "_uar_fresh_lease" in state:
            raise LeaseAuthorityConflictError(
                "FRESH_LEASE_PROVENANCE_RESERVED", "Fresh lease provenance is server-owned.")

    @staticmethod
    def _reject_unfenced_fresh_row(row):
        state = getattr(row, "context_state", None)
        if isinstance(state, Mapping) and "_uar_fresh_lease" in state:
            raise LeaseAuthorityConflictError(
                "FRESH_LEASE_FENCE_REQUIRED", "Fresh execution requires its owning lease fence.")

    async def _lock_ordinary_execution_in_uow(self, uow, execution_id):
        # Real repository uses a writer lock; historical synthetic repositories
        # may implement only the original read contract.
        lock = getattr(uow.agents, "lock_execution_mutation", None)
        read = getattr(uow.agents, "get_execution", None)
        row = await lock(execution_id) if callable(lock) else (
            await read(execution_id) if callable(read) else None)
        self._reject_unfenced_fresh_row(row)
        return row

    async def _lock_fresh_lease_in_uow(self, uow, execution_id, fresh_lease):
        if set(fresh_lease) != {"owner_instance_id", "lease_generation"}:
            raise ValueError("Fresh lease requires exact owner and generation.")
        row = await uow.agents.lock_fresh_taskless_execution_lease(
            execution_id, **fresh_lease)
        self._require_fresh_lease_now(row)
        return row

    @staticmethod
    def _require_fresh_lease_now(row):
        expiry = _utc_datetime(getattr(row, "lease_expires_at", None))
        provenance = getattr(row, "context_state", None)
        marker = provenance.get("_uar_fresh_lease") if isinstance(provenance, Mapping) else None
        if (row is None or row.state != "RUNNING" or row.task_id is not None
                or row.branch_id is not None or row.parent_execution_id is not None
                or not row.owner_instance_id or row.lease_generation != 1
                or marker != {"owner_instance_id": row.owner_instance_id, "lease_generation": 1}
                or expiry is None or expiry <= _utc_now()):
            raise LeaseAuthorityConflictError(
                "LEASE_FENCE_LOST", "Fresh taskless execution lease is no longer active.")

    async def _lock_projection_lease_in_uow(self, uow, execution_id, fresh_lease):
        if isinstance(fresh_lease, Mapping) and (
                "task_lease" in fresh_lease or "execution_id" in fresh_lease):
            row = await uow.agents.lock_task_projection_lease(execution_id, fresh_lease)
            self._require_projection_lease_now(row, fresh_lease)
            return row
        return await self._lock_fresh_lease_in_uow(uow, execution_id, fresh_lease)

    def _require_projection_lease_now(self, row, fresh_lease):
        if not isinstance(fresh_lease, Mapping) or "task_lease" not in fresh_lease:
            self._require_fresh_lease_now(row)
            return
        expiry = _utc_datetime(getattr(row, "lease_expires_at", None))
        marker = fresh_lease["task_lease"]
        if (row is None or row.id != fresh_lease["execution_id"]
                or row.state != "RUNNING" or row.task_id is None
                or (row.context_state or {}).get("_uar_fresh_lease") != marker
                or row.owner_instance_id != marker["owner_instance_id"]
                or row.lease_generation != marker["lease_generation"]
                or expiry is None or expiry <= _utc_now()):
            raise LeaseAuthorityConflictError(
                "LEASE_FENCE_LOST", "Task projection lease is no longer active.")

    async def _require_exact_task_runner_seed_in_uow(self, uow, row, context, fresh_lease, resume_plan):
        """Reprove the initial runtime seed before consuming the durable claim."""
        def reject():
            raise LeaseAuthorityConflictError("LEASE_HANDOFF_SEED_CHANGED", "Task runner seed differs from durable authority.")
        state = dict(row.context_state or {})
        lease = RenewableTaskLease(**fresh_lease["task_lease"])
        kind = lease.activation_kind
        expected_metadata = dict(state.get("metadata") or {})
        expected_fields = {key: state.get(key) for key in (
            "request_id", "workflow_id", "causation_id", "trace_id", "connection_id")}
        expected_limits = AgentExecutionLimits.model_validate(state.get("limits", {}))
        expected_transcript = None
        expected_fingerprint = None
        expected_counters = replace(context, usage=InferenceUsage(), tool_calls_used=0, retry_attempts_used=0)
        if resume_plan is not None:
            expected_metadata.update(client_id=resume_plan.target_client_id,
                                     r7_resume_plan_fingerprint=resume_plan.plan_fingerprint)
            expected_fields.update(request_id=resume_plan.request_id, trace_id=resume_plan.trace_id,
                                   connection_id=resume_plan.target_connection_id)
            await self._restore_resume_counters_in_uow(uow, expected_counters)
            if (context.iteration != resume_plan.iteration or context.wait_expires_at != resume_plan.wait_expires_at):
                reject()
        else:
            if (context.iteration != 0 or context.resume_revision is not None or context.resume_transcript
                    or context.wait_expires_at is not None):
                reject()
            if kind not in {"ROOT", "CHILD"}:
                expected_fields["connection_id"] = None
                for key in ("client_id", "connection_id", "origin_client_id", "origin_connection_id", "routing_connection_id"):
                    expected_metadata.pop(key, None)
                receipt = await getattr(uow.agents, f"get_task_{kind.lower()}_admission_by_execution")(row.id)
                if receipt is None:
                    reject()
                expected_fingerprint = (receipt.plan_fingerprint if kind == "RETRY" else receipt.runtime_seed_fingerprint)
                expected_transcript = list(row.transcript or [])
                if kind == "FORK":
                    seed_payload = fork_runtime_seed_payload(receipt.runtime_seed_json or {})
                    if fork_runtime_seed_fingerprint(seed_payload) != expected_fingerprint:
                        reject()
                    seed = ForkRuntimeSeed(**seed_payload)
                    expected_limits = AgentExecutionLimits.model_validate(seed.limits)
                    expected_metadata = dict(seed.metadata)
                    expected_fields.update({k: getattr(seed,k) for k in ("request_id","workflow_id","causation_id","trace_id")})
                    branch_context = await uow.agents.get_task_branch_context(row.branch_id)
                    if branch_context is None or branch_context.revision != seed.branch_context_revision:
                        reject()
                    overlay = [InferenceMessage.model_validate(item).model_dump(mode="json")
                               for item in (branch_context.overlay_messages or [])]
                    transcript = [InferenceMessage.model_validate(item).model_dump(mode="json")
                                  for item in (context.branch_base_transcript or [])]
                    base = transcript[:-len(overlay)] if overlay else transcript
                    tail = transcript[-len(overlay):] if overlay else []
                    if (fork_transcript_fingerprint(base) != seed.base_transcript_fingerprint
                            or fork_overlay_fingerprint(overlay) != seed.overlay_fingerprint or tail != overlay
                            or context.branch_base_transcript is None):
                        reject()
                    expected_transcript = transcript
        if (retry_value_fingerprint(dict(context.input)) != retry_value_fingerprint(dict(row.request or {}))
                or retry_value_fingerprint(dict(context.metadata)) != retry_value_fingerprint(expected_metadata)
                or context.limits != expected_limits or context.remaining_active_budget_seconds != row.remaining_active_budget_seconds
                or row.remaining_active_budget_seconds is None
                or not math.isfinite(float(row.remaining_active_budget_seconds))
                or (context.deadline is not None and (
                    not math.isfinite(context.deadline)
                    or context.remaining_active_seconds > row.remaining_active_budget_seconds + 1e-6))
                or any(getattr(context, k) != v for k, v in expected_fields.items())
                or context.branch_base_transcript != expected_transcript
                or context.branch_runtime_seed_fingerprint != expected_fingerprint
                or context.resume_pending_tool_calls or context.iteration_deadline_monotonic is not None
                or context.usage != expected_counters.usage or context.tool_calls_used != expected_counters.tool_calls_used
                or context.retry_attempts_used != expected_counters.retry_attempts_used
                or (context.agent is not None and context.agent.name != row.agent_id)):
            reject()

    def _needs_live_task_runner_grant(self, uow, context, fresh_lease, catalog):
        # An explicit development fixture opt-in is never server authority.
        fixture = (self._allow_sqlite_fixture_runner
                   and catalog is None
                   and context.identity.auth_type == "api_key"
                   and fresh_lease["task_lease"].get("activation_kind", "ROOT") != "ROOT"
                   and uow.session.get_bind().dialect.name == "sqlite")
        return not fixture

    @staticmethod
    async def _lock_renewable_activation_grant(uow, context, catalog):
        """Capture current SQL permission epoch inside the activation UoW."""
        if catalog is None:
            return None
        if not catalog.contains_definition(context.agent_id):
            raise PermissionError("Agent capability unavailable.")
        definition = catalog.get_definition(context.agent_id)
        if not ((definition.metadata or {}).get("required_permissions") or definition.required_scopes):
            return None
        if context.identity.auth_type != "jwt":
            raise PermissionError("Current Owner identity is required.")
        from ...application.policy.chat_grant_epoch import ChatGrantEpochAuthority
        witness = await ChatGrantEpochAuthority(catalog=catalog).lock_current(
            uow=uow, user_id=context.identity.user_id,
            organization_id=context.identity.organization_id, agent_id=context.agent_id)
        return witness

    async def _require_parent_dispatch(self, uow, row, context, catalog):
        """Reprove each ancestor in the same transaction as the child's next effect."""
        proof = row.context_state.get("_uar_child_admission")
        if context._parent_dispatch is None or not isinstance(proof, Mapping):
            raise PermissionError("No live parent Tool dispatch.")
        dispatch = context._parent_dispatch
        parent, invocation = dispatch.parent, dispatch.invocation
        iteration_id, fence = dispatch.iteration_id, dispatch.fence
        if (parent.execution_id != row.parent_execution_id or parent.identity != context.identity
                or parent.cancellation_event.is_set() or iteration_id != proof["iteration_id"]
                or fence != proof["parent_fence"] or invocation.invocation_id != proof["invocation_id"]
                or invocation.tool_call_id != proof["tool_call_id"]
                or invocation.state is not CapabilityInvocationState.RUNNING):
            raise PermissionError("Parent dispatch changed.")
        parent.ensure_active()
        source, call = await self.lock_fresh_tool_dispatch(
            uow, parent, invocation, iteration_id=iteration_id, fresh_lease=fence, catalog=catalog,
        )
        if (source.revision != proof["parent_revision"] or call.status != "PENDING"
                or await uow.agents.get_tool_result(source.id, call.tool_call_id) is not None):
            raise PermissionError("Parent ToolCall is no longer pending.")
        self._require_projection_lease_now(source, fence)
        parent.ensure_active()
        if dispatch.check_binding is not None:
            dispatch.check_binding()

    async def _require_live_task_runner_grant_in_uow(self, uow, row, context, catalog):
        """Revalidate canonical personal Owner/Session and admitted Agent."""
        try:
            owner = context.identity.user_id
            if context.identity.auth_type != "jwt" or not owner:
                raise PermissionError("Current Owner identity is required.")
            if (row.agent_id != context.agent_id or row.session_id != context.session_id
                    or row.task_id != context.task_id):
                raise PermissionError("Runner grant scope changed.")
            marker = row.context_state.get("_uar_fresh_lease") or {}
            if marker.get("activation_kind") == "CHILD":
                await self._require_parent_dispatch(uow, row, context, catalog)
            expected_epoch = marker.get("grant_epoch")
            if expected_epoch is not None and catalog is None:
                raise PermissionError("Bound Task grant authority unavailable.")
            if catalog is not None:
                from ...application.personal_agents import canonical_agent_values, validate_owner_agent_configuration
                from ...application.policy.authorization import AuthorizationService
                if not catalog.contains_definition(row.agent_id):
                    raise PermissionError("Agent capability unavailable.")
                definition = catalog.get_definition(row.agent_id)
                metadata = definition.metadata or {}
                if expected_epoch is not None or metadata.get("required_permissions") or definition.required_scopes:
                    # CR-02 is the existing PostgreSQL authority. It denies
                    # unsupported scope-backed grants rather than trust cached claims.
                    from ...application.policy.chat_grant_epoch import ChatGrantEpochAuthority
                    witness = await ChatGrantEpochAuthority(catalog=catalog).lock_current(
                        uow=uow, user_id=owner, organization_id=context.identity.organization_id,
                        agent_id=row.agent_id)
                    if (witness.epoch != expected_epoch
                            or witness.organization_id != marker.get("grant_organization_id")):
                        raise PermissionError("Task admission grant scope or epoch changed.")
                elif not AuthorizationService().is_allowed(context.identity, definition):
                    raise PermissionError("Agent capability grant changed.")
            task = await uow.agents.get_owned_task_for_update(row.task_id, owner)
            session = await uow.agents.get_owned_session(row.session_id, owner, for_update=True)
            if task is None or session is None or session.status != "ACTIVE":
                raise PermissionError("Current Owner or Session unavailable.")
            if catalog is not None:
                physical = await uow.agents.lock_admitted_personal_agent(owner, row.agent_id)
                if physical is None and metadata.get("caller_owner_user_id"):
                    raise PermissionError("Admitted Agent unavailable.")
                if physical is not None and validate_owner_agent_configuration(
                        physical, owner)["canonical_digest"] != canonical_agent_values(
                        context.agent, owner)["canonical_digest"]:
                    raise PermissionError("Admitted Agent definition changed.")
                await uow.agents.require_personal_session_member(owner, row.session_id, row.agent_id)
        except Exception as exc:
            raise LeaseAuthorityConflictError("LEASE_RUNNER_GRANT_REJECTED",
                "Current Task runner grant is unavailable.") from exc

    async def require_live_task_runner_grant_in_uow(self, uow, row, context, fresh_lease, *, catalog=None):
        """Check the active claim and current grant inside the caller's locked UoW."""
        receipt = row.context_state.get("_uar_runner_seed") or {}
        claim = row.context_state.get("_uar_runner_claim")
        if (row.id != context.execution_id or row.task_id != context.task_id
                or row.agent_id != context.agent_id or row.session_id != context.session_id
                or claim != {"lease_generation": row.lease_generation, "execution_revision": row.revision}
                or receipt.get("principal_fingerprint") != runner_principal_fingerprint(context.agent, context.identity)):
            raise LeaseAuthorityConflictError("LEASE_RUNNER_GRANT_REJECTED", "Runner principal changed.")
        if self._needs_live_task_runner_grant(uow, context, fresh_lease, catalog):
            await self._require_live_task_runner_grant_in_uow(uow, row, context, catalog)
        self._require_projection_lease_now(row, fresh_lease)

    async def require_live_task_runner_grant(self, context, fresh_lease, *, catalog=None):
        """Reprove the active grant at an execution boundary, not a dispatch transaction."""
        async with self.uow_factory() as uow:
            row = await self._lock_projection_lease_in_uow(uow, context.execution_id, fresh_lease)
            await self.require_live_task_runner_grant_in_uow(uow, row, context, fresh_lease, catalog=catalog)
            await uow.commit()

    async def require_committed_task_result_grant(self, context, lease, revision, result,
                                                  *, principal_fingerprint, catalog=None):
        """Reprove a committed result before handing it to a caller; never reacquire a lease."""
        async with self.uow_factory() as uow:
            row, _ = await uow.agents.lock_renewable_task_finish(context.execution_id, lease)
            if (row.state != "COMPLETED" or row.revision != revision
                    or row.id != context.execution_id or row.task_id != context.task_id
                    or row.agent_id != context.agent_id or row.session_id != context.session_id
                    or row.branch_id != context.branch_id or row.correlation_id != context.correlation_id
                    or row.result != result.model_dump(mode="json")
                    or "_uar_runner_claim" in row.context_state
                    or runner_principal_fingerprint(context.agent, context.identity) != principal_fingerprint):
                raise LeaseAuthorityConflictError("LEASE_RUNNER_GRANT_REJECTED",
                    "Committed Task result authority changed.")
            if await uow.agents.require_released_task_source(row) != lease:
                raise LeaseAuthorityConflictError("LEASE_RUNNER_GRANT_REJECTED",
                    "Committed Task release receipt changed.")
            if self._needs_live_task_runner_grant(
                    uow, context, lease.projection_fence(row.id), catalog):
                await self._require_live_task_runner_grant_in_uow(uow, row, context, catalog)
            await uow.commit()

    async def require_owned_task_handoff(self, context, revision, fresh_lease, *, resume_plan=None, consumed=None, catalog=None, compensation_only=False):
        """Validate an already acquired lease; never mint authority from a read."""
        async with self.uow_factory() as uow:
            row = await self._lock_projection_lease_in_uow(uow, context.execution_id, fresh_lease)
            task = await uow.agents.get_task(row.task_id)
            if (row.revision != revision or row.agent_id != context.agent_id
                    or row.session_id != context.session_id or row.correlation_id != context.correlation_id
                    or task is None or task.created_by != context.identity.user_id
                    or row.task_id != context.task_id or row.branch_id != context.branch_id
                    or any(getattr(row, k) != getattr(context, k) for k in (
                        "parent_execution_id", "retry_of_execution_id", "base_execution_id", "base_checkpoint_id"))):
                raise LeaseAuthorityConflictError("LEASE_HANDOFF_REJECTED", "Task handoff context or revision changed.")
            if row.lease_generation > 1:
                claim = await uow.agents.get_resume_claim(consumed.claim_id) if consumed is not None else None
                if (resume_plan is None or consumed is None or consumed.already_consumed
                        or consumed.renewable_lease is None
                        or consumed.renewable_lease.projection_fence(row.id) != fresh_lease
                        or claim is None or claim.state != "CONSUMED"
                        or claim.execution_id != row.id or claim.consumed_execution_revision != revision
                        or claim.resume_request_id != consumed.resume_request_id
                        or claim.checkpoint_id != row.current_checkpoint_id
                        or claim.plan_fingerprint != resume_plan.plan_fingerprint
                        or resume_plan_fingerprint(resume_plan) != claim.plan_fingerprint
                        or consumed.execution_id != row.id or consumed.checkpoint_id != claim.checkpoint_id
                        or consumed.consumed_execution_revision != revision
                        or consumed.source_execution_revision != claim.expected_execution_revision
                        or consumed.bound_client_id != row.bound_client_id
                        or consumed.bound_connection_id != row.bound_connection_id
                        or consumed.remaining_active_budget_seconds != row.remaining_active_budget_seconds
                        or consumed.remaining_active_budget_seconds != resume_plan.remaining_active_budget_seconds
                        or context.resume_revision != claim.expected_execution_revision
                        or context.resume_transcript != [item.model_dump(mode="json") for item in resume_plan.transcript_snapshot]):
                    raise LeaseAuthorityConflictError("LEASE_HANDOFF_REJECTED", "Exact consumed resume receipt required.")
            elif resume_plan is not None or consumed is not None:
                raise LeaseAuthorityConflictError("LEASE_HANDOFF_REJECTED", "Unexpected resume authority.")
            try:
                await self._require_exact_task_runner_seed_in_uow(uow, row, context, fresh_lease, resume_plan)
            except (ValueError, TypeError, KeyError) as exc:
                raise LeaseAuthorityConflictError("LEASE_HANDOFF_SEED_CHANGED", "Invalid Task runner seed.") from exc
            if not compensation_only and self._needs_live_task_runner_grant(uow, context, fresh_lease, catalog):
                await self._require_live_task_runner_grant_in_uow(uow, row, context, catalog)
            await uow.agents.consume_task_runner_claim(row, fresh_lease, revision,
                principal_fingerprint=runner_principal_fingerprint(context.agent, context.identity),
                compensation_only=compensation_only)
            await uow.commit()

    async def has_active_fresh_execution_lease(
        self, execution_id: str, *, owner_instance_id: str, lease_generation: int,
        task_projection_fence=None,
    ) -> bool:
        """Read-only current provenance/fence check; not a dispatch transaction."""
        if task_projection_fence is not None:
            try:
                async with self.uow_factory() as uow:
                    row = await self._lock_projection_lease_in_uow(uow, execution_id, task_projection_fence)
                    if (row.owner_instance_id != owner_instance_id or row.lease_generation != lease_generation):
                        return False
                    await uow.commit()
                    return True
            except LeaseAuthorityConflictError:
                return False
        row = await self.load_execution(execution_id)
        if row is not None and row.task_id is not None:
            state = row.context_state
            if not isinstance(state, Mapping) or "_uar_fresh_lease" not in state:
                return False
            async with self.uow_factory() as uow:
                active = await uow.agents.has_active_renewable_task_execution_lease(
                    execution_id, owner_instance_id=owner_instance_id,
                    lease_generation=lease_generation)
                await uow.commit()
                return active
        try:
            self._require_fresh_lease_now(row)
        except LeaseAuthorityConflictError:
            return False
        return (row.owner_instance_id == owner_instance_id
                and type(lease_generation) is int and row.lease_generation == lease_generation)

    async def update_checkpoint(
        self,
        execution_id: str,
        values: Dict[str, Any],
        *,
        recovery_fence: Mapping[str, Any] | None = None,
        fresh_lease: Mapping[str, Any] | None = None,
        publication_guard=None,
    ):
        if fresh_lease is None:
            self._reject_fresh_provenance_input(values)
        if fresh_lease is not None:
            if recovery_fence is not None or set(values) - {
                "context_state", "transcript", "inference_request", "inference_response"
            }:
                raise ValueError("Invalid fresh lease checkpoint fields or mixed fences.")
            incoming = values.get("context_state")
            if "context_state" in values and (
                not isinstance(incoming, Mapping) or "_uar_fresh_lease" in incoming
            ):
                raise ValueError("Fresh lease provenance is server-owned.")
            if isinstance(incoming, Mapping) and any(k in incoming for k in ("_uar_runner_claim", "_uar_runner_seed")):
                raise LeaseAuthorityConflictError("LEASE_HANDOFF_RESERVED", "Task runner claim is server-owned.")
        values = _normalize_json_fields(
            values, _EXECUTION_JSON_FIELDS, path="agent_executions"
        )
        async with self.uow_factory() as uow:
            locked_recovery_execution = None
            if recovery_fence is not None:
                locked_recovery_execution = (
                    await self._lock_recovery_projection_fence_in_uow(
                        uow,
                        execution_id,
                        recovery_fence,
                    )
                )
                execution = locked_recovery_execution
            elif fresh_lease is not None:
                execution = await self._lock_projection_lease_in_uow(uow, execution_id, fresh_lease)
            else:
                execution = await self._lock_ordinary_execution_in_uow(uow, execution_id)
            if execution is None:
                raise KeyError(f"Unknown agent execution: {execution_id}")

            incoming_state = values.get("context_state")
            if incoming_state is not None:
                if "continuation" in incoming_state:
                    raise ExecutionConflictError(
                        "LEGACY_CONTINUATION_READ_ONLY: "
                        "context_state['continuation'] cannot be written after R7-I."
                    )
                current_state = to_json_safe(
                    getattr(execution, "context_state", None) or {},
                    path="agent_executions.context_state",
                )
                # Historical Phase 6.9 continuation JSON remains inert data.
                # Ordinary context checkpoint updates preserve it without ever
                # treating it as runtime authority.
                values["context_state"] = {**current_state, **incoming_state}

            if recovery_fence is not None:
                self._require_recovery_projection_fence_now(
                    locked_recovery_execution,
                    recovery_fence,
                )
            if fresh_lease is not None:
                self._require_projection_lease_now(execution, fresh_lease)
            if publication_guard is not None:
                if fresh_lease is None or "task_lease" not in fresh_lease:
                    raise ValueError("Task publication requires renewable lease.")
                await publication_guard(uow, execution, "checkpoint", values)
            record = await uow.agents.update_execution(execution_id, values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            await uow.commit()
            return record

    async def commit_recovery_inference_handoff(
        self,
        execution_id: str,
        *,
        expected_revision: int,
        expected_checkpoint_id: str,
        expected_transcript: List[Dict[str, Any]],
        handoff_transcript: List[Dict[str, Any]],
        handoff_marker: Mapping[str, Any],
        recovery_fence: Mapping[str, Any],
    ) -> str:
        """Commit the F3-A -> F3-B transcript handoff exactly once.

        The tri-state decision and exact R12 lease proof share one locked UoW.
        No new schema or semantic execution revision is minted here.
        """

        expected = canonical_transcript_messages(list(expected_transcript))
        handoff = canonical_transcript_messages(list(handoff_transcript))
        marker = to_json_safe(
            dict(handoff_marker),
            path="agent_executions.context_state.r12_f3b_handoff",
        )

        async with self.uow_factory() as uow:
            execution = await self._lock_recovery_projection_fence_in_uow(
                uow,
                execution_id,
                recovery_fence,
            )
            if (
                int(execution.revision) != int(expected_revision)
                or str(execution.current_checkpoint_id or "")
                != str(expected_checkpoint_id)
            ):
                raise ExecutionConflictError(
                    "RECOVERY_INFERENCE_HANDOFF_CONFLICT: "
                    "execution revision/checkpoint differs from frozen authority."
                )

            current_transcript = canonical_transcript_messages(
                list(getattr(execution, "transcript", None) or [])
            )
            current_state = to_json_safe(
                getattr(execution, "context_state", None) or {},
                path="agent_executions.context_state",
            )
            existing_marker = current_state.get("r12_f3b_handoff")

            if existing_marker is not None:
                if (
                    existing_marker != marker
                    or current_transcript != handoff
                ):
                    raise ExecutionConflictError(
                        "RECOVERY_INFERENCE_HANDOFF_CONFLICT: "
                        "durable handoff identity/content differs from frozen authority."
                    )
                await uow.commit()
                return "REUSED"

            if current_transcript != expected:
                raise ExecutionConflictError(
                    "RECOVERY_INFERENCE_HANDOFF_CONFLICT: "
                    "durable transcript is neither frozen pre-handoff nor exact handoff."
                )

            self._require_recovery_projection_fence_now(
                execution,
                recovery_fence,
            )
            record = await uow.agents.update_execution(
                execution_id,
                {
                    "transcript": handoff,
                    "context_state": {
                        **current_state,
                        "r12_f3b_handoff": marker,
                    },
                },
            )
            if record is None:
                raise ExecutionConflictError(
                    "RECOVERY_INFERENCE_HANDOFF_CONFLICT: "
                    "AgentExecution disappeared during handoff."
                )
            await uow.commit()
            return "WRITTEN"

    async def compare_and_set_execution(
        self,
        execution_id: str,
        expected_revision: int,
        values: Dict[str, Any],
        *,
        recovery_fence: Mapping[str, Any] | None = None,
        fresh_lease: Mapping[str, Any] | None = None,
    ):
        if fresh_lease is None:
            self._reject_fresh_provenance_input(values)
        if fresh_lease is not None:
            if (recovery_fence is not None
                or values.get("state") not in {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT"}
                or set(values) - {"state", "wait_reason", "wait_expires_at",
                                  "result", "error", "completed_at",
                                  "remaining_active_budget_seconds"}
                or values.get("wait_reason") is not None
                or values.get("wait_expires_at") is not None):
                raise ValueError("Fresh lease CAS only permits terminal transitions.")
            values = {**values, "owner_instance_id": None, "lease_expires_at": None,
                      "wait_reason": None, "wait_expires_at": None}
        values = _normalize_json_fields(
            values, _EXECUTION_JSON_FIELDS, path="agent_executions"
        )
        async with self.uow_factory() as uow:
            locked_recovery_execution = None
            if recovery_fence is not None:
                locked_recovery_execution = (
                    await self._lock_recovery_projection_fence_in_uow(
                        uow,
                        execution_id,
                        recovery_fence,
                    )
                )
                if int(locked_recovery_execution.revision) != int(
                    expected_revision
                ):
                    raise ExecutionConflictError(
                        f"Stale AgentExecution revision: "
                        f"{execution_id}@{expected_revision}"
                    )
                self._require_recovery_projection_fence_now(
                    locked_recovery_execution,
                    recovery_fence,
                )
            if fresh_lease is not None:
                row = await self._lock_fresh_lease_in_uow(uow, execution_id, fresh_lease)
                self._require_fresh_lease_now(row)
            elif recovery_fence is None:
                await self._lock_ordinary_execution_in_uow(uow, execution_id)
            record = await uow.agents.compare_and_set_execution(
                execution_id,
                expected_revision,
                values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            if record is None:
                raise ExecutionConflictError(
                    f"Stale AgentExecution revision: {execution_id}@{expected_revision}"
                )
            await uow.commit()
            return record

    async def acquire_execution_lease(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        now_utc: datetime,
        lease_expires_at: datetime,
    ):
        """Acquire one unowned RUNNING execution lease without revision churn."""

        async with self.uow_factory() as uow:
            record = await uow.agents.acquire_execution_lease(
                execution_id,
                owner_instance_id=owner_instance_id,
                now_utc=now_utc,
                lease_expires_at=lease_expires_at,
            )
            if record is None:
                raise LeaseAuthorityConflictError(
                    "LEASE_ACQUIRE_REJECTED",
                    "Execution is not an unowned RUNNING lease candidate.",
                )
            await uow.commit()
            return record

    async def renew_fresh_execution_lease(
        self, execution_id: str, *, owner_instance_id: str,
        lease_generation: int, lease_seconds: float, task_projection_fence=None,
    ):
        """Renew fresh authority after acquiring the actual SQL writer lock."""
        self._validate_fresh_lease_duration(lease_seconds)
        fence = {"owner_instance_id": owner_instance_id,
                 "lease_generation": lease_generation}
        async with self.uow_factory() as uow:
            candidate = await uow.agents.get_execution(execution_id)
            if task_projection_fence is not None:
                row = await self._lock_projection_lease_in_uow(uow, execution_id, task_projection_fence)
                if row.owner_instance_id != owner_instance_id or row.lease_generation != lease_generation:
                    raise LeaseAuthorityConflictError("LEASE_FENCE_LOST", "Task heartbeat identity changed.")
            if candidate is not None and candidate.task_id is not None:
                record = await uow.agents.renew_renewable_task_execution_lease(
                    execution_id, **fence, lease_seconds=lease_seconds)
                if record is None:
                    raise LeaseAuthorityConflictError(
                        "LEASE_RENEW_REJECTED", "Task lease renewal predicate did not match.")
                await uow.commit()
                return record
            row = await self._lock_fresh_lease_in_uow(uow, execution_id, fence)
            now = _utc_now()
            if _utc_datetime(row.lease_expires_at) <= now:
                raise LeaseAuthorityConflictError(
                    "LEASE_FENCE_LOST", "Fresh execution lease expired before renewal.")
            record = await uow.agents.renew_execution_lease(
                execution_id, **fence, now_utc=now,
                new_lease_expires_at=now + timedelta(seconds=lease_seconds))
            if record is None:
                raise LeaseAuthorityConflictError(
                    "LEASE_RENEW_REJECTED", "Fresh lease renewal predicate did not match.")
            await uow.commit()
            return record

    async def renew_execution_lease(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        lease_generation: int,
        now_utc: datetime,
        new_lease_expires_at: datetime,
    ):
        """Renew an exact active lease without changing generation/revision."""

        async with self.uow_factory() as uow:
            record = await uow.agents.renew_execution_lease(
                execution_id,
                owner_instance_id=owner_instance_id,
                lease_generation=lease_generation,
                now_utc=now_utc,
                new_lease_expires_at=new_lease_expires_at,
            )
            if record is None:
                raise LeaseAuthorityConflictError(
                    "LEASE_RENEW_REJECTED",
                    "Lease owner/generation/expiry predicate did not match.",
                )
            await uow.commit()
            return record

    async def release_execution_lease(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        lease_generation: int,
    ):
        """Release an exact lease while retaining its durable generation."""

        async with self.uow_factory() as uow:
            record = await uow.agents.release_execution_lease(
                execution_id,
                owner_instance_id=owner_instance_id,
                lease_generation=lease_generation,
            )
            if record is None:
                raise LeaseAuthorityConflictError(
                    "LEASE_RELEASE_REJECTED",
                    "Lease owner/generation predicate did not match.",
                )
            await uow.commit()
            return record

    async def has_active_execution_lease_fence(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        lease_generation: int,
        now_utc: datetime,
        expected_lease_expires_at: datetime | None = None,
        recovery_context=None,
    ) -> bool:
        """Read-only durable active-fence predicate for runtime wiring.

        R12-F3 passes the exact F2 activation expiry so owner+generation alone
        can never authorize a recovered continuation after lease movement.
        """

        async with self.uow_factory() as uow:
            kwargs = {
                "owner_instance_id": owner_instance_id,
                "lease_generation": lease_generation,
                "now_utc": now_utc,
            }
            if expected_lease_expires_at is not None:
                kwargs["expected_lease_expires_at"] = (
                    expected_lease_expires_at
                )
            active = await uow.agents.has_active_execution_lease_fence(
                execution_id,
                **kwargs,
            )
            if active:
                # B5: an R12-F2 recovered marked Task is never authorized by
                # the legacy SQL owner/generation predicate alone. Re-prove
                # its exact R12-E receipt and current renewable Task scope.
                row = await uow.agents.get_execution(execution_id)
                source = dict(getattr(row, "context_state", None) or {}).get(
                    "_uar_recovery_source"
                )
                if source is not None or (
                    recovery_context is not None
                    and "_uar_fresh_lease" in (getattr(row, "context_state", None) or {})
                ):
                    try:
                        checkpoint = await uow.agents.get_execution_checkpoint(
                            row.current_checkpoint_id
                        )
                        old = uow.agents.validated_marked_recovery_source(
                            row, checkpoint, activated=True,
                        )
                        if old is None:
                            raise LeaseAuthorityConflictError(
                                "RECOVERY_ACTIVE_LEASE_FENCE_LOST",
                                "Marked recovery source receipt unavailable.",
                            )
                        if old.grant_epoch is not None and recovery_context is None:
                            raise LeaseAuthorityConflictError(
                                "RECOVERY_GRANT_REPROOF_REQUIRED", "Recovery context required.",
                            )
                        await self._lock_recovery_grant(uow, row, old, context=recovery_context)
                        marker = row.context_state["_uar_fresh_lease"]
                        lease = RenewableTaskLease(**marker)
                        locked = await uow.agents.lock_task_projection_lease(
                            execution_id, lease.projection_fence(execution_id),
                        )
                        active = (
                            locked.owner_instance_id == owner_instance_id
                            and locked.lease_generation == lease_generation
                            and (expected_lease_expires_at is None or
                                 _utc_datetime(locked.lease_expires_at) == expected_lease_expires_at)
                            and uow.agents.validated_marked_recovery_source(
                                locked, checkpoint, activated=True,
                            ) == old
                        )
                    except (LeaseAuthorityConflictError, TypeError, ValueError, KeyError):
                        active = False
            await uow.commit()
            return active

    async def _lock_waiting_child_grants(self, uow, execution_id, owner_user_id):
        # Acquire the same live grant witnesses as recovery, before locking
        # execution rows. The repository rechecks the exact set under lock.
        leases = {}
        current = execution_id
        while current not in leases:
            row = await uow.agents.get_execution(current)
            if row is None:
                raise ExecutionConflictError("Delegated execution missing.")
            lease = uow.agents._require_task_lease_identity(row)
            await self._lock_recovery_grant(uow, row, lease, principal=owner_user_id)
            leases[current] = lease
            if lease.activation_kind != "CHILD":
                return leases
            current = row.parent_execution_id
        raise ExecutionConflictError("Delegation cycle.")

    async def reconcile_waiting_child_terminal(
        self, *, execution_id, invocation_id, expected_invocation_revision,
        expected_attempt_id, owner_user_id, client_id, session_id,
        capability_runtime, target_connection_id, bound_socket, connected_at, timeout,
    ):
        """Query the originating Desktop outside SQL, then reprove the whole waiting chain."""
        from ..capability.runtime import CapabilityRuntime
        from ..capability.contracts.reconciliation import RemoteReconciliationStatus

        if not isinstance(capability_runtime, CapabilityRuntime):
            raise ExecutionConflictError("Canonical CapabilityRuntime is required.")
        registry = capability_runtime.connection_registry

        def require_connection():
            current = registry.get(target_connection_id)
            if (not current.is_usable or current.user_id != owner_user_id or current.session_id != session_id
                    or current.metadata.get("client_id") != client_id or current.connected_at != connected_at
                    or bound_socket is None or registry.get_socket(target_connection_id) is not bound_socket):
                raise ExecutionConflictError("Delegated reconciliation connection changed.")

        scope = dict(owner_user_id=owner_user_id, session_id=session_id, client_id=client_id,
                     expected_invocation_revision=expected_invocation_revision, expected_attempt_id=expected_attempt_id)
        async with self.uow_factory() as uow:
            leases = await self._lock_waiting_child_grants(uow, execution_id, owner_user_id)
            before, chain = await uow.agents.lock_waiting_child_chain(
                execution_id, invocation_id, expected_leases=leases, **scope,
            )
            if before.connection_id == target_connection_id:
                raise ExecutionConflictError("Reconciliation requires a new connection.")
            await uow.commit()
        require_connection()
        terminal = await capability_runtime.probe_remote_invocation(invocation_id, target_connection_id, timeout=timeout)
        if terminal.status is not RemoteReconciliationStatus.TERMINAL or terminal.ledger_state != "TERMINAL":
            return False
        async with self.uow_factory() as uow:
            leases = await self._lock_waiting_child_grants(uow, execution_id, owner_user_id)
            require_connection()
            uow.agents._stage_child_terminal_proof(execution_id, invocation_id, terminal, leases)
            await uow.agents.cas_waiting_child_terminal(
                execution_id, invocation_id, expected_leases=leases, prior_chain=chain, terminal=terminal, **scope,
            )
            require_connection()
            await uow.commit()
            return True

    async def list_client_ready_marked_r6_orphan_observations(
        self, *, owner_user_id: str, client_id: str, limit: int = 16,
        after_execution_id: str | None = None,
        after_invocation_id: str | None = None, child_session_id: str | None = None,
        task_id: str | None = None,
    ) -> list[dict]:
        """Read one bounded set of read-only R12-E orphan or delegated Tool reconciliation hints."""
        async with self.uow_factory() as uow:
            items = await uow.agents.list_client_ready_marked_r6_orphan_observations(
                owner_user_id=owner_user_id, client_id=client_id, limit=limit,
                after_execution_id=after_execution_id,
                after_invocation_id=after_invocation_id, child_session_id=child_session_id, task_id=task_id,
            )
            await uow.commit()
            return items

    async def list_waiting_recovery_r6_orphan_observations(
        self, *, limit: int = 16, after_execution_id: str | None = None,
        after_invocation_id: str | None = None,
    ) -> list[dict]:
        """Read-only startup observations; no R6 ownership is granted."""
        async with self.uow_factory() as uow:
            rows = await uow.agents.list_waiting_recovery_r6_orphan_observations(
                limit=limit, after_execution_id=after_execution_id,
                after_invocation_id=after_invocation_id,
            )
            await uow.commit()
            return rows

    async def list_expired_execution_leases(
        self,
        *,
        cutoff_utc: datetime,
        limit: int,
        after_expiry: Optional[datetime] = None,
        after_execution_id: Optional[str] = None,
    ):
        """Read one bounded page of expired owned RUNNING lease snapshots."""

        async with self.uow_factory() as uow:
            observations = await uow.agents.list_expired_execution_leases(
                cutoff_utc=cutoff_utc,
                limit=limit,
                after_expiry=after_expiry,
                after_execution_id=after_execution_id,
            )
            await uow.commit()
            return observations

    async def commit_recovery_waiting_checkpoint(
        self,
        execution_id: str,
        *,
        observed_owner_instance_id: str,
        observed_lease_generation: int,
        observed_lease_expires_at: datetime,
        takeover_now_utc: datetime,
        observed_revision: int | None = None,
    ):
        """Publish one legacy taskless stale execution as WAITING(RECOVERY)."""

        if (
            not isinstance(takeover_now_utc, datetime)
            or takeover_now_utc.tzinfo is None
            or takeover_now_utc.utcoffset() != timedelta(0)
        ):
            raise ValueError(
                "takeover_now_utc must be a timezone-aware UTC datetime"
            )
        if (
            not isinstance(observed_lease_expires_at, datetime)
            or observed_lease_expires_at.tzinfo is None
            or observed_lease_expires_at.utcoffset() != timedelta(0)
        ):
            raise ValueError(
                "observed_lease_expires_at must be a timezone-aware UTC datetime"
            )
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
        if observed_revision is not None and (
            isinstance(observed_revision, bool)
            or not isinstance(observed_revision, int)
            or observed_revision < 0
        ):
            raise ValueError("observed_revision must be a non-negative integer")

        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(execution_id)
            if execution is None:
                raise LeaseAuthorityConflictError(
                    "RECOVERY_TAKEOVER_REJECTED",
                    f"Unknown AgentExecution: {execution_id}",
                )
            if execution.task_id is not None:
                raise ExecutionConflictError(
                    "Task-scoped R12-E recovery requires TaskBudgetService."
                )
            self._reject_unfenced_fresh_row(execution)

            current_state = str(execution.state)
            current_revision = int(execution.revision)

            # Uncertain-commit replay: prove the exact already-committed winner
            # and return it without a second mutation.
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
                    raise LeaseAuthorityConflictError(
                        "RECOVERY_REPLAY_MISMATCH",
                        "WAITING(RECOVERY) does not point at the deterministic checkpoint.",
                    )
                payload = recovery_receipt_payload(
                    execution_id=execution_id,
                    source_revision=source_revision,
                    target_revision=target_revision,
                    checkpoint_id=checkpoint_id,
                    observed_owner_instance_id=observed_owner_instance_id,
                    observed_lease_generation=observed_lease_generation,
                    observed_lease_expires_at=observed_lease_expires_at,
                    takeover_now_utc=takeover_now_utc,
                )
                fingerprint = recovery_safe_point_fingerprint(payload)
                checkpoint = await uow.agents.get_execution_checkpoint(
                    checkpoint_id
                )
                if (
                    checkpoint is None
                    or int(checkpoint.execution_revision) != target_revision
                    or checkpoint.execution_id != execution_id
                    or checkpoint.wait_reason != "RECOVERY"
                    or dict(checkpoint.metadata_json or {}).get(
                        "r12_recovery_fingerprint"
                    )
                    != fingerprint
                ):
                    raise LeaseAuthorityConflictError(
                        "RECOVERY_REPLAY_MISMATCH",
                        "Committed recovery checkpoint does not match the frozen receipt.",
                    )
                await uow.commit()
                return execution

            durable_expiry = _utc_datetime(execution.lease_expires_at)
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
                raise LeaseAuthorityConflictError(
                    "RECOVERY_TAKEOVER_REJECTED",
                    "Execution no longer matches the exact expired lease receipt.",
                )

            source_revision = current_revision
            target_revision = source_revision + 1
            checkpoint_id = f"{execution_id}:checkpoint:{target_revision}"
            payload = recovery_receipt_payload(
                execution_id=execution_id,
                source_revision=source_revision,
                target_revision=target_revision,
                checkpoint_id=checkpoint_id,
                observed_owner_instance_id=observed_owner_instance_id,
                observed_lease_generation=observed_lease_generation,
                observed_lease_expires_at=observed_lease_expires_at,
                takeover_now_utc=takeover_now_utc,
            )
            fingerprint = recovery_safe_point_fingerprint(payload)

            try:
                safe_point = await reconstruct_r7c_safe_point_in_uow(
                    uow,
                    execution,
                    require_pending_invocation_authority=True,
                )
            except SafePointReconstructionError as exc:
                raise ExecutionConflictError(str(exc)) from exc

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
                "origin_connection_id": execution.bound_connection_id,
                "transcript_snapshot": list(
                    safe_point.transcript_snapshot
                ),
                "metadata_json": {
                    "r12_recovery_fingerprint": fingerprint,
                    "r12_recovery_receipt": payload,
                    "r12_recovery_iteration_id": safe_point.iteration_id,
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
            except IntegrityError as exc:
                # A competing recoverer can stage the same deterministic
                # checkpoint before our final execution CAS.  Roll back every
                # local staged write, then re-read and accept only the exact
                # durable winner for this frozen receipt.
                await uow.rollback()
                replay = await uow.agents.get_execution(execution_id)
                if (
                    replay is not None
                    and str(replay.state) == "WAITING"
                    and str(replay.wait_reason) == "RECOVERY"
                    and int(replay.revision) == target_revision
                    and replay.owner_instance_id is None
                    and replay.lease_expires_at is None
                    and int(replay.lease_generation)
                    == observed_lease_generation + 1
                    and replay.current_checkpoint_id == checkpoint_id
                ):
                    replay_checkpoint = (
                        await uow.agents.get_execution_checkpoint(
                            checkpoint_id
                        )
                    )
                    if (
                        replay_checkpoint is not None
                        and replay_checkpoint.execution_id == execution_id
                        and int(replay_checkpoint.execution_revision)
                        == target_revision
                        and replay_checkpoint.wait_reason == "RECOVERY"
                        and dict(
                            replay_checkpoint.metadata_json or {}
                        ).get("r12_recovery_fingerprint")
                        == fingerprint
                    ):
                        await uow.commit()
                        return replay
                raise LeaseAuthorityConflictError(
                    "RECOVERY_TAKEOVER_REJECTED",
                    "Competing recovery changed the deterministic recovery "
                    "safe point before final fenced CAS.",
                ) from exc
            except WaitingCheckpointConflictError as exc:
                raise ExecutionConflictError(str(exc)) from exc

            record = (
                await uow.agents.compare_and_set_recovery_waiting_execution(
                    execution_id,
                    source_revision,
                    observed_owner_instance_id=observed_owner_instance_id,
                    observed_lease_generation=observed_lease_generation,
                    observed_lease_expires_at=observed_lease_expires_at,
                    takeover_now_utc=takeover_now_utc,
                    values=staged_values,
                )
            )
            if record is None:
                await uow.rollback()
                raise LeaseAuthorityConflictError(
                    "RECOVERY_TAKEOVER_REJECTED",
                    "Recovery receipt lost its final fenced CAS.",
                )
            if (
                record.current_checkpoint_id != checkpoint_id
                or int(record.revision) != target_revision
                or int(record.lease_generation)
                != observed_lease_generation + 1
            ):
                await uow.rollback()
                raise ExecutionConflictError(
                    "Recovery CAS did not publish the complete safe point."
                )
            await uow.commit()
            return record

    async def fail_expired_execution_unrecoverable(
        self,
        execution_id: str,
        *,
        source_revision: int,
        observed_owner_instance_id: str,
        observed_lease_generation: int,
        observed_lease_expires_at: datetime,
        takeover_now_utc: datetime,
        reason_code: str,
    ):
        """Terminalize one exact non-task stale owner as FAILED."""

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

        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(execution_id)
            if execution is None:
                raise LeaseAuthorityConflictError(
                    "RECOVERY_TERMINAL_REJECTED",
                    f"Unknown AgentExecution: {execution_id}",
                )
            if execution.task_id is not None:
                raise ExecutionConflictError(
                    "Task-scoped H1-A failure requires TaskBudgetService."
                )

            expected_error = (
                "R12_STALE_RECOVERY_UNRECOVERABLE:"
                f"{reason_code}"
            )
            expected_receipt = {
                "execution_id": str(execution_id),
                "source_revision": int(source_revision),
                "target_revision": int(source_revision + 1),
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
            }
            current_context_state = dict(execution.context_state or {})
            current_revision = int(execution.revision)
            if (
                str(execution.state) == "FAILED"
                and current_revision == source_revision + 1
                and str(execution.error or "") == expected_error
                and execution.owner_instance_id is None
                and execution.lease_expires_at is None
                and int(execution.lease_generation)
                == observed_lease_generation + 1
                and current_context_state.get(
                    _H1A_TERMINAL_RECEIPT_CONTEXT_KEY
                )
                == expected_receipt
            ):
                await uow.commit()
                return execution

            durable_expiry = _utc_datetime(execution.lease_expires_at)
            if (
                str(execution.state) != "RUNNING"
                or current_revision != source_revision
                or execution.owner_instance_id
                != observed_owner_instance_id
                or int(execution.lease_generation)
                != observed_lease_generation
                or durable_expiry != observed_lease_expires_at
                or durable_expiry is None
                or durable_expiry > takeover_now_utc
            ):
                raise LeaseAuthorityConflictError(
                    "RECOVERY_TERMINAL_REJECTED",
                    "Execution no longer matches the exact expired lease receipt.",
                )

            terminal_context_state = dict(current_context_state)
            existing_terminal_receipt = terminal_context_state.get(
                _H1A_TERMINAL_RECEIPT_CONTEXT_KEY
            )
            if (
                existing_terminal_receipt is not None
                and existing_terminal_receipt != expected_receipt
            ):
                raise ExecutionConflictError(
                    "Existing H1-A terminal receipt conflicts with the "
                    "exact stale owner receipt."
                )
            terminal_context_state[
                _H1A_TERMINAL_RECEIPT_CONTEXT_KEY
            ] = expected_receipt

            record = (
                await uow.agents.compare_and_set_expired_execution_terminal(
                    execution_id,
                    source_revision,
                    observed_owner_instance_id=observed_owner_instance_id,
                    observed_lease_generation=observed_lease_generation,
                    observed_lease_expires_at=observed_lease_expires_at,
                    takeover_now_utc=takeover_now_utc,
                    reason_code=reason_code,
                    terminal_context_state=terminal_context_state,
                )
            )
            if record is None:
                await uow.rollback()
                raise LeaseAuthorityConflictError(
                    "RECOVERY_TERMINAL_REJECTED",
                    "Exact stale FAILED CAS lost its durable race.",
                )
            await uow.commit()
            return record


    async def commit_waiting_checkpoint(
        self,
        execution_id: str,
        expected_revision: int,
        values: Dict[str, Any],
        *,
        checkpoint_values: Dict[str, Any],
        pending_invocations: List[Dict[str, Any]],
        fresh_lease: Mapping[str, Any] | None = None,
    ):
        """Atomically persist one non-task normalized WAITING safe point."""
        self._reject_fresh_provenance_input(values)
        if fresh_lease is not None:
            allowed = {"state", "wait_reason", "wait_expires_at", "result", "error",
                       "completed_at", "remaining_active_budget_seconds"}
            if set(values) - allowed or values.get("state") != "WAITING":
                raise ValueError("Fresh WAITING transition has invalid fields.")
            if values.get("completed_at") is not None:
                raise ValueError("Fresh WAITING cannot be completed.")
        values = _normalize_json_fields(
            values, _EXECUTION_JSON_FIELDS, path="agent_executions"
        )
        target_revision = expected_revision + 1
        checkpoint_id = str(checkpoint_values["checkpoint_id"])

        async with self.uow_factory() as uow:
            if fresh_lease is not None:
                execution = await uow.agents.lock_execution_mutation(execution_id)
                if execution is not None and execution.revision == target_revision:
                    state = execution.context_state
                    if (set(fresh_lease) != {"owner_instance_id", "lease_generation"}
                            or type(fresh_lease.get("lease_generation")) is not int
                            or not isinstance(state, Mapping)
                            or state.get("_uar_fresh_lease") != dict(fresh_lease)
                            or execution.lease_generation != fresh_lease["lease_generation"]
                            or execution.state != "WAITING"
                            or execution.task_id is not None
                            or execution.owner_instance_id is not None
                            or execution.lease_expires_at is not None):
                        raise LeaseAuthorityConflictError("LEASE_FENCE_LOST", "Not the committed fresh WAITING owner.")
                    for key, value in values.items():
                        actual = getattr(execution, key)
                        if key == "wait_expires_at":
                            actual, value = _utc_datetime(actual), _utc_datetime(value)
                        if actual != value:
                            raise ExecutionConflictError("Fresh WAITING replay transition differs.")
                else:
                    execution = await self._lock_fresh_lease_in_uow(uow, execution_id, fresh_lease)
            else:
                execution = await self._lock_ordinary_execution_in_uow(uow, execution_id)
            if execution is None:
                raise ExecutionConflictError(
                    f"Unknown AgentExecution: {execution_id}"
                )

            if execution.revision == target_revision:
                try:
                    await verify_committed_waiting_checkpoint(
                        uow,
                        execution=execution,
                        source_revision=expected_revision,
                        checkpoint_values=checkpoint_values,
                        pending_invocations=pending_invocations,
                    )
                except WaitingCheckpointConflictError as exc:
                    raise ExecutionConflictError(str(exc)) from exc
                await uow.commit()
                return execution

            if (
                execution.revision != expected_revision
                or str(execution.state) != "RUNNING"
            ):
                raise ExecutionConflictError(
                    f"Stale AgentExecution revision/state: "
                    f"{execution_id}@{expected_revision}"
                )

            try:
                transition_values = await stage_waiting_checkpoint(
                    uow,
                    execution=execution,
                    source_revision=expected_revision,
                    transition_values=values,
                    checkpoint_values=checkpoint_values,
                    pending_invocations=pending_invocations, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            except WaitingCheckpointConflictError as exc:
                raise ExecutionConflictError(str(exc)) from exc

            if fresh_lease is not None:
                self._require_fresh_lease_now(execution)
                transition_values = {**transition_values, "owner_instance_id": None,
                                     "lease_expires_at": None}
            record = await uow.agents.compare_and_set_execution(
                execution_id,
                expected_revision,
                transition_values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            if record is None:
                await uow.rollback()
                raise ExecutionConflictError(
                    f"Stale AgentExecution revision: "
                    f"{execution_id}@{expected_revision}"
                )
            if record.current_checkpoint_id != checkpoint_id:
                await uow.rollback()
                raise ExecutionConflictError(
                    "WAITING CAS did not retain normalized checkpoint pointer."
                )
            await uow.commit()
            return record

    async def save_iteration(
        self,
        values: Dict[str, Any],
        *,
        recovery_fence: Mapping[str, Any] | None = None,
        fresh_lease: Mapping[str, Any] | None = None,
    ):
        values = _normalize_json_fields(
            values, _ITERATION_JSON_FIELDS, path="agent_iterations"
        )
        async with self.uow_factory() as uow:
            if fresh_lease is not None and recovery_fence is not None:
                raise ValueError("Mixed execution lease fences.")
            locked_recovery_execution = None
            if recovery_fence is not None:
                execution_id = str(values.get("execution_id") or "")
                if not execution_id:
                    raise ExecutionConflictError(
                        "RECOVERY_ACTIVE_LEASE_FENCE_LOST: "
                        "iteration write lacks execution identity."
                    )
                locked_recovery_execution = (
                    await self._lock_recovery_projection_fence_in_uow(
                        uow,
                        execution_id,
                        recovery_fence,
                    )
                )
                self._require_recovery_projection_fence_now(
                    locked_recovery_execution,
                    recovery_fence,
                )
            elif fresh_lease is not None:
                await self._lock_projection_lease_in_uow(uow, str(values["execution_id"]), fresh_lease)
            else:
                await self._lock_ordinary_execution_in_uow(uow, str(values["execution_id"]))
            record = await uow.agents.save_iteration(values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            await uow.commit()
            return record

    async def update_iteration(
        self,
        iteration_id: str,
        values: Dict[str, Any],
        *,
        recovery_fence: Mapping[str, Any] | None = None,
        fresh_lease: Mapping[str, Any] | None = None,
    ):
        values = _normalize_json_fields(
            values, _ITERATION_JSON_FIELDS, path="agent_iterations"
        )
        async with self.uow_factory() as uow:
            if fresh_lease is not None and recovery_fence is not None:
                raise ValueError("Mixed execution lease fences.")
            reader = getattr(uow.agents, "get_iteration", None)
            existing = await reader(iteration_id) if callable(reader) else None
            if existing is not None:
                execution_id = existing.execution_id
                if any(k in values and values[k] != getattr(existing, k)
                       for k in ("id", "execution_id", "iteration")):
                    raise LeaseAuthorityConflictError(
                        "ITERATION_IDENTITY_CONFLICT", "Iteration identity is immutable.")
            elif fresh_lease is not None:
                raise LeaseAuthorityConflictError(
                    "ITERATION_NOT_FOUND", "Fresh iteration does not exist.")
            else:
                execution_id = str(values.get("execution_id") or "")
            locked_recovery_execution = None
            if recovery_fence is not None:
                if not execution_id:
                    raise ExecutionConflictError(
                        "RECOVERY_ACTIVE_LEASE_FENCE_LOST: "
                        "iteration update lacks execution identity."
                    )
                locked_recovery_execution = (
                    await self._lock_recovery_projection_fence_in_uow(
                        uow,
                        execution_id,
                        recovery_fence,
                    )
                )
                self._require_recovery_projection_fence_now(
                    locked_recovery_execution,
                    recovery_fence,
                )
            elif fresh_lease is not None:
                await self._lock_projection_lease_in_uow(uow, execution_id, fresh_lease)
            elif execution_id:
                await self._lock_ordinary_execution_in_uow(uow, execution_id)
            record = await uow.agents.update_iteration(iteration_id, values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            await uow.commit()
            return record

    @staticmethod
    def _validate_existing_tool_call_identity(existing, values) -> None:
        expected = {
            "execution_id": existing.execution_id,
            "iteration_id": existing.iteration_id,
            "invocation_id": existing.invocation_id,
            "tool_call_id": existing.tool_call_id,
            "capability_id": existing.capability_id,
        }
        for key, durable in expected.items():
            supplied = values.get(key)
            if supplied != durable:
                raise ExecutionConflictError(
                    f"Conflicting durable tool-call {key}: "
                    f"{supplied!r} != {durable!r}."
                )
        if dict(values.get("arguments") or {}) != dict(existing.arguments or {}):
            raise ExecutionConflictError(
                "Conflicting durable tool-call arguments for reused tool_call_id."
            )

    async def require_fresh_tool_dispatch(
        self,
        context: AgentExecutionContext,
        invocation: CapabilityInvocation,
        *,
        iteration_id: str,
        fresh_lease: Mapping[str, Any],
        catalog=None,
    ) -> None:
        """Recheck the current lease, saved ToolCall and any Task quota receipt."""
        async with self.uow_factory() as uow:
            await self.lock_fresh_tool_dispatch(
                uow, context, invocation, iteration_id=iteration_id, fresh_lease=fresh_lease, catalog=catalog,
            )
            await uow.commit()

    async def lock_fresh_tool_dispatch(self, uow, context, invocation, *, iteration_id, fresh_lease, catalog):
        """Keep runner and quota rows locked through the caller's admission transaction."""
        execution_id = context.execution_id
        owner_user_id = context.identity.user_id
        if (not owner_user_id or invocation.execution_id != execution_id
                or invocation.owner_user_id != owner_user_id):
            raise ExecutionConflictError("Tool invocation changed execution scope.")
        execution = await self._lock_projection_lease_in_uow(uow, execution_id, fresh_lease)
        if (invocation.session_id != execution.session_id or context.session_id != execution.session_id
                or context.task_id != execution.task_id or context.branch_id != execution.branch_id):
            raise ExecutionConflictError("Tool invocation changed session or Task scope.")
        call = await uow.agents.get_tool_call(execution_id, invocation.tool_call_id)
        if call is None:
            raise ExecutionConflictError("Tool dispatch requires its saved ToolCall.")
        self._validate_existing_tool_call_identity(call, {
            "execution_id": invocation.execution_id,
            "iteration_id": iteration_id,
            "invocation_id": invocation.invocation_id,
            "tool_call_id": invocation.tool_call_id,
            "capability_id": invocation.capability_id,
            "arguments": invocation.arguments,
        })
        expected_request = capability_request_fingerprint(
            capability_id=call.capability_id, capability_version=invocation.capability_version,
            arguments=call.arguments, target=invocation.target,
        )
        if expected_request != invocation.request_fingerprint:
            raise ExecutionConflictError("Tool invocation differs from its saved arguments.")
        if execution.task_id is not None:
            await self.require_live_task_runner_grant_in_uow(
                uow, execution, context, fresh_lease, catalog=catalog,
            )
            kind = TaskBudgetReservationKind.TOOL_CALL
            receipt = await uow.agents.get_task_budget_reservation(
                execution.task_id, kind.value, call.tool_call_id,
                expected_incarnation_generation=fresh_lease["task_lease"]["task_budget_incarnation_generation"],
            )
            expected_charge = task_budget_reservation_fingerprint(kind, call.tool_call_id, {
                "execution_id": execution.id, "tool_call_id": call.tool_call_id,
                "capability_id": call.capability_id, "arguments": call.arguments,
            })
            if receipt is None or receipt.payload_fingerprint != expected_charge:
                raise ExecutionConflictError("Tool dispatch requires its saved Task quota receipt.")
        self._require_projection_lease_now(execution, fresh_lease)
        return execution, call

    async def save_tool_call(self, values: Dict[str, Any], *, fresh_lease: Mapping[str, Any] | None = None):
        values = _normalize_json_fields(
            values, _TOOL_CALL_JSON_FIELDS, path="agent_tool_calls"
        )
        async with self.uow_factory() as uow:
            if fresh_lease is not None:
                execution = await self._lock_projection_lease_in_uow(uow, str(values["execution_id"]), fresh_lease)
                await self._validate_tool_parent(uow, values, required=True)
            else:
                execution = await self._lock_ordinary_execution_in_uow(uow, str(values["execution_id"]))
                await self._validate_tool_parent(uow, values)
            existing = await uow.agents.get_tool_call(
                values["execution_id"], values["tool_call_id"]
            )
            if existing is not None:
                self._validate_existing_tool_call_identity(existing, values)
                record = existing
            else:
                repository = getattr(uow, "capability_invocations", None)
                if repository is None:
                    repository = CapabilityInvocationRepository(uow.session)
                invocation_id = str(values["invocation_id"])
                collision = (
                    await repository.lock_invocation_gc_serialization_fence(
                        invocation_id
                    )
                )
                if collision is not None:
                    raise ExecutionConflictError(
                        "Fresh AgentToolCall invocation_id is already bound "
                        "to an existing CapabilityInvocation."
                    )
                if fresh_lease is not None:
                    self._require_projection_lease_now(execution, fresh_lease)
                record = await uow.agents.save_tool_call(values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            await uow.commit()
            return record

    @staticmethod
    async def _validate_tool_parent(uow, values, *, required=False):
        reader = getattr(uow.agents, "get_iteration", None)
        iteration = await reader(values["iteration_id"]) if callable(reader) else None
        if (iteration is None and required) or (
            iteration is not None and iteration.execution_id != values["execution_id"]
        ):
            raise ExecutionConflictError("Tool projection iteration does not belong to execution.")

    async def update_tool_call(self, tool_call_id: str, values: Dict[str, Any], *,
                               fresh_lease: Mapping[str, Any] | None = None):
        values = _normalize_json_fields(
            values, _TOOL_CALL_JSON_FIELDS, path="agent_tool_calls"
        )
        async with self.uow_factory() as uow:
            existing = await uow.agents.get_tool_call_by_id(tool_call_id)
            if existing is None:
                if fresh_lease is not None:
                    raise ExecutionConflictError("Fresh ToolCall does not exist.")
                return None
            if fresh_lease is not None:
                await self._lock_projection_lease_in_uow(uow, existing.execution_id, fresh_lease)
            else:
                await self._lock_ordinary_execution_in_uow(uow, existing.execution_id)
            immutable = ("id", "execution_id", "iteration_id", "invocation_id", "tool_call_id",
                         "capability_id", "arguments")
            if any(key in values and values[key] != getattr(existing, key) for key in immutable):
                raise ExecutionConflictError("ToolCall identity is immutable.")
            record = await uow.agents.update_tool_call(tool_call_id, values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            await uow.commit()
            return record

    @staticmethod
    def _validate_existing_tool_result_identity(existing, values) -> None:
        expected = {
            "execution_id": existing.execution_id,
            "iteration_id": existing.iteration_id,
            "invocation_id": existing.invocation_id,
            "tool_call_id": existing.tool_call_id,
            "capability_id": existing.capability_id,
        }
        for key, durable in expected.items():
            supplied = values.get(key)
            if supplied != durable:
                raise ExecutionConflictError(
                    f"Conflicting durable tool-result {key}: "
                    f"{supplied!r} != {durable!r}."
                )

    @staticmethod
    def _validate_committed_tool_result_content(existing, values) -> None:
        comparable = {
            "success": existing.success,
            "output": existing.output,
            "error_code": existing.error_code,
            "error_message": existing.error_message,
            "retryable": existing.retryable,
        }
        for key, durable in comparable.items():
            supplied = values.get(key)
            if supplied != durable:
                raise ExecutionConflictError(
                    f"Conflicting COMMITTED tool-result {key}: "
                    f"{supplied!r} != {durable!r}."
                )

    @staticmethod
    def _validate_tool_result_invocation_identity(values, invocation) -> None:
        expected = {
            "invocation_id": invocation.invocation_id,
            "capability_id": invocation.capability_id,
            "execution_id": invocation.execution_id,
            "tool_call_id": invocation.tool_call_id,
        }
        for key, authoritative in expected.items():
            supplied = values.get(key)
            if authoritative is not None and supplied != authoritative:
                raise ExecutionConflictError(
                    f"Tool-result {key} does not match CapabilityInvocation authority."
                )

    _terminal_projection_from_invocation = staticmethod(terminal_tool_projection)

    @staticmethod
    def _require_recovery_projection_fence_now(
        execution,
        recovery_fence: Mapping[str, Any],
    ) -> None:
        """Prove the locked R12 fence is still live at this wall-clock instant."""

        owner = str(
            recovery_fence.get("owner_instance_id") or ""
        ).strip()
        try:
            generation = int(recovery_fence["lease_generation"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ExecutionConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST: "
                "invalid recovery lease generation."
            ) from exc
        expected_expiry = _utc_datetime(
            recovery_fence.get("lease_expires_at")
        )
        if not owner or generation <= 0 or expected_expiry is None:
            raise ExecutionConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST: "
                "incomplete recovery projection fence."
            )

        durable_expiry = _utc_datetime(
            getattr(execution, "lease_expires_at", None)
            if execution is not None
            else None
        )
        if (
            execution is None
            or str(execution.state) != "RUNNING"
            or str(execution.owner_instance_id or "") != owner
            or int(execution.lease_generation) != generation
            or durable_expiry != expected_expiry
            or durable_expiry is None
            or durable_expiry <= _utc_now()
        ):
            raise ExecutionConflictError(
                "RECOVERY_ACTIVE_LEASE_FENCE_LOST: "
                "projection transaction lost exact R12 authority."
            )

    async def _lock_recovery_projection_fence_in_uow(
        self,
        uow,
        execution_id: str,
        recovery_fence: Mapping[str, Any],
    ):
        """Lock and prove exact R12 authority in the projection transaction."""

        # Take CR-02 User/Member locks before execution locks, as in activation.
        execution = await uow.agents.get_execution(execution_id)
        state = dict(getattr(execution, "context_state", None) or {})
        if "_uar_recovery_source" in state:
            checkpoint = await uow.agents.get_execution_checkpoint(
                execution.current_checkpoint_id,
            )
            source = uow.agents.validated_marked_recovery_source(
                execution, checkpoint, activated=True,
            )
            if source is None:
                raise ExecutionConflictError(
                    "RECOVERY_ACTIVE_LEASE_FENCE_LOST: marked source not proven."
                )
            await self._lock_recovery_grant(uow, execution, source)
            marker = state["_uar_fresh_lease"]
            fresh = RenewableTaskLease(**marker).projection_fence(execution_id)
            execution = await self._lock_projection_lease_in_uow(
                uow, execution_id, fresh,
            )
            if uow.agents.validated_marked_recovery_source(
                execution, checkpoint, activated=True,
            ) != source:
                raise ExecutionConflictError("RECOVERY_ACTIVE_LEASE_FENCE_LOST: recovery source changed.")
        else:
            execution = await uow.agents.get_execution_for_update(execution_id, refresh=True)
            self._reject_unfenced_fresh_row(execution)
        self._require_recovery_projection_fence_now(
            execution, recovery_fence,
        )
        return execution

    async def _prove_orphan_source(self, uow, execution_id, invocation_id):
        """Reacquire the grant before Task locks. No grant survives network IO."""
        row = await uow.agents.get_execution(execution_id)
        if row is None or not row.current_checkpoint_id:
            raise LeaseAuthorityConflictError(
                "RECOVERY_SOURCE_PROVENANCE_CONFLICT", "Orphan checkpoint missing.",
            )
        checkpoint = await uow.agents.get_execution_checkpoint(row.current_checkpoint_id)
        lease = uow.agents.validated_marked_recovery_source(row, checkpoint)
        if lease is None:
            raise LeaseAuthorityConflictError(
                "RECOVERY_SOURCE_PROVENANCE_CONFLICT", "Marked recovery source required.",
            )
        if lease.grant_epoch is not None:
            witness = await self._lock_recovery_grant(uow, row, lease)
            uow.agents._stage_orphan_grant(row, invocation_id, lease, witness)
        return (row.current_checkpoint_id, checkpoint.metadata_json["r12_recovery_fingerprint"])

    async def arm_marked_recovery_r6_orphan(
        self, *, execution_id: str, invocation_id: str,
        expected_invocation_revision: int, expected_attempt_id: str,
    ) -> bool:
        """R12-E receipt-scoped orphan R6 CAS; never authorizes a terminal result."""
        async with self.uow_factory() as uow:
            await self._prove_orphan_source(uow, execution_id, invocation_id)
            result = await uow.agents.cas_marked_recovery_r6_orphan(
                execution_id, invocation_id,
                expected_invocation_revision=expected_invocation_revision,
                expected_attempt_id=expected_attempt_id,
            )
            await uow.commit()
            return result

    async def reconcile_marked_orphan_terminal(
        self, *, execution_id: str, invocation_id: str,
        expected_invocation_revision: int, expected_attempt_id: str,
        capability_runtime, target_connection_id: str,
        timeout: float = 12.0,
    ) -> bool:
        """Probe originating Desktop through R6; atomically promote result in SQL.

        Network IO happens outside the transaction. Its result is re-fenced
        against the exact R12-E receipt, attempt, invocation CAS and Task scope
        in the terminal projection transaction.
        """
        from ..capability.runtime import CapabilityRuntime
        from ..capability.contracts.reconciliation import RemoteReconciliationStatus
        if not isinstance(capability_runtime, CapabilityRuntime):
            raise ExecutionConflictError("Canonical CapabilityRuntime is required.")
        async with self.uow_factory() as uow:
            source = await self._prove_orphan_source(uow, execution_id, invocation_id)
            await uow.agents.lock_marked_orphan_recovery_scope(
                execution_id, invocation_id, allow_committed_result=True,
            )
            await uow.commit()
        probe = await capability_runtime.probe_remote_invocation(
            invocation_id, target_connection_id, timeout=timeout,
        )
        if probe.status is not RemoteReconciliationStatus.TERMINAL:
            return False
        async with self.uow_factory() as uow:
            if source != await self._prove_orphan_source(uow, execution_id, invocation_id):
                raise LeaseAuthorityConflictError(
                    "RECOVERY_SOURCE_PROVENANCE_CONFLICT", "Orphan checkpoint changed during probe.",
                )
            committed = await uow.agents.cas_marked_recovery_r6_terminal(
                execution_id, invocation_id,
                expected_invocation_revision=expected_invocation_revision,
                expected_attempt_id=expected_attempt_id, terminal=probe,
            )
            await uow.commit()
            return committed

    async def save_tool_result(
        self,
        values: Dict[str, Any],
        *,
        recovery_fence: Mapping[str, Any] | None = None,
        fresh_lease: Mapping[str, Any] | None = None,
    ):
        """Persist one projection without treating transport ambiguity as truth.

        Local/server outcomes commit immediately. A linked remote invocation is
        model-consumable only after R6 marks its outcome TERMINAL_COMMITTED.
        """
        values = _normalize_json_fields(
            values, _TOOL_RESULT_JSON_FIELDS, path="agent_tool_results"
        )
        async with self.uow_factory() as uow:
            if fresh_lease is not None and recovery_fence is not None:
                raise ValueError("Mixed execution lease fences.")
            locked_fresh = None
            locked_recovery_execution = None
            if recovery_fence is not None:
                locked_recovery_execution = (
                    await self._lock_recovery_projection_fence_in_uow(
                        uow,
                        str(values["execution_id"]),
                        recovery_fence,
                    )
                )
                if "_uar_recovery_source" in (
                    locked_recovery_execution.context_state or {}
                ):
                    current = RenewableTaskLease(
                        **locked_recovery_execution.context_state["_uar_fresh_lease"]
                    )
                    fresh_lease = current.projection_fence(
                        str(values["execution_id"])
                    )
                    locked_fresh = locked_recovery_execution
                    await self._validate_tool_parent(uow, values, required=True)
                    call = await uow.agents.get_tool_call(
                        values["execution_id"], values["tool_call_id"],
                    )
                    if call is None:
                        raise ExecutionConflictError(
                            "Recovered marked result has no durable ToolCall."
                        )
                    self._validate_existing_tool_result_identity(call, values)
            elif fresh_lease is not None:
                locked_fresh = await self._lock_projection_lease_in_uow(
                    uow, str(values["execution_id"]), fresh_lease)
                await self._validate_tool_parent(uow, values, required=True)
                call = await uow.agents.get_tool_call(values["execution_id"], values["tool_call_id"])
                if call is None:
                    raise ExecutionConflictError("Fresh result has no durable ToolCall.")
                self._validate_existing_tool_result_identity(call, values)
            else:
                await self._lock_ordinary_execution_in_uow(uow, str(values["execution_id"]))
                await self._validate_tool_parent(uow, values)
            existing = await uow.agents.get_tool_result(
                values["execution_id"], values["tool_call_id"]
            )
            invocation = None
            invocation_repo = getattr(uow, "capability_invocations", None)
            if invocation_repo is not None and values.get("invocation_id"):
                invocation = await invocation_repo.get_record(values["invocation_id"])

            if invocation_repo is None:
                # Compatibility-only stores used by older tests/adapters have
                # no R6 authority surface. Production SqlAlchemyUnitOfWork
                # always exposes capability_invocations.
                values["commit_state"] = "COMMITTED"
            elif invocation is None:
                authority = dict(values.get("extra_metadata") or {}).get(
                    "r7_commit_authority"
                )
                if authority == "AGENT_PRE_DISPATCH":
                    values["commit_state"] = "COMMITTED"
                else:
                    values["commit_state"] = "PROVISIONAL"
            else:
                self._validate_tool_result_invocation_identity(values, invocation)
                remote_state = getattr(invocation, "remote_outcome_state", None)
                if locked_fresh is not None and locked_fresh.task_id is not None:
                    if (invocation.state in TERMINAL_INVOCATION_STATES
                            and remote_state in (None, "TERMINAL_COMMITTED")):
                        values = self._terminal_projection_from_invocation(values, invocation)
                    else:
                        values["commit_state"] = "PROVISIONAL"
                elif remote_state is None:
                    values["commit_state"] = "COMMITTED"
                elif str(remote_state) == "TERMINAL_COMMITTED":
                    values = self._terminal_projection_from_invocation(
                        values, invocation
                    )
                else:
                    values["commit_state"] = "PROVISIONAL"

            if locked_fresh is not None:
                self._require_projection_lease_now(locked_fresh, fresh_lease)
            if existing is None:
                if recovery_fence is not None:
                    self._require_recovery_projection_fence_now(
                        locked_recovery_execution,
                        recovery_fence,
                    )
                record = await uow.agents.save_tool_result(values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            else:
                self._validate_existing_tool_result_identity(existing, values)
                if getattr(existing, "commit_state", "PROVISIONAL") == "COMMITTED":
                    self._validate_committed_tool_result_content(existing, values)
                    record = existing
                elif values["commit_state"] == "COMMITTED":
                    if recovery_fence is not None:
                        self._require_recovery_projection_fence_now(
                            locked_recovery_execution,
                            recovery_fence,
                        )
                    record = await uow.agents.update_tool_result(
                        values["execution_id"],
                        values["tool_call_id"],
                        values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
                else:
                    record = existing
            await uow.commit()
            return record

    async def load_tool_result(self, execution_id: str, tool_call_id: str):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_tool_result(execution_id, tool_call_id)
            await uow.commit()
            return record

    async def require_leased_resume_dispatch_receipts(
        self, context, plan, fresh_lease, *, catalog=None, selected_action=None,
    ):
        async with self.uow_factory() as uow:
            row = await self._lock_projection_lease_in_uow(uow, context.execution_id, fresh_lease)
            await self.require_live_task_runner_grant_in_uow(uow, row, context, fresh_lease, catalog=catalog)
            if (
                resume_plan_fingerprint(plan) != plan.plan_fingerprint
                or row.id != plan.execution_id
                or row.task_id != context.task_id
                or row.session_id != context.session_id
                or row.revision != plan.expected_execution_revision + 1
                or row.current_checkpoint_id != plan.checkpoint_id
                or row.bound_client_id != plan.target_client_id
                or row.bound_connection_id != plan.target_connection_id
                or row.task_id is None
            ):
                raise ExecutionConflictError("Leased resume runner claim changed.")
            matches = [
                item for item in await uow.agents.list_iterations(row.id)
                if item.iteration == plan.iteration
            ]
            ordered = tuple(plan.ordered_tool_call_ids)
            if (
                len(matches) != 1 or tuple(matches[0].tool_call_ids or ()) != ordered
                or len(set(ordered)) != len(ordered)
                or len({action.tool_call_id for action in plan.invocation_actions}) != len(plan.invocation_actions)
                or (selected_action is not None and selected_action not in plan.invocation_actions)
            ):
                raise ExecutionConflictError("Leased resume action batch changed.")
            for action in plan.invocation_actions:
                if action.action is ResumeInvocationActionKind.REUSE_COMMITTED:
                    continue
                if selected_action is not None and action != selected_action:
                    continue
                call = await uow.agents.get_tool_call(row.id, action.tool_call_id)
                invocation = await uow.capability_invocations.get_record(action.invocation_id)
                if (
                    call is None or invocation is None
                    or not (0 <= action.ordinal < len(ordered))
                    or ordered[action.ordinal] != action.tool_call_id
                    or call.iteration_id != matches[0].id
                    or call.invocation_id != action.invocation_id
                    or call.capability_id != action.capability_id
                    or invocation.execution_id != row.id
                    or invocation.tool_call_id != action.tool_call_id
                    or invocation.session_id != row.session_id
                    or invocation.owner_user_id != context.identity.user_id
                    or invocation.capability_id != action.capability_id
                    or invocation.capability_version != action.capability_version
                    or invocation.request_fingerprint != action.request_fingerprint
                    or invocation.revision != action.expected_invocation_revision
                    or invocation.state != action.expected_invocation_state.value
                    or invocation.wait_reason != "CONNECTION"
                    or invocation.idempotency != action.idempotency.value
                    or call.capability_id != invocation.capability_id
                    or invocation.remote_outcome_state != (
                        action.expected_remote_outcome_state.value
                        if action.expected_remote_outcome_state is not None else None
                    )
                    or capability_request_fingerprint(
                        capability_id=call.capability_id,
                        capability_version=invocation.capability_version,
                        arguments=call.arguments, target=coerce_capability_target(invocation.target_json),
                    ) != invocation.request_fingerprint
                ):
                    raise ExecutionConflictError("Leased resume saved R6/ToolCall identity changed.")
                kind = TaskBudgetReservationKind.TOOL_CALL
                receipt = await uow.agents.get_task_budget_reservation(
                    row.task_id, kind.value, call.tool_call_id,
                    expected_incarnation_generation=fresh_lease["task_lease"]["task_budget_incarnation_generation"])
                fingerprint = task_budget_reservation_fingerprint(kind, call.tool_call_id, {
                    "execution_id": row.id, "tool_call_id": call.tool_call_id,
                    "capability_id": call.capability_id, "arguments": call.arguments})
                if receipt is None or receipt.payload_fingerprint != fingerprint:
                    raise ExecutionConflictError("Leased resume dispatch requires its saved Task quota receipt.")
            self._require_projection_lease_now(row, fresh_lease)
            await uow.commit()

    async def load_leased_resume_tool_results(
        self, context: AgentExecutionContext, plan: ResumePlan,
        fresh_lease: Mapping[str, Any], *, catalog=None, allow_dispatch=False,
    ):
        """Read committed slots and optionally validated pending continuation slots."""
        async with self.uow_factory() as uow:
            row = await self._lock_projection_lease_in_uow(uow, context.execution_id, fresh_lease)
            await self.require_live_task_runner_grant_in_uow(uow, row, context, fresh_lease, catalog=catalog)
            if (
                (plan.has_tool_dispatch_actions and not allow_dispatch)
                or resume_plan_fingerprint(plan) != plan.plan_fingerprint
                or row.id != plan.execution_id
                or row.revision != plan.expected_execution_revision + 1
                or row.current_checkpoint_id != plan.checkpoint_id
                or row.bound_client_id != plan.target_client_id
                or row.bound_connection_id != plan.target_connection_id
            ):
                raise ExecutionConflictError("Leased resume no longer owns its committed Tool batch.")

            matches = [
                item for item in await uow.agents.list_iterations(row.id)
                if item.iteration == plan.iteration
            ]
            ordered_ids = plan.ordered_tool_call_ids
            if (
                len(matches) != 1
                or tuple(matches[0].tool_call_ids or ()) != ordered_ids
                or len(set(ordered_ids)) != len(ordered_ids)
            ):
                raise ExecutionConflictError("Leased resume Tool order differs from the saved iteration.")
            iteration = matches[0]

            actions = {action.tool_call_id: action for action in plan.invocation_actions}
            if len(actions) != len(plan.invocation_actions) or actions.keys() - set(ordered_ids):
                raise ExecutionConflictError("Leased resume actions differ from the saved Tool batch.")
            results = []
            for ordinal, tool_call_id in enumerate(ordered_ids):
                call = await uow.agents.get_tool_call(row.id, tool_call_id)
                result = await uow.agents.get_tool_result(row.id, tool_call_id)
                if call is None or call.iteration_id != iteration.id:
                    raise ExecutionConflictError("Leased resume ToolCall is missing or moved.")
                action = actions.get(tool_call_id)
                if (
                    allow_dispatch and action is not None
                    and action.action is not ResumeInvocationActionKind.REUSE_COMMITTED
                ):
                    if result is not None and result.commit_state == "COMMITTED":
                        raise ExecutionConflictError("Leased resume pending action was already committed.")
                    if action.ordinal != ordinal or action.invocation_id != call.invocation_id:
                        raise ExecutionConflictError("Leased resume pending action identity changed.")
                    results.append(None)
                    continue
                if (
                    result is None or result.commit_state != "COMMITTED"
                    or result.iteration_id != iteration.id
                    or result.invocation_id != call.invocation_id
                    or result.capability_id != call.capability_id
                ):
                    raise ExecutionConflictError("Leased resume requires a committed result for each saved ToolCall.")
                if action is not None:
                    invocation = await uow.capability_invocations.get_record(action.invocation_id)
                    if (
                        action.ordinal != ordinal or action.invocation_id != call.invocation_id
                        or action.capability_id != call.capability_id or invocation is None
                        or invocation.execution_id != row.id or invocation.tool_call_id != tool_call_id
                        or invocation.capability_id != action.capability_id
                        or invocation.owner_user_id != plan.target_user_id
                        or invocation.capability_version != action.capability_version
                        or invocation.request_fingerprint != action.request_fingerprint
                        or invocation.revision != action.expected_invocation_revision
                        or invocation.state != action.expected_invocation_state.value
                        or invocation.remote_outcome_state != RemoteOutcomeState.TERMINAL_COMMITTED.value
                    ):
                        raise ExecutionConflictError("Leased resume Tool outcome differs from the committed invocation.")
                results.append(result)
            self._require_projection_lease_now(row, fresh_lease)
            await uow.commit()
            return tuple(results)

    async def load_committed_tool_result(
        self,
        execution_id: str,
        tool_call_id: str,
        *,
        recovery_fence: Mapping[str, Any] | None = None,
        fresh_lease: Mapping[str, Any] | None = None,
    ):
        """Return only model-consumable result projections.

        A PROVISIONAL remote projection may be promoted exactly once when R6
        already carries TERMINAL_COMMITTED authority. Promotion uses the R6
        terminal output/error rather than the stale transport projection.
        """
        async with self.uow_factory() as uow:
            if fresh_lease is not None and recovery_fence is not None:
                raise ValueError("Mixed execution lease fences.")
            locked_fresh = None
            locked_recovery_execution = None
            if recovery_fence is not None:
                locked_recovery_execution = (
                    await self._lock_recovery_projection_fence_in_uow(
                        uow, execution_id, recovery_fence,
                    )
                )
                if "_uar_recovery_source" in (
                    locked_recovery_execution.context_state or {}
                ):
                    current = RenewableTaskLease(
                        **locked_recovery_execution.context_state["_uar_fresh_lease"]
                    )
                    fresh_lease = current.projection_fence(execution_id)
                    locked_fresh = locked_recovery_execution
            elif fresh_lease is not None:
                locked_fresh = await self._lock_projection_lease_in_uow(uow, execution_id, fresh_lease)
            record = await uow.agents.get_tool_result(execution_id, tool_call_id)
            if record is None:
                await uow.commit()
                return None
            if getattr(record, "commit_state", "PROVISIONAL") == "COMMITTED":
                await uow.commit()
                return record

            if fresh_lease is None and recovery_fence is None:
                await self._lock_ordinary_execution_in_uow(uow, execution_id)
                # Another writer may have promoted the result while we waited.
                record = await uow.agents.get_tool_result(execution_id, tool_call_id)
                if record is None or record.commit_state == "COMMITTED":
                    await uow.commit()
                    return record
            invocation_repo = getattr(uow, "capability_invocations", None)
            if invocation_repo is None:
                await uow.commit()
                return None
            invocation = await invocation_repo.get_record(record.invocation_id)
            if invocation is None:
                await uow.commit()
                return None
            values = {
                "id": record.id,
                "execution_id": record.execution_id,
                "iteration_id": record.iteration_id,
                "tool_call_id": record.tool_call_id,
                "invocation_id": record.invocation_id,
                "capability_id": record.capability_id,
                "success": record.success,
                "output": record.output,
                "error_code": record.error_code,
                "error_message": record.error_message,
                "retryable": record.retryable,
                "extra_metadata": dict(record.extra_metadata or {}),
                "attempt": record.attempt,
            }
            self._validate_tool_result_invocation_identity(values, invocation)
            remote_state = getattr(invocation, "remote_outcome_state", None)
            if locked_fresh is not None and locked_fresh.task_id is not None:
                terminal = (invocation.state in TERMINAL_INVOCATION_STATES
                            and remote_state in (None, "TERMINAL_COMMITTED"))
            else:
                terminal = str(remote_state) == "TERMINAL_COMMITTED"
            if not terminal:
                await uow.commit()
                return None

            values = _normalize_json_fields(
                self._terminal_projection_from_invocation(values, invocation),
                _TOOL_RESULT_JSON_FIELDS,
                path="agent_tool_results",
            )
            if recovery_fence is not None:
                self._require_recovery_projection_fence_now(
                    locked_recovery_execution,
                    recovery_fence,
                )
            if locked_fresh is not None:
                self._require_projection_lease_now(locked_fresh, fresh_lease)
            record = await uow.agents.update_tool_result(
                execution_id,
                tool_call_id,
                values, **({"fresh_lease": fresh_lease} if fresh_lease is not None else {}))
            await uow.commit()
            return record

    async def load_fork_capability_invocations(
        self,
        execution_id: str,
    ) -> tuple[Any, ...]:
        """Read all durable CapabilityInvocation rows for R8-C planning.

        This method deliberately uses the transaction-scoped repository and
        performs no reconciliation, projection promotion, or lifecycle write.
        """
        async with self.uow_factory() as uow:
            repository = getattr(uow, "capability_invocations", None)
            if repository is None:
                raise ExecutionConflictError(
                    "FORK_INVOCATION_STORE_UNAVAILABLE: "
                    "shared UoW has no capability invocation repository."
                )
            rows = await repository.list_records_for_execution(execution_id)
            await uow.commit()
            return tuple(rows)

    async def load_fork_committed_tool_result(
        self,
        execution_id: str,
        tool_call_id: str,
    ):
        """Read an already-COMMITTED tool projection without promoting it."""
        async with self.uow_factory() as uow:
            record = await uow.agents.get_tool_result(
                execution_id,
                tool_call_id,
            )
            if (
                record is None
                or getattr(record, "commit_state", "PROVISIONAL")
                != "COMMITTED"
            ):
                await uow.commit()
                return None
            await uow.commit()
            return record

    @staticmethod
    def _fork_tool_result_message(record) -> InferenceMessage:
        return InferenceMessage(
            role="tool",
            name=record.capability_id,
            tool_call_id=record.tool_call_id,
            content=(
                record.output
                if record.success
                else {
                    "error_code": record.error_code,
                    "error_message": record.error_message,
                }
            ),
            metadata={
                "success": record.success,
                "retryable": record.retryable,
            },
        )

    async def materialize_checkpoint_transcript(
        self,
        checkpoint,
    ) -> tuple[InferenceMessage, ...]:
        async with self.uow_factory() as uow:
            try:
                materialized = await materialize_checkpoint_transcript_in_uow(
                    uow,
                    checkpoint,
                )
            except CheckpointTranscriptMaterializationError:
                raise
            await uow.commit()
            return materialized

    async def load_fork_safe_checkpoint_transcript(
        self,
        execution_id: str,
        checkpoint_id: str,
    ) -> tuple[InferenceMessage, ...]:
        """Strict R8-C transcript proof with zero durable mutation.

        Unlike the R7 resume-prefix reader, this helper never silently drops a
        tool projection. Every source tool message must already be backed by a
        COMMITTED AgentToolResult and the checkpoint active batch is rebuilt in
        canonical AgentIteration.tool_call_ids order.
        """

        async with self.uow_factory() as uow:
            checkpoint = await uow.agents.get_execution_checkpoint(
                checkpoint_id
            )
            if (
                checkpoint is None
                or checkpoint.execution_id != execution_id
            ):
                raise ExecutionConflictError(
                    "FORK_CHECKPOINT_LINEAGE_CONFLICT: "
                    "normalized checkpoint does not belong to source execution."
                )
            try:
                materialized = await materialize_checkpoint_transcript_in_uow(
                    uow,
                    checkpoint,
                )
            except CheckpointTranscriptMaterializationError as exc:
                raise ExecutionConflictError(str(exc)) from exc

            pending = await uow.agents.list_checkpoint_pending_invocations(
                checkpoint_id
            )
            if pending:
                raise ExecutionConflictError(
                    "FORK_PENDING_INVOCATIONS: source checkpoint was cut "
                    "with unresolved invocation snapshots."
                )

            iterations = await uow.agents.list_iterations(execution_id)
            iteration = next(
                (
                    item
                    for item in iterations
                    if int(item.iteration) == int(checkpoint.iteration)
                ),
                None,
            )
            if iteration is None:
                raise ExecutionConflictError(
                    "FORK_TRANSCRIPT_UNSAFE: checkpoint iteration is missing."
                )

            ordered_tool_call_ids = tuple(
                str(item)
                for item in (iteration.tool_call_ids or ())
            )
            active_ids = set(ordered_tool_call_ids)
            committed: dict[str, Any] = {}

            async def require_committed(tool_call_id: str):
                cached = committed.get(tool_call_id)
                if cached is not None:
                    return cached
                record = await uow.agents.get_tool_result(
                    execution_id,
                    tool_call_id,
                )
                if (
                    record is None
                    or getattr(record, "commit_state", "PROVISIONAL")
                    != "COMMITTED"
                ):
                    raise ExecutionConflictError(
                        "FORK_TRANSCRIPT_UNSAFE: tool result "
                        f"{tool_call_id!r} is not durably COMMITTED."
                    )
                if (
                    record.execution_id != execution_id
                    or record.tool_call_id != tool_call_id
                ):
                    raise ExecutionConflictError(
                        "FORK_COMMITTED_RESULT_CONFLICT: tool-result identity "
                        "does not match source execution."
                    )

                invocation_repository = getattr(
                    uow,
                    "capability_invocations",
                    None,
                )
                if invocation_repository is None:
                    raise ExecutionConflictError(
                        "FORK_INVOCATION_STORE_UNAVAILABLE: shared UoW has "
                        "no capability invocation repository."
                    )
                invocation = await invocation_repository.get_record(
                    record.invocation_id
                )
                if (
                    invocation is None
                    or invocation.execution_id != execution_id
                    or invocation.tool_call_id != tool_call_id
                    or invocation.capability_id != record.capability_id
                ):
                    raise ExecutionConflictError(
                        "FORK_COMMITTED_RESULT_CONFLICT: COMMITTED tool result "
                        "has no matching CapabilityInvocation authority."
                    )

                committed[tool_call_id] = record
                return record

            result: list[InferenceMessage] = []
            seen_active: set[str] = set()
            for message in materialized:
                if message.role != "tool":
                    result.append(message)
                    continue

                tool_call_id = message.tool_call_id
                if not tool_call_id:
                    raise ExecutionConflictError(
                        "FORK_TRANSCRIPT_UNSAFE: tool message has no "
                        "tool_call_id."
                    )
                durable = await require_committed(tool_call_id)
                canonical = self._fork_tool_result_message(durable)
                if (
                    message.model_dump(mode="json")
                    != canonical.model_dump(mode="json")
                ):
                    raise ExecutionConflictError(
                        "FORK_TRANSCRIPT_UNSAFE: raw tool message differs "
                        "from durable COMMITTED projection."
                    )

                if tool_call_id in active_ids:
                    if tool_call_id in seen_active:
                        raise ExecutionConflictError(
                            "FORK_TRANSCRIPT_UNSAFE: active tool projection "
                            "appears more than once."
                        )
                    seen_active.add(tool_call_id)
                    continue
                result.append(canonical)

            for tool_call_id in ordered_tool_call_ids:
                durable = await require_committed(tool_call_id)
                if durable.iteration_id != iteration.id:
                    raise ExecutionConflictError(
                        "FORK_COMMITTED_RESULT_CONFLICT: active-batch tool "
                        "result belongs to another iteration."
                    )
                result.append(self._fork_tool_result_message(durable))

            await uow.commit()
            return tuple(result)

    async def prepare_fork_execution_context(
        self,
        execution_id: str,
        *,
        identity: Identity,
        agent,
        clock: ExecutionClock | None = None,
    ) -> ForkExecutionBootstrap:
        """Reconstruct R8-E branch context without acquiring execution authority."""

        def fail(code: str, message: str):
            raise ExecutionConflictError(f"{code}: {message}")

        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(execution_id)
            if execution is None:
                fail("FORK_EXECUTION_NOT_FOUND", "Fork execution does not exist.")
            if int(execution.revision) > 1:
                fail(
                    "FORK_EXECUTION_ALREADY_ACTIVATED",
                    "Fork execution is no longer RUNNING@1 pre-activation authority.",
                )
            if (
                str(execution.state) != "RUNNING"
                or int(execution.revision) != 1
                or execution.current_checkpoint_id is not None
                or execution.task_id is None
                or execution.branch_id is None
                or execution.base_execution_id is None
                or execution.base_checkpoint_id is None
                or execution.retry_of_execution_id is not None
                or execution.bound_client_id is not None
                or execution.bound_connection_id is not None
            ):
                fail(
                    "FORK_EXECUTION_LINEAGE_CONFLICT",
                    "Fork execution is not an unactivated R8-D output.",
                )

            receipt = await uow.agents.get_task_fork_admission_by_execution(
                execution_id
            )
            if receipt is None:
                fail(
                    "FORK_ADMISSION_NOT_FOUND",
                    "Fork execution has no immutable ForkAdmission.",
                )
            if (
                receipt.runtime_seed_json is None
                or receipt.runtime_seed_fingerprint is None
            ):
                fail(
                    "FORK_RUNTIME_SEED_MISSING",
                    "ForkAdmission predates immutable runtime-seed evidence.",
                )
            try:
                seed_payload = fork_runtime_seed_payload(
                    receipt.runtime_seed_json
                )
                if int(seed_payload["version"]) != 1:
                    raise ValueError("unsupported seed version")
                if (
                    fork_runtime_seed_fingerprint(seed_payload)
                    != receipt.runtime_seed_fingerprint
                ):
                    raise ValueError("runtime seed fingerprint mismatch")
                seed = ForkRuntimeSeed(**seed_payload)
                limits = AgentExecutionLimits.model_validate(seed.limits)
            except Exception as exc:
                raise ExecutionConflictError(
                    "FORK_RUNTIME_SEED_INVALID: immutable runtime seed is invalid."
                ) from exc

            if any(
                key in seed.metadata
                for key in (
                    "client_id",
                    "connection_id",
                    "origin_client_id",
                    "origin_connection_id",
                    "routing_connection_id",
                )
            ):
                fail(
                    "FORK_RUNTIME_SEED_INVALID",
                    "Fork runtime seed contains inherited transport affinity.",
                )

            task = await uow.agents.get_task(receipt.task_id)
            if task is None:
                fail("FORK_ADMISSION_CORRUPT", "ForkAdmission task is missing.")
            if str(task.created_by) != identity.user_id:
                fail(
                    "FORK_FOREIGN_PRINCIPAL",
                    "Authenticated identity does not own this AgentTask.",
                )
            task_status = str(getattr(task.status, "value", task.status))
            if task_status not in {"RUNNING", "WAITING"}:
                fail(
                    "FORK_ADMISSION_CORRUPT",
                    "Fork task is no longer RUNNING/WAITING.",
                )

            branch = await uow.agents.get_task_branch(receipt.branch_id)
            if branch is None:
                fail("FORK_BRANCH_NOT_FOUND", "Fork TaskBranch is missing.")
            if str(getattr(branch.resolution_state, "value", branch.resolution_state)) != "OPEN":
                fail("FORK_BRANCH_NOT_OPEN", "Fork TaskBranch is not OPEN.")
            branch_context = await uow.agents.get_task_branch_context(
                receipt.branch_id
            )
            if branch_context is None:
                fail(
                    "FORK_BRANCH_CONTEXT_MISSING",
                    "Fork TaskBranchContext is missing.",
                )

            admission_corrupt = (
                receipt.execution_id != execution.id
                or receipt.branch_id != execution.branch_id
                or receipt.task_id != execution.task_id
                or receipt.created_by != identity.user_id
                or task.id != receipt.task_id
                or task.session_id != execution.session_id
            )
            if admission_corrupt:
                fail(
                    "FORK_ADMISSION_CORRUPT",
                    "ForkAdmission no longer matches task/execution authority.",
                )
            if (
                branch.task_id != receipt.task_id
                or branch.current_execution_id != execution.id
                or branch.parent_branch_id != receipt.source_branch_id
                or branch.base_execution_id != receipt.source_execution_id
                or branch.base_checkpoint_id != receipt.source_checkpoint_id
                or execution.base_execution_id != receipt.source_execution_id
                or execution.base_checkpoint_id != receipt.source_checkpoint_id
            ):
                fail(
                    "FORK_BRANCH_LINEAGE_CONFLICT",
                    "Fork Branch/Execution lineage differs from admission authority.",
                )

            if (
                int(branch_context.revision)
                != int(seed.branch_context_revision)
            ):
                fail(
                    "FORK_BRANCH_CONTEXT_CHANGED",
                    "Fork BranchContext revision changed after admission.",
                )
            try:
                overlay = [
                    InferenceMessage.model_validate(item)
                    for item in (branch_context.overlay_messages or [])
                ]
            except Exception as exc:
                raise ExecutionConflictError(
                    "FORK_BRANCH_CONTEXT_CHANGED: overlay is invalid."
                ) from exc
            if any(item.role != "user" for item in overlay):
                fail(
                    "FORK_OVERLAY_ROLE_INVALID",
                    "Initial R8 FORK overlay must contain only user messages.",
                )
            if (
                fork_overlay_fingerprint(
                    [item.model_dump(mode="json") for item in overlay]
                )
                != seed.overlay_fingerprint
            ):
                fail(
                    "FORK_BRANCH_CONTEXT_CHANGED",
                    "Fork overlay differs from immutable admission evidence.",
                )

            checkpoint = await uow.agents.get_execution_checkpoint(
                receipt.source_checkpoint_id
            )
            if checkpoint is None:
                fail(
                    "FORK_BASE_CHECKPOINT_MISSING",
                    "Fork base checkpoint is missing.",
                )
            if (
                checkpoint.execution_id != receipt.source_execution_id
                or checkpoint.session_id != execution.session_id
                or checkpoint.task_id != receipt.task_id
                or checkpoint.branch_id != receipt.source_branch_id
                or int(checkpoint.iteration) != int(seed.checkpoint_iteration)
            ):
                fail(
                    "FORK_BASE_CHECKPOINT_CONFLICT",
                    "Fork base checkpoint lineage changed.",
                )

            from .fork_planning import (
                ForkPlanError,
                _load_fork_safe_transcript_in_uow,
            )
            try:
                base_transcript = await _load_fork_safe_transcript_in_uow(
                    uow,
                    receipt.source_execution_id,
                    checkpoint,
                )
            except ForkPlanError as exc:
                raise ExecutionConflictError(
                    f"FORK_BASE_TRANSCRIPT_CHANGED: {exc}"
                ) from exc
            if (
                fork_transcript_fingerprint(base_transcript)
                != seed.base_transcript_fingerprint
            ):
                fail(
                    "FORK_BASE_TRANSCRIPT_CHANGED",
                    "Fork base transcript differs from immutable seed.",
                )

            if (
                fork_request_fingerprint(dict(execution.request or {}))
                != seed.request_fingerprint
            ):
                fail(
                    "FORK_RUNTIME_CONTEXT_CONFLICT",
                    "Fork execution request differs from immutable seed.",
                )
            remaining = execution.remaining_active_budget_seconds
            if (
                remaining is None
                or not math.isfinite(float(remaining))
                or float(remaining) < 0
                or float(remaining)
                != float(seed.remaining_active_budget_seconds)
            ):
                fail(
                    "FORK_RUNTIME_CONTEXT_CONFLICT",
                    "Fork execution active budget differs from immutable seed.",
                )

            if agent is None or getattr(agent, "name", None) != execution.agent_id:
                fail(
                    "FORK_EXECUTION_LINEAGE_CONFLICT",
                    "Current AgentDefinition does not match fork execution agent.",
                )

            branch_base_transcript = [
                item.model_dump(mode="json") for item in base_transcript
            ] + [item.model_dump(mode="json") for item in overlay]
            context = AgentExecutionContext.create(
                execution_id=execution.id,
                agent_id=execution.agent_id,
                session_id=execution.session_id,
                correlation_id=execution.correlation_id,
                identity=identity,
                limits=limits,
                request_id=seed.request_id,
                task_id=execution.task_id,
                branch_id=execution.branch_id,
                parent_execution_id=execution.parent_execution_id,
                retry_of_execution_id=None,
                base_execution_id=execution.base_execution_id,
                base_checkpoint_id=execution.base_checkpoint_id,
                workflow_id=seed.workflow_id,
                connection_id=None,
                agent=agent,
                input=dict(execution.request or {}),
                metadata=dict(seed.metadata),
                causation_id=seed.causation_id,
                trace_id=seed.trace_id,
                branch_base_transcript=branch_base_transcript,
                branch_runtime_seed_fingerprint=(
                    receipt.runtime_seed_fingerprint
                ),
                remaining_active_budget_seconds=float(remaining),
                wait_expires_at=None,
                clock=clock,
                activate_budget=False,
            )
            context.validate_context_seed()
            bootstrap = ForkExecutionBootstrap(
                execution_id=execution.id,
                expected_execution_revision=1,
                task_id=execution.task_id,
                branch_id=execution.branch_id,
                fork_request_id=receipt.fork_request_id,
                plan_fingerprint=receipt.plan_fingerprint,
                runtime_seed_fingerprint=receipt.runtime_seed_fingerprint,
                branch_context_revision=int(branch_context.revision),
                context=context,
                runner_principal_fingerprint=runner_principal_fingerprint(context.agent, context.identity),
            )
            await uow.commit()
            return bootstrap

    async def update_execution(self, execution_id: str, values: Dict[str, Any]):
        self._reject_fresh_provenance_input(values)
        values = _normalize_json_fields(
            values, _EXECUTION_JSON_FIELDS, path="agent_executions"
        )
        async with self.uow_factory() as uow:
            await self._lock_ordinary_execution_in_uow(uow, execution_id)
            record = await uow.agents.update_execution(execution_id, values)
            await uow.commit()
            return record

    async def load_execution(self, execution_id: str):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_execution(execution_id)
            await uow.commit()
            return record

    async def load_owned_task_execution(self, execution_id: str, owner_user_id: str):
        async with self.uow_factory() as uow:
            return await uow.agents.get_owned_task_execution(execution_id, owner_user_id)

    async def load_iteration(self, execution_id: str, *, iteration_id: str | None = None, iteration_number: int | None = None):
        async with self.uow_factory() as uow:
            if iteration_id is not None:
                record = await uow.agents.get_iteration(iteration_id)
            else:
                iterations = await uow.agents.list_iterations(execution_id)
                if iteration_number is not None:
                    record = next(
                        (item for item in iterations if item.iteration == iteration_number),
                        None,
                    )
                else:
                    record = max(iterations, key=lambda item: item.iteration, default=None)
            await uow.commit()
            return record

    @staticmethod
    def _checkpoint_contract(record) -> DurableExecutionCheckpoint:
        return DurableExecutionCheckpoint(
            checkpoint_id=record.checkpoint_id,
            execution_id=record.execution_id,
            execution_revision=record.execution_revision,
            session_id=record.session_id,
            task_id=record.task_id,
            branch_id=record.branch_id,
            parent_checkpoint_id=record.parent_checkpoint_id,
            iteration=record.iteration,
            wait_reason=record.wait_reason,
            remaining_active_budget_seconds=record.remaining_active_budget_seconds,
            wait_expires_at=record.wait_expires_at,
            origin_client_id=record.origin_client_id,
            origin_connection_id=record.origin_connection_id,
            transcript_snapshot=(
                tuple(dict(item) for item in record.transcript_snapshot)
                if record.transcript_snapshot is not None
                else None
            ),
            transcript_ref=record.transcript_ref,
            transcript_version=record.transcript_version,
            side_effect_watermark=record.side_effect_watermark,
            legacy_source_key=record.legacy_source_key,
            metadata=dict(record.metadata_json or {}),
            created_at=record.created_at,
        )

    @staticmethod
    def _pending_invocation_contract(record) -> CheckpointPendingInvocation:
        return CheckpointPendingInvocation(
            checkpoint_id=record.checkpoint_id,
            ordinal=record.ordinal,
            invocation_id=record.invocation_id,
            invocation_revision=record.invocation_revision,
            tool_call_id=record.tool_call_id,
            capability_id=record.capability_id,
            capability_version=record.capability_version,
            request_fingerprint=record.request_fingerprint,
            idempotency=record.idempotency,
            observed_remote_outcome_state=record.observed_remote_outcome_state,
            origin_client_id=record.origin_client_id,
            origin_connection_id=record.origin_connection_id,
        )

    @staticmethod
    def _resume_claim_contract(record) -> ResumeClaim:
        return ResumeClaim(
            claim_id=record.claim_id,
            execution_id=record.execution_id,
            checkpoint_id=record.checkpoint_id,
            resume_request_id=record.resume_request_id,
            expected_execution_revision=record.expected_execution_revision,
            user_id=record.user_id,
            wait_reason=record.wait_reason,
            trigger_type=normalize_resume_trigger_type(record.trigger_type).value,
            plan_fingerprint=record.plan_fingerprint,
            claim_expires_at=_utc_datetime(record.claim_expires_at),
            client_id=record.client_id,
            connection_id=record.connection_id,
            state=ResumeClaimState(record.state),
            revision=record.revision,
            rejection_code=record.rejection_code,
            consumed_execution_revision=record.consumed_execution_revision,
            metadata=dict(record.metadata_json or {}),
            created_at=_utc_datetime(record.created_at),
            consumed_at=_utc_datetime(record.consumed_at),
            rejected_at=_utc_datetime(record.rejected_at),
            expired_at=_utc_datetime(record.expired_at),
        )

    @staticmethod
    def _claim_intent_matches(record, intent: ResumeClaimIntent) -> bool:
        return (
            record.execution_id == intent.execution_id
            and record.checkpoint_id == intent.checkpoint_id
            and record.expected_execution_revision
            == intent.expected_execution_revision
            and record.plan_fingerprint == intent.plan_fingerprint
            and record.user_id == intent.user_id
            and record.client_id == intent.client_id
            and record.connection_id == intent.connection_id
            and record.wait_reason == intent.wait_reason
            and normalize_resume_trigger_type(record.trigger_type)
            is normalize_resume_trigger_type(intent.trigger_type)
        )

    async def load_resume_claim_by_request_id(
        self,
        resume_request_id: str,
    ) -> ResumeClaim | None:
        async with self.uow_factory() as uow:
            record = await uow.agents.get_resume_claim_by_request_id(
                resume_request_id
            )
            result = (
                self._resume_claim_contract(record)
                if record is not None
                else None
            )
            await uow.commit()
            return result

    @staticmethod
    def _created_claim_can_rebind_to_plan(
        record,
        plan: ResumePlan,
        resume_request_id: str,
    ) -> bool:
        """Prove a CREATED claim differs from this plan only by connection generation.

        ResumePlan fingerprints intentionally bind target_connection_id.  A
        reconnect retry may therefore migrate one still-CREATED claim only
        when the current durable fingerprint equals the new plan with the
        claim's old connection substituted back in.  This keeps all logical
        resume semantics frozen while allowing K2 -> K3 transport rebinding.
        """

        if (
            record.resume_request_id != resume_request_id
            or record.execution_id != plan.execution_id
            or record.checkpoint_id != plan.checkpoint_id
            or record.expected_execution_revision
            != plan.expected_execution_revision
            or record.user_id != plan.target_user_id
            or record.client_id != plan.target_client_id
            or record.wait_reason != "CONNECTION"
            or normalize_resume_trigger_type(record.trigger_type)
            is not ResumeTriggerType.CLIENT_RECONNECT
            or not record.connection_id
            or not plan.target_connection_id
        ):
            return False

        prior_connection_plan = replace(
            plan,
            target_connection_id=str(record.connection_id),
            plan_fingerprint="",
        )
        return (
            record.plan_fingerprint
            == resume_plan_fingerprint(prior_connection_plan)
        )

    async def rebind_created_resume_claim(
        self,
        claim_id: str,
        *,
        plan: ResumePlan,
        resume_request_id: str,
    ) -> ResumeClaim:
        """CAS one retryable CREATED claim onto a newer connection generation.

        A read-only locator transaction may identify the Task, but Task-linked
        CREATED authority is always revalidated in a fresh Task-writer-fenced
        transaction.  Non-CREATED winners remain authoritative and claim TTL is
        never extended.
        """

        if not plan.target_user_id:
            raise ResumeClaimRejected(
                "FOREIGN_PRINCIPAL",
                "CLIENT_RECONNECT plan requires a target principal.",
            )
        if not plan.target_client_id:
            raise ResumeClaimRejected(
                "FOREIGN_CLIENT",
                "CLIENT_RECONNECT plan requires a stable target client_id.",
            )
        if not plan.target_connection_id:
            raise ResumeClaimRejected(
                "CONNECTION_NOT_READY",
                "CLIENT_RECONNECT plan requires a target connection_id.",
            )
        if resume_plan_fingerprint(plan) != plan.plan_fingerprint:
            raise ResumeClaimRejected(
                "STALE_RESUME_PLAN",
                "ResumePlan fingerprint does not match its semantics.",
            )

        for _ in range(8):
            try:
                # Locator-only UoW.  It MUST close before a Task-scoped writer
                # fence is acquired so SQLite never upgrades a stale read
                # snapshot into the authoritative writer transaction.
                async with self.uow_factory() as locator_uow:
                    locator_record = await locator_uow.agents.get_resume_claim(
                        claim_id
                    )
                    if locator_record is None:
                        await locator_uow.commit()
                        raise ResumeClaimRejected(
                            "STALE_RESUME_CLAIM",
                            "ResumeClaim does not exist.",
                        )
                    if locator_record.state != ResumeClaimState.CREATED.value:
                        result = self._resume_claim_contract(locator_record)
                        await locator_uow.commit()
                        return result
                    if not self._created_claim_can_rebind_to_plan(
                        locator_record,
                        plan,
                        resume_request_id,
                    ):
                        await locator_uow.commit()
                        raise ResumeClaimRejected(
                            "RESUME_REQUEST_CONFLICT",
                            "CREATED ResumeClaim differs by more than "
                            "connection generation.",
                        )
                    locator_execution = await locator_uow.agents.get_execution(
                        locator_record.execution_id
                    )
                    if locator_execution is None:
                        await locator_uow.commit()
                        raise ResumeClaimRejected(
                            "STALE_RESUME_CLAIM",
                            "ResumeClaim execution no longer exists.",
                        )
                    locator_task_id = locator_execution.task_id
                    if locator_task_id != plan.task_id:
                        await locator_uow.commit()
                        raise ResumeClaimRejected(
                            "RESUME_REQUEST_CONFLICT",
                            "ResumeClaim Task lineage differs from ResumePlan.",
                        )
                    await locator_uow.commit()

                async with self.uow_factory() as uow:
                    task = None
                    if locator_task_id is not None:
                        task = (
                            await uow.agents.lock_task_gc_serialization_fence(
                                locator_task_id
                            )
                        )
                        if task is None:
                            await uow.rollback()
                            raise ResumeClaimRejected(
                                "TASK_TERMINAL",
                                "ResumeClaim AgentTask no longer exists.",
                            )

                    record = await uow.agents.get_resume_claim(claim_id)
                    if record is None:
                        await uow.commit()
                        raise ResumeClaimRejected(
                            "STALE_RESUME_CLAIM",
                            "ResumeClaim does not exist.",
                        )
                    if record.state != ResumeClaimState.CREATED.value:
                        result = self._resume_claim_contract(record)
                        await uow.commit()
                        return result
                    if not self._created_claim_can_rebind_to_plan(
                        record,
                        plan,
                        resume_request_id,
                    ):
                        await uow.commit()
                        raise ResumeClaimRejected(
                            "RESUME_REQUEST_CONFLICT",
                            "CREATED ResumeClaim differs by more than "
                            "connection generation.",
                        )

                    execution = await uow.agents.get_execution(record.execution_id)
                    if (
                        execution is None
                        or execution.id != plan.execution_id
                        or execution.task_id != locator_task_id
                    ):
                        await uow.rollback()
                        raise ResumeClaimRejected(
                            "RESUME_REQUEST_CONFLICT",
                            "ResumeClaim execution lineage changed.",
                        )

                    if (
                        task is not None
                        and str(task.status) in _TASK_TERMINAL_STATES
                    ):
                        rejected = await uow.agents.compare_and_set_resume_claim(
                            claim_id,
                            int(record.revision),
                            ResumeClaimState.CREATED.value,
                            {
                                "state": ResumeClaimState.REJECTED.value,
                                "rejection_code": "TASK_RESOLVED",
                                "rejected_at": datetime.now(timezone.utc),
                            },
                        )
                        if rejected is None:
                            await uow.rollback()
                            continue
                        await uow.commit()
                        raise ResumeClaimRejected(
                            "TASK_TERMINAL",
                            "Terminal AgentTask cannot rebind a ResumeClaim.",
                        )

                    if (
                        record.connection_id == plan.target_connection_id
                        and record.plan_fingerprint == plan.plan_fingerprint
                    ):
                        result = self._resume_claim_contract(record)
                        await uow.commit()
                        return result

                    updated = await uow.agents.compare_and_set_resume_claim(
                        claim_id,
                        int(record.revision),
                        ResumeClaimState.CREATED.value,
                        {
                            "connection_id": plan.target_connection_id,
                            "plan_fingerprint": plan.plan_fingerprint,
                        },
                    )
                    if updated is None:
                        await uow.rollback()
                        continue
                    result = self._resume_claim_contract(updated)
                    await uow.commit()
                    return result
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise ResumeClaimDeferred(
            "RESUME_CONFLICT",
            "ResumeClaim connection rebind conflicts exhausted.",
            retryable=True,
        )
    async def record_resume_claim_handoff(
        self,
        claim_id: str,
        *,
        status: str,
        payload: Mapping[str, Any],
    ) -> ResumeClaim:
        """Durably record the R7-G process-local handoff outcome.

        ResumeClaim state deliberately remains CONSUMED.  The metadata marker
        is the durable ACK-loss replay authority: ACCEPTED means supervisor
        ownership was established before the wire ACK; FAILED means authority
        was acquired but activation was recovered/terminalized without ACK.
        """

        normalized_status = str(status).upper()
        if normalized_status not in {"ACCEPTED", "FAILED"}:
            raise ValueError("handoff status must be ACCEPTED or FAILED")
        handoff = {
            "status": normalized_status,
            **to_json_safe(
                dict(payload),
                path="agent_resume_claims.metadata.r7_g_handoff",
            ),
        }

        for _ in range(8):
            try:
                async with self.uow_factory() as uow:
                    record = await uow.agents.get_resume_claim(claim_id)
                    if record is None:
                        await uow.commit()
                        raise ResumeClaimRejected(
                            "STALE_RESUME_CLAIM",
                            "ResumeClaim does not exist.",
                        )
                    if record.state != ResumeClaimState.CONSUMED.value:
                        await uow.commit()
                        raise ResumeClaimRejected(
                            "STALE_RESUME_CLAIM",
                            "ResumeClaim handoff requires CONSUMED authority.",
                        )

                    metadata = dict(record.metadata_json or {})
                    existing = metadata.get("r7_g_handoff")
                    if existing is not None:
                        if existing != handoff:
                            await uow.commit()
                            raise ResumeClaimRejected(
                                "RESUME_REQUEST_CONFLICT",
                                "ResumeClaim already has a different handoff outcome.",
                            )
                        result = self._resume_claim_contract(record)
                        await uow.commit()
                        return result

                    metadata["r7_g_handoff"] = handoff
                    updated = await uow.agents.compare_and_set_resume_claim(
                        claim_id,
                        record.revision,
                        ResumeClaimState.CONSUMED.value,
                        {"metadata_json": metadata},
                    )
                    if updated is None:
                        await uow.rollback()
                        continue
                    result = self._resume_claim_contract(updated)
                    await uow.commit()
                    return result
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise ResumeClaimDeferred(
            "RESUME_CONFLICT",
            "ResumeClaim handoff recording conflicts exhausted.",
            retryable=True,
        )

    async def get_or_create_resume_claim(
        self,
        intent: ResumeClaimIntent,
    ) -> ResumeClaim:
        """Persist one idempotent CREATED resume intent.

        Retrying the same resume_request_id never extends claim TTL.  Task-linked
        CREATE and CREATED replay use a fresh Task-writer-fenced authoritative
        transaction so a terminal Task can never publish actionable CREATED
        authority.
        """

        if not intent.resume_request_id:
            raise ValueError("resume_request_id must be non-empty")
        if not intent.execution_id or not intent.checkpoint_id:
            raise ValueError("execution_id/checkpoint_id must be non-empty")
        if intent.expected_execution_revision < 0:
            raise ValueError("expected_execution_revision must be non-negative")
        expires_at = _utc_datetime(intent.claim_expires_at)
        if expires_at is None:
            raise ValueError("claim_expires_at must be set")

        values = {
            "claim_id": f"resume-claim-{uuid.uuid4().hex}",
            "execution_id": intent.execution_id,
            "checkpoint_id": intent.checkpoint_id,
            "resume_request_id": intent.resume_request_id,
            "expected_execution_revision": intent.expected_execution_revision,
            "user_id": intent.user_id,
            "client_id": intent.client_id,
            "connection_id": intent.connection_id,
            "wait_reason": intent.wait_reason,
            "trigger_type": normalize_resume_trigger_type(
                intent.trigger_type
            ).value,
            "state": ResumeClaimState.CREATED.value,
            "revision": 0,
            "plan_fingerprint": intent.plan_fingerprint,
            "claim_expires_at": expires_at,
            "metadata_json": to_json_safe(
                dict(intent.metadata),
                path="agent_resume_claims.metadata",
            ),
        }

        for _ in range(8):
            try:
                # Locate immutable Task lineage in a read-only transaction.
                # Close it before opening the authoritative writer UoW.
                async with self.uow_factory() as locator_uow:
                    locator_existing = (
                        await locator_uow.agents.get_resume_claim_by_request_id(
                            intent.resume_request_id
                        )
                    )
                    if locator_existing is not None:
                        if not self._claim_intent_matches(
                            locator_existing, intent
                        ):
                            await locator_uow.commit()
                            raise ResumeClaimRejected(
                                "RESUME_REQUEST_CONFLICT",
                                "resume_request_id was reused with different semantics.",
                            )
                        if (
                            locator_existing.state
                            != ResumeClaimState.CREATED.value
                        ):
                            result = self._resume_claim_contract(locator_existing)
                            await locator_uow.commit()
                            return result

                    locator_execution = await locator_uow.agents.get_execution(
                        intent.execution_id
                    )
                    if locator_execution is None:
                        await locator_uow.commit()
                        raise ResumeClaimRejected(
                            "STALE_RESUME_CLAIM",
                            "ResumeClaim execution no longer exists.",
                        )
                    locator_task_id = locator_execution.task_id
                    await locator_uow.commit()

                async with self.uow_factory() as uow:
                    task = None
                    if locator_task_id is not None:
                        task = (
                            await uow.agents.lock_task_gc_serialization_fence(
                                locator_task_id
                            )
                        )
                        if task is None:
                            await uow.rollback()
                            raise ResumeClaimRejected(
                                "TASK_TERMINAL",
                                "ResumeClaim AgentTask no longer exists.",
                            )

                    existing = (
                        await uow.agents.get_resume_claim_by_request_id(
                            intent.resume_request_id
                        )
                    )
                    if existing is not None:
                        if not self._claim_intent_matches(existing, intent):
                            await uow.commit()
                            raise ResumeClaimRejected(
                                "RESUME_REQUEST_CONFLICT",
                                "resume_request_id was reused with different semantics.",
                            )
                        if existing.state != ResumeClaimState.CREATED.value:
                            result = self._resume_claim_contract(existing)
                            await uow.commit()
                            return result

                    execution = await uow.agents.get_execution(
                        intent.execution_id
                    )
                    if (
                        execution is None
                        or execution.task_id != locator_task_id
                    ):
                        await uow.rollback()
                        raise ResumeClaimRejected(
                            "STALE_RESUME_CLAIM",
                            "ResumeClaim execution lineage changed.",
                        )

                    if task is not None:
                        if str(task.status) in _TASK_TERMINAL_STATES:
                            if (
                                existing is not None
                                and existing.state
                                == ResumeClaimState.CREATED.value
                            ):
                                rejected = (
                                    await uow.agents.compare_and_set_resume_claim(
                                        existing.claim_id,
                                        int(existing.revision),
                                        ResumeClaimState.CREATED.value,
                                        {
                                            "state": ResumeClaimState.REJECTED.value,
                                            "rejection_code": "TASK_RESOLVED",
                                            "rejected_at": datetime.now(
                                                timezone.utc
                                            ),
                                        },
                                    )
                                )
                                if rejected is None:
                                    await uow.rollback()
                                    continue
                                await uow.commit()
                            else:
                                await uow.rollback()
                            raise ResumeClaimRejected(
                                "TASK_TERMINAL",
                                "Terminal AgentTask cannot create or replay "
                                "a CREATED ResumeClaim.",
                            )

                        if execution.branch_id is not None:
                            branch_record = await uow.agents.get_task_branch(
                                execution.branch_id
                            )
                            if (
                                branch_record is None
                                or branch_record.task_id != execution.task_id
                                or str(branch_record.resolution_state) != "OPEN"
                                or branch_record.current_execution_id
                                != execution.id
                            ):
                                await uow.rollback()
                                raise ResumeClaimRejected(
                                    "BRANCH_NOT_OPEN",
                                    "Resolved or non-current TaskBranch cannot "
                                    "create a ResumeClaim.",
                                )

                    if existing is not None:
                        result = self._resume_claim_contract(existing)
                        await uow.commit()
                        return result

                    record = await uow.agents.save_resume_claim(values)
                    result = self._resume_claim_contract(record)
                    await uow.commit()
                    return result
            except IntegrityError:
                # UNIQUE(resume_request_id) is the durable creation fence.
                # Re-locate the winner in a fresh transaction.
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise ResumeClaimDeferred(
            "RESUME_CONFLICT",
            "ResumeClaim creation conflicts exhausted.",
            retryable=True,
        )
    @staticmethod
    def _claim_matches_plan(record, spec: ResumeClaimConsumeSpec) -> bool:
        plan = spec.plan
        return (
            record.resume_request_id == spec.resume_request_id
            and record.execution_id == plan.execution_id
            and record.checkpoint_id == plan.checkpoint_id
            and record.expected_execution_revision
            == plan.expected_execution_revision
            and record.plan_fingerprint == plan.plan_fingerprint
            and record.user_id == plan.target_user_id
            and record.client_id == plan.target_client_id
            and record.connection_id == plan.target_connection_id
            and record.wait_reason == "CONNECTION"
            and normalize_resume_trigger_type(record.trigger_type)
            is ResumeTriggerType.CLIENT_RECONNECT
        )

    async def _reject_created_claim_in_uow(
        self,
        uow,
        claim,
        *,
        code: str,
        now_utc: datetime,
    ) -> ResumeClaimError:
        rejected = await uow.agents.compare_and_set_resume_claim(
            claim.claim_id,
            claim.revision,
            ResumeClaimState.CREATED.value,
            {
                "state": ResumeClaimState.REJECTED.value,
                "rejection_code": code,
                "rejected_at": now_utc,
            },
        )
        if rejected is None:
            return ResumeClaimRejected(
                "STALE_RESUME_CLAIM",
                "ResumeClaim changed while rejection was being recorded.",
            )
        return ResumeClaimRejected(code, code)

    async def _consume_resume_claim_once(
        self,
        spec: ResumeClaimConsumeSpec,
        *, context=None, catalog=None,
    ) -> ResumeClaimConsumeResult | ResumeClaimError:
        plan = spec.plan
        now_utc = _utc_datetime(spec.now_utc)
        if now_utc is None:
            raise ValueError("now_utc must be set")
        if not plan.target_user_id:
            raise ResumeClaimRejected(
                "FOREIGN_PRINCIPAL",
                "CLIENT_RECONNECT plan requires a target principal.",
            )
        if not plan.target_client_id:
            raise ResumeClaimRejected(
                "FOREIGN_CLIENT",
                "CLIENT_RECONNECT plan requires a stable target client_id.",
            )
        if not plan.target_connection_id:
            raise ResumeClaimRejected(
                "CONNECTION_NOT_READY",
                "CLIENT_RECONNECT plan requires a target connection_id.",
            )

        async with self.uow_factory() as uow:
            claim = await uow.agents.get_resume_claim(spec.claim_id)
            if claim is None:
                await uow.commit()
                return ResumeClaimRejected(
                    "STALE_RESUME_CLAIM",
                    "ResumeClaim does not exist.",
                )
            if not self._claim_matches_plan(claim, spec):
                await uow.commit()
                return ResumeClaimRejected(
                    "RESUME_REQUEST_CONFLICT",
                    "ResumeClaim semantics do not match the frozen ResumePlan.",
                )

            computed_fingerprint = resume_plan_fingerprint(plan)
            if computed_fingerprint != plan.plan_fingerprint:
                if claim.state == ResumeClaimState.CREATED.value:
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="STALE_RESUME_CLAIM",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error
                await uow.commit()
                return ResumeClaimRejected(
                    "STALE_RESUME_CLAIM",
                    "ResumePlan fingerprint does not match its semantics.",
                )

            if claim.state == ResumeClaimState.CONSUMED.value:
                if claim.consumed_execution_revision is None:
                    await uow.commit()
                    return ResumeClaimRejected(
                        "STALE_RESUME_CLAIM",
                        "CONSUMED ResumeClaim has no consumed execution revision.",
                    )
                result = ResumeClaimConsumeResult(
                    claim_id=claim.claim_id,
                    resume_request_id=claim.resume_request_id,
                    execution_id=claim.execution_id,
                    checkpoint_id=claim.checkpoint_id,
                    source_execution_revision=claim.expected_execution_revision,
                    consumed_execution_revision=claim.consumed_execution_revision,
                    remaining_active_budget_seconds=plan.remaining_active_budget_seconds,
                    bound_client_id=claim.client_id,
                    bound_connection_id=claim.connection_id,
                    already_consumed=True,
                )
                await uow.commit()
                return result
            if claim.state == ResumeClaimState.EXPIRED.value:
                await uow.commit()
                return ResumeClaimRejected("CLAIM_EXPIRED", "ResumeClaim expired.")
            if claim.state == ResumeClaimState.REJECTED.value:
                code = claim.rejection_code or "STALE_RESUME_CLAIM"
                await uow.commit()
                return ResumeClaimRejected(code, code)
            if (
                claim.state != ResumeClaimState.CREATED.value
                or claim.revision != spec.expected_claim_revision
            ):
                await uow.commit()
                return ResumeClaimRejected(
                    "STALE_RESUME_CLAIM",
                    "ResumeClaim state/revision is stale.",
                )

            claim_expires_at = _utc_datetime(claim.claim_expires_at)
            if claim_expires_at is None or now_utc >= claim_expires_at:
                expired = await uow.agents.compare_and_set_resume_claim(
                    claim.claim_id,
                    claim.revision,
                    ResumeClaimState.CREATED.value,
                    {
                        "state": ResumeClaimState.EXPIRED.value,
                        "expired_at": now_utc,
                    },
                )
                if expired is None:
                    await uow.rollback()
                    return ResumeClaimRejected(
                        "STALE_RESUME_CLAIM",
                        "ResumeClaim changed while expiring.",
                    )
                await uow.commit()
                return ResumeClaimRejected("CLAIM_EXPIRED", "ResumeClaim expired.")

            execution = await uow.agents.get_execution(plan.execution_id)
            if execution is None:
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="RESUME_CONFLICT", now_utc=now_utc
                )
                await uow.commit()
                return error
            if (
                str(execution.state) != "WAITING"
                or execution.revision != plan.expected_execution_revision
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="RESUME_CONFLICT", now_utc=now_utc
                )
                await uow.commit()
                return error
            if (
                execution.session_id != plan.session_id
                or execution.agent_id != plan.agent_id
                or execution.task_id != plan.task_id
                or execution.branch_id != plan.branch_id
                or execution.parent_execution_id != plan.parent_execution_id
                or execution.retry_of_execution_id != plan.retry_of_execution_id
                or execution.base_execution_id != plan.base_execution_id
                or execution.base_checkpoint_id != plan.base_checkpoint_id
                or execution.correlation_id != plan.correlation_id
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="RESUME_CONFLICT", now_utc=now_utc
                )
                await uow.commit()
                return error
            if (
                execution.current_checkpoint_id != plan.checkpoint_id
                or str(execution.wait_reason) != "CONNECTION"
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="STALE_CHECKPOINT", now_utc=now_utc
                )
                await uow.commit()
                return error

            checkpoint = await uow.agents.get_execution_checkpoint(
                plan.checkpoint_id
            )
            if (
                checkpoint is None
                or checkpoint.execution_id != plan.execution_id
                or checkpoint.execution_revision != execution.revision
                or checkpoint.session_id != plan.session_id
                or checkpoint.task_id != plan.task_id
                or checkpoint.branch_id != plan.branch_id
                or checkpoint.iteration != plan.iteration
                or checkpoint.wait_reason != str(execution.wait_reason)
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="STALE_CHECKPOINT", now_utc=now_utc
                )
                await uow.commit()
                return error

            remaining = checkpoint.remaining_active_budget_seconds
            if (
                remaining is None
                or not math.isfinite(float(remaining))
                or float(remaining) <= 0.0
                or float(remaining) != float(plan.remaining_active_budget_seconds)
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="RESUME_CONFLICT", now_utc=now_utc
                )
                await uow.commit()
                return error

            execution_wait_expires_at = _utc_datetime(execution.wait_expires_at)
            checkpoint_wait_expires_at = _utc_datetime(checkpoint.wait_expires_at)
            plan_wait_expires_at = _utc_datetime(plan.wait_expires_at)
            if (
                execution_wait_expires_at != checkpoint_wait_expires_at
                or checkpoint_wait_expires_at != plan_wait_expires_at
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="STALE_CHECKPOINT", now_utc=now_utc
                )
                await uow.commit()
                return error
            locked_task = None
            if plan.task_id is not None:
                # Any task-scoped WAITING lifecycle mutation that can affect
                # aggregate branch activity serializes on Task first,
                # including WAIT-TTL expiry before resume capacity is staged.
                locked_task = await uow.agents.get_task_for_update(plan.task_id)
                if (
                    locked_task is None
                    or locked_task.session_id != plan.session_id
                    or locked_task.created_by != plan.target_user_id
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow, claim, code="TASK_TERMINAL", now_utc=now_utc
                    )
                    await uow.commit()
                    return error
                if str(locked_task.status) in _TASK_TERMINAL_STATES:
                    error = await self._reject_created_claim_in_uow(
                        uow, claim, code="TASK_TERMINAL", now_utc=now_utc
                    )
                    await uow.commit()
                    return error

                # R9 branch resolution shares Task-first serialization. Lock
                # TaskBudget then Branch in the frozen order before any
                # WAITING -> RUNNING/timeout authority mutation.
                locked_budget = await uow.agents.get_task_budget_for_update(
                    plan.task_id
                )
                if locked_budget is None or str(locked_budget.state) != "OPEN":
                    error = await self._reject_created_claim_in_uow(
                        uow, claim, code="TASK_TERMINAL", now_utc=now_utc
                    )
                    await uow.commit()
                    return error
                if plan.branch_id is not None:
                    locked_branch = await uow.agents.get_task_branch_for_update(
                        plan.branch_id
                    )
                    if (
                        locked_branch is None
                        or locked_branch.task_id != plan.task_id
                        or str(locked_branch.resolution_state) != "OPEN"
                        or locked_branch.current_execution_id
                        != plan.execution_id
                    ):
                        error = await self._reject_created_claim_in_uow(
                            uow, claim, code="BRANCH_NOT_OPEN", now_utc=now_utc
                        )
                        await uow.commit()
                        return error

            if (
                execution_wait_expires_at is not None
                and now_utc >= execution_wait_expires_at
            ):
                timed_out = await uow.agents.compare_and_set_waiting_execution(
                    plan.execution_id,
                    plan.expected_execution_revision,
                    plan.checkpoint_id,
                    "CONNECTION",
                    {
                        "state": "TIMEOUT",
                        "wait_reason": None,
                        "wait_expires_at": None,
                        "remaining_active_budget_seconds": float(remaining),
                        "error": "WAIT_TTL_EXPIRED",
                        "completed_at": now_utc,
                    },
                )
                if timed_out is None:
                    await uow.rollback()
                    return ResumeClaimRejected(
                        "RESUME_CONFLICT",
                        "Execution changed while applying WAIT expiry.",
                    )
                rejected = await uow.agents.compare_and_set_resume_claim(
                    claim.claim_id,
                    claim.revision,
                    ResumeClaimState.CREATED.value,
                    {
                        "state": ResumeClaimState.REJECTED.value,
                        "rejection_code": "WAIT_EXPIRED",
                        "rejected_at": now_utc,
                    },
                )
                if rejected is None:
                    await uow.rollback()
                    return ResumeClaimRejected(
                        "STALE_RESUME_CLAIM",
                        "ResumeClaim changed during WAIT expiry.",
                    )
                if plan.task_id is not None:
                    activity = await reconcile_multibranch_task_activity_in_uow(
                        uow,
                        task_id=plan.task_id,
                        locked_task=locked_task,
                    )
                    if activity is None:
                        await uow.rollback()
                        return ResumeClaimDeferred(
                            "RESUME_CONFLICT",
                            "AgentTask activity changed during WAIT expiry.",
                            retryable=True,
                        )
                await uow.commit()
                return ResumeClaimRejected(
                    "WAIT_EXPIRED",
                    "WAITING execution TTL expired.",
                )

            if checkpoint.origin_client_id != plan.target_client_id:
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="FOREIGN_CLIENT", now_utc=now_utc
                )
                await uow.commit()
                return error
            if (
                checkpoint.origin_connection_id
                and checkpoint.origin_connection_id == plan.target_connection_id
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="CONNECTION_NOT_READY", now_utc=now_utc
                )
                await uow.commit()
                return error

            pending = await uow.agents.list_checkpoint_pending_invocations(
                plan.checkpoint_id
            )
            actions = tuple(plan.invocation_actions)
            if (
                len(pending) != len(actions)
                or {item.invocation_id for item in pending}
                != {item.invocation_id for item in actions}
                or {item.tool_call_id for item in pending}
                != {item.tool_call_id for item in actions}
                or len({item.invocation_id for item in actions}) != len(actions)
                or len({item.tool_call_id for item in actions}) != len(actions)
            ):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="STALE_CHECKPOINT", now_utc=now_utc
                )
                await uow.commit()
                return error
            pending_by_invocation = {item.invocation_id: item for item in pending}
            terminal_states = {
                item.value for item in TERMINAL_INVOCATION_STATES
            }
            safe_replay = {
                CapabilityIdempotency.IDEMPOTENT.value,
                CapabilityIdempotency.DEDUPLICATED.value,
            }

            action_tool_call_ids = {
                item.tool_call_id for item in actions
            }
            for tool_call_id in plan.ordered_tool_call_ids:
                if tool_call_id in action_tool_call_ids:
                    continue
                tool_call = await uow.agents.get_tool_call(
                    plan.execution_id,
                    tool_call_id,
                )
                tool_result = await uow.agents.get_tool_result(
                    plan.execution_id,
                    tool_call_id,
                )
                if (
                    tool_call is None
                    or tool_result is None
                    or getattr(tool_result, "commit_state", "PROVISIONAL")
                    != "COMMITTED"
                    or tool_result.invocation_id != tool_call.invocation_id
                    or tool_result.capability_id != tool_call.capability_id
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="STALE_RECONCILIATION_SNAPSHOT",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

            for action in actions:
                snapshot = pending_by_invocation.get(action.invocation_id)
                if (
                    snapshot is None
                    or snapshot.ordinal != action.ordinal
                    or snapshot.tool_call_id != action.tool_call_id
                    or snapshot.capability_id != action.capability_id
                    or snapshot.capability_version != action.capability_version
                    or snapshot.request_fingerprint != action.request_fingerprint
                    or snapshot.idempotency != action.idempotency.value
                    or snapshot.origin_client_id != plan.target_client_id
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="STALE_CHECKPOINT",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

                invocation = await uow.capability_invocations.get_record(
                    action.invocation_id
                )
                expected_outcome = (
                    action.expected_remote_outcome_state.value
                    if action.expected_remote_outcome_state is not None
                    else None
                )
                if (
                    invocation is None
                    or invocation.execution_id != plan.execution_id
                    or invocation.tool_call_id != action.tool_call_id
                    or invocation.capability_id != action.capability_id
                    or invocation.capability_version != action.capability_version
                    or invocation.request_fingerprint != action.request_fingerprint
                    or invocation.idempotency != action.idempotency.value
                    or invocation.owner_user_id != plan.target_user_id
                    or invocation.origin_client_id != plan.target_client_id
                    or invocation.revision != action.expected_invocation_revision
                    or invocation.state != action.expected_invocation_state.value
                    or invocation.remote_outcome_state != expected_outcome
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="STALE_RECONCILIATION_SNAPSHOT",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

                if action.action is ResumeInvocationActionKind.REUSE_COMMITTED:
                    tool_result = await uow.agents.get_tool_result(
                        plan.execution_id,
                        action.tool_call_id,
                    )
                    if (
                        invocation.state not in terminal_states
                        or invocation.remote_outcome_state
                        != RemoteOutcomeState.TERMINAL_COMMITTED.value
                        or tool_result is None
                        or getattr(tool_result, "commit_state", "PROVISIONAL")
                        != "COMMITTED"
                        or tool_result.invocation_id != action.invocation_id
                        or tool_result.capability_id != action.capability_id
                    ):
                        error = await self._reject_created_claim_in_uow(
                            uow,
                            claim,
                            code="STALE_RECONCILIATION_SNAPSHOT",
                            now_utc=now_utc,
                        )
                        await uow.commit()
                        return error
                elif action.action is ResumeInvocationActionKind.DISPATCH_NOT_DISPATCHED:
                    if (
                        invocation.state != CapabilityInvocationState.WAITING.value
                        or invocation.wait_reason
                        != CapabilityWaitReason.CONNECTION.value
                        or invocation.remote_outcome_state
                        != RemoteOutcomeState.NOT_DISPATCHED.value
                    ):
                        error = await self._reject_created_claim_in_uow(
                            uow,
                            claim,
                            code="STALE_RECONCILIATION_SNAPSHOT",
                            now_utc=now_utc,
                        )
                        await uow.commit()
                        return error
                elif action.action is ResumeInvocationActionKind.REPLAY_SAFE:
                    if (
                        invocation.state != CapabilityInvocationState.WAITING.value
                        or invocation.wait_reason
                        != CapabilityWaitReason.CONNECTION.value
                        or invocation.remote_outcome_state
                        not in {
                            RemoteOutcomeState.IN_FLIGHT.value,
                            RemoteOutcomeState.OUTCOME_UNKNOWN.value,
                        }
                        or invocation.idempotency not in safe_replay
                    ):
                        error = await self._reject_created_claim_in_uow(
                            uow,
                            claim,
                            code="STALE_RECONCILIATION_SNAPSHOT",
                            now_utc=now_utc,
                        )
                        await uow.commit()
                        return error

            previous_lease = renewed_lease = None
            state = execution.context_state or {}
            marked = isinstance(state, Mapping) and "_uar_fresh_lease" in state
            if marked or spec.lease_owner_instance_id is not None or spec.lease_seconds is not None:
                if (not marked or plan.task_id is None or plan.branch_id is None
                        or not isinstance(spec.lease_owner_instance_id, str)
                        or not spec.lease_owner_instance_id.strip()
                        or isinstance(spec.lease_seconds, bool)
                        or not isinstance(spec.lease_seconds, (int, float))
                        or not math.isfinite(spec.lease_seconds) or spec.lease_seconds <= 0):
                    await uow.rollback()
                    return ResumeClaimRejected("RESUME_CONFLICT", "Renewable Task resume authority required.")
                try:
                    previous_lease = RenewableTaskLease(**state["_uar_fresh_lease"])
                    released, _ = await uow.agents.lock_renewable_task_finish(plan.execution_id, previous_lease)
                    await uow.agents.require_released_task_source(released)
                    if previous_lease.task_id != plan.task_id or previous_lease.branch_id != plan.branch_id:
                        raise ValueError("Renewable resume scope changed.")
                    if previous_lease.grant_epoch is not None or catalog is not None:
                        if (context is None or context.identity.user_id != plan.target_user_id
                                or context.execution_id != plan.execution_id
                                or context.prepared_principal_fingerprint != spec.runner_principal_fingerprint
                                or spec.runner_principal_fingerprint != runner_principal_fingerprint(context.agent, context.identity)):
                            raise LeaseAuthorityConflictError("LEASE_RUNNER_GRANT_REJECTED", "Resume grant principal unavailable.")
                        await self._require_live_task_runner_grant_in_uow(uow, released, context, catalog)
                    renewed_lease = replace(previous_lease,
                        owner_instance_id=spec.lease_owner_instance_id,
                        lease_generation=previous_lease.lease_generation + 1)
                except (LeaseAuthorityConflictError, TypeError, ValueError):
                    await uow.rollback()
                    return ResumeClaimRejected("RESUME_CONFLICT", "Renewable resume scope changed.")
            if plan.task_id is not None:
                # Task authority was locked before WAIT expiry handling. Keep
                # that same lock through capacity/execution/activity writes.
                assert locked_task is not None

                # R7 resume may change current branch activity WAITING -> RUNNING.
                # Advance a semantic no-op Task activity epoch before
                # TaskBudget/execution writes so SQLite cannot commit a stale
                # reconciler snapshot after this authority wins. Do not expose
                # RUNNING until the execution CAS succeeds and the aggregate
                # reconciler derives it.
                activity_task = await uow.agents.compare_and_set_task(
                    plan.task_id,
                    int(locked_task.revision),
                    {
                        "status": str(locked_task.status),
                        "wait_reasons": list(
                            locked_task.wait_reasons or []
                        ),
                    },
                )
                if activity_task is None:
                    await uow.rollback()
                    return ResumeClaimDeferred(
                        "RESUME_CONFLICT",
                        "AgentTask activity epoch changed during resume.",
                        retryable=True,
                    )
                locked_task = activity_task

                await prepare_resume_capacity_in_uow(
                    uow,
                    task_id=plan.task_id,
                    execution_id=plan.execution_id,
                    source_revision=plan.expected_execution_revision,
                    delegated=plan.parent_execution_id is not None,
                    **({"renewable_lease": renewed_lease, "resume_claim_id": claim.claim_id}
                       if renewed_lease is not None else {}),
                )

            resume_values = {
                    "state": "RUNNING",
                    "wait_reason": None,
                    "wait_expires_at": None,
                    "bound_client_id": plan.target_client_id,
                    "bound_connection_id": plan.target_connection_id,
                    "started_at": now_utc,
            }
            if renewed_lease is not None:
                try:
                    updated_execution, consumed = await uow.agents.resume_renewable_task_execution(
                        plan.execution_id, plan.expected_execution_revision, plan.checkpoint_id,
                        resume_values, previous=previous_lease, lease=renewed_lease,
                        lease_seconds=spec.lease_seconds, claim_id=claim.claim_id, claim_revision=claim.revision,
                        principal_fingerprint=spec.runner_principal_fingerprint)
                except LeaseAuthorityConflictError:
                    await uow.rollback()
                    return ResumeClaimRejected("RESUME_CONFLICT", "Renewable resume fence lost.")
            else:
                updated_execution = await uow.agents.compare_and_set_waiting_execution(
                    plan.execution_id, plan.expected_execution_revision, plan.checkpoint_id,
                    "CONNECTION", resume_values)
            if updated_execution is None:
                await uow.rollback()
                return ResumeClaimRejected(
                    "RESUME_CONFLICT",
                    "AgentExecution claim CAS lost.",
                )

            if plan.task_id is not None:
                activity = await reconcile_multibranch_task_activity_in_uow(
                    uow,
                    task_id=plan.task_id,
                    locked_task=locked_task,
                )
                if activity is None:
                    await uow.rollback()
                    return ResumeClaimDeferred(
                        "RESUME_CONFLICT",
                        "AgentTask activity CAS lost during resume.",
                        retryable=True,
                    )

            consumed_revision = plan.expected_execution_revision + 1
            if renewed_lease is None:
                consumed = await uow.agents.compare_and_set_resume_claim(
                    claim.claim_id,
                    claim.revision,
                    ResumeClaimState.CREATED.value,
                    {
                        "state": ResumeClaimState.CONSUMED.value,
                        "consumed_at": now_utc,
                        "consumed_execution_revision": consumed_revision,
                    },
                )
            if consumed is None:
                await uow.rollback()
                return ResumeClaimRejected(
                    "STALE_RESUME_CLAIM",
                    "ResumeClaim consumption CAS lost.",
                )

            if renewed_lease is not None:
                try:
                    await uow.agents.lock_renewable_task_execution_lease(
                        plan.execution_id, **renewed_lease.fence())
                except LeaseAuthorityConflictError:
                    await uow.rollback()
                    return ResumeClaimRejected("RESUME_CONFLICT", "Renewable resume authority lost before commit.")
            result = ResumeClaimConsumeResult(
                claim_id=claim.claim_id,
                resume_request_id=claim.resume_request_id,
                execution_id=plan.execution_id,
                checkpoint_id=plan.checkpoint_id,
                source_execution_revision=plan.expected_execution_revision,
                consumed_execution_revision=consumed_revision,
                remaining_active_budget_seconds=float(remaining),
                bound_client_id=plan.target_client_id,
                bound_connection_id=plan.target_connection_id,
                already_consumed=False,
                renewable_lease=renewed_lease,
            )
            await uow.commit()
            return result

    async def consume_resume_claim(
        self,
        spec: ResumeClaimConsumeSpec,
        *, context=None, catalog=None,
    ) -> ResumeClaimConsumeResult:
        """Atomically acquire R7-F durable resume authority.

        The transaction revalidates the normalized checkpoint and every R7-D
        invocation snapshot, then couples TaskBudget reacquisition (when
        task-scoped), AgentExecution WAITING -> RUNNING and ResumeClaim
        CREATED -> CONSUMED.
        """

        for _ in range(8):
            try:
                outcome = await self._consume_resume_claim_once(spec, context=context, catalog=catalog)
                if isinstance(outcome, ResumeClaimDeferred):
                    # Activity-epoch / aggregate-activity conflicts are
                    # transactionally rolled back and retain the same CREATED
                    # claim + WAITING execution. Retry the exact claim/plan
                    # inside this bounded authority loop before surfacing a
                    # retryable conflict to transport.
                    continue
                if isinstance(outcome, ResumeClaimError):
                    raise outcome
                return outcome
            except IntegrityError:
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise ResumeClaimDeferred(
            "RESUME_CONFLICT",
            "ResumeClaim SQL conflicts exhausted.",
            retryable=True,
        )

    @staticmethod
    def _recovery_claim_matches_plan(
        record,
        spec: RecoveryActivationSpec,
    ) -> bool:
        plan = spec.plan
        return (
            record.resume_request_id == spec.resume_request_id
            and record.execution_id == plan.execution_id
            and record.checkpoint_id == plan.checkpoint_id
            and record.expected_execution_revision
            == plan.expected_execution_revision
            and record.plan_fingerprint == plan.plan_fingerprint
            and record.user_id == plan.resolved_recovery_principal
            and record.client_id == plan.target_client_id
            and record.connection_id == plan.target_connection_id
            and record.wait_reason == "RECOVERY"
            and normalize_resume_trigger_type(record.trigger_type)
            is ResumeTriggerType.SERVER_RECOVERY
        )

    async def _consume_recovery_claim_once(
        self,
        spec: RecoveryActivationSpec,
    ) -> RecoveryActivationResult | ResumeClaimError:
        plan = spec.plan
        now_utc = spec.activation_now_utc
        lease_expires_at = spec.activation_lease_expires_at
        owner_instance_id = spec.activation_owner_instance_id

        if (
            not isinstance(now_utc, datetime)
            or now_utc.tzinfo is None
            or now_utc.utcoffset() != timedelta(0)
        ):
            raise ValueError(
                "activation_now_utc must be a timezone-aware UTC datetime"
            )
        if (
            not isinstance(lease_expires_at, datetime)
            or lease_expires_at.tzinfo is None
            or lease_expires_at.utcoffset() != timedelta(0)
        ):
            raise ValueError(
                "activation_lease_expires_at must be a timezone-aware UTC datetime"
            )
        if lease_expires_at <= now_utc:
            raise ValueError(
                "activation_lease_expires_at must be later than activation_now_utc"
            )
        if not isinstance(owner_instance_id, str) or not owner_instance_id.strip():
            raise ValueError(
                "activation_owner_instance_id must be a non-empty string"
            )
        owner_instance_id = owner_instance_id.strip()

        if plan.target_trigger is not ResumeTriggerType.SERVER_RECOVERY:
            raise ResumeClaimRejected(
                "RECOVERY_TRIGGER_CONFLICT",
                "R12-F2 activation requires SERVER_RECOVERY.",
            )
        if recovery_plan_fingerprint(plan) != plan.plan_fingerprint:
            raise ResumeClaimRejected(
                "STALE_RECOVERY_PLAN",
                "RecoveryPlan fingerprint does not match its semantics.",
            )

        async with self.uow_factory() as uow:
            claim = await uow.agents.get_resume_claim(spec.claim_id)
            if claim is None:
                await uow.commit()
                return ResumeClaimRejected(
                    "STALE_RESUME_CLAIM",
                    "ResumeClaim does not exist.",
                )
            if not self._recovery_claim_matches_plan(claim, spec):
                await uow.commit()
                return ResumeClaimRejected(
                    "RESUME_REQUEST_CONFLICT",
                    "ResumeClaim semantics do not match the RecoveryPlan.",
                )

            if claim.state == ResumeClaimState.CONSUMED.value:
                metadata = dict(claim.metadata_json or {})
                handoff = metadata.get("r12_f2_activation_handoff")
                if not isinstance(handoff, dict):
                    await uow.commit()
                    return ResumeClaimRejected(
                        "STALE_RECOVERY_ACTIVATION",
                        "CONSUMED recovery claim lacks activation handoff proof.",
                    )
                try:
                    handoff_version = int(handoff["version"])
                    handoff_kind = str(handoff["kind"])
                    handoff_owner = str(
                        handoff["activation_owner_instance_id"]
                    )
                    handoff_generation = int(handoff["lease_generation"])
                    handoff_activation_now = datetime.fromisoformat(
                        str(handoff["activation_now_utc"])
                    )
                    handoff_expiry = datetime.fromisoformat(
                        str(handoff["lease_expires_at"])
                    )
                    handoff_revision = int(
                        handoff["consumed_execution_revision"]
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    await uow.commit()
                    return ResumeClaimRejected(
                        "STALE_RECOVERY_ACTIVATION",
                        "Recovery activation handoff proof is malformed.",
                    )

                execution = await uow.agents.get_execution(plan.execution_id)
                current_expiry = (
                    _utc_datetime(execution.lease_expires_at)
                    if execution is not None
                    else None
                )
                handoff_activation_now = _utc_datetime(
                    handoff_activation_now
                )
                handoff_expiry = _utc_datetime(handoff_expiry)
                expected_revision = plan.expected_execution_revision + 1
                expected_generation = (
                    int(plan.expected_unowned_lease_generation) + 1
                )
                if (
                    handoff_version != 1
                    or handoff_kind != "SERVER_RECOVERY_ACTIVATION"
                    or handoff_owner != owner_instance_id
                    or handoff_revision != expected_revision
                    or handoff_generation != expected_generation
                    or handoff_activation_now is None
                    or handoff_activation_now >= handoff_expiry
                    or handoff_expiry != lease_expires_at
                    or claim.consumed_execution_revision != expected_revision
                    or str(handoff.get("execution_id") or "")
                    != plan.execution_id
                    or str(handoff.get("checkpoint_id") or "")
                    != plan.checkpoint_id
                    or str(handoff.get("recovery_fingerprint") or "")
                    != plan.recovery_fingerprint
                    or str(handoff.get("recovery_plan_fingerprint") or "")
                    != plan.plan_fingerprint
                    or execution is None
                    or str(execution.state) != "RUNNING"
                    or int(execution.revision) != expected_revision
                    or str(execution.current_checkpoint_id or "")
                    != plan.checkpoint_id
                    or str(execution.owner_instance_id or "")
                    != handoff_owner
                    or int(execution.lease_generation) != handoff_generation
                    or current_expiry != handoff_expiry
                    or handoff_expiry is None
                    or handoff_expiry <= now_utc
                ):
                    await uow.commit()
                    return ResumeClaimRejected(
                        "STALE_RECOVERY_ACTIVATION",
                        "Committed recovery activation no longer owns the exact lease.",
                    )
                if "_server_memory_binding" in (execution.request or {}):
                    await uow.commit()
                    return ResumeClaimRejected(
                        "RECOVERY_MEMORY_SELECTION_UNSUPPORTED",
                        "Selected Memory recovery has not been admitted.",
                    )
                if {"_uar_recovery_source", "_uar_fresh_lease"}.intersection(execution.context_state or {}):
                    checkpoint = await uow.agents.get_execution_checkpoint(plan.checkpoint_id)
                    try:
                        previous = uow.agents.validated_marked_recovery_source(
                            execution, checkpoint, activated=True,
                        )
                        if previous is None:
                            raise LeaseAuthorityConflictError(
                                "RECOVERY_SOURCE_PROVENANCE_CONFLICT", "Recovery source missing.",
                            )
                        await self._lock_recovery_grant(
                            uow, execution, previous, principal=plan.resolved_recovery_principal,
                        )
                    except LeaseAuthorityConflictError:
                        await uow.rollback()
                        return ResumeClaimRejected(
                            "RECOVERY_GRANT_REPROOF_REQUIRED", "Recovery authority changed.",
                        )
                result = RecoveryActivationResult(
                    claim_id=claim.claim_id,
                    resume_request_id=claim.resume_request_id,
                    execution_id=plan.execution_id,
                    checkpoint_id=plan.checkpoint_id,
                    source_execution_revision=plan.expected_execution_revision,
                    consumed_execution_revision=expected_revision,
                    activation_owner_instance_id=handoff_owner,
                    lease_generation=handoff_generation,
                    lease_expires_at=handoff_expiry,
                    already_consumed=True,
                )
                await uow.commit()
                return result

            if claim.state == ResumeClaimState.EXPIRED.value:
                await uow.commit()
                return ResumeClaimRejected(
                    "CLAIM_EXPIRED",
                    "ResumeClaim expired.",
                )
            if claim.state == ResumeClaimState.REJECTED.value:
                code = claim.rejection_code or "STALE_RESUME_CLAIM"
                await uow.commit()
                return ResumeClaimRejected(code, code)
            if (
                claim.state != ResumeClaimState.CREATED.value
                or int(claim.revision) != int(spec.expected_claim_revision)
            ):
                await uow.commit()
                return ResumeClaimRejected(
                    "STALE_RESUME_CLAIM",
                    "ResumeClaim state/revision is stale.",
                )

            claim_expires_at = _utc_datetime(claim.claim_expires_at)
            if claim_expires_at is None or now_utc >= claim_expires_at:
                expired = await uow.agents.compare_and_set_resume_claim(
                    claim.claim_id,
                    claim.revision,
                    ResumeClaimState.CREATED.value,
                    {
                        "state": ResumeClaimState.EXPIRED.value,
                        "expired_at": now_utc,
                    },
                )
                if expired is None:
                    await uow.rollback()
                    return ResumeClaimDeferred(
                        "RECOVERY_ACTIVATION_CONFLICT",
                        "ResumeClaim changed while expiring.",
                        retryable=True,
                    )
                await uow.commit()
                return ResumeClaimRejected(
                    "CLAIM_EXPIRED",
                    "ResumeClaim expired.",
                )

            execution = await uow.agents.get_execution(plan.execution_id)
            if (
                execution is None
                or str(execution.state) != "WAITING"
                or str(execution.wait_reason or "") != "RECOVERY"
                or int(execution.revision)
                != int(plan.expected_execution_revision)
                or str(execution.current_checkpoint_id or "")
                != plan.checkpoint_id
                or execution.owner_instance_id is not None
                or execution.lease_expires_at is not None
                or int(execution.lease_generation)
                != int(plan.expected_unowned_lease_generation)
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="RECOVERY_ACTIVATION_CONFLICT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            # The durable request can differ from the snapshot used by the planner.
            # Reject before reacquiring capacity or advancing the execution.
            if "_server_memory_binding" in (execution.request or {}):
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="RECOVERY_MEMORY_SELECTION_UNSUPPORTED", now_utc=now_utc,
                )
                await uow.commit()
                return error

            if (
                str(execution.session_id) != plan.session_id
                or str(execution.agent_id) != plan.agent_id
                or execution.task_id != plan.task_id
                or execution.branch_id != plan.branch_id
                or execution.parent_execution_id != plan.parent_execution_id
                or execution.retry_of_execution_id
                != plan.retry_of_execution_id
                or execution.base_execution_id != plan.base_execution_id
                or execution.base_checkpoint_id != plan.base_checkpoint_id
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="RECOVERY_LINEAGE_CONFLICT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            checkpoint = await uow.agents.get_execution_checkpoint(
                plan.checkpoint_id
            )
            if (
                checkpoint is None
                or str(checkpoint.execution_id) != plan.execution_id
                or int(checkpoint.execution_revision)
                != int(plan.expected_execution_revision)
                or str(checkpoint.session_id) != plan.session_id
                or checkpoint.task_id != plan.task_id
                or checkpoint.branch_id != plan.branch_id
                or int(checkpoint.iteration) != int(plan.iteration)
                or str(checkpoint.wait_reason) != "RECOVERY"
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="STALE_CHECKPOINT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            execution_wait_expires_at = _utc_datetime(
                execution.wait_expires_at
            )
            checkpoint_wait_expires_at = _utc_datetime(
                checkpoint.wait_expires_at
            )
            plan_wait_expires_at = _utc_datetime(plan.wait_expires_at)
            if not (
                execution_wait_expires_at
                == checkpoint_wait_expires_at
                == plan_wait_expires_at
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="STALE_CHECKPOINT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error
            if plan_wait_expires_at is not None:
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="RECOVERY_WAIT_TTL_UNRELEASED",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            remaining = checkpoint.remaining_active_budget_seconds
            if (
                remaining is None
                or not math.isfinite(float(remaining))
                or float(remaining) <= 0.0
                or float(remaining)
                != float(plan.remaining_active_budget_seconds)
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="RECOVERY_ACTIVE_BUDGET_CONFLICT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            checkpoint_metadata = dict(checkpoint.metadata_json or {})
            receipt = checkpoint_metadata.get("r12_recovery_receipt")
            fingerprint = str(
                checkpoint_metadata.get("r12_recovery_fingerprint") or ""
            )
            if (
                not isinstance(receipt, dict)
                or fingerprint != plan.recovery_fingerprint
                or recovery_safe_point_fingerprint(dict(receipt))
                != plan.recovery_fingerprint
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="RECOVERY_FINGERPRINT_CONFLICT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            try:
                marked_source_lease = uow.agents.validated_marked_recovery_source(
                    execution, checkpoint,
                )
            except LeaseAuthorityConflictError as exc:
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="RECOVERY_SOURCE_PROVENANCE_CONFLICT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error
            try:
                await self._lock_recovery_grant(
                    uow, execution, marked_source_lease, principal=plan.resolved_recovery_principal,
                )
            except LeaseAuthorityConflictError:
                error = await self._reject_created_claim_in_uow(
                    uow, claim, code="RECOVERY_GRANT_REPROOF_REQUIRED",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error
            recovered_renewable_lease = None
            if marked_source_lease is not None:
                recovered_renewable_lease = RenewableTaskLease(**{
                    **marked_source_lease.marker(),
                    "owner_instance_id": owner_instance_id,
                    "lease_generation": int(plan.expected_unowned_lease_generation) + 1,
                })

            session = await uow.agents.get_session(plan.session_id)
            principal = (
                str(getattr(session, "owner_user_id", "") or "")
                if session is not None
                else ""
            )
            if principal != plan.resolved_recovery_principal:
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="FOREIGN_PRINCIPAL",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            locked_task = None
            locked_budget = None
            if plan.task_id is not None:
                locked_task = await uow.agents.get_task_for_update(plan.task_id)
                if (
                    locked_task is None
                    or str(locked_task.session_id) != plan.session_id
                    or str(locked_task.created_by)
                    != plan.resolved_recovery_principal
                    or str(locked_task.status) in _TASK_TERMINAL_STATES
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="TASK_TERMINAL",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

                locked_budget = await uow.agents.get_task_budget_for_update(
                    plan.task_id
                )
                if (
                    locked_budget is None
                    or str(locked_budget.state) != "OPEN"
                    or plan.task_budget_incarnation_generation is None
                    or int(locked_budget.incarnation_generation)
                    != int(plan.task_budget_incarnation_generation)
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="TASK_BUDGET_CONFLICT",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

                if plan.branch_id is not None:
                    locked_branch = await uow.agents.get_task_branch_for_update(
                        plan.branch_id
                    )
                    if (
                        locked_branch is None
                        or str(locked_branch.task_id) != plan.task_id
                        or str(locked_branch.resolution_state) != "OPEN"
                        or str(locked_branch.current_execution_id or "")
                        != plan.execution_id
                    ):
                        error = await self._reject_created_claim_in_uow(
                            uow,
                            claim,
                            code="BRANCH_NOT_OPEN",
                            now_utc=now_utc,
                        )
                        await uow.commit()
                        return error
            elif (
                plan.task_revision is not None
                or plan.task_budget_incarnation_generation is not None
                or plan.task_budget_revision is not None
                or plan.branch_id is not None
                or plan.branch_revision is not None
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="RECOVERY_LINEAGE_CONFLICT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            pending = await uow.agents.list_checkpoint_pending_invocations(
                plan.checkpoint_id
            )
            actions = tuple(plan.invocation_actions)
            if (
                len(pending) != len(actions)
                or [str(item.invocation_id) for item in pending]
                != [item.invocation_id for item in actions]
            ):
                error = await self._reject_created_claim_in_uow(
                    uow,
                    claim,
                    code="STALE_RECONCILIATION_SNAPSHOT",
                    now_utc=now_utc,
                )
                await uow.commit()
                return error

            action_tool_call_ids = {
                item.tool_call_id for item in actions
            }
            for tool_call_id in plan.ordered_tool_call_ids:
                if tool_call_id in action_tool_call_ids:
                    continue
                tool_call = await uow.agents.get_tool_call(
                    plan.execution_id,
                    tool_call_id,
                )
                tool_result = await uow.agents.get_tool_result(
                    plan.execution_id,
                    tool_call_id,
                )
                if (
                    tool_call is None
                    or tool_result is None
                    or getattr(tool_result, "commit_state", "PROVISIONAL")
                    != "COMMITTED"
                    or tool_result.invocation_id != tool_call.invocation_id
                    or tool_result.capability_id != tool_call.capability_id
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="STALE_RECONCILIATION_SNAPSHOT",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

            for snapshot, action in zip(pending, actions):
                if (
                    int(snapshot.ordinal) != int(action.ordinal)
                    or str(snapshot.tool_call_id) != action.tool_call_id
                    or str(snapshot.capability_id) != action.capability_id
                    or snapshot.capability_version
                    != action.capability_version
                    or snapshot.request_fingerprint
                    != action.request_fingerprint
                    or str(snapshot.idempotency) != action.idempotency.value
                    or snapshot.origin_client_id != action.origin_client_id
                    or snapshot.origin_connection_id
                    != action.origin_connection_id
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="STALE_CHECKPOINT",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

                invocation = await uow.capability_invocations.get_record(
                    action.invocation_id
                )
                expected_outcome = (
                    action.expected_remote_outcome_state.value
                    if action.expected_remote_outcome_state is not None
                    else None
                )
                if (
                    invocation is None
                    or str(invocation.execution_id) != plan.execution_id
                    or str(invocation.tool_call_id) != action.tool_call_id
                    or str(invocation.capability_id) != action.capability_id
                    or invocation.capability_version
                    != action.capability_version
                    or invocation.request_fingerprint
                    != action.request_fingerprint
                    or str(invocation.kind) != action.kind.value
                    or str(invocation.execution_mode)
                    != action.execution_mode.value
                    or str(invocation.idempotency)
                    != action.idempotency.value
                    or invocation.owner_user_id
                    != plan.resolved_recovery_principal
                    or invocation.origin_client_id
                    != action.origin_client_id
                    or (
                        action.origin_connection_id is not None
                        and invocation.connection_id
                        != action.origin_connection_id
                    )
                    or int(invocation.revision)
                    != int(action.expected_invocation_revision)
                    or str(invocation.state)
                    != action.expected_invocation_state.value
                    or invocation.remote_outcome_state != expected_outcome
                ):
                    error = await self._reject_created_claim_in_uow(
                        uow,
                        claim,
                        code="STALE_RECONCILIATION_SNAPSHOT",
                        now_utc=now_utc,
                    )
                    await uow.commit()
                    return error

                if action.action is ResumeInvocationActionKind.REUSE_COMMITTED:
                    tool_result = await uow.agents.get_tool_result(
                        plan.execution_id,
                        action.tool_call_id,
                    )
                    if (
                        tool_result is None
                        or getattr(tool_result, "commit_state", "PROVISIONAL")
                        != "COMMITTED"
                        or tool_result.invocation_id != action.invocation_id
                        or tool_result.capability_id != action.capability_id
                    ):
                        error = await self._reject_created_claim_in_uow(
                            uow,
                            claim,
                            code="STALE_RECONCILIATION_SNAPSHOT",
                            now_utc=now_utc,
                        )
                        await uow.commit()
                        return error

            if plan.task_id is not None:
                assert locked_task is not None
                activity_task = await uow.agents.compare_and_set_task(
                    plan.task_id,
                    int(locked_task.revision),
                    {
                        "status": str(locked_task.status),
                        "wait_reasons": list(locked_task.wait_reasons or []),
                    },
                )
                if activity_task is None:
                    await uow.rollback()
                    return ResumeClaimDeferred(
                        "RECOVERY_ACTIVATION_CONFLICT",
                        "AgentTask activity epoch changed during recovery activation.",
                        retryable=True,
                    )
                locked_task = activity_task

                await prepare_resume_capacity_in_uow(
                    uow,
                    task_id=plan.task_id,
                    execution_id=plan.execution_id,
                    source_revision=plan.expected_execution_revision,
                    delegated=plan.parent_execution_id is not None,
                    **({
                        "renewable_lease": recovered_renewable_lease,
                        "resume_claim_id": claim.claim_id,
                    } if recovered_renewable_lease is not None else {}),
                )

            updated_execution = await uow.agents.compare_and_set_waiting_execution(
                plan.execution_id,
                plan.expected_execution_revision,
                plan.checkpoint_id,
                "RECOVERY",
                {
                    "state": "RUNNING",
                    "wait_reason": None,
                    "wait_expires_at": None,
                    "bound_client_id": plan.target_client_id,
                    "bound_connection_id": plan.target_connection_id,
                    "started_at": now_utc,
                },
            )
            if updated_execution is None:
                await uow.rollback()
                return ResumeClaimDeferred(
                    "RECOVERY_ACTIVATION_CONFLICT",
                    "AgentExecution recovery activation CAS lost.",
                    retryable=True,
                )

            leased_execution = await uow.agents.acquire_execution_lease(
                plan.execution_id,
                owner_instance_id=owner_instance_id,
                now_utc=now_utc,
                lease_expires_at=lease_expires_at,
            )
            expected_generation = (
                int(plan.expected_unowned_lease_generation) + 1
            )
            if (
                leased_execution is None
                or str(leased_execution.owner_instance_id or "")
                != owner_instance_id
                or int(leased_execution.lease_generation)
                != expected_generation
                or _utc_datetime(leased_execution.lease_expires_at)
                != lease_expires_at
            ):
                await uow.rollback()
                return ResumeClaimDeferred(
                    "RECOVERY_ACTIVATION_CONFLICT",
                    "Fresh recovery execution lease acquisition lost.",
                    retryable=True,
                )

            consumed_revision = plan.expected_execution_revision + 1
            metadata = dict(claim.metadata_json or {})
            metadata["r12_f2_activation_handoff"] = {
                "version": 1,
                "kind": "SERVER_RECOVERY_ACTIVATION",
                "execution_id": plan.execution_id,
                "checkpoint_id": plan.checkpoint_id,
                "recovery_fingerprint": plan.recovery_fingerprint,
                "recovery_plan_fingerprint": plan.plan_fingerprint,
                "activation_owner_instance_id": owner_instance_id,
                "activation_now_utc": now_utc.isoformat(),
                "lease_generation": expected_generation,
                "lease_expires_at": lease_expires_at.isoformat(),
                "consumed_execution_revision": consumed_revision,
            }
            consumed = await uow.agents.compare_and_set_resume_claim(
                claim.claim_id,
                claim.revision,
                ResumeClaimState.CREATED.value,
                {
                    "state": ResumeClaimState.CONSUMED.value,
                    "consumed_at": now_utc,
                    "consumed_execution_revision": consumed_revision,
                    "metadata_json": metadata,
                },
            )
            if consumed is None:
                await uow.rollback()
                return ResumeClaimDeferred(
                    "RECOVERY_ACTIVATION_CONFLICT",
                    "ResumeClaim consumption CAS lost.",
                    retryable=True,
                )

            if plan.task_id is not None:
                activity = await reconcile_multibranch_task_activity_in_uow(
                    uow,
                    task_id=plan.task_id,
                    locked_task=locked_task,
                )
                if activity is None:
                    await uow.rollback()
                    return ResumeClaimDeferred(
                        "RECOVERY_ACTIVATION_CONFLICT",
                        "AgentTask activity CAS lost during recovery activation.",
                        retryable=True,
                    )

            # B5: no marked Task may commit a legacy R12-F2 activation.
            # Mint the new renewable marker and SQL-only seed only after the
            # same UoW has consumed the recovery claim and booked capacity.
            if recovered_renewable_lease is not None:
                await uow.agents.bind_recovered_marked_task_runner(
                    plan.execution_id,
                    lease=recovered_renewable_lease,
                    claim_id=claim.claim_id,
                    recovery_fingerprint=plan.recovery_fingerprint,
                )

            result = RecoveryActivationResult(
                claim_id=claim.claim_id,
                resume_request_id=claim.resume_request_id,
                execution_id=plan.execution_id,
                checkpoint_id=plan.checkpoint_id,
                source_execution_revision=plan.expected_execution_revision,
                consumed_execution_revision=consumed_revision,
                activation_owner_instance_id=owner_instance_id,
                lease_generation=expected_generation,
                lease_expires_at=lease_expires_at,
                already_consumed=False,
            )
            await uow.commit()
            return result

    async def consume_recovery_claim(
        self,
        spec: RecoveryActivationSpec,
    ) -> RecoveryActivationResult:
        """Atomically activate one R12-F2 SERVER_RECOVERY ResumeClaim.

        The single transaction revalidates the immutable recovery plan,
        TaskBudget incarnation and invocation snapshots, stages any task
        resume-capacity writes, publishes WAITING(RECOVERY) -> RUNNING,
        acquires the fresh R12-C execution lease, records a versioned durable
        activation handoff, consumes the existing ResumeClaim and commits once.
        """

        for _ in range(8):
            try:
                outcome = await self._consume_recovery_claim_once(spec)
                if isinstance(outcome, ResumeClaimDeferred):
                    continue
                if isinstance(outcome, ResumeClaimError):
                    raise outcome
                return outcome
            except IntegrityError:
                continue
            except OperationalError as exc:
                message = str(exc).lower()
                if "locked" in message or "busy" in message:
                    continue
                raise

        raise ResumeClaimDeferred(
            "RECOVERY_ACTIVATION_CONFLICT",
            "SERVER_RECOVERY claim SQL conflicts exhausted.",
            retryable=True,
        )

    async def backfill_legacy_inline_checkpoints(
        self,
        *,
        limit: int | None = None,
        scan_limit: int | None = None,
        conversion_after=None,
        validation_after=None,
    ) -> CheckpointBackfillResult:
        """Run one bounded R11-D LEGACY_INLINE -> DUAL convergence batch."""

        if limit is not None and limit <= 0:
            raise ValueError("limit must be positive")
        if scan_limit is not None and scan_limit <= 0:
            raise ValueError("scan_limit must be positive")
        async with self.uow_factory() as uow:
            result = await backfill_legacy_inline_checkpoints_in_uow(
                uow,
                limit=limit,
                scan_limit=scan_limit,
                conversion_after=conversion_after,
                validation_after=validation_after,
            )
            await uow.commit()
            return result

    async def load_pending_resume_tickets(
        self,
        *,
        owner_user_id: str,
        client_id: str,
    ) -> tuple[dict[str, Any], ...]:
        """Read only canonical normalized WAITING tickets for one client."""

        async with self.uow_factory() as uow:
            executions = await uow.agents.list_waiting_executions_for_client(
                owner_user_id=owner_user_id,
                client_id=client_id,
            )
            tickets: list[dict[str, Any]] = []
            for execution in executions:
                checkpoint_id = getattr(execution, "current_checkpoint_id", None)
                if not checkpoint_id:
                    continue
                checkpoint = await uow.agents.get_execution_checkpoint(checkpoint_id)
                if (
                    checkpoint is None
                    or checkpoint.execution_id != execution.id
                    or checkpoint.execution_revision != execution.revision
                ):
                    raise ExecutionConflictError(
                        "AgentExecution current normalized checkpoint is missing or stale."
                    )
                pending = await uow.agents.list_checkpoint_pending_invocations(
                    checkpoint_id
                )
                tickets.append(
                    build_waiting_ticket_payload(
                        execution,
                        checkpoint,
                        pending,
                    )
                )
            await uow.commit()
            return tuple(tickets)

    async def load_current_checkpoint(
        self,
        execution_id: str,
    ) -> DurableExecutionCheckpoint | None:
        """Load only the normalized checkpoint named by AgentExecution."""

        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(execution_id)
            if execution is None:
                await uow.commit()
                return None
            checkpoint_id = getattr(execution, "current_checkpoint_id", None)
            if not checkpoint_id:
                await uow.commit()
                return None
            checkpoint = await uow.agents.get_execution_checkpoint(checkpoint_id)
            if (
                checkpoint is None
                or checkpoint.execution_id != execution.id
                or checkpoint.execution_revision != execution.revision
            ):
                raise ExecutionConflictError(
                    "AgentExecution current normalized checkpoint is missing or stale."
                )
            result = self._checkpoint_contract(checkpoint)
            await uow.commit()
            return result

    async def load_checkpoint_pending_invocations(
        self,
        checkpoint_id: str,
    ) -> tuple[CheckpointPendingInvocation, ...]:
        async with self.uow_factory() as uow:
            checkpoint = await uow.agents.get_execution_checkpoint(checkpoint_id)
            if checkpoint is None:
                await uow.commit()
                return ()
            rows = await uow.agents.list_checkpoint_pending_invocations(
                checkpoint_id
            )
            result = tuple(
                self._pending_invocation_contract(item)
                for item in rows
            )
            await uow.commit()
            return result

    async def load_committed_checkpoint_transcript(
        self,
        execution_id: str,
        checkpoint_id: str,
        *,
        active_tool_call_ids: tuple[str, ...] = (),
    ) -> tuple[dict[str, Any], ...]:
        """Return the R7-C safe prefix for one normalized checkpoint."""

        active_ids = set(active_tool_call_ids)
        async with self.uow_factory() as uow:
            checkpoint = await uow.agents.get_execution_checkpoint(checkpoint_id)
            if checkpoint is None or checkpoint.execution_id != execution_id:
                raise ExecutionConflictError(
                    "Normalized checkpoint does not belong to execution."
                )
            try:
                materialized = await materialize_checkpoint_transcript_in_uow(
                    uow,
                    checkpoint,
                )
            except CheckpointTranscriptMaterializationError as exc:
                raise ExecutionConflictError(str(exc)) from exc

            outward_messages = (
                [dict(item) for item in checkpoint.transcript_snapshot]
                if checkpoint.transcript_snapshot is not None
                else [item.model_dump(mode="json") for item in materialized]
            )
            if len(outward_messages) != len(materialized):
                raise ExecutionConflictError(
                    "TRANSCRIPT_REPRESENTATION_CORRUPT: "
                    "checkpoint transcript length changed during materialization."
                )

            result: list[dict[str, Any]] = []
            for item, outward in zip(materialized, outward_messages):
                if item.role != "tool":
                    result.append(outward)
                    continue
                tool_call_id = item.tool_call_id
                if not tool_call_id or tool_call_id in active_ids:
                    continue
                durable = await uow.agents.get_tool_result(
                    execution_id,
                    tool_call_id,
                )
                if (
                    durable is None
                    or getattr(durable, "commit_state", "PROVISIONAL")
                    != "COMMITTED"
                ):
                    continue
                result.append(
                    {
                        "role": "tool",
                        "content": (
                            durable.output
                            if durable.success
                            else {
                                "error_code": durable.error_code,
                                "error_message": durable.error_message,
                            }
                        ),
                        "tool_calls": [],
                        "name": durable.capability_id,
                        "tool_call_id": durable.tool_call_id,
                        "metadata": {
                            "success": durable.success,
                            "retryable": durable.retryable,
                        },
                    }
                )
            await uow.commit()
            return tuple(result)

    @staticmethod
    async def _restore_resume_counters_in_uow(uow, context):
        durable_iterations = await uow.agents.list_iterations(
            context.execution_id
        )
        usage_totals: dict[str, int | float] = {}
        for iteration in durable_iterations:
            response = getattr(iteration, "inference_response", None)
            raw_usage = (
                dict(response.get("usage") or {})
                if isinstance(response, dict)
                else {}
            )
            for key, value in raw_usage.items():
                if isinstance(value, bool) or not isinstance(
                    value, (int, float)
                ):
                    continue
                usage_totals[key] = usage_totals.get(key, 0) + value
        context.usage = InferenceUsage.model_validate(usage_totals)

        durable_tool_calls = await uow.agents.list_tool_calls(
            context.execution_id
        )
        context.tool_calls_used = len(durable_tool_calls)
        retry_attempts_used = 0
        for tool_call in durable_tool_calls:
            result = await uow.agents.get_tool_result(
                context.execution_id,
                tool_call.tool_call_id,
            )
            if result is None:
                continue
            attempt = getattr(result, "attempt", 1)
            if isinstance(attempt, int) and not isinstance(attempt, bool):
                retry_attempts_used += max(0, attempt - 1)
        context.retry_attempts_used = retry_attempts_used


    async def prepare_resume_plan_context(
        self,
        plan: ResumePlan,
        *,
        identity: Identity,
        limits: AgentExecutionLimits | None = None,
        agent=None,
        clock: ExecutionClock | None = None,
    ) -> AgentExecutionContext:
        """Reconstruct the exact read-only R7-D context before claim consume.

        This method never acquires execution authority. It exists so R7-G can
        reserve process-local ownership using the same cancellation scope
        before F3 atomically consumes the ResumeClaim.
        """

        if resume_plan_fingerprint(plan) != plan.plan_fingerprint:
            raise ExecutionConflictError(
                "STALE_RESUME_PLAN: plan fingerprint does not match semantics."
            )
        if identity.user_id != plan.target_user_id:
            raise ExecutionConflictError(
                "FOREIGN_PRINCIPAL: resume identity differs from plan."
            )
        if not plan.target_client_id or not plan.target_connection_id:
            raise ExecutionConflictError(
                "CONNECTION_NOT_READY: resume plan has no K2 identity."
            )

        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(plan.execution_id)
            if execution is None:
                raise ExecutionConflictError(
                    f"Unknown AgentExecution: {plan.execution_id}"
                )
            if (
                str(execution.state) != "WAITING"
                or execution.revision != plan.expected_execution_revision
                or execution.current_checkpoint_id != plan.checkpoint_id
                or str(execution.wait_reason) != "CONNECTION"
            ):
                raise ExecutionConflictError(
                    "STALE_RESUME_PLAN: execution is no longer the planned "
                    "WAITING authority."
                )
            if (
                execution.session_id != plan.session_id
                or execution.agent_id != plan.agent_id
                or execution.task_id != plan.task_id
                or execution.branch_id != plan.branch_id
                or execution.parent_execution_id != plan.parent_execution_id
                or execution.retry_of_execution_id != plan.retry_of_execution_id
                or execution.base_execution_id != plan.base_execution_id
                or execution.base_checkpoint_id != plan.base_checkpoint_id
                or execution.correlation_id != plan.correlation_id
            ):
                raise ExecutionConflictError(
                    "STALE_RESUME_PLAN: execution lineage differs from plan."
                )

            checkpoint = await uow.agents.get_execution_checkpoint(
                plan.checkpoint_id
            )
            if (
                checkpoint is None
                or checkpoint.execution_id != plan.execution_id
                or checkpoint.execution_revision
                != plan.expected_execution_revision
                or checkpoint.session_id != plan.session_id
                or checkpoint.task_id != plan.task_id
                or checkpoint.branch_id != plan.branch_id
                or checkpoint.iteration != plan.iteration
                or checkpoint.wait_reason != "CONNECTION"
                or checkpoint.origin_client_id != plan.target_client_id
            ):
                raise ExecutionConflictError(
                    "STALE_CHECKPOINT: normalized checkpoint differs from plan."
                )

            execution_remaining = getattr(
                execution,
                "remaining_active_budget_seconds",
                None,
            )
            checkpoint_remaining = getattr(
                checkpoint,
                "remaining_active_budget_seconds",
                None,
            )
            if (
                execution_remaining is None
                or checkpoint_remaining is None
                or float(execution_remaining)
                != float(plan.remaining_active_budget_seconds)
                or float(checkpoint_remaining)
                != float(plan.remaining_active_budget_seconds)
            ):
                raise ExecutionConflictError(
                    "STALE_RESUME_PLAN: active budget differs from checkpoint."
                )
            if (
                _utc_datetime(getattr(execution, "wait_expires_at", None))
                != _utc_datetime(plan.wait_expires_at)
                or _utc_datetime(getattr(checkpoint, "wait_expires_at", None))
                != _utc_datetime(plan.wait_expires_at)
            ):
                raise ExecutionConflictError(
                    "STALE_CHECKPOINT: wait expiry differs from plan."
                )

            state = getattr(execution, "context_state", None) or {}
            restored_limits = limits or AgentExecutionLimits.model_validate(
                state.get("limits", {})
            )
            metadata = dict(state.get("metadata", {}) or {})
            metadata["client_id"] = plan.target_client_id
            metadata["r7_resume_plan_fingerprint"] = plan.plan_fingerprint

            context = AgentExecutionContext.create(
                execution_id=plan.execution_id,
                agent_id=plan.agent_id,
                session_id=plan.session_id,
                correlation_id=plan.correlation_id,
                identity=identity,
                limits=restored_limits,
                request_id=plan.request_id,
                chat_turn_id=AgentExecutionContext.read_chat_turn_id(state, execution.id),
                task_id=plan.task_id,
                branch_id=plan.branch_id,
                parent_execution_id=plan.parent_execution_id,
                retry_of_execution_id=plan.retry_of_execution_id,
                base_execution_id=plan.base_execution_id,
                base_checkpoint_id=plan.base_checkpoint_id,
                workflow_id=state.get("workflow_id"),
                connection_id=plan.target_connection_id,
                agent=agent,
                input=dict(execution.request or {}),
                metadata=metadata,
                causation_id=state.get("causation_id"),
                trace_id=plan.trace_id,
                remaining_active_budget_seconds=(
                    plan.remaining_active_budget_seconds
                ),
                wait_expires_at=plan.wait_expires_at,
                clock=clock,
                activate_budget=False,
            )
            context.iteration = plan.iteration

            # Execution-scoped budgets/accounting survive process restart.
            # A reconnect must not mint fresh retry capacity or discard model
            # usage accumulated before the WAITING checkpoint.
            await self._restore_resume_counters_in_uow(uow, context)

            context.resume_transcript = [
                item.model_dump(mode="json")
                for item in plan.transcript_snapshot
            ]
            # Canonical R7-F4 never sends pending calls through the legacy
            # ordinary execute_capability() resume path.
            context.resume_pending_tool_calls = []
            context.resume_revision = plan.expected_execution_revision
            context.prepared_principal_fingerprint = runner_principal_fingerprint(context.agent, context.identity)
            await uow.commit()
            return context

    async def prepare_recovery_plan_context(
        self,
        plan: RecoveryPlan,
        activation: RecoveryActivationResult,
        *,
        identity: Identity,
        limits: AgentExecutionLimits | None = None,
        agent=None,
        clock: ExecutionClock | None = None,
    ) -> AgentExecutionContext:
        """Reconstruct exact R12-F3 local context after F2 activation.

        This is a read-only handoff. RecoveryPlan + RecoveryActivationResult
        remain the execution authority; no ResumePlan/ResumeClaim surrogate is
        manufactured and no durable transition is performed here.
        """

        if recovery_plan_fingerprint(plan) != plan.plan_fingerprint:
            raise ExecutionConflictError(
                "STALE_RECOVERY_PLAN: plan fingerprint does not match semantics."
            )
        if plan.target_trigger is not ResumeTriggerType.SERVER_RECOVERY:
            raise ExecutionConflictError(
                "RECOVERY_TRIGGER_CONFLICT: SERVER_RECOVERY is required."
            )
        if str(identity.user_id or "") != plan.resolved_recovery_principal:
            raise ExecutionConflictError(
                "FOREIGN_PRINCIPAL: recovery identity differs from plan."
            )
        if (
            activation.execution_id != plan.execution_id
            or activation.checkpoint_id != plan.checkpoint_id
            or activation.source_execution_revision
            != plan.expected_execution_revision
            or activation.consumed_execution_revision
            != plan.expected_execution_revision + 1
            or activation.lease_generation
            != plan.expected_unowned_lease_generation + 1
            or not str(activation.activation_owner_instance_id or "").strip()
        ):
            raise ExecutionConflictError(
                "STALE_RECOVERY_ACTIVATION: activation differs from plan."
            )
        activation_expiry = _utc_datetime(activation.lease_expires_at)
        now_utc = _utc_datetime(
            clock.now_utc() if clock is not None else datetime.now(timezone.utc)
        )
        if (
            activation_expiry is None
            or now_utc is None
            or activation_expiry <= now_utc
        ):
            raise ExecutionConflictError(
                "STALE_RECOVERY_ACTIVATION: activation lease is expired."
            )

        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(plan.execution_id)
            if execution is None:
                raise ExecutionConflictError(
                    f"Unknown AgentExecution: {plan.execution_id}"
                )
            durable_expiry = _utc_datetime(
                getattr(execution, "lease_expires_at", None)
            )
            if (
                str(execution.state) != "RUNNING"
                or int(execution.revision)
                != activation.consumed_execution_revision
                or str(execution.current_checkpoint_id or "")
                != plan.checkpoint_id
                or str(execution.owner_instance_id or "")
                != activation.activation_owner_instance_id
                or int(execution.lease_generation)
                != activation.lease_generation
                or durable_expiry != activation_expiry
                or durable_expiry is None
                or durable_expiry <= now_utc
                or execution.wait_reason is not None
                or execution.wait_expires_at is not None
                or execution.bound_client_id != plan.target_client_id
                or execution.bound_connection_id != plan.target_connection_id
            ):
                raise ExecutionConflictError(
                    "STALE_RECOVERY_AUTHORITY: RUNNING lease handoff changed."
                )
            if (
                execution.session_id != plan.session_id
                or execution.agent_id != plan.agent_id
                or execution.task_id != plan.task_id
                or execution.branch_id != plan.branch_id
                or execution.parent_execution_id != plan.parent_execution_id
                or execution.retry_of_execution_id
                != plan.retry_of_execution_id
                or execution.base_execution_id != plan.base_execution_id
                or execution.base_checkpoint_id != plan.base_checkpoint_id
            ):
                raise ExecutionConflictError(
                    "STALE_RECOVERY_PLAN: execution lineage differs from plan."
                )

            checkpoint = await uow.agents.get_execution_checkpoint(
                plan.checkpoint_id
            )
            if (
                checkpoint is None
                or checkpoint.execution_id != plan.execution_id
                or int(checkpoint.execution_revision)
                != plan.expected_execution_revision
                or checkpoint.session_id != plan.session_id
                or checkpoint.task_id != plan.task_id
                or checkpoint.branch_id != plan.branch_id
                or int(checkpoint.iteration) != int(plan.iteration)
                or str(checkpoint.wait_reason) != "RECOVERY"
            ):
                raise ExecutionConflictError(
                    "STALE_RECOVERY_CHECKPOINT: checkpoint differs from plan."
                )
            checkpoint_metadata = dict(
                getattr(checkpoint, "metadata_json", None) or {}
            )
            if (
                str(
                    checkpoint_metadata.get(
                        "r12_recovery_fingerprint"
                    )
                    or ""
                )
                != plan.recovery_fingerprint
            ):
                raise ExecutionConflictError(
                    "STALE_RECOVERY_CHECKPOINT: recovery fingerprint changed."
                )

            execution_remaining = getattr(
                execution, "remaining_active_budget_seconds", None
            )
            checkpoint_remaining = getattr(
                checkpoint, "remaining_active_budget_seconds", None
            )
            if (
                execution_remaining is None
                or checkpoint_remaining is None
                or float(execution_remaining)
                != float(plan.remaining_active_budget_seconds)
                or float(checkpoint_remaining)
                != float(plan.remaining_active_budget_seconds)
            ):
                raise ExecutionConflictError(
                    "STALE_RECOVERY_PLAN: active budget differs from checkpoint."
                )

            state = getattr(execution, "context_state", None) or {}
            restored_limits = limits or AgentExecutionLimits.model_validate(
                state.get("limits", {})
            )
            metadata = dict(state.get("metadata", {}) or {})
            metadata["client_id"] = plan.target_client_id
            metadata["r12_recovery_plan_fingerprint"] = plan.plan_fingerprint
            metadata["r12_recovery_fingerprint"] = plan.recovery_fingerprint
            metadata["r12_activation_owner_instance_id"] = (
                activation.activation_owner_instance_id
            )
            metadata["r12_activation_lease_generation"] = (
                activation.lease_generation
            )
            metadata["r12_activation_lease_expires_at"] = (
                activation_expiry.isoformat()
            )

            context = AgentExecutionContext.create(
                execution_id=plan.execution_id,
                agent_id=plan.agent_id,
                session_id=plan.session_id,
                correlation_id=execution.correlation_id,
                identity=identity,
                limits=restored_limits,
                request_id=state.get("request_id"),
                task_id=plan.task_id,
                branch_id=plan.branch_id,
                parent_execution_id=plan.parent_execution_id,
                retry_of_execution_id=plan.retry_of_execution_id,
                base_execution_id=plan.base_execution_id,
                base_checkpoint_id=plan.base_checkpoint_id,
                workflow_id=state.get("workflow_id"),
                connection_id=plan.target_connection_id,
                agent=agent,
                input=dict(execution.request or {}),
                metadata=metadata,
                causation_id=state.get("causation_id"),
                trace_id=state.get("trace_id"),
                remaining_active_budget_seconds=(
                    plan.remaining_active_budget_seconds
                ),
                wait_expires_at=None,
                clock=clock,
                activate_budget=False,
            )
            context.iteration = plan.iteration

            if "_uar_recovery_source" in (execution.context_state or {}):
                previous = uow.agents.validated_marked_recovery_source(
                    execution, checkpoint, activated=True,
                )
                await self._lock_recovery_grant(
                    uow, execution, previous, principal=plan.resolved_recovery_principal, context=context,
                )
            durable_iterations = await uow.agents.list_iterations(
                plan.execution_id
            )
            usage_totals: dict[str, int | float] = {}
            for iteration in durable_iterations:
                response = getattr(iteration, "inference_response", None)
                raw_usage = (
                    dict(response.get("usage") or {})
                    if isinstance(response, dict)
                    else {}
                )
                for key, value in raw_usage.items():
                    if isinstance(value, bool) or not isinstance(
                        value, (int, float)
                    ):
                        continue
                    usage_totals[key] = usage_totals.get(key, 0) + value
            context.usage = InferenceUsage.model_validate(usage_totals)

            durable_tool_calls = await uow.agents.list_tool_calls(
                plan.execution_id
            )
            context.tool_calls_used = len(durable_tool_calls)
            retry_attempts_used = 0
            for tool_call in durable_tool_calls:
                result = await uow.agents.get_tool_result(
                    plan.execution_id,
                    tool_call.tool_call_id,
                )
                if result is None:
                    continue
                attempt = getattr(result, "attempt", 1)
                if isinstance(attempt, int) and not isinstance(attempt, bool):
                    retry_attempts_used += max(0, attempt - 1)
            context.retry_attempts_used = retry_attempts_used
            context.resume_transcript = [
                item.model_dump(mode="json")
                for item in plan.transcript_snapshot
            ]
            context.resume_pending_tool_calls = []
            context.resume_revision = activation.consumed_execution_revision
            await uow.commit()
            return context

    async def resume_execution(
        self,
        execution_id: str,
        *,
        identity: Identity | None = None,
        limits: AgentExecutionLimits | None = None,
        agent=None,
        clock: ExecutionClock | None = None,
    ) -> AgentExecutionContext | None:
        async with self.uow_factory() as uow:
            execution = await uow.agents.get_execution(execution_id)
            if execution is None:
                await uow.commit()
                return None

            try:
                safe_point = await reconstruct_r7c_safe_point_in_uow(
                    uow,
                    execution,
                )
            except SafePointReconstructionError as exc:
                raise ExecutionConflictError(str(exc)) from exc

            # Ordinary R7 resume still requires the current checkpoint to be
            # the same semantic revision.  R12-E alone may consume an older
            # checkpoint as an immutable prefix for a stale RUNNING revision.
            checkpoint_id = getattr(execution, "current_checkpoint_id", None)
            if (
                checkpoint_id
                and safe_point.checkpoint_revision
                != int(execution.revision)
            ):
                raise ExecutionConflictError(
                    "AgentExecution current checkpoint is missing or stale."
                )

            resume_transcript = [
                dict(item) for item in safe_point.transcript_snapshot
            ]
            pending_tool_calls = [
                {
                    "execution_id": item.execution_id,
                    "iteration": safe_point.iteration_number,
                    "invocation_id": item.invocation_id,
                    "tool_call_id": item.tool_call_id,
                    "capability_id": item.capability_id,
                    "arguments": item.arguments,
                    "connection_id": (
                        (getattr(item, "extra_metadata", None) or {}).get(
                            "connection_id"
                        )
                    ),
                    "metadata": {
                        **dict(getattr(item, "extra_metadata", None) or {}),
                        "iteration_id": item.iteration_id,
                        "persisted_status": item.status,
                    },
                }
                for item in safe_point.ordered_tool_calls
            ]

            state = getattr(execution, "context_state", None) or {}
            restored_limits = limits or AgentExecutionLimits.model_validate(
                state.get("limits", {})
            )
            context = AgentExecutionContext.create(
                execution_id=execution.id,
                agent_id=execution.agent_id,
                session_id=execution.session_id,
                correlation_id=execution.correlation_id,
                identity=identity or Identity(
                    user_id="resume",
                    auth_type="api_key",
                    scopes={"*"},
                ),
                limits=restored_limits,
                request_id=state.get("request_id"),
                task_id=execution.task_id,
                branch_id=getattr(execution, "branch_id", None),
                parent_execution_id=getattr(
                    execution,
                    "parent_execution_id",
                    state.get("parent_execution_id"),
                ),
                retry_of_execution_id=getattr(
                    execution, "retry_of_execution_id", None
                ),
                base_execution_id=getattr(execution, "base_execution_id", None),
                base_checkpoint_id=getattr(execution, "base_checkpoint_id", None),
                workflow_id=state.get("workflow_id"),
                agent=agent,
                input=execution.request,
                metadata=state.get("metadata", {}),
                causation_id=state.get("causation_id"),
                trace_id=state.get("trace_id"),
                connection_id=state.get("connection_id"),
                remaining_active_budget_seconds=getattr(
                    execution,
                    "remaining_active_budget_seconds",
                    None,
                ),
                wait_expires_at=getattr(execution, "wait_expires_at", None),
                clock=clock,
                # Rehydration is read-only timing reconstruction.  Do not
                # consume active budget until the WAITING -> RUNNING CAS wins.
                activate_budget=False,
            )
            context.iteration = safe_point.iteration_number
            context.resume_transcript = resume_transcript
            context.resume_pending_tool_calls = pending_tool_calls
            context.resume_revision = getattr(execution, "revision", 0)
            await uow.commit()
            return context

    async def terminalize_legacy_task_and_reject_resume_claims(
        self,
        task_id: str,
        *,
        allowed_source_states,
        target_state: str,
        values: Dict[str, Any] | None = None,
    ):
        """Atomically terminalize one legacy no-TaskBudget Task and its claims.

        This is deliberately narrow: it is only for service-less coordinator
        terminal durability.  A TaskBudget row means authority belongs to
        TaskBudgetService and therefore fails closed here.
        """

        target_state = str(target_state)
        if target_state not in _TASK_TERMINAL_STATES:
            raise ValueError(
                "target_state must be COMPLETED, FAILED or CANCELLED"
            )
        allowed = {str(item) for item in allowed_source_states}
        if not allowed:
            raise ValueError("allowed_source_states must not be empty")
        normalized = _normalize_json_fields(
            dict(values or {}),
            _TASK_JSON_FIELDS,
            path="agent_tasks",
        )
        normalized["status"] = target_state

        for _ in range(8):
            try:
                async with self.uow_factory() as uow:
                    task = await uow.agents.lock_task_gc_serialization_fence(
                        task_id
                    )
                    if task is None:
                        await uow.rollback()
                        raise LookupError(f"Unknown AgentTask: {task_id}")

                    budget = await uow.agents.get_task_budget_for_update(task_id)
                    if budget is not None:
                        await uow.rollback()
                        raise TaskConflictError(
                            "Legacy terminalization encountered a TaskBudget."
                        )

                    current_state = str(task.status)
                    if current_state in _TASK_TERMINAL_STATES:
                        await uow.commit()
                        return task
                    if current_state not in allowed:
                        await uow.rollback()
                        raise TaskConflictError(
                            f"AgentTask {task_id} is {current_state}, "
                            f"expected one of {sorted(allowed)}"
                        )

                    claims = (
                        await uow.agents
                        .list_created_resume_claims_for_task_for_update(task_id)
                    )
                    updated_task = await uow.agents.compare_and_set_task(
                        task_id,
                        int(task.revision),
                        normalized,
                    )
                    if updated_task is None:
                        await uow.rollback()
                        continue

                    now_utc = datetime.now(timezone.utc)
                    claim_conflict = False
                    for claim in claims:
                        changed = await uow.agents.compare_and_set_resume_claim(
                            claim.claim_id,
                            int(claim.revision),
                            ResumeClaimState.CREATED.value,
                            {
                                "state": ResumeClaimState.REJECTED.value,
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

        raise TaskConflictError(
            f"Legacy AgentTask terminalization conflicts exhausted for {task_id}"
        )

    async def update_task(self, task_id: str, values: Dict[str, Any]):
        values = _normalize_json_fields(
            values, _TASK_JSON_FIELDS, path="agent_tasks"
        )
        async with self.uow_factory() as uow:
            record = await uow.agents.update_task(task_id, values)
            await uow.commit()
            return record

    async def load_fork_admission_by_execution(self, execution_id: str):
        async with self.uow_factory() as uow:
            record = await uow.agents.get_task_fork_admission_by_execution(
                execution_id
            )
            await uow.commit()
            return record
