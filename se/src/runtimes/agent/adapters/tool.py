from __future__ import annotations

import asyncio
import uuid
from typing import Any, Awaitable, Callable, Sequence

from ..contracts.context import AgentExecutionContext
from ..contracts.policy import (
    AgentExecutionPolicy,
    AgentToolPolicy,
    PolicyDecision,
)
from ..contracts.tool import (
    ToolExecutionPort,
    ToolExecutionRequest,
    ToolExecutionResult,
)
from ..contracts.resume import (
    ResumeInvocationAction,
    ResumeInvocationActionKind,
)
from ..tool_execution.errors import (
   AGENT_TOOL_BUDGET_EXCEEDED,
   AGENT_TOOL_NOT_VISIBLE,
   AGENT_TOOL_POLICY_DENIED,
   CAPABILITY_INVALID_ARGUMENT,
   CAPABILITY_NOT_FOUND,
   CAPABILITY_UNAUTHORIZED,
    normalize_tool_exception,
)
from ..tool_execution.validator import (
   JsonSchemaToolArgumentValidator,
   ToolArgumentValidator,
)
from ...capability.contracts.definition import (
    CapabilityExecutionMode,
    CapabilityKind,
)
from ...capability.contracts.error import (
    CapabilityContinuationDispatchGuardError,
    TOOL_CALL_TIMEOUT,
)
from ...capability.contracts.invocation import ExistingInvocationContinuationMode
from ...capability.contracts.implementation import CapabilityExecutionLocation
from ...capability.contracts.target import (
    CapabilityInvocationTarget,
    ResourceScope,
)
from ...capability.catalog import CapabilityNotFoundError


_SBX2_SANDBOX_CAPABILITY_IDS = frozenset(
    {
        "file.read",
        "file.search",
        "file.write",
        "file.append",
        "file.replace",
        "glob.find",
    }
)


