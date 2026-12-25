# src/runtime/runtimes/capability/runtime.py
import asyncio
import structlog
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Awaitable, Callable, Coroutine, Dict, Mapping, Optional

from ...kernel.base import BaseRuntime, HealthStatus, RuntimeContext, RuntimeManifest
from .registry import CapabilityRegistry, CapabilityState
from .drivers.base import BaseCapabilityDriver
from .contracts.context import CapabilityExecutionContext, OwnedAgentDispatch, OwnedChildWaiting
from .contracts.error import (
    CAPABILITY_CONTINUATION_ATTEMPT_CONFLICT,
    CAPABILITY_CONTINUATION_INVALID_STATE,
    CAPABILITY_CONTINUATION_NOT_FOUND,
    CAPABILITY_CONTINUATION_STALE,
    CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
    CAPABILITY_CONTINUATION_UNSAFE,
    CapabilityContinuationDispatchGuardError,
    CapabilityInitialDispatchGuardError,
    CAPABILITY_DISPATCH_AUTHORITY_LOST,
    CapabilityError,
    REMOTE_INVOCATION_CONFLICT,
    REMOTE_OUTCOME_UNKNOWN,
    TOOL_CALL_TIMEOUT,
)
from .contracts.result import CapabilityResult
from .contracts.definition import (
    CapabilityDefinition,
    CapabilityExecutionMode,
    CapabilityIdempotency,
    CapabilityKind,
)
from .drivers.mcp_driver import McpCapabilityDriver
from .drivers.remote_client_driver import RemoteClientDriver
from .driver_registry import CapabilityDriverRegistry
from .fingerprint import capability_request_fingerprint
from .invocation import CapabilityInvocationLifecycle
from .reconciliation import RemoteInvocationReconciliationService
from .contracts.invocation import (
    CapabilityInvocation,
    CapabilityInvocationAttempt,
    CapabilityInvocationState,
    CapabilityWaitReason,
    ExistingInvocationContinuationMode,
    RemoteOutcomeState,
    TERMINAL_INVOCATION_STATES,
)
from .contracts.target import (
    CapabilityInvocationTarget,
    coerce_capability_target,
)
from .catalog import CapabilityCatalog
from .contracts.implementation import (
    CapabilityExecutionLocation,
    CapabilityImplementation,
    CapabilityImplementationState,
    CapabilityOwnerType,
)
from .policy import (
    CapabilityAccessPolicy,
    CapabilityAccessProfile,
    CapabilityRequestContext,
    CapabilityRoutingPolicy,
    implementation_supports_target,
)
from ...runtimes.connection.registry import (
    ConnectionRegistry,
    ConnectionStateError,
)
from ...runtimes.connection.realtime import (
    RealtimeMultiplexer,
    RemoteCapabilityError,
    RemoteDispatchAuthorityUnavailable,
)
from ...runtimes.connection.multiplexer import RemoteConnectionLost
from ...runtimes.connection.protocol import CAPABILITY_AUTHORITY_V1
from ...domain.schemas.identity import Identity
from ...domain.schemas.event import BaseEvent
from ...application.policy.authorization import AuthorizationService
from ...application.user_budget import UserBudgetDualAccountingError
from ...application.user_tool_quota import (
    ToolQuotaAdmission,
    UserToolQuotaConflictError,
    UserToolQuotaError,
)
from ...infrastructure.storage.repositories.capability_publications import (
    PublicationAuthorityUnavailable,
    PublicationPermissionDenied,
)
from .validation import JsonSchemaCapabilityArgumentValidator

ContinuationDispatchGuard = Callable[
    [CapabilityInvocation, str, str | None, str | None],
    Awaitable[None],
]
InitialDispatchGuard = Callable[[CapabilityInvocation], Awaitable[OwnedAgentDispatch | None]]

logger = structlog.get_logger(__name__)


