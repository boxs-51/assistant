from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Sequence

from ..contracts.context import AgentExecutionContext
from ..contracts.tool import (
    ToolExecutionPort,
    ToolExecutionRequest,
    ToolExecutionResult,
)
from ..contracts.resume import ResumeInvocationAction
from ...capability.contracts.error import (
    CapabilityContinuationDispatchGuardError,
)


RetryDecider = Callable[[ToolExecutionResult, int], bool]
ContinuationPreDispatchPrepare = Callable[
    [Any], Awaitable[ResumeInvocationAction]
]
ContinuationCanonicalDispatchGuard = Callable[
    [Any, Any, str, str | None, str | None],
    Awaitable[None],
]


@dataclass
class _ExecutionEntry:
    task: asyncio.Task[ToolExecutionResult]
    fingerprint: str
    waiters: int = 0
    cancel_requested: bool = False
    cleanup_task: asyncio.Task[None] | None = None


@dataclass(frozen=True)
class _CompletedEntry:
    result: ToolExecutionResult
    fingerprint: str


class AgentToolExecutionCoordinator(ToolExecutionPort):
    """Canonical orchestration boundary for agent tool execution.

    The coordinator owns batch-level invariants: request validation, duplicate
    detection, bounded scheduling, deterministic result ordering, and optional
    retry policy.

    Duplicate execution protection is scoped to the lifetime of this
    coordinator and keyed by execution_id + invocation_id. This prevents
    concurrent duplicate dispatches without introducing persistence into
    Phase 5.6.
    """

    def __init__(
        self,
        executor: ToolExecutionPort,
        *,
        retry_decider: RetryDecider | None = None,
        max_attempts: int | None = None,
        max_completed_entries: int | None = None,
    ) -> None:
        if max_attempts is not None and max_attempts < 1:
            raise ValueError("max_attempts must be >= 1 when provided.")
        if max_completed_entries is not None and max_completed_entries < 1:
            raise ValueError("max_completed_entries must be >= 1 when provided.")
        self._executor = executor
        self._retry_decider = retry_decider or self._never_retry
        self._max_attempts = max_attempts
        self._max_completed_entries = max_completed_entries
        self._inflight: dict[tuple[str, str], _ExecutionEntry] = {}
        self._completed: dict[
            tuple[str, str],
            _CompletedEntry,
        ] = {}
        self._ledger_lock = asyncio.Lock()

    @property
    def supports_initial_dispatch_guard(self) -> bool:
        return getattr(self._executor, "supports_initial_dispatch_guard", False) is True

    def _record_completed(
        self,
        key: tuple[str, str],
        entry: _CompletedEntry,
    ) -> None:
        """Record completed result with LRU bounded retention."""
        if key in self._completed:
            del self._completed[key]
        self._completed[key] = entry
        if (
            self._max_completed_entries is not None
            and len(self._completed) > self._max_completed_entries
        ):
            first_key = next(iter(self._completed))
            del self._completed[first_key]

    async def _run_execution(
        self,
        key: tuple[str, str],
        fingerprint: str,
        context: AgentExecutionContext,
        request: ToolExecutionRequest,
    ) -> ToolExecutionResult:
        """Run execution task and guarantee result commit to completed ledger."""
        result = await self._execute_once_or_retry(context, request)
        async with self._ledger_lock:
            self._record_completed(key, _CompletedEntry(result, fingerprint))
            current = self._inflight.get(key)
            if current is not None and current.task is asyncio.current_task():
                self._inflight.pop(key, None)
        return result

    async def execute(
        self,
        context: AgentExecutionContext,
        request: ToolExecutionRequest,
    ) -> ToolExecutionResult:
        self._validate_request(context, request)

        key = (request.execution_id, request.invocation_id)
        fingerprint = self._request_fingerprint(request)

        while True:
            cleanup_task: asyncio.Task[None] | None = None

            async with self._ledger_lock:
                completed = self._completed.get(key)
                if completed is not None:
                    if completed.fingerprint != fingerprint:
                        raise ValueError(
                            "Conflicting request for existing invocation_id."
                        )
                    # Touch to update LRU order
                    self._completed[key] = self._completed.pop(key)
                    return completed.result

                existing = self._inflight.get(key)
                if existing is not None:
                    if existing.fingerprint != fingerprint:
                        raise ValueError(
                            "Conflicting request for in-flight invocation_id."
                        )

                    if existing.cancel_requested:
                        cleanup_task = existing.task
                    else:
                        existing.waiters += 1
                        task = existing.task
                else:
                    task = asyncio.create_task(
                        self._run_execution(key, fingerprint, context, request),
                        name=(
                            f"tool:{request.execution_id}:"
                            f"{request.invocation_id}"
                        ),
                    )
                    self._inflight[key] = _ExecutionEntry(
                        task=task,
                        fingerprint=fingerprint,
                        waiters=1,
                    )

            if cleanup_task is None:
                break

            await asyncio.gather(
                cleanup_task,
                return_exceptions=True,
            )

            async with self._ledger_lock:
                current = self._inflight.get(key)
                if current is not None and current.task is cleanup_task:
                    self._inflight.pop(key, None)

        try:
            result = await self._await_with_cancellation(
                context,
                task,
            )
        except BaseException:
            async with self._ledger_lock:
                current = self._inflight.get(key)
                cleanup_task_to_await: asyncio.Task[None] | None = None
                if current is not None and current.task is task:
                    current.waiters -= 1
                    if current.waiters <= 0:
                        if (
                            current.cleanup_task is None
                            or current.cleanup_task.done()
                        ):
                            current.cleanup_task = asyncio.create_task(
                                self._cleanup_cancelled_entry(
                                    key,
                                    task,
                                ),
                                name=(
                                    f"tool-cleanup:{request.execution_id}:"
                                    f"{request.invocation_id}"
                                ),
                            )
                        cleanup_task_to_await = current.cleanup_task

            if cleanup_task_to_await is not None:
                await asyncio.gather(
                    cleanup_task_to_await,
                    return_exceptions=True,
                )
            raise

        async with self._ledger_lock:
            current = self._inflight.get(key)
            if current is not None and current.task is task:
                current.waiters -= 1
                if task.done():
                    self._inflight.pop(key, None)
                    self._record_completed(
                       key,
                       _CompletedEntry(
                           result=result,
                           fingerprint=fingerprint,
                        ),
                    )

        return result

    async def _cleanup_cancelled_entry(
        self,
        key: tuple[str, str],
        task: asyncio.Task[ToolExecutionResult],
    ) -> None:
        """Cancel a shared task only after already-scheduled callers can join.

        ``asyncio.create_task()`` only schedules a caller; it does not execute
        it immediately. The zero-yield hand-off prevents a caller cancellation
        from cancelling the shared task before another already-created waiter
        has registered itself.
        """
        await asyncio.sleep(0)

        async with self._ledger_lock:
            current = self._inflight.get(key)
            if current is None or current.task is not task:
                return

            if current.waiters > 0:
                current.cancel_requested = False
                current.cleanup_task = None
                return

            current.cancel_requested = True
            if not task.done():
                task.cancel()

        await asyncio.gather(
            task,
            return_exceptions=True,
        )

        async with self._ledger_lock:
            current = self._inflight.get(key)
            if current is not None and current.task is task:
                self._inflight.pop(key, None)

    async def _wait_for_task_cleanup(
        self,
        context: AgentExecutionContext,
        request: ToolExecutionRequest,
    ) -> None:
        """Wait until cancellation cleanup for one invocation has settled."""
        key = (request.execution_id, request.invocation_id)

        async with self._ledger_lock:
            current = self._inflight.get(key)
            cleanup_task = (
                current.cleanup_task
                if current is not None
                else None
            )

        if cleanup_task is not None:
            await asyncio.gather(
                cleanup_task,
                return_exceptions=True,
            )

        async with self._ledger_lock:
            current = self._inflight.get(key)
            if (
                current is not None
                and current.task.done()
                and current.waiters <= 0
            ):
                self._inflight.pop(key, None)

    @staticmethod
    def _request_fingerprint(
        request: ToolExecutionRequest,
    ) -> str:
        """Return a stable semantic fingerprint for idempotency validation."""
        payload = {
            "execution_id": request.execution_id,
            "iteration": request.iteration,
            "invocation_id": request.invocation_id,
            "tool_call_id": request.tool_call_id,
            "capability_id": request.capability_id,
            "arguments": request.arguments,
        }
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    async def _execute_once_or_retry(
        self,
        context: AgentExecutionContext,
        request: ToolExecutionRequest,
    ) -> ToolExecutionResult:
        attempt = 1
        max_retry_attempts = context.limits.max_retry_attempts
        if max_retry_attempts < 0:
            raise ValueError("max_retry_attempts must be >= 0.")

        execution_max_attempts = 1 + max_retry_attempts
        if self._max_attempts is not None:
            execution_max_attempts = min(
                execution_max_attempts,
                self._max_attempts,
            )

        while True:
            context.ensure_active()

            result = await self._executor.execute(
                context,
                request,
            )

            if not result.retryable:
                return self._with_attempt(result, attempt)

            if attempt >= execution_max_attempts:
                return self._with_attempt(result, attempt)

            if not self._retry_decider(result, attempt):
                return self._with_attempt(result, attempt)

            context.ensure_active()

            if not await context.reserve_retry_attempt():
                return self._with_attempt(result, attempt)

            attempt += 1

            context.ensure_active()

    async def execute_many(
        self,
        context: AgentExecutionContext,
        requests: Sequence[ToolExecutionRequest],
        *,
        max_parallel: int,
    ) -> Sequence[ToolExecutionResult]:
        if max_parallel < 1:
            raise ValueError("max_parallel must be >= 1.")

        request_list = list(requests)
        self._validate_batch(context, request_list)

        if not request_list:
            return []

        semaphore = asyncio.Semaphore(
            min(max_parallel, context.limits.max_parallel_tools)
        )

        async def run_one(request: ToolExecutionRequest) -> ToolExecutionResult:
            async with semaphore:
                return await self.execute(context, request)

        tasks = [
            asyncio.create_task(
                run_one(request),
                name=(
                    f"tool-batch:{context.execution_id}:"
                    f"{request.invocation_id}"
                ),
            )
            for request in request_list
        ]

        try:
            raw_results = await self._gather_with_cancellation(
                context,
                tasks,
            )
        except BaseException:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

        return self._order_results(request_list, raw_results)

    async def continue_invocation(
        self,
        context: AgentExecutionContext,
        action: ResumeInvocationAction,
        *,
        continuation_dispatch_guard=None,
    ) -> ToolExecutionResult:
        """Delegate one continuation without ordinary retry orchestration."""

        runner = getattr(self._executor, "continue_invocation", None)
        if not callable(runner):
            raise RuntimeError(
                "R7 continuation executor is unavailable."
            )
        if continuation_dispatch_guard is None:
            return await runner(context, action)
        return await runner(
            context,
            action,
            continuation_dispatch_guard=continuation_dispatch_guard,
        )

    async def continue_invocations(
        self,
        context: AgentExecutionContext,
        actions: Sequence[Any],
        *,
        max_parallel: int,
        pre_dispatch_prepare: ContinuationPreDispatchPrepare | None = None,
        canonical_dispatch_guard: (
            ContinuationCanonicalDispatchGuard | None
        ) = None,
        preserve_started_on_failure: bool = False,
    ) -> Sequence[ToolExecutionResult]:
        """Run a continuation subset concurrently and return plan order.

        The default path is the unchanged R7 continuation behavior.
        R12-F3 may supply a recovery-only pre_dispatch_prepare callback.
        It runs inside each semaphore slot immediately before continuation and
        returns the bounded ResumeInvocationAction only after the caller's
        recovery fences pass.

        When preserve_started_on_failure is true, a prepare/fence failure
        cancels only slots that have not entered continuation lifecycle setup.
        Started-but-pre-send slots remain alive long enough to observe the
        shared canonical guard failure and fail closed at the final send seam;
        slots already final-send-authorized continue canonical R6/UBQ truth.
        """

        if max_parallel < 1:
            raise ValueError("max_parallel must be >= 1.")
        action_list = list(actions)
        if not action_list:
            return []

        seen_invocations: set[str] = set()
        seen_tool_calls: set[str] = set()
        for action in action_list:
            if action.invocation_id in seen_invocations:
                raise ValueError(
                    "Duplicate invocation_id in continuation batch: "
                    f"{action.invocation_id!r}."
                )
            if action.tool_call_id in seen_tool_calls:
                raise ValueError(
                    "Duplicate tool_call_id in continuation batch: "
                    f"{action.tool_call_id!r}."
                )
            seen_invocations.add(action.invocation_id)
            seen_tool_calls.add(action.tool_call_id)

        semaphore = asyncio.Semaphore(
            min(max_parallel, context.limits.max_parallel_tools)
        )
        prepare_failed = asyncio.Event()
        continuation_started: set[str] = set()
        physical_dispatch_authorized: set[str] = set()

        async def run_one(raw_action: Any) -> ToolExecutionResult:
            async with semaphore:
                action = raw_action
                if pre_dispatch_prepare is not None:
                    if prepare_failed.is_set():
                        raise RuntimeError(
                            "Continuation dispatch stopped after a "
                            "pre-dispatch fence failure."
                        )
                    try:
                        action = await pre_dispatch_prepare(raw_action)
                    except BaseException:
                        prepare_failed.set()
                        raise
                    if prepare_failed.is_set():
                        raise RuntimeError(
                            "Continuation dispatch stopped after a "
                            "pre-dispatch fence failure."
                        )
                continuation_started.add(raw_action.invocation_id)
                if canonical_dispatch_guard is None:
                    return await self.continue_invocation(
                        context,
                        action,
                    )

                async def runtime_guard(
                    invocation,
                    selected_implementation_id: str,
                    target_connection_id: str | None,
                    origin_connection_id: str | None,
                ) -> None:
                    try:
                        context.ensure_active()
                        if prepare_failed.is_set():
                            raise CapabilityContinuationDispatchGuardError(
                                "RECOVERY_BATCH_FAIL_CLOSED",
                                "A sibling continuation already lost "
                                "recovery dispatch authority.",
                                retryable=True,
                            )
                        await canonical_dispatch_guard(
                            raw_action,
                            invocation,
                            selected_implementation_id,
                            target_connection_id,
                            origin_connection_id,
                        )
                        context.ensure_active()
                        if prepare_failed.is_set():
                            raise CapabilityContinuationDispatchGuardError(
                                "RECOVERY_BATCH_FAIL_CLOSED",
                                "A sibling continuation lost recovery "
                                "dispatch authority before this slot sent.",
                                retryable=True,
                            )
                        # RealtimeMultiplexer runs this guard at the send boundary.
                        # A terminal result from an earlier attempt can already be available.
                        physical_dispatch_authorized.add(
                            raw_action.invocation_id
                        )
                    except BaseException:
                        prepare_failed.set()
                        raise

                return await self.continue_invocation(
                    context,
                    action,
                    continuation_dispatch_guard=runtime_guard,
                )

        tasks = [
            asyncio.create_task(
                run_one(action),
                name=(
                    f"tool-resume:{context.execution_id}:"
                    f"{action.invocation_id}"
                ),
            )
            for action in action_list
        ]
        try:
            raw_results = await self._gather_with_cancellation(
                context,
                tasks,
                shield_children=preserve_started_on_failure,
            )
        except BaseException:
            if preserve_started_on_failure:
                for task, action in zip(tasks, action_list):
                    if task.done():
                        continue
                    if action.invocation_id not in continuation_started:
                        task.cancel()
                        continue
                    if (
                        action.invocation_id
                        not in physical_dispatch_authorized
                    ):
                        # Started but still pre-send: do not cancel the R6
                        # lifecycle attempt. Let its shared runtime_guard see
                        # prepare_failed and restore canonical pre-send truth.
                        continue
                    # Final-send-authorized work is also preserved so R6/UBQ
                    # can finish authoritative external-outcome recording.
            else:
                for task in tasks:
                    if not task.done():
                        task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

        by_id: dict[str, ToolExecutionResult] = {}
        for result in raw_results:
            if result.tool_call_id in by_id:
                raise ValueError(
                    "Duplicate resumed tool result for tool_call_id="
                    f"{result.tool_call_id!r}."
                )
            by_id[result.tool_call_id] = result

        ordered: list[ToolExecutionResult] = []
        for action in action_list:
            result = by_id.get(action.tool_call_id)
            if result is None:
                raise ValueError(
                    "Missing resumed result for tool_call_id="
                    f"{action.tool_call_id!r}."
                )
            if (
                result.execution_id != context.execution_id
                or result.invocation_id != action.invocation_id
                or result.capability_id != action.capability_id
            ):
                raise ValueError(
                    "R7 continuation result identity does not match action."
                )
            ordered.append(result)
        return ordered

    def can_continue_server_side(self, capability_id: str) -> bool:
        checker = getattr(self._executor, "can_continue_server_side", None)
        return bool(checker and checker(capability_id))

    async def _await_with_cancellation(
        self,
        context: AgentExecutionContext,
        task: asyncio.Task[ToolExecutionResult],
    ) -> ToolExecutionResult:
        if task.done():
            return await task

        context.ensure_active()

        cancellation_task = asyncio.create_task(
            context.cancellation_event.wait(),
            name=f"tool-cancel:{context.execution_id}",
        )

        try:
            done, _ = await asyncio.wait(
                {task, cancellation_task},
                timeout=context.remaining_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )

            if task in done:
                return await task

            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

            if cancellation_task in done:
                raise asyncio.CancelledError

            raise TimeoutError(
                "Agent execution deadline exceeded during tool execution."
            )
        finally:
            if not cancellation_task.done():
                cancellation_task.cancel()
            await asyncio.gather(
                cancellation_task,
                return_exceptions=True,
            )

    async def _gather_with_cancellation(
        self,
        context: AgentExecutionContext,
        tasks: Sequence[asyncio.Task[ToolExecutionResult]],
        *,
        shield_children: bool = False,
    ) -> list[ToolExecutionResult]:
        cancellation_task = asyncio.create_task(
            context.cancellation_event.wait(),
            name=f"tool-batch-cancel:{context.execution_id}",
        )

        gather_task = asyncio.create_task(
            self._gather_tasks(
                tasks,
                shield_children=shield_children,
            ),
            name=f"tool-batch-gather:{context.execution_id}",
        )

        try:
            done, _ = await asyncio.wait(
                {gather_task, cancellation_task},
                timeout=context.remaining_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )

            if gather_task in done:
                return list(await gather_task)

            gather_task.cancel()
            await asyncio.gather(
                gather_task,
                return_exceptions=True,
            )

            if cancellation_task in done:
                raise asyncio.CancelledError

            raise TimeoutError(
                "Agent execution deadline exceeded during tool batch."
            )
        except BaseException:
            if not gather_task.done():
                gather_task.cancel()
            await asyncio.gather(
                gather_task,
                return_exceptions=True,
            )
            raise
        finally:
            if not cancellation_task.done():
                cancellation_task.cancel()
            await asyncio.gather(
                cancellation_task,
                return_exceptions=True,
            )

    async def _gather_tasks(
        self,
        tasks: Sequence[asyncio.Task[ToolExecutionResult]],
        *,
        shield_children: bool = False,
    ) -> list[ToolExecutionResult]:
        if shield_children:
            return list(
                await asyncio.gather(
                    *(asyncio.shield(task) for task in tasks)
                )
            )
        return list(await asyncio.gather(*tasks))

    @staticmethod
    def _validate_request(
        context: AgentExecutionContext,
        request: ToolExecutionRequest,
    ) -> None:
        if request.execution_id != context.execution_id:
            raise ValueError(
                "Tool request execution_id does not match execution context."
            )
        if request.iteration < 1:
            raise ValueError("Tool request iteration must be >= 1.")
        if not request.tool_call_id:
            raise ValueError("Tool request tool_call_id must be non-empty.")
        if not request.invocation_id:
            raise ValueError("Tool request invocation_id must be non-empty.")
        if not request.capability_id:
            raise ValueError("Tool request capability_id must be non-empty.")

    @classmethod
    def _validate_batch(
        cls,
        context: AgentExecutionContext,
        requests: Sequence[ToolExecutionRequest],
    ) -> None:
        seen: set[str] = set()
        for request in requests:
            cls._validate_request(context, request)
            if request.tool_call_id in seen:
                raise ValueError(
                    "Duplicate tool_call_id in one execution batch: "
                    f"{request.tool_call_id!r}."
                )
            seen.add(request.tool_call_id)

    @staticmethod
    def _order_results(
        requests: Sequence[ToolExecutionRequest],
        results: Sequence[ToolExecutionResult],
    ) -> list[ToolExecutionResult]:
        by_id: dict[str, ToolExecutionResult] = {}
        for result in results:
            if result.tool_call_id in by_id:
                raise ValueError(
                    "Duplicate tool result for tool_call_id="
                    f"{result.tool_call_id!r}."
                )
            by_id[result.tool_call_id] = result

        ordered: list[ToolExecutionResult] = []
        for request in requests:
            result = by_id.get(request.tool_call_id)
            if result is None:
                raise ValueError(
                    "Missing tool result for tool_call_id="
                    f"{request.tool_call_id!r}."
                )
            if result.execution_id != request.execution_id:
                raise ValueError(
                    "Tool result execution_id does not match request."
                )
            if result.iteration != request.iteration:
                raise ValueError(
                    "Tool result iteration does not match request."
                )
            if result.capability_id != request.capability_id:
                raise ValueError(
                    "Tool result capability_id does not match request."
                )
            ordered.append(result)

        if len(ordered) != len(results):
            raise ValueError("Tool execution returned an unexpected result count.")
        return ordered

    @staticmethod
    def _with_attempt(
        result: ToolExecutionResult,
        attempt: int,
    ) -> ToolExecutionResult:
        if result.metadata.get("attempt") == attempt:
            return result
        return result.model_copy(
            update={
                "metadata": {
                    **result.metadata,
                    "attempt": attempt,
                }
            }
        )

    @staticmethod
    def _never_retry(result: ToolExecutionResult, attempt: int) -> bool:
        return False
