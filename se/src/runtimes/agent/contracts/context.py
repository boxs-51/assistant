from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Dict, Mapping, Optional

from ....domain.schemas.agent import AgentDefinition
from ....domain.schemas.agent_execution import AgentExecutionLimits, MAX_AGENT_PROPOSED_TASK_SECONDS
from ....domain.schemas.identity import Identity
from .clock import ExecutionClock, SystemExecutionClock
from .inference import InferenceUsage


if TYPE_CHECKING:
    from ...capability.contracts.invocation import CapabilityInvocation


@dataclass(frozen=True, slots=True)
class ParentToolDispatch:
    parent: AgentExecutionContext
    iteration_id: str
    fence: Mapping[str, Any]
    invocation: CapabilityInvocation
    check_binding: Callable[[], None] | None


class UnknownActiveBudgetError(RuntimeError):
    """Active execution budget is unknown and must not be regenerated."""


class ExecutionContextSeedError(RuntimeError):
    code = "EXECUTION_CONTEXT_SEED_CONFLICT"

    def __init__(self, message: str) -> None:
        super().__init__(f"{self.code}: {message}")


class _UnsetActiveBudget:
    pass


_UNSET_ACTIVE_BUDGET = _UnsetActiveBudget()


def _normalize_active_budget(value: float) -> float:
    normalized = float(value)
    if not math.isfinite(normalized) or normalized < 0:
        raise ValueError(
            "remaining_active_budget_seconds must be a finite non-negative value"
        )
    return normalized