class CapabilityToolExecutionAdapter(ToolExecutionPort):
    """Canonical Agent tool gateway over CapabilityRuntime."""

    supports_initial_dispatch_guard = True

    def __init__(
        self,
        capability_runtime: Any,
        tool_policy: AgentToolPolicy,
        execution_policy: AgentExecutionPolicy,
        argument_validator: ToolArgumentValidator | None = None,
    ) -> None:
        self._capability_runtime = capability_runtime
        self._tool_policy = tool_policy
        self._execution_policy = execution_policy
        self._argument_validator = argument_validator or JsonSchemaToolArgumentValidator()

    async def execute(
        self,
        context: AgentExecutionContext,
        request: ToolExecutionRequest,
    ) -> ToolExecutionResult:
        if request.execution_id != context.execution_id:
            raise ValueError(
                "Tool request execution_id does not match execution context."
            )
        if request.connection_id != context.connection_id:
            raise ValueError(
                "Tool request connection_id does not match execution context."
            )

        if request.capability_id == "agent.budget.configure":
            if request._initial_dispatch_guard is not None:
                return self._denied(request, AGENT_TOOL_POLICY_DENIED)
            if not await context.reserve_tool_call():
                return self._denied(request, AGENT_TOOL_BUDGET_EXCEEDED)
            try:
                allocation = context.configure_time_budget(dict(request.arguments))
            except (KeyError, TypeError, ValueError) as exc:
                return self._failure(
                    request,
                    code="AGENT_BUDGET_INVALID",
                    message=str(exc),
                    retryable=True,
                    pre_dispatch=True,
                )
            return ToolExecutionResult(
                execution_id=context.execution_id,
                iteration=request.iteration,
                invocation_id=request.invocation_id,
                tool_call_id=request.tool_call_id,
                capability_id=request.capability_id,
                success=True,
                output=allocation,
            )

        if (
            self._execution_policy.check_tool_call(context, request)
            is not PolicyDecision.ALLOW
        ):
            if context.tool_calls_used >= context.limits.max_tool_calls:
                return self._denied(request, AGENT_TOOL_BUDGET_EXCEEDED)
            return self._denied(request, AGENT_TOOL_POLICY_DENIED)

        # 1. Kiểm tra sự tồn tại trong global registry trước (CAPABILITY_NOT_FOUND)
        record = self._capability_runtime.registry.get(request.capability_id)
        definition = record.definition if record is not None and record.executable else None
        catalog = getattr(self._capability_runtime, "catalog", None)
        if definition is None and catalog is not None:
            try:
                candidate = catalog.get_definition(request.capability_id)
                if catalog.list_implementations(
                    request.capability_id,
                    routable_only=True,
                ):
                    definition = candidate
            except (KeyError, CapabilityNotFoundError):
                definition = None
        if definition is None:
            return self._denied(request, CAPABILITY_NOT_FOUND)

        # 2. Kiểm tra quyền hiển thị đối với Agent cụ thể (AGENT_TOOL_NOT_VISIBLE)
        if (
            self._tool_policy.is_visible(
                agent_id=context.agent_id,
                capability_id=request.capability_id,
            )
            is not True
        ):
            return self._denied(request, AGENT_TOOL_NOT_VISIBLE)

        if (
            self._tool_policy.authorize(
                identity=context.identity,
                agent_id=context.agent_id,
                capability_id=request.capability_id,
            )
            is not PolicyDecision.ALLOW
        ):
            return self._denied(request, CAPABILITY_UNAUTHORIZED)

        context.ensure_active()
        validation = self._argument_validator.validate(
            definition,
            request.arguments,
        )
        if not validation.valid:
            code = validation.error_code or CAPABILITY_INVALID_ARGUMENT
            return self._failure(
                request,
                code=code,
                message=validation.error_message or code,
                retryable=False,
                pre_dispatch=True,
            )

        caller_execution_remaining = context.remaining_seconds
        caller_iteration_remaining = context.remaining_iteration_seconds
        # Capture the mode used for the deadline before reserving capacity.
        # The catalog can change while the invocation or HITL is pending.
        execution_mode = definition.execution_mode
        is_long_running = (
            execution_mode is CapabilityExecutionMode.LONG_RUNNING
            or definition.kind is CapabilityKind.AGENT
        )
        initial_guard = request._initial_dispatch_guard
        admitted_kind = definition.kind
        if initial_guard is not None and admitted_kind is not CapabilityKind.TOOL:
            from ...capability.drivers.agent_driver import AgentCapabilityDriver
            from ...capability.local_support_loader import LazyAgentCapabilityDriver
            if (admitted_kind is not CapabilityKind.AGENT or not context.task_id
                    or execution_mode is not CapabilityExecutionMode.LONG_RUNNING
                    or request._owned_child_runner is None or record is None or not record.executable
                    or type(record.driver) not in (AgentCapabilityDriver, LazyAgentCapabilityDriver)):
                return self._denied(request, AGENT_TOOL_POLICY_DENIED)
        timeout = context.remaining_for_operation(
            None
            if is_long_running
            else getattr(context.limits, "tool_timeout_seconds", None)
        )
        if timeout <= 0:
            if is_long_running:
                return self._failure(
                    request,
                    code="CAPABILITY_TIMEOUT",
                    message="Agent execution deadline exceeded before tool start.",
                    retryable=True,
                    pre_dispatch=True,
                )
            return self._failure(
                request,
                code=TOOL_CALL_TIMEOUT,
                message="Tool call hard deadline exceeded before dispatch.",
                retryable=True,
                metadata={
                    "timeout_scope": "tool_call",
                    "timeout_seconds": max(0.0, float(timeout)),
                },
                pre_dispatch=True,
            )

        if not await context.reserve_tool_call():
            return self._denied(request, "AGENT_TOOL_BUDGET_EXCEEDED")

        target = None
        if request.capability_id in _SBX2_SANDBOX_CAPABILITY_IDS:
            if context.connection_id is None:
                target = CapabilityInvocationTarget(
                    resource_scope=ResourceScope.SANDBOX,
                    resource_ref=context.execution_id,
                )
            else:
                target = self._client_local_target(context)
                if target is None:
                    return self._failure(
                        request,
                        code="CAPABILITY_TARGET_UNAVAILABLE",
                        message=(
                            "Connection-bound file/glob execution requires "
                            "a stable client identity."
                        ),
                        retryable=True,
                        pre_dispatch=True,
                    )

        dispatch_options = {}
        if initial_guard is not None:
            def check_binding(invocation):
                # Registry records are immutable and replaced on lifecycle changes.
                # Re-registering even the same callable requires a new admission.
                if (record is not None and record.executable
                        and self._capability_runtime.registry.get(request.capability_id) is not record):
                    raise PermissionError("The local Tool registration changed after admission.")
                if (invocation.kind is not admitted_kind or invocation.execution_mode is not execution_mode
                        or definition.kind is not admitted_kind or definition.execution_mode is not execution_mode):
                    raise PermissionError("The Tool kind or execution mode changed after admission.")
                if (
                    self._tool_policy.is_visible(agent_id=context.agent_id, capability_id=request.capability_id) is not True
                    or self._tool_policy.authorize(identity=context.identity, agent_id=context.agent_id,
                                                   capability_id=request.capability_id) is not PolicyDecision.ALLOW
                ):
                    raise PermissionError("Tool grant changed before dispatch.")
            async def check_dispatch(invocation):
                await initial_guard(invocation)
                check_binding(invocation)
                if admitted_kind is CapabilityKind.AGENT:
                    from ...capability.contracts.context import OwnedAgentDispatch
                    return OwnedAgentDispatch(
                        record.driver, request._owned_child_runner, lambda: check_binding(invocation),
                    )

            dispatch_options["initial_dispatch_guard"] = check_dispatch
            dispatch_options["require_post_approval_authority"] = True

        try:
            result = await self._capability_runtime.execute_capability(
                capability_id=request.capability_id,
                arguments=request.arguments,
                identity=context.identity,
                execution_id=context.execution_id,
                caller_agent_execution_id=context.execution_id,
                caller_execution_remaining_seconds=(
                    caller_execution_remaining
                ),
                caller_iteration_remaining_seconds=(
                    caller_iteration_remaining
                ),
                invocation_id=request.invocation_id,
                turn_id=context.chat_turn_id,
                request_id=context.request_id,
                session_id=context.session_id,
                task_id=context.task_id,
                branch_id=context.branch_id,
                correlation_id=context.correlation_id,
                trace_id=context.trace_id,
                connection_id=context.connection_id,
                workflow_id=context.workflow_id,
                timeout_seconds=timeout,
                cancellation_event=context.cancellation_event,
                target=target,
                metadata={
                    **context.metadata,
                    **request.metadata,
                    **({"turn_id": context.metadata["turn_id"]} if context.metadata.get("turn_id") else {}),
                    "tool_call_id": request.tool_call_id,
                    "invocation_id": request.invocation_id,
                },
                **dispatch_options,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            normalized = normalize_tool_exception(
                exc,
                capability_id=request.capability_id,
                invocation_id=request.invocation_id,
            )
            return self._failure(
                request,
                code=normalized.code,
                message=normalized.message,
                retryable=normalized.retryable,
                metadata=dict(normalized.details),
            )

        self._validate_capability_result(result, request.invocation_id, request.capability_id)
        context.record_usage(tool_invocations=1)
        return ToolExecutionResult(
            execution_id=context.execution_id,
            iteration=request.iteration,
            invocation_id=result.invocation_id,
            tool_call_id=request.tool_call_id,
            capability_id=request.capability_id,
            success=True,
            output=result.output,
            metadata=dict(result.metadata),
        )

    async def continue_invocation(
        self,
        context: AgentExecutionContext,
        action: ResumeInvocationAction,
        *,
        continuation_dispatch_guard: (
            Callable[[Any, str, str | None, str | None], Awaitable[None]]
            | None
        ) = None,
    ) -> ToolExecutionResult:
        """Continue exactly one R7-E logical invocation.

        This path intentionally bypasses ordinary execute_capability(), tool-call
        admission and retry accounting. The logical tool call was admitted before
        the WAITING checkpoint; R7-E owns the new durable attempt and its fences.
        """

        if action.action is ResumeInvocationActionKind.REUSE_COMMITTED:
            raise ValueError(
                "REUSE_COMMITTED must be loaded from durable AgentToolResult."
            )
        if context.connection_id is None:
            raise ValueError(
                "R7 continuation requires a claimed target connection."
            )
        context.ensure_active()

        mode = ExistingInvocationContinuationMode(action.action.value)
        try:
            result = await self._capability_runtime.continue_invocation(
                action.invocation_id,
                target_connection_id=context.connection_id,
                mode=mode,
                expected_revision=action.expected_invocation_revision,
                expected_request_fingerprint=action.request_fingerprint,
                cancellation_event=context.cancellation_event,
                continuation_dispatch_guard=(
                    continuation_dispatch_guard
                ),
                **({"require_post_approval_authority": True}
                   if continuation_dispatch_guard is not None else {}),
                chat_turn_id=context.chat_turn_id,
            )
        except asyncio.CancelledError:
            raise
        except CapabilityContinuationDispatchGuardError:
            raise
        except Exception as exc:
            normalized = normalize_tool_exception(
                exc,
                capability_id=action.capability_id,
                invocation_id=action.invocation_id,
            )
            metadata = {
                **dict(normalized.details),
                "r7_resume_action": action.action.value,
                "r7_expected_invocation_revision": (
                    action.expected_invocation_revision
                ),
            }
            lifecycle = getattr(
                self._capability_runtime,
                "invocation_lifecycle",
                None,
            )
            store = getattr(lifecycle, "store", None)
            getter = getattr(store, "get", None)
            if callable(getter):
                current = await getter(action.invocation_id)
                if current is not None:
                    metadata["attempt"] = current.attempt
                    metadata["remote_outcome_state"] = (
                        current.remote_outcome_state.value
                        if current.remote_outcome_state is not None
                        else None
                    )
            return ToolExecutionResult(
                execution_id=context.execution_id,
                iteration=context.iteration,
                invocation_id=action.invocation_id,
                tool_call_id=action.tool_call_id,
                capability_id=action.capability_id,
                success=False,
                error_code=normalized.code,
                error_message=normalized.message,
                retryable=normalized.retryable,
                metadata=metadata,
            )

        self._validate_capability_result(result, action.invocation_id, action.capability_id)
        return ToolExecutionResult(
            execution_id=context.execution_id,
            iteration=context.iteration,
            invocation_id=action.invocation_id,
            tool_call_id=action.tool_call_id,
            capability_id=action.capability_id,
            success=True,
            output=result.output,
            metadata={
                **dict(result.metadata),
                "r7_resume_action": action.action.value,
            },
        )

    @staticmethod
    def _validate_capability_result(result, invocation_id: str, capability_id: str) -> None:
        """Do not invent a terminal outcome from an invalid successful-return envelope."""
        if (getattr(result, "invocation_id", None) != invocation_id
                or getattr(result, "capability_id", None) != capability_id):
            raise ValueError("Capability result identity does not match invocation.")
        if getattr(result, "success", None) is not True:
            raise ValueError("Capability result violates successful-return contract.")

    def _client_local_target(
        self,
        context: AgentExecutionContext,
    ) -> CapabilityInvocationTarget | None:
        connection_id = context.connection_id
        if connection_id is None:
            return None

        registry = getattr(self._capability_runtime, "connection_registry", None)
        getter = getattr(registry, "get", None)
        if not callable(getter):
            return None
        try:
            snapshot = getter(connection_id)
        except Exception:
            return None

        if str(getattr(snapshot, "user_id", "") or "") != str(
            getattr(context.identity, "user_id", "") or ""
        ):
            return None

        snapshot_metadata = getattr(snapshot, "metadata", {}) or {}
        metadata_get = getattr(snapshot_metadata, "get", None)
        if not callable(metadata_get):
            return None
        stable_client_id = str(metadata_get("client_id") or "")
        if (
            not stable_client_id
            or stable_client_id != stable_client_id.strip()
        ):
            return None

        return CapabilityInvocationTarget(
            resource_scope=ResourceScope.CLIENT_LOCAL,
            stable_client_id=stable_client_id,
        )

    async def execute_many(
        self,
        context: AgentExecutionContext,
        requests: Sequence[ToolExecutionRequest],
        *,
        max_parallel: int,
    ) -> Sequence[ToolExecutionResult]:
        """Compatibility batch API; canonical concurrency belongs to coordinator."""
        if max_parallel < 1:
            raise ValueError("max_parallel must be >= 1.")
        return [await self.execute(context, request) for request in requests]

    def can_continue_server_side(self, capability_id: str) -> bool:
        """Return whether a new routing decision can avoid the lost client."""
        catalog = getattr(self._capability_runtime, "catalog", None)
        if catalog is None:
            return False
        try:
            implementations = catalog.list_implementations(
                capability_id,
                routable_only=True,
            )
        except (KeyError, CapabilityNotFoundError):
            return False
        return any(
            item.location is not CapabilityExecutionLocation.CLIENT
            for item in implementations
        )

    @staticmethod
    def new_request(
        *,
        context: AgentExecutionContext,
        iteration: int,
        tool_call_id: str,
        capability_id: str,
        arguments: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> ToolExecutionRequest:
        return ToolExecutionRequest(
            execution_id=context.execution_id,
            iteration=iteration,
            invocation_id=f"inv_{uuid.uuid4().hex}",
            tool_call_id=tool_call_id,
            capability_id=capability_id,
            connection_id=context.connection_id,
            arguments=dict(arguments),
            metadata=dict(metadata or {}),
        )

    @staticmethod
    def _denied(
        request: ToolExecutionRequest,
        code: str,
    ) -> ToolExecutionResult:
        return CapabilityToolExecutionAdapter._failure(
            request,
            code=code,
            message=code,
            retryable=False,
            pre_dispatch=True,
        )

    @staticmethod
    def _failure(
        request: ToolExecutionRequest,
        *,
        code: str,
        message: str,
        retryable: bool,
        metadata: dict[str, Any] | None = None,
        pre_dispatch: bool = False,
    ) -> ToolExecutionResult:
        result_metadata = dict(metadata or {})
        if pre_dispatch:
            result_metadata["r7_commit_authority"] = "AGENT_PRE_DISPATCH"
        return ToolExecutionResult(
            execution_id=request.execution_id,
            iteration=request.iteration,
            invocation_id=request.invocation_id,
            tool_call_id=request.tool_call_id,
            capability_id=request.capability_id,
            success=False,
            error_code=code,
            error_message=message,
            retryable=retryable,
            metadata=result_metadata,
        )