class CapabilityRuntime(BaseRuntime):
    """Runtime quản lý toàn bộ vòng đời và thực thi các Capability/Tools."""

    def __init__(
        self,
        registry: CapabilityRegistry | None = None,
        authorization: AuthorizationService | None = None,
        catalog: CapabilityCatalog | None = None,
        routing_policy: CapabilityRoutingPolicy | None = None,
        connection_registry: ConnectionRegistry | None = None,
        realtime: RealtimeMultiplexer | None = None,
        driver_registry: CapabilityDriverRegistry | None = None,
        invocation_lifecycle: CapabilityInvocationLifecycle | None = None,
        tool_quota_service: Any | None = None,
        argument_validator: Any | None = None,
        publication_authority: Any | None = None,
    ):
        manifest = RuntimeManifest(
            id="capability_runtime",
            name="CapabilityRuntime",
            version="1.0.0"
        )
        super().__init__(manifest=manifest)
        self.event_bus = None
        self.registry = registry if registry is not None else CapabilityRegistry()
        self.authorization = authorization if authorization is not None else AuthorizationService()
        self.catalog = catalog
        self.routing_policy = routing_policy
        self.connection_registry = connection_registry
        self.realtime = realtime
        self.driver_registry = driver_registry or CapabilityDriverRegistry()
        self.invocation_lifecycle = invocation_lifecycle or CapabilityInvocationLifecycle()
        self.tool_quota_service = tool_quota_service
        self.tool_risk_warnings = None
        self.publication_authority = publication_authority
        self.argument_validator = (
            argument_validator or JsonSchemaCapabilityArgumentValidator()
        )
        effective_connections = (
            connection_registry
            or getattr(realtime, "registry", None)
        )
        self.reconciliation_service = (
            RemoteInvocationReconciliationService(
                self.invocation_lifecycle,
                effective_connections,
                realtime,
            )
            if effective_connections is not None and realtime is not None
            else None
        )
        
        self._subscribed = False
        self.mcp_manager = None

    async def reconcile_remote_invocation(
        self,
        invocation_id: str,
        connection_id: str,
        *,
        timeout: float | None = None,
    ):
        if self.reconciliation_service is None:
            raise RuntimeError(
                "Remote invocation reconciliation is unavailable."
            )
        return await self.reconciliation_service.reconcile(
            invocation_id,
            connection_id,
            timeout=timeout,
        )

    async def probe_remote_invocation(
        self, invocation_id: str, connection_id: str,
        *, timeout: float | None = None,
    ):
        """Read-only R6 originating-client reconciliation; SQL owner commits later."""
        if self.reconciliation_service is None:
            raise RuntimeError("Remote invocation reconciliation is unavailable.")
        return await self.reconciliation_service.reconcile(
            invocation_id, connection_id, timeout=timeout,
            commit_terminal=False,
        )

    async def initialize(self, context: RuntimeContext) -> None:
        await super().initialize(context)
        self.event_bus = context.event_bus
        self.mcp_manager = getattr(context.container, "mcp_manager", None)
        if not self._subscribed:
            self.event_bus.subscribe(
                "capability.command.execute",
                self._handle_execute_command,
            )
            self._subscribed = True
        self._is_initialized = True
        logger.info("Capability Runtime initialized.")

    async def start(self) -> None:
        if self.state.name == "DISPOSED":
            raise RuntimeError("Cannot start a disposed CapabilityRuntime.")
        self._is_running = True
        logger.info("Capability Runtime started.")

    async def stop(self) -> None:
        if self.event_bus is not None and self._subscribed:
            self.event_bus.unsubscribe(
                "capability.command.execute",
                self._handle_execute_command,
            )
            self._subscribed = False
        self._is_running = False
        logger.info("Capability Runtime stopped.")

    async def _handle_execute_command(self, event: BaseEvent):
        """Handler nhận Command yêu cầu chạy Tool và phát Event thông báo kết quả."""
        capability_id = (
            event.payload.get("capability_id")
            or event.payload.get("tool_name")
        )
        arguments = event.payload.get("arguments", {})
        identity = event.payload.get("identity")

        try:
            result = await self.execute_capability(
                capability_id=capability_id,
                arguments=arguments,
                identity=identity,
                execution_id=event.payload.get("execution_id"),
                caller_agent_execution_id=event.payload.get(
                    "caller_agent_execution_id"
                ),
                invocation_id=event.payload.get("invocation_id"),
                turn_id=event.turn_id,
                request_id=event.payload.get("request_id"),
                session_id=event.session_id,
                task_id=event.payload.get("task_id"),
                branch_id=event.payload.get("branch_id"),
                correlation_id=event.payload.get("correlation_id"),
                trace_id=event.payload.get("trace_id"),
                workflow_id=event.payload.get("workflow_id"),
                target=event.payload.get("target"),
            )

            await self.event_bus.publish(BaseEvent(
                event_name="capability.event.executed",
                session_id=event.session_id,
                payload={
                    "capability_id": capability_id,
                    "tool_name": capability_id,
                    "result": result.output,
                    "capability_result": result.model_dump(mode="json"),
                    }
            ))
        except Exception as e:
            logger.error(
                "Failed to process capability execution command",
                capability_id=capability_id,
                error=str(e),
            )
            await self.event_bus.publish(BaseEvent(
                event_name="capability.event.failed",
                session_id=event.session_id,
                payload={
                    "capability_id": capability_id,
                    "tool_name": capability_id,
                    "error": str(e),
                    "capability_error": (
                        e.model_dump() if isinstance(e, CapabilityError) else
                        CapabilityError.from_exception(
                            e,
                            capability_id=capability_id,
                        ).model_dump()
                    ),
                },
            ))

    def register_tool(self, driver: BaseCapabilityDriver):
        """Backward-compatible alias for capability registration."""
        self.registry.register_capability(driver)

    def register_capability(self, driver: BaseCapabilityDriver):
        return self.registry.register_capability(driver)

    def _require_publication_authority(self):
        if self.publication_authority is None:
            raise PublicationAuthorityUnavailable(
                "Durable Skill publication authority is not configured."
            )
        return self.publication_authority

    @staticmethod
    def _caller_user_publisher_id(identity: Identity) -> str:
        """Do not misidentify API-key IDs as user-owned publication principals.

        P1A ownership and DIRECT recipient ACLs are user_id based. Credentials
        without a user identity must fail closed with an HTTP-mappable 403
        before any SQL reservation or process-local Catalog mutation.
        """
        publisher_id = str(identity.user_id or "").strip()
        if not publisher_id:
            raise PublicationPermissionDenied(
                "User identity is required for caller capability publication."
            )
        return publisher_id

    async def publish_caller_context_skill(
        self,
        definition: CapabilityDefinition,
        *,
        identity: Identity,
    ) -> CapabilityDefinition:
        publisher_id = self._caller_user_publisher_id(identity)
        authority = self._require_publication_authority()
        await authority.publish_user_context(
            definition,
            publisher_id=publisher_id,
        )
        return definition

    async def reserve_caller_namespace(
        self,
        definition: CapabilityDefinition,
        *,
        identity: Identity,
    ):
        publisher_id = self._caller_user_publisher_id(identity)
        authority = self.publication_authority
        if authority is None:
            return None
        return await authority.reserve_user_namespace(
            definition,
            publisher_id=publisher_id,
        )

    async def reserve_system_namespace(self, definition: CapabilityDefinition):
        authority = self.publication_authority
        if authority is None:
            return None
        return await authority.reserve_system_namespace(definition)

    async def publish_system_direct_context(
        self, definition: CapabilityDefinition, *, expected_revision: int
    ) -> CapabilityDefinition:
        authority = self._require_publication_authority()
        await authority.publish_system_direct_context(
            definition, expected_revision=expected_revision
        )
        return definition

    async def revoke_caller_context_skill(
        self,
        capability_id: str,
        *,
        identity: Identity,
    ) -> None:
        publisher_id = self._caller_user_publisher_id(identity)
        authority = self._require_publication_authority()
        await authority.revoke_user_context(
            capability_id,
            publisher_id=publisher_id,
        )

    async def get_direct_context_skills(self, identity: Identity):
        if self.publication_authority is not None:
            definitions = await self.publication_authority.list_visible_definitions(
                identity
            )
            return sorted(
                (
                    definition
                    for definition in definitions
                    if definition.kind is CapabilityKind.SKILL
                    and definition.execution_mode
                    is CapabilityExecutionMode.CONTEXT_ONLY
                    and self.authorization.is_allowed(identity, definition)
                ),
                key=lambda item: item.capability_id,
            )

        # Without the durable authority, caller-origin Catalog Skills must
        # never become a local security fallback. Preserve only internal
        # runtime-registered Skills plus explicitly server-managed Catalog
        # definitions for legacy/offline server-owned operation.
        definitions = [
            driver.definition
            for driver in self.registry.get_all_drivers()
            if driver.definition.kind is CapabilityKind.SKILL
            and driver.definition.execution_mode
            is CapabilityExecutionMode.CONTEXT_ONLY
            and self.authorization.is_allowed(identity, driver)
        ]
        known_ids = {item.capability_id for item in definitions}
        if self.catalog is not None:
            definitions.extend(
                definition
                for definition in self.catalog.list_definitions()
                if definition.capability_id not in known_ids
                and definition.kind is CapabilityKind.SKILL
                and definition.execution_mode
                is CapabilityExecutionMode.CONTEXT_ONLY
                and definition.metadata.get("server_managed") is True
                and self.authorization.is_allowed(identity, definition)
            )
        return sorted(definitions, key=lambda item: item.capability_id)

    async def list_visible_context_skills(self, identity: Identity):
        return await self.get_direct_context_skills(identity)

    async def get_visible_context_skill(
        self, capability_id: str, identity: Identity
    ):
        for definition in await self.get_direct_context_skills(identity):
            if definition.capability_id == capability_id:
                return definition
        return None

    async def get_available_capabilities(
        self,
        identity: Identity,
        access_profile: CapabilityAccessProfile = CapabilityAccessProfile.AGENT_POLICY,
    ):
        definitions = [
            driver.definition
            for driver in self.registry.get_all_drivers()
            if self.authorization.is_allowed(identity, driver)
            and CapabilityAccessPolicy.allows(driver.definition, access_profile)
        ]
        known_ids = {item.capability_id for item in definitions}
        if self.catalog is not None:
            definitions.extend(
                definition
                for definition in self.catalog.list_definitions()
                if definition.capability_id not in known_ids
                and definition.kind is CapabilityKind.SKILL
                and definition.execution_mode is CapabilityExecutionMode.CONTEXT_ONLY
                and definition.metadata.get("server_managed") is True
                and self.authorization.is_allowed(identity, definition)
                and CapabilityAccessPolicy.allows(definition, access_profile)
            )
        return sorted(definitions, key=lambda item: item.capability_id)

    async def check_health(self):
        failed = False
        degraded = False
        for record in self.registry.list_records():
            driver = record.driver
            if driver is None:
                continue
            if record.state in {
                CapabilityState.DISABLED,
                CapabilityState.REMOVED,
            }:
                continue
            try:
                if not await driver.check_health():
                    if record.definition.source == "MCP":
                        degraded = True
                        self.registry.set_state(
                            record.id,
                            CapabilityState.UNAVAILABLE,
                        )
                    else:
                        failed = True
                        return self._failed_health_status()
                elif record.state in {
                    CapabilityState.UNAVAILABLE,
                    CapabilityState.DEGRADED,
                }:
                    self.registry.set_state(
                        record.id,
                        CapabilityState.ENABLED,
                    )
            except Exception:
                if record.definition.source == "MCP":
                    degraded = True
                    self.registry.set_state(
                        record.id,
                        CapabilityState.UNAVAILABLE,
                    )
                else:
                    failed = True
                    return self._failed_health_status()
        if failed:
            return self._failed_health_status()
        if degraded:
            return HealthStatus.DEGRADED
        return self._healthy_health_status()

    @staticmethod
    def _healthy_health_status():
        return HealthStatus.HEALTHY

    @staticmethod
    def _failed_health_status():
        return HealthStatus.FAILED

    async def discover_mcp_capabilities(self, server_name: str) -> int:
        """Discover remote MCP tools and register them as executable capabilities."""
        if self.mcp_manager is None:
            raise RuntimeError("MCP infrastructure is not available.")

        descriptors = await self.mcp_manager.get_tools_from_cache(server_name)
        for descriptor in descriptors:
            definition = CapabilityDefinition(
                id=f"{descriptor.server_name}:{descriptor.name}",
                version="1.0",
                name=f"{descriptor.server_name}:{descriptor.name}",
                description=descriptor.description,
                input_schema=descriptor.input_schema,
                source="MCP",
                execution_kind="MCP",
                metadata={
                    "mcp_server": descriptor.server_name,
                    "mcp_tool_name": descriptor.name,
                },
            )
            driver = McpCapabilityDriver(definition, self.mcp_manager)
            self.register_capability(driver)
            if self.catalog is not None:
                self.catalog.register_definition(definition)
                implementation_id = (
                    f"mcp:{descriptor.server_name}:{descriptor.name}"
                )
                if not self.catalog.contains_implementation(implementation_id):
                    implementation = CapabilityImplementation.from_definition(
                        definition,
                        implementation_id=implementation_id,
                        location=CapabilityExecutionLocation.MCP,
                        driver_kind="MCP",
                        owner_type=CapabilityOwnerType.SYSTEM,
                    )
                    self.catalog.register_implementation(implementation)
                    self.catalog.transition_implementation(
                        implementation_id,
                        CapabilityImplementationState.ENABLED,
                    )
                self.driver_registry.bind(
                    implementation_id,
                    driver,
                    replace=True,
                )
        return len(descriptors)

    async def continue_invocation(
        self,
        invocation_id: str,
        *,
        target_connection_id: str | None,
        mode: ExistingInvocationContinuationMode,
        expected_revision: int,
        expected_request_fingerprint: str,
        cancellation_event: asyncio.Event | None = None,
        continuation_dispatch_guard: ContinuationDispatchGuard | None = None,
        require_post_approval_authority: bool = False,
        chat_turn_id: str | None = None,
    ) -> CapabilityResult:
        """Continue one durable logical invocation by creating exactly one attempt.

        This is intentionally distinct from execute_capability: that method
        creates a new logical CapabilityInvocation, while this method reuses
        the existing row and preserves its semantic identity.
        """
        started = time.perf_counter()
        cancellation_event = cancellation_event or asyncio.Event()
        if cancellation_event.is_set():
            raise asyncio.CancelledError()

        try:
            mode = ExistingInvocationContinuationMode(mode)
        except ValueError as exc:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_UNSAFE,
                message=f"Unsupported continuation mode: {mode!r}",
                category="CONTINUATION",
                retryable=False,
                safe_for_client=True,
                invocation_id=invocation_id,
            ) from exc

        store = self.invocation_lifecycle.store
        invocation = await store.get(invocation_id)
        if invocation is None:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_NOT_FOUND,
                message=f"Unknown capability invocation: {invocation_id}",
                category="CONTINUATION",
                retryable=False,
                safe_for_client=True,
                invocation_id=invocation_id,
            )

        self._validate_existing_continuation(
            invocation,
            mode=mode,
            expected_revision=expected_revision,
            expected_request_fingerprint=expected_request_fingerprint,
        )
        continuation_origin_connection_id = invocation.connection_id
        await self._validate_attempt_history(invocation)

        continuation_admission: ToolQuotaAdmission | None = None
        tool_quota_enabled = (
            invocation.kind is CapabilityKind.TOOL
            and self.tool_quota_service is not None
            and bool(getattr(self.tool_quota_service, "enabled", False))
        )
        if tool_quota_enabled:
            try:
                continuation_admission = (
                    await self.tool_quota_service.recover_tool_call(
                        owner_user_id=str(invocation.owner_user_id or ""),
                        invocation_id=invocation.invocation_id,
                        capability_id=invocation.capability_id,
                        request_fingerprint=invocation.request_fingerprint,
                        arguments=dict(invocation.arguments or {}),
                        execution_id=invocation.execution_id,
                        tool_call_id=invocation.tool_call_id,
                        workflow_id=invocation.workflow_id,
                        session_id=invocation.session_id,
                    )
                )
            except (UserToolQuotaError, UserBudgetDualAccountingError) as exc:
                code = str(getattr(exc, "code", "USER_TOOL_QUOTA_CONFLICT"))
                raise CapabilityError(
                    code=code,
                    message=str(exc),
                    category="QUOTA",
                    retryable=False,
                    safe_for_client=False,
                    cause_type=type(exc).__name__,
                    capability_id=invocation.capability_id,
                    invocation_id=invocation.invocation_id,
                ) from exc
            if continuation_admission is None:
                raise CapabilityError(
                    code="USER_TOOL_QUOTA_CONFLICT",
                    message=(
                        "UBQ-3 continuation has no recoverable quota authority."
                    ),
                    category="QUOTA",
                    retryable=False,
                    safe_for_client=False,
                    capability_id=invocation.capability_id,
                    invocation_id=invocation.invocation_id,
                )

        driver, implementation = self._resolve_continuation_target(
            invocation,
            target_connection_id=target_connection_id,
        )
        if require_post_approval_authority and (
            continuation_dispatch_guard is None
            or self.connection_registry.get(target_connection_id).metadata.get(CAPABILITY_AUTHORITY_V1) is not True
        ):
            # Fail before allocating a new attempt. An older Desktop cannot
            # prove the runner is still authorized after a local approval.
            raise CapabilityContinuationDispatchGuardError(
                "CONTINUATION_AUTHORITY_UNAVAILABLE",
                "Resuming this Tool requires a final authority check on Desktop.",
                retryable=True,
            )

        context = CapabilityExecutionContext.create(
            identity=None,
            execution_id=invocation.execution_id,
            invocation_id=invocation.invocation_id,
            caller_agent_execution_id=invocation.execution_id,
            session_id=invocation.session_id,
            correlation_id=invocation.correlation_id,
            trace_id=invocation.trace_id,
            connection_id=target_connection_id,
            target=invocation.target,
            workflow_id=invocation.workflow_id,
            attempt=invocation.attempt + 1,
            cancellation_event=cancellation_event,
            metadata={
                "tool_call_id": invocation.tool_call_id,
                "continuation_mode": mode.value,
                "request_fingerprint": invocation.request_fingerprint,
            },
        )

        try:
            invocation, attempt = (
                await self.invocation_lifecycle.begin_continuation_attempt(
                    invocation,
                    implementation_id=implementation.implementation_id,
                    driver_kind=implementation.driver_kind,
                    connection_id=target_connection_id,
                    continuation_mode=mode.value,
                )
            )
        except RuntimeError as exc:
            current = await store.get(invocation_id)
            code = (
                CAPABILITY_CONTINUATION_STALE
                if current is not None
                and current.revision != expected_revision
                else CAPABILITY_CONTINUATION_ATTEMPT_CONFLICT
            )
            raise CapabilityError(
                code=code,
                message=str(exc),
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
                details={
                    "expected_revision": expected_revision,
                    "current_revision": (
                        current.revision if current is not None else None
                    ),
                },
            ) from exc

        context.attempt = invocation.attempt
        try:
            invocation, attempt = (
                await self.invocation_lifecycle.start_continuation_attempt(
                    invocation,
                    attempt,
                )
            )
        except RuntimeError as exc:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_STALE,
                message=str(exc),
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            ) from exc
        # Bind only after the atomic RUNNING transition so the dispatch
        # callback closes over the current invocation revision.
        self._bind_remote_dispatch_started(
            driver,
            invocation,
            continuation_dispatch_guard=continuation_dispatch_guard,
            require_post_approval_authority=require_post_approval_authority,
            selected_implementation_id=implementation.implementation_id,
            target_connection_id=target_connection_id,
            origin_connection_id=continuation_origin_connection_id,
        )

        try:
            result = await self._run_invocation_attempt(
                invocation=invocation,
                attempt=attempt,
                driver=driver,
                selected_implementation_id=implementation.implementation_id,
                selected_implementation=implementation,
                effective_implementation_id=implementation.implementation_id,
                effective_driver_kind=implementation.driver_kind,
                context=context,
                capability_id=invocation.capability_id,
                arguments=invocation.arguments,
                identity=None,
                request_metadata=dict(context.metadata),
                routing_connection_id=target_connection_id,
                started=started,
                allow_internal_retry=False,
                canonical_agent_tool_hard_timeout=False,
                timeout_seconds=None,
                continuation_mode=mode,
                chat_turn_id=chat_turn_id if chat_turn_id == invocation.turn_id else None,
            )
        except BaseException:
            persisted = await store.get(invocation.invocation_id)
            try:
                await self._finalize_tool_quota_for_invocation(
                    continuation_admission,
                    persisted,
                )
            except Exception:
                logger.exception(
                    "UBQ-3 terminal reconciliation failed after continuation error",
                    invocation_id=invocation.invocation_id,
                    capability_id=invocation.capability_id,
                )
            raise

        persisted = await store.get(invocation.invocation_id)
        await self._finalize_tool_quota_for_invocation(
            continuation_admission,
            persisted,
        )
        return result

    def _validate_existing_continuation(
        self,
        invocation: CapabilityInvocation,
        *,
        mode: ExistingInvocationContinuationMode,
        expected_revision: int,
        expected_request_fingerprint: str,
    ) -> None:
        if invocation.revision != expected_revision:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_STALE,
                message="CapabilityInvocation revision changed after planning.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
                details={
                    "expected_revision": expected_revision,
                    "current_revision": invocation.revision,
                },
            )
        if (
            not invocation.capability_version
            or not invocation.request_fingerprint
            or invocation.request_fingerprint
            != expected_request_fingerprint
        ):
            raise CapabilityError(
                code=REMOTE_INVOCATION_CONFLICT,
                message="Continuation semantic fingerprint does not match.",
                category="RECONCILIATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        recomputed = capability_request_fingerprint(
            capability_id=invocation.capability_id,
            capability_version=invocation.capability_version,
            arguments=invocation.arguments,
            target=invocation.target,
        )
        if recomputed != invocation.request_fingerprint:
            raise CapabilityError(
                code=REMOTE_INVOCATION_CONFLICT,
                message="Durable invocation arguments no longer match fingerprint.",
                category="RECONCILIATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        if not invocation.execution_id or not invocation.tool_call_id:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_INVALID_STATE,
                message=(
                    "Agent-owned continuation requires durable execution_id "
                    "and tool_call_id lineage."
                ),
                category="CONTINUATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        if (
            invocation.state is not CapabilityInvocationState.WAITING
            or invocation.wait_reason is not CapabilityWaitReason.CONNECTION
        ):
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_INVALID_STATE,
                message=(
                    "Existing invocation continuation requires "
                    "WAITING(CONNECTION)."
                ),
                category="CONTINUATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
                details={
                    "state": invocation.state.value,
                    "wait_reason": (
                        invocation.wait_reason.value
                        if invocation.wait_reason is not None
                        else None
                    ),
                },
            )

        if mode is ExistingInvocationContinuationMode.DISPATCH_NOT_DISPATCHED:
            allowed = (
                invocation.remote_outcome_state
                is RemoteOutcomeState.NOT_DISPATCHED
            )
        else:
            allowed = (
                invocation.remote_outcome_state
                in {
                    RemoteOutcomeState.IN_FLIGHT,
                    RemoteOutcomeState.OUTCOME_UNKNOWN,
                }
                and invocation.idempotency
                in {
                    CapabilityIdempotency.IDEMPOTENT,
                    CapabilityIdempotency.DEDUPLICATED,
                }
            )
        if not allowed:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_UNSAFE,
                message=(
                    f"Continuation mode {mode.value} is incompatible with "
                    "the durable R6 outcome/idempotency snapshot."
                ),
                category="CONTINUATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
                details={
                    "remote_outcome_state": (
                        invocation.remote_outcome_state.value
                        if invocation.remote_outcome_state is not None
                        else None
                    ),
                    "idempotency": invocation.idempotency.value,
                },
            )

    async def _validate_attempt_history(
        self,
        invocation: CapabilityInvocation,
    ) -> None:
        attempts = await self.invocation_lifecycle.store.list_attempts(
            invocation.invocation_id
        )
        numbers = sorted(item.attempt_number for item in attempts)
        expected = list(range(1, invocation.attempt + 1))
        if (
            numbers != expected
            or any(
                item.state not in TERMINAL_INVOCATION_STATES
                for item in attempts
            )
        ):
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_ATTEMPT_CONFLICT,
                message="CapabilityInvocation attempt history is inconsistent.",
                category="CONTINUATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
                details={
                    "invocation_attempt": invocation.attempt,
                    "attempt_numbers": numbers,
                    "attempt_states": [
                        item.state.value for item in attempts
                    ],
                },
            )

    def _resolve_continuation_target(
        self,
        invocation: CapabilityInvocation,
        *,
        target_connection_id: str | None,
    ) -> tuple[RemoteClientDriver, CapabilityImplementation]:
        if (
            not target_connection_id
            or self.catalog is None
            or self.connection_registry is None
            or self.realtime is None
        ):
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation target connection is unavailable.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        if target_connection_id == invocation.connection_id:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation requires a new connection generation.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        try:
            snapshot = self.connection_registry.get(target_connection_id)
        except Exception as exc:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation target connection does not exist.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            ) from exc
        if not snapshot.is_usable:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation target connection is not ACTIVE.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        client_id = str(snapshot.metadata.get("client_id") or "")
        if (
            not invocation.owner_user_id
            or snapshot.user_id != invocation.owner_user_id
            or not invocation.origin_client_id
            or client_id != invocation.origin_client_id
        ):
            raise CapabilityError(
                code="CAPABILITY_UNAUTHORIZED",
                message=(
                    "Continuation target must be the same user and stable "
                    "client installation."
                ),
                category="AUTHORIZATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )

        try:
            definition = self.catalog.get_definition(
                invocation.capability_id
            )
            candidates = [
                item
                for item in self.catalog.list_implementations(
                    invocation.capability_id,
                    routable_only=True,
                )
                if (
                    item.location is CapabilityExecutionLocation.CLIENT
                    and item.owner_type is CapabilityOwnerType.CLIENT
                    and item.driver_kind == "REMOTE_CLIENT"
                    and item.connection_id == target_connection_id
                    and item.owner_id == invocation.owner_user_id
                    and str(item.metadata.get("client_id") or "")
                    == invocation.origin_client_id
                    and item.version == invocation.capability_version
                    and implementation_supports_target(item, invocation.target)
                )
            ]
        except Exception as exc:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation capability is not available on target.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            ) from exc

        if (
            definition.version != invocation.capability_version
            or definition.kind is not invocation.kind
            or definition.execution_mode is not invocation.execution_mode
            or definition.idempotency is not invocation.idempotency
        ):
            raise CapabilityError(
                code=REMOTE_INVOCATION_CONFLICT,
                message="Continuation capability contract changed.",
                category="RECONCILIATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        if len(candidates) != 1:
            code = (
                REMOTE_INVOCATION_CONFLICT
                if len(candidates) > 1
                else CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE
            )
            raise CapabilityError(
                code=code,
                message=(
                    "Continuation requires exactly one matching client "
                    "implementation on the target connection."
                ),
                category="CONTINUATION",
                retryable=(len(candidates) == 0),
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
                details={"candidate_count": len(candidates)},
            )
        implementation = candidates[0]
        return (
            RemoteClientDriver(
                definition,
                self.realtime,
                target_connection_id,
            ),
            implementation,
        )

    def _revalidate_continuation_target_at_dispatch(
        self,
        invocation: CapabilityInvocation,
        *,
        target_connection_id: str | None,
    ) -> CapabilityImplementation:
        """Re-prove the live continuation target at the physical dispatch seam.

        Unlike the initial selector, this helper intentionally allows the
        invocation row to already carry the target connection from the R6
        continuation-attempt transition. It performs no durable mutation and
        returns the current catalog implementation only.
        """

        if (
            not target_connection_id
            or self.catalog is None
            or self.connection_registry is None
            or self.realtime is None
        ):
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation target connection is unavailable.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        try:
            snapshot = self.connection_registry.get(target_connection_id)
        except Exception as exc:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation target connection does not exist.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            ) from exc
        if not snapshot.is_usable:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation target connection is not ACTIVE.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )

        client_id = str(snapshot.metadata.get("client_id") or "")
        if (
            not invocation.owner_user_id
            or snapshot.user_id != invocation.owner_user_id
            or not invocation.origin_client_id
            or client_id != invocation.origin_client_id
        ):
            raise CapabilityError(
                code="CAPABILITY_UNAUTHORIZED",
                message=(
                    "Continuation target must be the same user and stable "
                    "client installation."
                ),
                category="AUTHORIZATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        try:
            definition = self.catalog.get_definition(
                invocation.capability_id
            )
            candidates = [
                item
                for item in self.catalog.list_implementations(
                    invocation.capability_id,
                    routable_only=True,
                )
                if (
                    item.location is CapabilityExecutionLocation.CLIENT
                    and item.owner_type is CapabilityOwnerType.CLIENT
                    and item.driver_kind == "REMOTE_CLIENT"
                    and item.connection_id == target_connection_id
                    and item.owner_id == invocation.owner_user_id
                    and str(item.metadata.get("client_id") or "")
                    == invocation.origin_client_id
                    and item.version == invocation.capability_version
                    and implementation_supports_target(item, invocation.target)
                )
            ]
        except Exception as exc:
            raise CapabilityError(
                code=CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE,
                message="Continuation capability is not available on target.",
                category="CONTINUATION",
                retryable=True,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            ) from exc

        if (
            definition.version != invocation.capability_version
            or definition.kind is not invocation.kind
            or definition.execution_mode is not invocation.execution_mode
            or definition.idempotency is not invocation.idempotency
        ):
            raise CapabilityError(
                code=REMOTE_INVOCATION_CONFLICT,
                message="Continuation capability contract changed.",
                category="RECONCILIATION",
                retryable=False,
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
            )
        if len(candidates) != 1:
            code = (
                REMOTE_INVOCATION_CONFLICT
                if len(candidates) > 1
                else CAPABILITY_CONTINUATION_TARGET_UNAVAILABLE
            )
            raise CapabilityError(
                code=code,
                message=(
                    "Continuation requires exactly one live client "
                    "implementation at dispatch."
                ),
                category="CONTINUATION",
                retryable=(len(candidates) == 0),
                safe_for_client=True,
                capability_id=invocation.capability_id,
                invocation_id=invocation.invocation_id,
                details={"candidate_count": len(candidates)},
            )
        return candidates[0]

    @staticmethod
    def _require_same_logical_invocation(
        existing: CapabilityInvocation,
        candidate: CapabilityInvocation,
    ) -> None:
        fields = (
            "invocation_id",
            "owner_user_id",
            "capability_id",
            "capability_version",
            "kind",
            "execution_mode",
            "idempotency",
            "request_fingerprint",
            "target",
            "execution_id",
            "workflow_id",
            "tool_call_id",
            "session_id",
            "turn_id",
        )
        mismatched = [
            field
            for field in fields
            if getattr(existing, field) != getattr(candidate, field)
        ]
        if (
            mismatched
            or dict(existing.arguments or {}) != dict(candidate.arguments or {})
        ):
            raise CapabilityError(
                code=REMOTE_INVOCATION_CONFLICT,
                message="Capability invocation id conflicts with durable logical identity.",
                category="CONCURRENCY",
                retryable=False,
                safe_for_client=True,
                capability_id=candidate.capability_id,
                invocation_id=candidate.invocation_id,
                details={"mismatched_fields": mismatched},
            )

    async def _preflight_existing_tool_invocation(
        self,
        existing: CapabilityInvocation,
        candidate: CapabilityInvocation,
        *,
        implementation_id: str,
        driver_kind: str,
        connection_id: str | None,
    ) -> str:
        """Reject semantic/state conflicts before any renewable quota mutation."""
        self._require_same_logical_invocation(existing, candidate)

        if (
            existing.state is CapabilityInvocationState.CREATED
            and existing.attempt == 0
        ):
            attempts = await self.invocation_lifecycle.store.list_attempts(
                existing.invocation_id
            )
            if attempts:
                raise CapabilityError(
                    code=REMOTE_INVOCATION_CONFLICT,
                    message=(
                        "CREATED invocation has ambiguous persisted attempt "
                        "history."
                    ),
                    category="CONCURRENCY",
                    retryable=False,
                    safe_for_client=False,
                    capability_id=existing.capability_id,
                    invocation_id=existing.invocation_id,
                )
            return "INITIAL_CREATED"

        if (
            existing.state is CapabilityInvocationState.DISPATCHING
            and existing.attempt == 1
        ):
            attempts = await self.invocation_lifecycle.store.list_attempts(
                existing.invocation_id
            )
            if (
                len(attempts) != 1
                or attempts[0].attempt_number != 1
                or attempts[0].state
                is not CapabilityInvocationState.DISPATCHING
                or attempts[0].implementation_id != implementation_id
                or attempts[0].driver_kind != driver_kind
                or attempts[0].connection_id != connection_id
            ):
                raise CapabilityError(
                    code=REMOTE_INVOCATION_CONFLICT,
                    message=(
                        "DISPATCHING invocation has ambiguous or changed "
                        "initial-attempt authority."
                    ),
                    category="CONCURRENCY",
                    retryable=False,
                    safe_for_client=False,
                    capability_id=existing.capability_id,
                    invocation_id=existing.invocation_id,
                )
            return "INITIAL_DISPATCHING"

        if existing.state in TERMINAL_INVOCATION_STATES:
            return "TERMINAL"

        raise CapabilityError(
            code=REMOTE_INVOCATION_CONFLICT,
            message=(
                "Ordinary capability execution cannot acquire renewable quota "
                f"for an existing {existing.state.value} invocation."
            ),
            category="CONCURRENCY",
            retryable=False,
            safe_for_client=True,
            capability_id=existing.capability_id,
            invocation_id=existing.invocation_id,
            details={
                "state": existing.state.value,
                "attempt": existing.attempt,
            },
        )

    async def _finalize_tool_quota_for_invocation(
        self,
        admission: ToolQuotaAdmission | None,
        invocation: CapabilityInvocation | None,
    ) -> ToolQuotaAdmission | None:
        service = self.tool_quota_service
        if service is None or admission is None or admission.historical_bridge:
            return admission
        if invocation is None:
            return admission

        if (
            invocation.state is CapabilityInvocationState.COMPLETED
            or invocation.remote_outcome_state
            is RemoteOutcomeState.TERMINAL_COMMITTED
            or (
                invocation.state is CapabilityInvocationState.FAILED
                and invocation.remote_outcome_state is None
            )
        ):
            return await service.settle_tool_call(admission)

        if (
            invocation.state in TERMINAL_INVOCATION_STATES
            and invocation.remote_outcome_state
            is RemoteOutcomeState.NOT_DISPATCHED
        ):
            return await service.release_tool_call(admission)

        # WAITING, IN_FLIGHT, OUTCOME_UNKNOWN, local timeout/cancel ambiguity,
        # and any other uncertain state remain fail-closed as RESERVED.
        return admission

    @staticmethod
    def _replayed_terminal_result(
        invocation: CapabilityInvocation,
        *,
        started: float,
    ) -> CapabilityResult:
        if invocation.state is CapabilityInvocationState.COMPLETED:
            completed_at = invocation.completed_at or datetime.now(timezone.utc)
            started_at = invocation.started_at or invocation.created_at
            duration_ms = max(
                0.0,
                (completed_at - started_at).total_seconds() * 1000.0,
            )
            return CapabilityResult(
                invocation_id=invocation.invocation_id,
                capability_id=invocation.capability_id,
                output=invocation.output,
                output_type=type(invocation.output).__name__,
                started_at=started_at,
                completed_at=completed_at,
                duration_ms=duration_ms,
                metadata={
                    "attempt": invocation.attempt,
                    "replayed_terminal": True,
                },
            )

        error = dict(invocation.error or {})
        raise CapabilityError(
            code=str(error.get("code") or REMOTE_INVOCATION_CONFLICT),
            message=str(
                error.get("message")
                or "Capability invocation is already terminal."
            ),
            category=str(error.get("category") or "REPLAY"),
            retryable=bool(error.get("retryable", False)),
            safe_for_client=bool(error.get("safe_for_client", True)),
            cause_type=error.get("cause_type"),
            capability_id=invocation.capability_id,
            invocation_id=invocation.invocation_id,
            details=dict(error.get("details") or {}),
        )

    async def execute_capability(
        self,
        capability_id: str,
        arguments: Mapping[str, Any],
        identity: Identity,
        *,
        execution_id: str | None = None,
        caller_agent_execution_id: str | None = None,
        caller_execution_remaining_seconds: float | None = None,
        caller_iteration_remaining_seconds: float | None = None,
        invocation_id: str | None = None,
        turn_id: str | None = None,
        request_id: str | None = None,
        session_id: str | None = None,
        task_id: str | None = None,
        branch_id: str | None = None,
        correlation_id: str | None = None,
        trace_id: str | None = None,
        connection_id: str | None = None,
        target: CapabilityInvocationTarget | Mapping[str, Any] | None = None,
        workflow_id: str | None = None,
        timeout_seconds: float | None = None,
        cancellation_event: asyncio.Event | None = None,
        metadata: Optional[Dict[str, Any]] = None,
        initial_dispatch_guard: InitialDispatchGuard | None = None,
        require_post_approval_authority: bool = False,
    ) -> CapabilityResult:
        if require_post_approval_authority and initial_dispatch_guard is None:
            raise ValueError("The final Tool authority check requires an execution guard.")
        started = time.perf_counter()
        if caller_agent_execution_id is not None:
            if execution_id is None:
                execution_id = caller_agent_execution_id
            elif execution_id != caller_agent_execution_id:
                raise ValueError(
                    "caller_agent_execution_id must match execution_id "
                    "for Agent-owned capability invocations."
                )

        request_metadata = dict(metadata or {})
        metadata_target = request_metadata.pop("target", None)
        try:
            if target is not None and metadata_target is not None:
                explicit_target = coerce_capability_target(target)
                metadata_semantic_target = coerce_capability_target(
                    metadata_target
                )
                if explicit_target != metadata_semantic_target:
                    raise ValueError(
                        "Explicit target does not match metadata['target']."
                    )
                canonical_target = explicit_target
            else:
                canonical_target = coerce_capability_target(
                    target if target is not None else metadata_target
                )
        except (TypeError, ValueError) as exc:
            raise CapabilityError(
                code="CAPABILITY_INVALID_TARGET",
                message=str(exc),
                category="VALIDATION",
                retryable=False,
                safe_for_client=True,
                cause_type=type(exc).__name__,
                capability_id=capability_id,
                invocation_id=invocation_id,
            ) from exc
        effective_correlation_id = (
            correlation_id
            if correlation_id is not None
            else request_metadata.get("correlation_id")
        )
        effective_trace_id = (
            trace_id
            if trace_id is not None
            else request_metadata.get("trace_id")
        )
        metadata_connection_id = request_metadata.get("connection_id")
        if (
            connection_id is not None
            and metadata_connection_id is not None
            and connection_id != metadata_connection_id
        ):
            raise ValueError(
                "Explicit connection_id does not match metadata['connection_id']."
            )

        driver, selected_implementation_id = self._resolve_execution_driver(
            capability_id,
            identity,
            request_metadata,
            connection_id=connection_id,
            target=canonical_target,
        )
        if not driver:
            raise ValueError(
                f"Capability '{capability_id}' not found or unavailable."
            )
        if not self.authorization.is_allowed(identity, driver):
            raise PermissionError(
                f"Capability '{capability_id}' is not authorized."
            )

        effective_execution_connection_id = (
            connection_id or metadata_connection_id
        )
        if isinstance(driver, RemoteClientDriver):
            # A semantic target may resolve the active physical connection
            # without the caller naming a transient connection generation.
            effective_execution_connection_id = driver.connection_id

        tool_quota_enabled = (
            driver.definition.kind is CapabilityKind.TOOL
            and self.tool_quota_service is not None
            and bool(getattr(self.tool_quota_service, "enabled", False))
        )

        canonical_agent_tool_hard_timeout = (
            caller_agent_execution_id is not None
            and timeout_seconds is not None
            and driver.definition.kind is CapabilityKind.TOOL
            and driver.definition.execution_mode
            is not CapabilityExecutionMode.LONG_RUNNING
        )

        if tool_quota_enabled:
            validation = self.argument_validator.validate(
                driver.definition,
                arguments,
            )
            if not validation.valid:
                code = validation.error_code or "CAPABILITY_INVALID_ARGUMENT"
                raise CapabilityError(
                    code=code,
                    message=validation.error_message or code,
                    category="VALIDATION",
                    retryable=False,
                    safe_for_client=True,
                    capability_id=capability_id,
                    invocation_id=invocation_id,
                )

        context = CapabilityExecutionContext.create(
            identity=identity,
            execution_id=execution_id,
            invocation_id=invocation_id,
            caller_agent_execution_id=caller_agent_execution_id,
            caller_execution_remaining_seconds=(
                caller_execution_remaining_seconds
            ),
            caller_iteration_remaining_seconds=(
                caller_iteration_remaining_seconds
            ),
            request_id=request_id,
            session_id=session_id,
            task_id=task_id,
            branch_id=branch_id,
            correlation_id=effective_correlation_id,
            trace_id=effective_trace_id,
            connection_id=effective_execution_connection_id,
            target=canonical_target,
            workflow_id=workflow_id,
            timeout_seconds=timeout_seconds,
            cancellation_event=cancellation_event,
            metadata=request_metadata,
        )

        selected_implementation = (
            self.catalog.get_implementation(selected_implementation_id)
            if (
                self.catalog is not None
                and selected_implementation_id is not None
            )
            else None
        )
        effective_implementation_id = (
            selected_implementation_id or f"legacy:{capability_id}"
        )
        effective_driver_kind = (
            selected_implementation.driver_kind
            if selected_implementation is not None
            else type(driver).__name__
        )
        origin_client_id = None
        if (
            selected_implementation is not None
            and selected_implementation.location
            is CapabilityExecutionLocation.CLIENT
        ):
            origin_client_id = selected_implementation.metadata.get("client_id")
        elif isinstance(driver, RemoteClientDriver):
            origin_client_id = request_metadata.get("client_id")

        request_fingerprint = capability_request_fingerprint(
            capability_id=capability_id,
            capability_version=driver.definition.version,
            arguments=arguments,
            target=canonical_target,
        )
        candidate = CapabilityInvocation(
            invocation_id=context.invocation_id,
            capability_id=capability_id,
            capability_version=driver.definition.version,
            kind=driver.definition.kind,
            execution_mode=driver.definition.execution_mode,
            idempotency=driver.definition.idempotency,
            request_fingerprint=request_fingerprint,
            target=canonical_target,
            owner_user_id=identity.user_id,
            origin_client_id=origin_client_id,
            remote_outcome_state=(
                RemoteOutcomeState.NOT_DISPATCHED
                if isinstance(driver, RemoteClientDriver)
                else None
            ),
            implementation_id=effective_implementation_id,
            driver_kind=effective_driver_kind,
            session_id=context.session_id,
            turn_id=turn_id or request_metadata.get("turn_id"),
            # Only caller-supplied execution lineage is durable logical
            # identity. Direct API/DIRECT calls may receive a request-local
            # generated execution id in CapabilityExecutionContext; persisting
            # that synthetic id would make same-invocation replay conflict.
            execution_id=(
                execution_id
                if tool_quota_enabled
                else context.execution_id
            ),
            workflow_id=context.workflow_id,
            tool_call_id=request_metadata.get("tool_call_id"),
            connection_id=context.connection_id,
            max_attempts=max(
                1,
                int(request_metadata.get("max_attempts", 1)),
            ),
            arguments=dict(arguments),
            deadline_at=(
                datetime.now(timezone.utc)
                + timedelta(seconds=timeout_seconds)
                if timeout_seconds is not None
                else None
            ),
            correlation_id=context.correlation_id,
            trace_id=context.trace_id,
        )

        admission: ToolQuotaAdmission | None = None
        preexisting: CapabilityInvocation | None = None
        preexisting_mode: str | None = None
        if tool_quota_enabled:
            try:
                resolver = getattr(
                    self.tool_quota_service,
                    "resolve_owner",
                    None,
                )
                if callable(resolver):
                    resolution = await resolver(
                        identity=identity,
                        task_id=context.task_id,
                    )
                    if resolution is not None:
                        candidate.owner_user_id = resolution.owner_user_id
            except (UserToolQuotaError, UserBudgetDualAccountingError) as exc:
                code = str(
                    getattr(exc, "code", "USER_BUDGET_OWNER_UNRESOLVED")
                )
                raise CapabilityError(
                    code=code,
                    message=str(exc),
                    category="QUOTA",
                    retryable=False,
                    safe_for_client=(
                        code == "USER_BUDGET_OWNER_UNRESOLVED"
                    ),
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=candidate.invocation_id,
                ) from exc

            preexisting = await self.invocation_lifecycle.store.get(
                candidate.invocation_id
            )
            if preexisting is not None:
                preexisting_mode = (
                    await self._preflight_existing_tool_invocation(
                        preexisting,
                        candidate,
                        implementation_id=effective_implementation_id,
                        driver_kind=effective_driver_kind,
                        connection_id=context.connection_id,
                    )
                )

            try:
                if preexisting is None:
                    admission = await self.tool_quota_service.reserve_tool_call(
                        identity=identity,
                        invocation_id=candidate.invocation_id,
                        capability_id=capability_id,
                        request_fingerprint=request_fingerprint,
                        arguments=dict(arguments),
                        execution_id=candidate.execution_id,
                        tool_call_id=candidate.tool_call_id,
                        task_id=context.task_id,
                        workflow_id=candidate.workflow_id,
                        session_id=candidate.session_id,
                    )
                else:
                    authority = (
                        await self.tool_quota_service.find_tool_call_authority(
                            owner_user_id=str(
                                preexisting.owner_user_id or ""
                            ),
                            invocation_id=preexisting.invocation_id,
                            capability_id=preexisting.capability_id,
                            request_fingerprint=str(
                                preexisting.request_fingerprint or ""
                            ),
                            arguments=dict(preexisting.arguments or {}),
                            execution_id=preexisting.execution_id,
                            tool_call_id=preexisting.tool_call_id,
                            workflow_id=preexisting.workflow_id,
                            session_id=preexisting.session_id,
                        )
                    )
                    if preexisting_mode == "TERMINAL":
                        if authority is None:
                            raise UserToolQuotaConflictError(
                                "terminal invocation has no pre-existing "
                                "UBQ charge authority"
                            )
                        admission = authority
                    elif authority is None:
                        admission = (
                            await self.tool_quota_service.reserve_tool_call(
                                identity=identity,
                                invocation_id=candidate.invocation_id,
                                capability_id=capability_id,
                                request_fingerprint=request_fingerprint,
                                arguments=dict(arguments),
                                execution_id=candidate.execution_id,
                                tool_call_id=candidate.tool_call_id,
                                task_id=context.task_id,
                                workflow_id=candidate.workflow_id,
                                session_id=candidate.session_id,
                            )
                        )
                    elif (
                        authority.historical_bridge
                        or authority.reservation_state != "RESERVED"
                    ):
                        raise UserToolQuotaConflictError(
                            "pre-dispatch invocation has incompatible terminal "
                            "UBQ charge authority"
                        )
                    else:
                        admission = authority
            except (UserToolQuotaError, UserBudgetDualAccountingError) as exc:
                code = str(getattr(exc, "code", "USER_TOOL_QUOTA_ERROR"))
                raise CapabilityError(
                    code=code,
                    message=str(exc),
                    category="QUOTA",
                    retryable=False,
                    safe_for_client=code in {
                        "USER_TOOL_QUOTA_EXHAUSTED",
                        "USER_TOOL_CAPABILITY_QUOTA_EXHAUSTED",
                        "USER_BUDGET_OWNER_UNRESOLVED",
                    },
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=candidate.invocation_id,
                ) from exc
            if admission is not None:
                candidate.owner_user_id = admission.owner_user_id

        if not tool_quota_enabled:
            await self.invocation_lifecycle.create(candidate)
            invocation = candidate
            self._bind_remote_dispatch_started(driver, invocation)
            invocation.attempt = 1
            attempt = await self.invocation_lifecycle.start_attempt(
                invocation,
                implementation_id=effective_implementation_id,
                driver_kind=effective_driver_kind,
                connection_id=context.connection_id,
            )
            await self.invocation_lifecycle.transition(
                invocation,
                CapabilityInvocationState.DISPATCHING,
                attempt_id=attempt.attempt_id,
            )
            await self.invocation_lifecycle.transition(
                invocation,
                CapabilityInvocationState.RUNNING,
                attempt_id=attempt.attempt_id,
            )
            return await self._run_invocation_attempt(
                invocation=invocation,
                attempt=attempt,
                driver=driver,
                selected_implementation_id=selected_implementation_id,
                selected_implementation=selected_implementation,
                effective_implementation_id=effective_implementation_id,
                effective_driver_kind=effective_driver_kind,
                context=context,
                capability_id=capability_id,
                arguments=arguments,
                identity=identity,
                request_metadata=request_metadata,
                routing_connection_id=context.connection_id,
                started=started,
                allow_internal_retry=True,
                canonical_agent_tool_hard_timeout=(
                    canonical_agent_tool_hard_timeout
                ),
                timeout_seconds=timeout_seconds,
                chat_turn_id=turn_id if turn_id == invocation.turn_id else None,
                initial_dispatch_guard=initial_dispatch_guard,
                require_post_approval_authority=require_post_approval_authority,
            )

        existing = await self.invocation_lifecycle.store.get(
            candidate.invocation_id
        )
        if admission is not None and existing is None:
            historical_without_invocation = admission.historical_bridge
            direct_terminal_without_invocation = (
                not admission.historical_bridge
                and admission.reservation_state != "RESERVED"
            )
            if (
                historical_without_invocation
                or direct_terminal_without_invocation
            ):
                raise CapabilityError(
                    code=REMOTE_INVOCATION_CONFLICT,
                    message=(
                        "Existing UBQ charge authority has no recoverable "
                        "durable CapabilityInvocation."
                    ),
                    category="CONCURRENCY",
                    retryable=False,
                    safe_for_client=False,
                    capability_id=capability_id,
                    invocation_id=candidate.invocation_id,
                )

        if existing is None:
            try:
                await self.invocation_lifecycle.create(candidate)
                invocation = candidate
            except Exception:
                winner = await self.invocation_lifecycle.store.get(
                    candidate.invocation_id
                )
                if winner is None:
                    raise
                self._require_same_logical_invocation(winner, candidate)
                invocation = winner
        else:
            self._require_same_logical_invocation(existing, candidate)
            invocation = existing

        if invocation.state in TERMINAL_INVOCATION_STATES:
            admission = await self._finalize_tool_quota_for_invocation(
                admission,
                invocation,
            )
            return self._replayed_terminal_result(
                invocation,
                started=started,
            )

        if (
            invocation.state is CapabilityInvocationState.CREATED
            and invocation.attempt == 0
        ):
            invocation, attempt = (
                await self.invocation_lifecycle.begin_initial_attempt(
                    invocation,
                    implementation_id=effective_implementation_id,
                    driver_kind=effective_driver_kind,
                    connection_id=context.connection_id,
                )
            )
            invocation, attempt = (
                await self.invocation_lifecycle.start_initial_attempt(
                    invocation,
                    attempt,
                )
            )
        elif (
            invocation.state is CapabilityInvocationState.DISPATCHING
            and invocation.attempt == 1
        ):
            attempts = await self.invocation_lifecycle.store.list_attempts(
                invocation.invocation_id
            )
            if (
                len(attempts) != 1
                or attempts[0].attempt_number != 1
                or attempts[0].state
                is not CapabilityInvocationState.DISPATCHING
            ):
                raise CapabilityError(
                    code=REMOTE_INVOCATION_CONFLICT,
                    message="Initial invocation attempt history is ambiguous.",
                    category="CONCURRENCY",
                    retryable=False,
                    safe_for_client=False,
                    capability_id=capability_id,
                    invocation_id=invocation.invocation_id,
                )
            attempt = attempts[0]
            if (
                attempt.implementation_id != effective_implementation_id
                or attempt.driver_kind != effective_driver_kind
                or attempt.connection_id != context.connection_id
            ):
                raise CapabilityError(
                    code=REMOTE_INVOCATION_CONFLICT,
                    message=(
                        "Initial attempt target changed before physical dispatch."
                    ),
                    category="ROUTING",
                    retryable=True,
                    safe_for_client=True,
                    capability_id=capability_id,
                    invocation_id=invocation.invocation_id,
                )
            invocation, attempt = (
                await self.invocation_lifecycle.start_initial_attempt(
                    invocation,
                    attempt,
                )
            )
        else:
            raise CapabilityError(
                code=REMOTE_INVOCATION_CONFLICT,
                message=(
                    "Ordinary capability execution cannot restart an existing "
                    f"{invocation.state.value} invocation."
                ),
                category="CONCURRENCY",
                retryable=False,
                safe_for_client=True,
                capability_id=capability_id,
                invocation_id=invocation.invocation_id,
                details={
                    "state": invocation.state.value,
                    "attempt": invocation.attempt,
                },
            )

        context.attempt = invocation.attempt
        self._bind_remote_dispatch_started(driver, invocation)

        try:
            result = await self._run_invocation_attempt(
                invocation=invocation,
                attempt=attempt,
                driver=driver,
                selected_implementation_id=selected_implementation_id,
                selected_implementation=selected_implementation,
                effective_implementation_id=effective_implementation_id,
                effective_driver_kind=effective_driver_kind,
                context=context,
                capability_id=capability_id,
                arguments=arguments,
                identity=identity,
                request_metadata=request_metadata,
                routing_connection_id=context.connection_id,
                started=started,
                allow_internal_retry=True,
                canonical_agent_tool_hard_timeout=(
                    canonical_agent_tool_hard_timeout
                ),
                timeout_seconds=timeout_seconds,
                chat_turn_id=turn_id if turn_id == invocation.turn_id else None,
                initial_dispatch_guard=initial_dispatch_guard,
                require_post_approval_authority=require_post_approval_authority,
            )
        except BaseException:
            persisted = await self.invocation_lifecycle.store.get(
                invocation.invocation_id
            )
            try:
                await self._finalize_tool_quota_for_invocation(
                    admission,
                    persisted,
                )
            except Exception:
                logger.exception(
                    "UBQ-3 terminal reconciliation failed after capability error",
                    invocation_id=invocation.invocation_id,
                    capability_id=capability_id,
                )
            raise

        persisted = await self.invocation_lifecycle.store.get(
            invocation.invocation_id
        )
        await self._finalize_tool_quota_for_invocation(
            admission,
            persisted,
        )
        return result

    async def _warn_before_driver(
        self,
        invocation: CapabilityInvocation,
        attempt: CapabilityInvocationAttempt,
        arguments: Mapping[str, Any],
        chat_turn_id: str | None,
        task_execution_id: str | None,
    ) -> None:
        warning = await self.tool_risk_warnings.before_dispatch(
            invocation, arguments, chat_turn_id=chat_turn_id, task_execution_id=task_execution_id,
        )
        if warning is not None and invocation.execution_id is not None:
            await self.invocation_lifecycle.record_tool_risk(attempt, warning.sources)

    async def _run_invocation_attempt(
        self,
        *,
        invocation: CapabilityInvocation,
        attempt: CapabilityInvocationAttempt,
        driver: BaseCapabilityDriver,
        selected_implementation_id: str | None,
        selected_implementation: CapabilityImplementation | None,
        effective_implementation_id: str,
        effective_driver_kind: str,
        context: CapabilityExecutionContext,
        capability_id: str,
        arguments: Mapping[str, Any],
        identity: Identity | None,
        request_metadata: Dict[str, Any],
        routing_connection_id: str | None,
        started: float,
        allow_internal_retry: bool,
        canonical_agent_tool_hard_timeout: bool,
        timeout_seconds: float | None,
        continuation_mode: ExistingInvocationContinuationMode | None = None,
        chat_turn_id: str | None = None,
        initial_dispatch_guard: InitialDispatchGuard | None = None,
        require_post_approval_authority: bool = False,
    ) -> CapabilityResult:
        logger.info(
            "Executing capability",
            capability_id=capability_id,
            invocation_id=context.invocation_id,
        )
        started_at = datetime.now(timezone.utc)
        excluded_implementation_ids: set[str] = set()

        def check_current_target(current: CapabilityInvocation) -> None:
            # The request fingerprint covers the version, arguments and target.
            # Bind the execution contract too, including after Desktop approval.
            if (driver.definition.kind is not current.kind
                    or driver.definition.execution_mode is not current.execution_mode
                    or driver.definition.idempotency is not current.idempotency):
                raise PermissionError("The Tool execution contract changed before dispatch.")
            fingerprint = capability_request_fingerprint(
                capability_id=capability_id, capability_version=driver.definition.version,
                arguments=arguments, target=context.target,
            )
            if fingerprint != current.request_fingerprint or not self.authorization.is_allowed(identity, driver):
                raise PermissionError("Tool target, arguments or authorization changed before dispatch.")
            remote = isinstance(driver, RemoteClientDriver)
            if require_post_approval_authority and remote and selected_implementation_id is None:
                raise PermissionError("Remote Tool confirmation requires a registered implementation.")
            if require_post_approval_authority and selected_implementation_id is not None:
                if not remote and self.driver_registry.get(selected_implementation_id) is not driver:
                    raise PermissionError("The local Tool binding changed before dispatch.")
                active = self.routing_policy.select(
                    self.catalog, capability_id, preferred_implementation_id=selected_implementation_id,
                    context=CapabilityRequestContext(
                        owner_id=identity.user_id,
                        connection_id=driver.connection_id if remote else routing_connection_id,
                        scopes=frozenset(identity.scopes), target=context.target,
                    ),
                    excluded_implementation_ids=frozenset(excluded_implementation_ids),
                )
                registered = self.catalog.get_definition(capability_id)
                # Catalog lifecycle transitions replace the implementation object.
                # An enabled ID alone does not prove uninterrupted registration.
                if (active is not selected_implementation
                        or active.implementation_id != selected_implementation_id
                        or (remote and active.connection_id != driver.connection_id)
                        or registered.version != driver.definition.version
                        or registered.kind is not current.kind
                        or registered.execution_mode is not current.execution_mode
                        or registered.idempotency is not current.idempotency):
                    raise PermissionError("The registered Tool target changed before dispatch.")
            if context.cancelled or context.remaining_seconds == 0:
                raise PermissionError("Tool authority expired or was cancelled before dispatch.")

        async def check_current_dispatch(current: CapabilityInvocation) -> None:
            assert initial_dispatch_guard is not None
            delegation = await initial_dispatch_guard(current)
            check_current_target(current)
            if current.kind is CapabilityKind.AGENT:
                if not isinstance(delegation, OwnedAgentDispatch) or delegation.driver is not driver:
                    raise PermissionError("A guarded Agent requires a bound child runner.")

                def check_child_binding():
                    delegation.check_binding()
                    check_current_target(current)

                async def run_child(supervisor, child):
                    from ..agent.persistence import ExecutionConflictError, LeaseAuthorityConflictError
                    try:
                        if supervisor is None or context.cancelled or not context.task_id:
                            raise PermissionError("A supervised Task is required.")
                        check_child_binding()
                        return await delegation.run(
                            supervisor, child, invocation=current, check_binding=check_child_binding,
                        )
                    except (PermissionError, ExecutionConflictError, LeaseAuthorityConflictError) as error:
                        raise self._dispatch_authority_error(current) from error

                context._owned_child_runner = run_child

        async def try_remote_retry(
            retry_error: dict[str, Any],
            *,
            allow_retry: bool,
        ) -> bool:
            nonlocal driver
            nonlocal selected_implementation_id
            nonlocal selected_implementation
            nonlocal effective_implementation_id
            nonlocal effective_driver_kind
            nonlocal attempt

            can_retry = (
                allow_internal_retry
                and allow_retry
                and invocation.attempt < invocation.max_attempts
                and self.catalog is not None
                and selected_implementation_id is not None
            )
            if not can_retry:
                return False

            if attempt.completed_at is None:
                await self.invocation_lifecycle.finish_attempt(
                    attempt,
                    CapabilityInvocationState.FAILED,
                    error=retry_error,
                )
            await self.invocation_lifecycle.transition(
                invocation,
                CapabilityInvocationState.RETRYING,
                attempt_id=attempt.attempt_id,
            )
            excluded_implementation_ids.add(selected_implementation_id)
            retry_metadata = {
                **request_metadata,
                "excluded_implementation_ids": sorted(
                    excluded_implementation_ids
                ),
            }
            try:
                driver, selected_implementation_id = (
                    self._resolve_execution_driver(
                        capability_id,
                        identity,
                        retry_metadata,
                        connection_id=routing_connection_id,
                        target=invocation.target,
                    )
                )
            except Exception:
                driver = None
                return False

            if driver is not None and not self.authorization.is_allowed(
                identity,
                driver,
            ):
                driver = None
                return False

            assert driver is not None
            assert selected_implementation_id is not None
            selected_implementation = self.catalog.get_implementation(
                selected_implementation_id
            )
            effective_implementation_id = selected_implementation_id
            effective_driver_kind = selected_implementation.driver_kind
            invocation.implementation_id = effective_implementation_id
            invocation.driver_kind = effective_driver_kind
            invocation.connection_id = selected_implementation.connection_id
            context.connection_id = selected_implementation.connection_id
            invocation.attempt += 1
            context.attempt = invocation.attempt
            self._bind_remote_dispatch_started(driver, invocation)
            attempt = await self.invocation_lifecycle.start_attempt(
                invocation,
                implementation_id=effective_implementation_id,
                driver_kind=effective_driver_kind,
                connection_id=selected_implementation.connection_id,
            )
            await self.invocation_lifecycle.transition(
                invocation,
                CapabilityInvocationState.DISPATCHING,
                attempt_id=attempt.attempt_id,
            )
            await self.invocation_lifecycle.transition(
                invocation,
                CapabilityInvocationState.RUNNING,
                attempt_id=attempt.attempt_id,
            )
            return True

        while True:
            previous_remote_outcome = invocation.remote_outcome_state
            driver_phase_entered = False
            try:
                if self.tool_risk_warnings is not None:
                    try:
                        await self._await_invocation_operation(
                            context,
                            lambda: self._warn_before_driver(
                                invocation, attempt, arguments, chat_turn_id,
                                context.caller_agent_execution_id,
                            ),
                            task_name=f"capability-risk:{context.invocation_id}",
                        )
                    except asyncio.TimeoutError:
                        raise
                    except Exception as exc:
                        raise CapabilityError(
                            code="TOOL_RISK_CHECK_UNAVAILABLE",
                            message="Tool risk warning rules could not be evaluated.",
                            category="EXECUTION",
                            retryable=False,
                            safe_for_client=True,
                            capability_id=capability_id,
                            invocation_id=invocation.invocation_id,
                        ) from exc
                    if context.remaining_seconds == 0:
                        raise asyncio.TimeoutError()
                if context.cancelled:
                    raise asyncio.CancelledError()
                driver_options = {}
                if initial_dispatch_guard is not None:
                    if isinstance(driver, RemoteClientDriver):
                        self._bind_remote_dispatch_started(
                            driver, invocation, initial_dispatch_guard=check_current_dispatch,
                            require_post_approval_authority=require_post_approval_authority,
                        )
                    else:
                        driver_options["before_execute"] = lambda: self._check_initial_dispatch(
                            invocation, check_current_dispatch,
                        )
                driver_phase_entered = True
                raw_output = await self._execute_driver_once(
                    driver,
                    context,
                    capability_id=capability_id,
                    arguments=arguments,
                    **driver_options,
                )
                break
            except OwnedChildWaiting as exc:
                if invocation is not exc.invocation or invocation.kind is not CapabilityKind.AGENT:
                    raise self._dispatch_authority_error(invocation) from exc
                # End this attempt without publishing a terminal Tool result.
                # Only the child's own remote invocation can be reconciled.
                suspended = CapabilityError(
                    code="WAITING_FOR_AGENT", message=str(exc), category="RECONCILIATION",
                    retryable=False, safe_for_client=True, capability_id=capability_id,
                    invocation_id=invocation.invocation_id,
                )
                await self.invocation_lifecycle.finish_attempt(
                    attempt, CapabilityInvocationState.FAILED, error=suspended.model_dump(),
                )
                await self.invocation_lifecycle.transition(
                    invocation, CapabilityInvocationState.WAITING,
                    wait_reason=CapabilityWaitReason.DEPENDENCY, attempt_id=attempt.attempt_id,
                )
                raise suspended from exc
            except ConnectionStateError as exc:
                # The transport rejected the connection before remote invoke
                # could enter the send boundary.  Restore the durable proof
                # that this attempt did not dispatch.
                if (
                    isinstance(driver, RemoteClientDriver)
                    and invocation.remote_outcome_state
                    is RemoteOutcomeState.IN_FLIGHT
                    and continuation_mode
                    is not ExistingInvocationContinuationMode.REPLAY_SAFE
                ):
                    await self.invocation_lifecycle.update_remote_outcome(
                        invocation,
                        RemoteOutcomeState.NOT_DISPATCHED,
                    )
                details = {
                    "connection_id": context.connection_id,
                    "invocation_id": context.invocation_id,
                    "remote_outcome_state": (
                        invocation.remote_outcome_state.value
                        if invocation.remote_outcome_state is not None
                        else None
                    ),
                    "idempotency": invocation.idempotency.value,
                    "request_fingerprint": invocation.request_fingerprint,
                }
                retry_error = {
                    "code": "REMOTE_CONNECTION_LOST",
                    "message": str(exc),
                    "details": details,
                }
                if await try_remote_retry(
                    retry_error,
                    allow_retry=True,
                ):
                    continue

                normalized = CapabilityError(
                    code="REMOTE_CONNECTION_LOST",
                    message=str(exc),
                    category="CONNECTION",
                    retryable=False,
                    safe_for_client=True,
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=context.invocation_id,
                    details=details,
                )
                error = normalized.model_dump()
                if attempt.completed_at is None:
                    await self.invocation_lifecycle.finish_attempt(
                        attempt,
                        CapabilityInvocationState.FAILED,
                        error=error,
                    )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.WAITING,
                    wait_reason=CapabilityWaitReason.CONNECTION,
                    attempt_id=attempt.attempt_id,
                )
                raise normalized from exc
            except RemoteConnectionLost as exc:
                if (
                    isinstance(driver, RemoteClientDriver)
                    and invocation.remote_outcome_state
                    is not RemoteOutcomeState.OUTCOME_UNKNOWN
                ):
                    await self.invocation_lifecycle.update_remote_outcome(
                        invocation,
                        RemoteOutcomeState.OUTCOME_UNKNOWN,
                    )
                details = {
                    "connection_id": exc.connection_id,
                    "invocation_id": exc.invocation_id,
                    "remote_outcome_state": RemoteOutcomeState.OUTCOME_UNKNOWN.value,
                    "idempotency": invocation.idempotency.value,
                    "request_fingerprint": invocation.request_fingerprint,
                }
                retry_error = {
                    "code": REMOTE_OUTCOME_UNKNOWN,
                    "message": str(exc),
                    "details": details,
                }
                replay_safe = invocation.idempotency in {
                    CapabilityIdempotency.IDEMPOTENT,
                    CapabilityIdempotency.DEDUPLICATED,
                }
                if await try_remote_retry(
                    retry_error,
                    allow_retry=replay_safe,
                ):
                    continue

                normalized = CapabilityError(
                    code=REMOTE_OUTCOME_UNKNOWN,
                    message=str(exc),
                    category="RECONCILIATION",
                    retryable=False,
                    safe_for_client=True,
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=context.invocation_id,
                    details=details,
                )
                error = normalized.model_dump()
                if attempt.completed_at is None:
                    await self.invocation_lifecycle.finish_attempt(
                        attempt, CapabilityInvocationState.FAILED, error=error
                    )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.WAITING,
                    wait_reason=CapabilityWaitReason.CONNECTION,
                    attempt_id=attempt.attempt_id,
                )
                raise normalized from exc
            except RemoteCapabilityError as exc:
                details = {
                    "remote_details": exc.details,
                    "remote_outcome_state": (
                        RemoteOutcomeState.TERMINAL_COMMITTED.value
                    ),
                }
                normalized = CapabilityError(
                    code=exc.code,
                    message=str(exc),
                    category="REMOTE",
                    # A client-supplied retryable hint is not a server-issued
                    # authority to start a fresh side effect. This invocation
                    # is already terminal-committed, so same-ID replay must
                    # remain terminal and non-retryable.
                    retryable=False,
                    safe_for_client=True,
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=context.invocation_id,
                    details=details,
                )
                error = normalized.model_dump()
                await self.invocation_lifecycle.finish_attempt(
                    attempt,
                    CapabilityInvocationState.FAILED,
                    error=error,
                )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.FAILED,
                    attempt_id=attempt.attempt_id,
                    error=error,
                    remote_outcome_state=(
                        RemoteOutcomeState.TERMINAL_COMMITTED
                    ),
                )
                raise normalized from exc
            except asyncio.TimeoutError as exc:
                # A failed risk lookup cannot introduce a dispatch, but an
                # earlier attempt may already have an uncertain outcome.
                remote_timeout_uncertain = (
                    isinstance(driver, RemoteClientDriver)
                    and (
                        invocation.remote_outcome_state in {
                            RemoteOutcomeState.IN_FLIGHT,
                            RemoteOutcomeState.OUTCOME_UNKNOWN,
                        }
                        or (
                            driver_phase_entered and invocation.remote_outcome_state
                            is RemoteOutcomeState.NOT_DISPATCHED
                        )
                    )
                )
                if (
                    remote_timeout_uncertain
                    and invocation.remote_outcome_state
                    is not RemoteOutcomeState.OUTCOME_UNKNOWN
                ):
                    await self.invocation_lifecycle.update_remote_outcome(
                        invocation,
                        RemoteOutcomeState.OUTCOME_UNKNOWN,
                    )
                timeout_code = (
                    TOOL_CALL_TIMEOUT
                    if canonical_agent_tool_hard_timeout
                    else "CAPABILITY_TIMEOUT"
                )
                timeout_details = (
                    {
                        "timeout_scope": "tool_call",
                        "timeout_seconds": timeout_seconds,
                    }
                    if canonical_agent_tool_hard_timeout
                    else {}
                )
                error = {
                    "code": timeout_code,
                    "message": str(exc),
                }
                if timeout_details:
                    error["details"] = timeout_details
                await self.invocation_lifecycle.finish_attempt(
                    attempt, CapabilityInvocationState.TIMED_OUT, error=error
                )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.TIMED_OUT,
                    attempt_id=attempt.attempt_id,
                    error=error,
                )
                raise CapabilityError(
                    code=timeout_code,
                    message=f"Capability '{capability_id}' timed out.",
                    category="TIMEOUT",
                    retryable=not remote_timeout_uncertain,
                    safe_for_client=True,
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=context.invocation_id,
                    details=timeout_details,
                ) from exc
            except asyncio.CancelledError as exc:
                if (
                    isinstance(driver, RemoteClientDriver)
                    and (
                        invocation.remote_outcome_state is RemoteOutcomeState.IN_FLIGHT
                        or (
                            driver_phase_entered and invocation.remote_outcome_state
                            is RemoteOutcomeState.NOT_DISPATCHED
                        )
                    )
                ):
                    await self.invocation_lifecycle.update_remote_outcome(
                        invocation,
                        RemoteOutcomeState.OUTCOME_UNKNOWN,
                    )
                error = {"code": "CAPABILITY_CANCELLED", "message": str(exc)}
                await self.invocation_lifecycle.finish_attempt(
                    attempt, CapabilityInvocationState.CANCELLED, error=error
                )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.CANCELLED,
                    attempt_id=attempt.attempt_id,
                    error=error,
                )
                raise CapabilityError(
                    code="CAPABILITY_CANCELLED",
                    message=f"Capability '{capability_id}' was cancelled.",
                    category="CANCELLED",
                    retryable=False,
                    safe_for_client=True,
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=context.invocation_id,
                ) from exc
            except CapabilityContinuationDispatchGuardError as exc:
                error = {
                    "code": exc.code,
                    "message": str(exc),
                    "retryable": exc.retryable,
                }
                if attempt.completed_at is None:
                    await self.invocation_lifecycle.finish_attempt(
                        attempt,
                        CapabilityInvocationState.FAILED,
                        error=error,
                    )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.WAITING,
                    wait_reason=CapabilityWaitReason.CONNECTION,
                    attempt_id=attempt.attempt_id,
                    error=error,
                    # The guard refused the frame or denied the final call
                    # before the local effect. Preserve any prior uncertainty.
                    remote_outcome_state=previous_remote_outcome,
                )
                raise
            except (RemoteDispatchAuthorityUnavailable, CapabilityInitialDispatchGuardError) as failure:
                exc = (
                    failure if isinstance(failure, CapabilityInitialDispatchGuardError)
                    else self._dispatch_authority_error(invocation)
                )
                error = exc.model_dump()
                await self.invocation_lifecycle.finish_attempt(
                    attempt, CapabilityInvocationState.FAILED, error=error,
                )
                reconcile = previous_remote_outcome in {
                    RemoteOutcomeState.IN_FLIGHT, RemoteOutcomeState.OUTCOME_UNKNOWN,
                }
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.WAITING if reconcile else CapabilityInvocationState.FAILED,
                    wait_reason=CapabilityWaitReason.CONNECTION if reconcile else None,
                    attempt_id=attempt.attempt_id, error=error,
                    remote_outcome_state=previous_remote_outcome,
                )
                if exc is failure:
                    raise
                raise exc from failure
            except CapabilityError as exc:
                error = exc.model_dump()
                await self.invocation_lifecycle.finish_attempt(
                    attempt, CapabilityInvocationState.FAILED, error=error
                )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.FAILED,
                    attempt_id=attempt.attempt_id,
                    error=error,
                )
                raise
            except Exception as exc:
                if (
                    isinstance(driver, RemoteClientDriver)
                    and invocation.remote_outcome_state
                    is RemoteOutcomeState.IN_FLIGHT
                ):
                    await self.invocation_lifecycle.update_remote_outcome(
                        invocation,
                        RemoteOutcomeState.OUTCOME_UNKNOWN,
                    )
                original_code = getattr(exc, "code", None)
                details: Dict[str, Any] = {}
                if original_code:
                    details["original_error_code"] = str(original_code)
                remote_details = getattr(exc, "details", None)
                if remote_details is not None:
                    details["remote_details"] = remote_details
                normalized = CapabilityError(
                    code="CAPABILITY_EXECUTION_FAILED",
                    message=str(exc),
                    category="EXECUTION",
                    retryable=bool(getattr(exc, "retryable", False)),
                    safe_for_client=False,
                    cause_type=type(exc).__name__,
                    capability_id=capability_id,
                    invocation_id=context.invocation_id,
                    details=details,
                )
                error = normalized.model_dump()
                await self.invocation_lifecycle.finish_attempt(
                    attempt, CapabilityInvocationState.FAILED, error=error
                )
                await self.invocation_lifecycle.transition(
                    invocation,
                    CapabilityInvocationState.FAILED,
                    attempt_id=attempt.attempt_id,
                    error=error,
                )
                raise normalized from exc

        completed_at = time.perf_counter()
        completed_at_utc = datetime.now(timezone.utc)
        await self.invocation_lifecycle.finish_attempt(
            attempt, CapabilityInvocationState.COMPLETED
        )
        await self.invocation_lifecycle.transition(
            invocation,
            CapabilityInvocationState.COMPLETED,
            attempt_id=attempt.attempt_id,
            output=raw_output,
            remote_outcome_state=(
                RemoteOutcomeState.TERMINAL_COMMITTED
                if isinstance(driver, RemoteClientDriver)
                else None
            ),
        )
        return CapabilityResult(
            invocation_id=context.invocation_id,
            capability_id=capability_id,
            output=raw_output,
            output_type=type(raw_output).__name__,
            started_at=started_at,
            completed_at=completed_at_utc,
            duration_ms=(completed_at - started) * 1000,
            metadata={
                "attempt": invocation.attempt,
                **(
                    {"implementation_id": selected_implementation_id}
                    if selected_implementation_id is not None
                    else {}
                ),
                **(
                    {
                        "continuation_mode": continuation_mode.value,
                        "request_fingerprint": invocation.request_fingerprint,
                    }
                    if continuation_mode is not None
                    else {}
                ),
            },
        )

    def _bind_remote_dispatch_started(
        self,
        driver: BaseCapabilityDriver,
        invocation: CapabilityInvocation,
        *,
        continuation_dispatch_guard: ContinuationDispatchGuard | None = None,
        initial_dispatch_guard: InitialDispatchGuard | None = None,
        require_post_approval_authority: bool = False,
        selected_implementation_id: str | None = None,
        target_connection_id: str | None = None,
        origin_connection_id: str | None = None,
    ) -> None:
        if not isinstance(driver, RemoteClientDriver):
            return

        async def mark_started(envelope) -> None:
            if (
                invocation.remote_outcome_state
                is RemoteOutcomeState.NOT_DISPATCHED
            ):
                await self.invocation_lifecycle.update_remote_outcome(
                    invocation,
                    RemoteOutcomeState.IN_FLIGHT,
                )
            await check_authority(envelope)

        async def check_authority(envelope) -> None:
            # Only mark_started may mutate the attempt. Desktop invokes this
            # check again after HITL on the same dispatch and fingerprint.
            if continuation_dispatch_guard is not None:
                if not selected_implementation_id or (
                    require_post_approval_authority and (
                        envelope.invocation_id != invocation.invocation_id
                        or envelope.execution_id != invocation.execution_id
                        or envelope.connection_id != target_connection_id
                        or envelope.payload.get("request_fingerprint") != invocation.request_fingerprint
                    )
                ):
                    raise CapabilityContinuationDispatchGuardError(
                        "RECOVERY_CONTINUATION_AFFINITY_CHANGED",
                        "Continuation dispatch identity changed.",
                    )
                await continuation_dispatch_guard(
                    invocation,
                    selected_implementation_id,
                    target_connection_id,
                    origin_connection_id,
                )
                if require_post_approval_authority:
                    try:
                        current = self._revalidate_continuation_target_at_dispatch(
                            invocation, target_connection_id=target_connection_id,
                        )
                    except CapabilityError as exc:
                        raise CapabilityContinuationDispatchGuardError(
                            "RECOVERY_CONTINUATION_AFFINITY_CHANGED",
                            "Continuation target is no longer available.",
                        ) from exc
                    if current.implementation_id != selected_implementation_id:
                        raise CapabilityContinuationDispatchGuardError(
                            "RECOVERY_CONTINUATION_AFFINITY_CHANGED",
                            "Continuation implementation changed.",
                        )
            if initial_dispatch_guard is not None:
                await self._check_initial_dispatch(
                    invocation, initial_dispatch_guard, transport_envelope=envelope,
                )

        driver.set_dispatch_started_handler(
            mark_started,
            at_transport_boundary=continuation_dispatch_guard is not None or initial_dispatch_guard is not None,
            after_approval=check_authority if require_post_approval_authority else None,
        )

    @staticmethod
    async def _check_initial_dispatch(
        invocation: CapabilityInvocation,
        guard: InitialDispatchGuard,
        *,
        transport_envelope=None,
    ) -> None:
        try:
            if (transport_envelope is not None
                    and transport_envelope.payload.get("request_fingerprint") != invocation.request_fingerprint):
                raise PermissionError("Tool frame differs from the recorded invocation.")
            await guard(invocation)
        except Exception as exc:
            raise CapabilityRuntime._dispatch_authority_error(invocation) from exc

    @staticmethod
    def _dispatch_authority_error(invocation: CapabilityInvocation) -> CapabilityInitialDispatchGuardError:
        return CapabilityInitialDispatchGuardError(
            code=CAPABILITY_DISPATCH_AUTHORITY_LOST,
            message="Capability dispatch requires current execution authority.",
            category="AUTHORIZATION",
            retryable=False,
            safe_for_client=True,
            capability_id=invocation.capability_id,
            invocation_id=invocation.invocation_id,
        )

    def _resolve_execution_driver(
        self,
        capability_id: str,
        identity: Identity,
        metadata: Dict[str, Any],
        *,
        connection_id: str | None = None,
        target: CapabilityInvocationTarget | None = None,
    ) -> tuple[BaseCapabilityDriver | None, str | None]:
        legacy_driver = self.registry.get_driver(capability_id)
        if self.catalog is None or not self.catalog.contains_definition(capability_id):
            if target is not None:
                raise PermissionError(
                    "Explicit capability targets require catalog routing."
                )
            return legacy_driver, None
        if self.routing_policy is None:
            raise RuntimeError(
                "Capability catalog is configured without routing policy."
            )

        effective_connection_id = connection_id or metadata.get("connection_id")

        selected = self.routing_policy.select(
            self.catalog,
            capability_id,
            context=CapabilityRequestContext(
                owner_id=identity.user_id,
                connection_id=effective_connection_id,
                scopes=frozenset(identity.scopes),
                target=target,
            ),
            preferred_implementation_id=metadata.get(
                "implementation_id"
            ),
            excluded_implementation_ids=frozenset(
                metadata.get("excluded_implementation_ids", ())
            ),
        )

        if selected.location == CapabilityExecutionLocation.CLIENT:
            if self.realtime is None or not selected.connection_id:
                raise RuntimeError(
                    "Client capability execution requires realtime and connection."
                )
            return RemoteClientDriver(
                self.catalog.get_definition(capability_id),
                self.realtime,
                selected.connection_id,
            ), selected.implementation_id

        bound_driver = self.driver_registry.get(selected.implementation_id)
        if bound_driver is not None:
            if bound_driver.definition.capability_id != selected.capability_id:
                raise RuntimeError(
                    f"Implementation '{selected.implementation_id}' is bound to "
                    f"capability '{bound_driver.definition.capability_id}', not "
                    f"'{selected.capability_id}'."
                )
            return bound_driver, selected.implementation_id

        # Temporary migration bridge for a single legacy server driver. New
        # registrations bind explicitly by implementation_id.
        if selected.location == CapabilityExecutionLocation.SERVER and legacy_driver:
            self.driver_registry.bind(selected.implementation_id, legacy_driver)
            return legacy_driver, selected.implementation_id

        raise RuntimeError(
            f"No driver bound for implementation '{selected.implementation_id}'"
        )

    @staticmethod
    async def _execute_driver_once(
        driver: BaseCapabilityDriver,
        context: CapabilityExecutionContext,
        *,
        capability_id: str,
        arguments: Mapping[str, Any],
        before_execute: Callable[[], Awaitable[None]] | None = None,
    ) -> Any:
        async def execute():
            if before_execute is not None:
                await before_execute()
                if context.cancelled:
                    raise asyncio.CancelledError()
            return await driver.execute(context, dict(arguments))

        return await CapabilityRuntime._await_invocation_operation(
            context,
            execute,
            task_name=f"capability:{capability_id}:{context.invocation_id}",
        )

    @staticmethod
    async def _await_invocation_operation(
        context: CapabilityExecutionContext,
        operation: Callable[[], Coroutine[Any, Any, Any]],
        *,
        task_name: str,
    ) -> Any:
        if context.cancelled:
            raise asyncio.CancelledError()
        operation_task = asyncio.create_task(operation(), name=task_name)
        cancellation_task = asyncio.create_task(
            context.cancellation_event.wait(),
            name=f"capability-cancel:{context.invocation_id}",
        )
        try:
            done, _ = await asyncio.wait(
                {operation_task, cancellation_task},
                timeout=context.remaining_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if operation_task in done:
                return await operation_task
            if cancellation_task in done:
                raise asyncio.CancelledError()
            raise asyncio.TimeoutError()
        except BaseException:
            if not operation_task.done():
                operation_task.cancel()
            await asyncio.gather(
                operation_task,
                return_exceptions=True,
            )
            raise
        finally:
            cancellation_task.cancel()
            await asyncio.gather(cancellation_task, return_exceptions=True)

    async def execute_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        identity: Identity,
        context: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Compatibility wrapper for the legacy Tool API."""
        context = context or {}
        result = await self.execute_capability(
            capability_id=tool_name,
            arguments=arguments,
            identity=identity,
            execution_id=context.get("execution_id"),
            caller_agent_execution_id=context.get(
                "caller_agent_execution_id"
            ),
            invocation_id=context.get("invocation_id"),
            turn_id=context.get("turn_id"),
            request_id=context.get("request_id"),
            session_id=context.get("session_id"),
            connection_id=context.get("connection_id"),
            target=context.get("target"),
            workflow_id=context.get("workflow_id"),
            metadata={
                key: value
                for key, value in context.items()
                if key not in {
                    "execution_id",
                    "caller_agent_execution_id",
                    "invocation_id",
                    "request_id",
                    "session_id",
                    "workflow_id",
                    "identity",
                    "target",
                }
            },
        )
        return result.output

    async def get_available_tools(self, identity: Identity):
        """Compatibility view; provider adapters can migrate later."""
        return [
            {
                "type": "function",
                "function": {
                    "name": definition.name,
                    "description": definition.description,
                    "parameters": definition.parameters,
                },
            }
            for definition in await self.get_available_capabilities(identity)
        ]