@dataclass(slots=True)
class AgentExecutionContext:
    """Request scope for one agent execution.

    R4-A2 keeps the legacy ``deadline`` attribute as the process-local active
    monotonic deadline. Durable state stores a remaining duration instead.
    """

    execution_id: str
    agent_id: str
    session_id: str
    correlation_id: str
    identity: Identity
    limits: AgentExecutionLimits

    request_id: str | None = None
    task_id: str | None = None
    branch_id: str | None = None
    parent_execution_id: str | None = None
    retry_of_execution_id: str | None = None
    base_execution_id: str | None = None
    base_checkpoint_id: str | None = None
    workflow_id: str | None = None
    connection_id: str | None = None
    agent: AgentDefinition | None = None
    input: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    # Process-local proof for a synchronous Agent-to-Agent call. Never serialized.
    _parent_dispatch: ParentToolDispatch | None = field(default=None, init=False, repr=False, compare=False)

    clock: ExecutionClock = field(
        default_factory=SystemExecutionClock,
        repr=False,
        compare=False,
    )
    started_monotonic: float = 0.0
    deadline: float | None = None
    remaining_active_budget_seconds: float | None = None
    wait_expires_at: datetime | None = None
    iteration_deadline_monotonic: float | None = None
    iteration: int = 0
    tool_calls_used: int = 0
    retry_attempts_used: int = 0
    usage: InferenceUsage = field(default_factory=InferenceUsage)
    causation_id: str | None = None
    trace_id: str | None = None
    branch_base_transcript: list[Dict[str, Any]] | None = None
    branch_runtime_seed_fingerprint: str | None = None
    resume_transcript: list[Dict[str, Any]] = field(default_factory=list)
    resume_pending_tool_calls: list[Dict[str, Any]] = field(default_factory=list)
    resume_revision: int | None = None
    prepared_principal_fingerprint: str | None = None
    waiting_checkpoint_transcript: list[Dict[str, Any]] = field(
        default_factory=list
    )
    waiting_pending_invocations: list[Dict[str, Any]] = field(
        default_factory=list
    )
    waiting_origin_connection_id: str | None = None
    cancellation_event: asyncio.Event = field(default_factory=asyncio.Event)
    chat_turn_id: str | None = None
    _tool_budget_lock: asyncio.Lock = field(
        default_factory=asyncio.Lock,
        init=False,
        repr=False,
    )
    _retry_budget_lock: asyncio.Lock = field(
        default_factory=asyncio.Lock,
        init=False,
        repr=False,
    )

    def chat_turn_state(self) -> dict[str, Any]:
        if not self.chat_turn_id:
            return {}
        return {"chat_turn_binding": {
            "execution_id": self.execution_id, "turn_id": self.chat_turn_id,
        }}

    @staticmethod
    def read_chat_turn_id(state: dict[str, Any] | None, execution_id: str) -> str | None:
        binding = (state or {}).get("chat_turn_binding")
        if not isinstance(binding, dict) or binding.get("execution_id") != execution_id:
            return None
        turn_id = binding.get("turn_id")
        return turn_id if isinstance(turn_id, str) and turn_id else None

    @classmethod
    def create(
        cls,
        *,
        execution_id: str,
        agent_id: str,
        session_id: str,
        correlation_id: str,
        identity: Identity,
        limits: AgentExecutionLimits,
        request_id: str | None = None,
        chat_turn_id: str | None = None,
        task_id: str | None = None,
        branch_id: str | None = None,
        parent_execution_id: str | None = None,
        retry_of_execution_id: str | None = None,
        base_execution_id: str | None = None,
        base_checkpoint_id: str | None = None,
        workflow_id: str | None = None,
        connection_id: str | None = None,
        agent: AgentDefinition | None = None,
        input: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        causation_id: str | None = None,
        trace_id: str | None = None,
        branch_base_transcript: Optional[list[Dict[str, Any]]] = None,
        branch_runtime_seed_fingerprint: str | None = None,
        remaining_active_budget_seconds: (
            float | None | _UnsetActiveBudget
        ) = _UNSET_ACTIVE_BUDGET,
        clock: ExecutionClock | None = None,
        wait_expires_at: datetime | None = None,
        activate_budget: bool = True,
        now_monotonic: float | None = None,
    ) -> "AgentExecutionContext":
        execution_clock = clock or SystemExecutionClock()
        started = (
            execution_clock.monotonic()
            if now_monotonic is None
            else float(now_monotonic)
        )

        if remaining_active_budget_seconds is _UNSET_ACTIVE_BUDGET:
            remaining_budget = _normalize_active_budget(
                limits.timeout_seconds
            )
        elif remaining_active_budget_seconds is None:
            # Explicit None means legacy/unknown durable provenance.  Do not
            # silently mint a fresh configured timeout.
            remaining_budget = None
        else:
            remaining_budget = _normalize_active_budget(
                remaining_active_budget_seconds
            )

        active_deadline = (
            None
            if remaining_budget is None or not activate_budget
            else started + remaining_budget
        )

        return cls(
            execution_id=execution_id,
            agent_id=agent_id,
            session_id=session_id,
            correlation_id=correlation_id,
            identity=identity,
            limits=limits,
            request_id=request_id,
            chat_turn_id=chat_turn_id,
            task_id=task_id,
            branch_id=branch_id,
            parent_execution_id=parent_execution_id,
            retry_of_execution_id=retry_of_execution_id,
            base_execution_id=base_execution_id,
            base_checkpoint_id=base_checkpoint_id,
            workflow_id=workflow_id,
            connection_id=connection_id,
            agent=agent,
            input=dict(input or {}),
            metadata=dict(metadata or {}),
            clock=execution_clock,
            started_monotonic=started,
            deadline=active_deadline,
            remaining_active_budget_seconds=remaining_budget,
            wait_expires_at=wait_expires_at,
            causation_id=causation_id,
            trace_id=trace_id,
            branch_base_transcript=(
                None
                if branch_base_transcript is None
                else [dict(item) for item in branch_base_transcript]
            ),
            branch_runtime_seed_fingerprint=branch_runtime_seed_fingerprint,
        )

    def validate_context_seed(self) -> None:
        """Reject ambiguous R7 RESUME + R8 FORK transcript authority."""
        if self.branch_base_transcript is None:
            if self.branch_runtime_seed_fingerprint is not None:
                raise ExecutionContextSeedError(
                    "FORK seed fingerprint exists without branch transcript."
                )
            return
        if not self.branch_runtime_seed_fingerprint:
            raise ExecutionContextSeedError(
                "FORK branch transcript has no runtime seed fingerprint."
            )
        if (
            self.resume_revision is not None
            or self.resume_transcript
            or self.resume_pending_tool_calls
        ):
            raise ExecutionContextSeedError(
                "FORK branch seed and R7 resume seed are mutually exclusive."
            )

    @property
    def active_deadline_monotonic(self) -> float | None:
        """Explicit R4 name for the legacy process-local ``deadline``."""
        return self.deadline

    @active_deadline_monotonic.setter
    def active_deadline_monotonic(self, value: float | None) -> None:
        self.deadline = value

    @property
    def active_budget_running(self) -> bool:
        return self.deadline is not None

    @property
    def remaining_active_seconds(self) -> float | None:
        """Return live remaining budget, or the frozen durable duration."""
        if self.deadline is not None:
            return max(0.0, self.deadline - self.clock.monotonic())
        return self.remaining_active_budget_seconds

    @property
    def remaining_iteration_seconds(self) -> float:
        """Return the current iteration envelope bounded by execution time."""
        execution_remaining = self.remaining_seconds
        if self.iteration_deadline_monotonic is None:
            return execution_remaining
        iteration_remaining = max(
            0.0,
            self.iteration_deadline_monotonic - self.clock.monotonic(),
        )
        return min(execution_remaining, iteration_remaining)

    @property
    def iteration_timed_out(self) -> bool:
        return (
            self.iteration_deadline_monotonic is not None
            and self.remaining_iteration_seconds <= 0.0
            and not self.timed_out
        )

    def begin_iteration_budget(self) -> float:
        """Start one process-local iteration deadline.

        The deadline is never persisted. After restart a resumed pending tool
        batch receives a new iteration envelope bounded by the reconstructed
        execution budget.
        """
        execution_remaining = self.remaining_seconds
        configured = getattr(
            self.limits,
            "iteration_timeout_seconds",
            None,
        )
        budget = (
            execution_remaining
            if configured is None
            else max(
                0.0,
                min(execution_remaining, float(configured)),
            )
        )
        self.iteration_deadline_monotonic = (
            self.clock.monotonic() + budget
        )
        return budget

    def clear_iteration_budget(self) -> None:
        self.iteration_deadline_monotonic = None

    def remaining_for_operation(
        self,
        timeout_seconds: float | None,
    ) -> float:
        """Clamp an operation by execution + iteration + local timeout."""
        remaining = self.remaining_iteration_seconds
        if timeout_seconds is None:
            return remaining
        return max(0.0, min(remaining, float(timeout_seconds)))

    @property
    def remaining_seconds(self) -> float:
        """Remaining execution time clamped by the task wall-clock deadline.

        Unknown legacy budget fails closed as zero instead of becoming
        unbounded or regenerating ``limits.timeout_seconds``.
        """
        remaining = self.remaining_active_seconds
        if remaining is None:
            return 0.0
        task_deadline = self.metadata.get("task_deadline_at")
        if task_deadline is not None:
            task_remaining = float(task_deadline) - self.clock.now_utc().timestamp()
            remaining = min(remaining, max(0.0, task_remaining))
        return remaining

    def configure_time_budget(self, values: dict[str, Any]) -> dict[str, float]:
        """Apply an Agent proposal without extending the task's hard deadline."""
        if self.task_id is not None or not self.metadata.get("agent_time_budget_enabled"):
            raise ValueError("Agent time budget proposals are unavailable.")

        configured_deadline = self.metadata.get("task_deadline_at")
        proposal = values.get("task_seconds")
        if configured_deadline is None:
            if proposal is None:
                raise ValueError("The first proposal requires task_seconds.")
            task_seconds = float(proposal)
            maximum = min(MAX_AGENT_PROPOSED_TASK_SECONDS, float(self.metadata["task_max_timeout_seconds"]))
            if not math.isfinite(task_seconds) or not 0 < task_seconds <= maximum:
                raise ValueError("task_seconds exceeds the allowed task time.")
            started_at = float(self.metadata["task_started_at"])
            configured_deadline = started_at + task_seconds
            if configured_deadline <= self.clock.now_utc().timestamp():
                raise ValueError("The proposed task deadline has already passed.")
        elif proposal is not None:
            raise ValueError("The task deadline cannot be reset.")

        allocations: dict[str, float] = {}
        for argument, field_name in (
            ("iteration_seconds", "iteration_timeout_seconds"),
            ("inference_seconds", "inference_timeout_seconds"),
            ("tool_seconds", "tool_timeout_seconds"),
        ):
            if argument not in values:
                continue
            amount = float(values[argument])
            if not math.isfinite(amount) or amount <= 0:
                raise ValueError(f"{argument} must be positive and finite.")
            if amount > min(MAX_AGENT_PROPOSED_TASK_SECONDS, float(self.metadata["task_max_timeout_seconds"])):
                raise ValueError(f"{argument} exceeds the allowed task time.")
            allocations[field_name] = amount

        if self.metadata.get("task_deadline_at") is None:
            self.metadata["task_deadline_at"] = configured_deadline
            self.metadata["task_proposed_seconds"] = task_seconds
        self.limits.timeout_seconds = float(self.metadata["task_proposed_seconds"])
        for field_name, amount in allocations.items():
            setattr(self.limits, field_name, amount)

        task_remaining = max(
            0.0, float(configured_deadline) - self.clock.now_utc().timestamp()
        )
        self.deadline = self.clock.monotonic() + task_remaining
        self.remaining_active_budget_seconds = task_remaining
        return {
            "task_remaining_seconds": task_remaining,
            "iteration_seconds": self.limits.iteration_timeout_seconds,
            "inference_seconds": self.limits.inference_timeout_seconds,
            "tool_seconds": self.limits.tool_timeout_seconds,
        }

    @property
    def timed_out(self) -> bool:
        return self.remaining_seconds <= 0.0

    @property
    def task_timed_out(self) -> bool:
        deadline = self.metadata.get("task_deadline_at")
        return (
            deadline is not None
            and self.clock.now_utc().timestamp() >= float(deadline)
        )

    @property
    def cancelled(self) -> bool:
        return self.cancellation_event.is_set()

    def cancel(self) -> None:
        self.cancellation_event.set()

    def freeze_active_budget(self) -> float | None:
        """Freeze active elapsed-time consumption into a durable duration."""
        remaining = self.remaining_active_seconds
        self.remaining_active_budget_seconds = remaining
        self.deadline = None
        self.clear_iteration_budget()
        return remaining

    def restore_active_budget(
        self,
        remaining_active_budget_seconds: (
            float | None | _UnsetActiveBudget
        ) = _UNSET_ACTIVE_BUDGET,
    ) -> float:
        """Start an active monotonic deadline from a known remaining duration."""
        if remaining_active_budget_seconds is not _UNSET_ACTIVE_BUDGET:
            if remaining_active_budget_seconds is None:
                self.remaining_active_budget_seconds = None
            else:
                self.remaining_active_budget_seconds = _normalize_active_budget(
                    remaining_active_budget_seconds
                )

        remaining = self.remaining_active_budget_seconds
        if remaining is None:
            self.deadline = None
            raise UnknownActiveBudgetError(
                "Cannot restore Agent execution with unknown active budget."
            )

        self.deadline = self.clock.monotonic() + remaining
        return remaining

    def next_iteration(self) -> int:
        self.iteration += 1
        return self.iteration

    def record_tool_calls(self, count: int = 1) -> int:
        if count < 0:
            raise ValueError("tool call count increment must be non-negative")
        self.tool_calls_used += count
        return self.tool_calls_used

    async def reserve_tool_call(self) -> bool:
        """Atomically reserve one tool-call budget slot before execution."""
        async with self._tool_budget_lock:
            if self.tool_calls_used >= self.limits.max_tool_calls:
                return False
            self.tool_calls_used += 1
            return True

    async def reserve_retry_attempt(self) -> bool:
        """Atomically reserve one execution-scoped retry attempt.

        The initial tool execution is not counted here. Only additional
        attempts caused by retry policy consume this budget.
        """
        async with self._retry_budget_lock:
            if self.retry_attempts_used >= self.limits.max_retry_attempts:
                return False
            self.retry_attempts_used += 1
            return True

    def ensure_active(self) -> None:
        if self.cancelled:
            raise asyncio.CancelledError
        if self.timed_out:
            raise TimeoutError("Agent execution deadline exceeded.")

    def remaining_for(self, timeout_seconds: float | None) -> float:
        remaining = self.remaining_seconds
        if timeout_seconds is None:
            return remaining
        return max(0.0, min(remaining, float(timeout_seconds)))

    def record_usage(self, **values: int | float) -> None:
        data = self.usage.model_dump()
        for key, value in values.items():
            data[key] = data.get(key, 0) + value
        self.usage = InferenceUsage.model_validate(data)
