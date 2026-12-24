from contextlib import asynccontextmanager
from pathlib import Path
import tempfile
import asyncio
import os
from typing import Dict, Any, Tuple
import uuid
from fastapi import FastAPI
import httpx
import structlog
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .infrastructure.event_bus.manager import EventingManager

from .kernel.kernel import RuntimeKernel

# Config & Observability
from .infrastructure.config import ConfigurationRegistry, ConfigManager, ConfigSchema
from .infrastructure.observability import ObservabilityConfig, LoggingConfig, TracingConfig

from .transport.gateway.middleware.metris import setup_gateway_observability
from .transport.gateway.middleware.factory import create_middleware_stack

# Storage & UoW
from .infrastructure.storage.core.manager import StorageEngine
from .infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from .infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from .infrastructure.storage.repositories.capability_publications import (
    CapabilityPublicationRepository,
)
from .infrastructure.mcp.mcp_manager import GatewayMcpManager

# Security & Gateway Infrastructure
from .transport.gateway.limiter import RateLimiterManager
from .circuit_breaker import CircuitBreakerManager

from .transport.gateway.authentication.oauth import create_oauth_client
from .transport.gateway.authentication.manager import AuthenticationManager
from .transport.gateway.authentication.authentication import Authentication

from .transport.gateway.authentication.authenticators.api_key_authenticator import APIKeyAuthenticator
from .transport.gateway.authentication.authenticators.jwt_authenticator import JWTAuthenticator

from .transport.gateway.authentication.services import (APIKeyService, LoginService, OAuthService, PasswordResetService,
OTPStorageService, RegistrationService, TokenService, UserService, GuestSessionService)

from .runtimes.connection.runtime import ConnectionRuntime
from .runtimes.session.runtime import SessionRuntime
from .runtimes.workflow.runtime import WorkflowRuntime
from .runtimes.capability.runtime import CapabilityRuntime
from .runtimes.provider.runtime import ProviderRuntime
from .runtimes.event.runtime import EventRuntime
from .runtimes.context.runtime import ContextRuntime

# Canonical versioned HTTP transport routers
from .transport.gateway.api.v1 import (
    admin as admin_router,
    agent_router,
    assets_router,
    auth_router,
    capability_router,
    chat_router,
    embeddings_router,
    events_router,
    files_router,
    health_router,
    models_router,
    multi_agent_router,
    session_router,
    tool_router,
)
from .application.container import ApplicationContainer
from .application.assets import AssetService
from .application.assets.tool_generated_media import (
    F7T_A1_ENROLLMENT,
    ToolGeneratedMediaCanonicalizer,
)
from .application.messages import CanonicalMessageService
from .application.user_budget import (
    DualAccountingSettings,
    UserBudgetDualAccountingService,
)
from .application.user_tool_quota import (
    ToolQuotaSettings,
    UserToolQuotaService,
)
from .application.user_inference_quota import (
    InferenceQuotaSettings,
    UserInferenceQuotaService,
)
from .application.policy.authorization import AuthorizationService
from .application.policy.chat_grant_epoch import ChatGrantEpochAuthority
from .application.policy.tool_risk import ToolRiskWarningService
from .agent.registry import AgentRegistry
from .tool.registry import ToolRegistry
from .runtimes.capability.registry import CapabilityRegistry
from .runtimes.capability.catalog import CapabilityCatalog
from .runtimes.capability.registration import ClientCapabilityRegistrationService
from .runtimes.capability.policy import CapabilityRoutingPolicy
from .runtimes.capability.local_tool_loader import register_local_tools
from .runtimes.capability.builtins import register_builtin_support
from .runtimes.capability.contracts.sandbox import SandboxProfile
from .runtimes.capability.sandbox import SandboxManager
from .runtimes.capability.invocation import CapabilityInvocationLifecycle
from .runtimes.agent.coordinator import MultiAgentCoordinator
from .runtimes.agent.persistence import (
    AggregateControlError,
    DurableAgentStore,
    ForkControlError,
    RetryControlError,
)
from .runtimes.agent.runtime import AgentRuntime
from .runtimes.agent.supervisor import AgentExecutionSupervisor
from .runtimes.agent.task_budget import TaskBudgetService
from .runtimes.agent.stale_lease_scanner import StaleLeaseScanCoordinator
from .runtimes.agent.recovery_control_plane import H1ARecoveryControlPlane
from .runtimes.agent.resume_planning import AgentResumePlanningService
from .runtimes.agent.fork_planning import AgentForkPlanningService
from .runtimes.agent.retry_planning import AgentRetryPlanningService
from .runtimes.agent.ids import AgentExecutionIdFactory
from .runtimes.agent.assembly import DefaultAgentContextAssembler
from .runtimes.agent.selection import DeterministicCapabilitySelector
from .runtimes.agent.system_prompt import DefaultAgentSystemPromptProvider
from .runtimes.agent.capabilities import RegistryAgentCapabilityResolver, RegistryAgentSkillResolver
from .runtimes.agent.events import EventBusAgentEventPublisher
from .runtimes.agent.adapters import (
    ContextBuilderAdapter,
    ProviderInferenceAdapter,
    CapabilityToolExecutionAdapter,
    DefaultAgentExecutionPolicy,
    RegistryAgentToolPolicy,
)
from .runtimes.agent.tool_execution import AgentToolExecutionCoordinator
from .runtimes.agent.contracts.context import AgentExecutionContext
from .runtimes.chat import DirectChatRuntime
from .domain.schemas.agent_execution import AgentExecutionLimits
from .domain.schemas.task_budget import TaskBudgetLimits, TaskBudgetPolicy
from .domain.schemas.event import BaseEvent
from .version import __version__
logger = structlog.get_logger(__name__)

def _classify_fork_replay_execution(execution) -> str:
    """Classify only durable R8-F lifecycle shapes that may be replayed."""

    state = str(getattr(execution, "state", ""))
    try:
        revision = int(getattr(execution, "revision"))
    except (TypeError, ValueError) as exc:
        raise ForkControlError(
            "FORK_ADMISSION_CORRUPT",
            "Fork execution has an invalid durable revision.",
        ) from exc

    if state == "RUNNING" and revision == 1:
        return "PREACTIVATION"
    if state == "RUNNING" and revision >= 2:
        return "IDENTITY_REPLAY"
    if state == "WAITING" and revision >= 3:
        return "IDENTITY_REPLAY"
    if state in {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT"} and revision >= 2:
        return "IDENTITY_REPLAY"

    raise ForkControlError(
        "FORK_ADMISSION_CORRUPT",
        (
            "ForkAdmission execution has an invalid lifecycle shape: "
            f"{state}@{revision}."
        ),
    )


async def _activate_fork_owned(
    *,
    store,
    runtime,
    supervisor,
    token,
    bootstrap,
    identity,
):
    """Resolve durable activation to a known outcome across caller cancellation."""

    activation_task = asyncio.create_task(
        store.activate_fork_execution(
            bootstrap,
            identity=identity,
            require_active_owner=True,
        ),
        name=f"fork-activation:{bootstrap.execution_id}",
    )
    try:
        return await asyncio.shield(activation_task)
    except asyncio.CancelledError:
        outcome = (
            await asyncio.gather(
                activation_task,
                return_exceptions=True,
            )
        )[0]
        if not isinstance(outcome, BaseException):
            try:
                await runtime.cancel_activated_fork_execution(
                    bootstrap.context,
                    outcome.activated_execution_revision,
                    error_message="FORK_ACTIVATION_CALLER_CANCELLED",
                )
            finally:
                await supervisor.release_reserved(token)
        else:
            await supervisor.release_reserved(token)
        raise


async def execute_forked_agent_task_control_plane(
    container,
    task_id,
    request,
    identity,
):
    """R8-F durable replay/activation path for an already-created E2."""

    store = container.agent_durable_store
    planner = container.fork_planning_service
    budget_service = container.task_budget_service
    supervisor = container.agent_execution_supervisor
    runtime = container.agent_runtime
    principal = str(identity.user_id or "")
    if not principal:
        raise PermissionError("Authenticated principal is required.")

    replay = await store.load_fork_replay(
        task_id=task_id,
        fork_request_id=request.fork_request_id,
        source_branch_id=request.source_branch_id,
        source_execution_id=request.source_execution_id,
        source_checkpoint_id=request.source_checkpoint_id,
        target_user_id=principal,
        require_active_owner=True,
        overlay_messages=request.overlay_messages,
    )
    if replay is not None:
        admission = replay.admission
    else:
        plan = await planner.build_fork_plan(
            fork_request_id=request.fork_request_id,
            task_id=task_id,
            source_branch_id=request.source_branch_id,
            source_execution_id=request.source_execution_id,
            source_checkpoint_id=request.source_checkpoint_id,
            target_user_id=principal,
            overlay_messages=tuple(request.overlay_messages),
        )
        admission = await budget_service.consume_fork_plan(plan, require_active_owner=True)

    current = await store.load_execution(admission.execution_id)
    if current is None:
        raise ForkControlError(
            "FORK_ADMISSION_CORRUPT",
            "ForkAdmission execution is missing.",
        )

    lifecycle = _classify_fork_replay_execution(current)
    if lifecycle == "IDENTITY_REPLAY":
        return {
            "task_id": task_id,
            "fork_request_id": request.fork_request_id,
            "branch_id": admission.branch_id,
            "execution_id": admission.execution_id,
            "execution_state": str(current.state),
            "execution_revision": int(current.revision),
            "started": False,
        }

    agent = container.agent_registry.get(current.agent_id)
    if agent is None:
        raise LookupError(
            f"Agent '{current.agent_id}' is not registered."
        )

    bootstrap = await store.prepare_fork_execution_context(
        admission.execution_id,
        identity=identity,
        agent=agent,
    )

    token = await supervisor.reserve(bootstrap.context)
    activation = None
    try:
        try:
            activation = await _activate_fork_owned(
                store=store,
                runtime=runtime,
                supervisor=supervisor,
                token=token,
                bootstrap=bootstrap,
                identity=identity,
            )
        except asyncio.CancelledError:
            raise
        except PermissionError:
            await supervisor.release_reserved(token)
            raise
        except BaseException:
            # Every ordinary pre-WIN exit releases process-local ownership.
            await supervisor.release_reserved(token)
            latest = await store.load_execution(admission.execution_id)
            if latest is None:
                raise ForkControlError(
                    "FORK_ADMISSION_CORRUPT",
                    "ForkAdmission execution disappeared during activation.",
                )
            latest_lifecycle = _classify_fork_replay_execution(latest)
            if latest_lifecycle == "IDENTITY_REPLAY":
                return {
                    "task_id": task_id,
                    "fork_request_id": request.fork_request_id,
                    "branch_id": admission.branch_id,
                    "execution_id": admission.execution_id,
                    "execution_state": str(latest.state),
                    "execution_revision": int(latest.revision),
                    "started": False,
                }
            raise

        try:
            bootstrap.context.restore_active_budget(
                activation.remaining_active_budget_seconds
            )
            owned_task = await supervisor.start_reserved(
                token,
                bootstrap.context,
                lambda: runtime.execute(
                    bootstrap.context,
                    durable_revision=(
                        activation.activated_execution_revision
                    ),
                ),
            )
        except BaseException as handoff_error:
            try:
                await runtime.cancel_activated_fork_execution(
                    bootstrap.context,
                    activation.activated_execution_revision,
                    error_message=(
                        "FORK_RUNTIME_HANDOFF_FAILED: "
                        f"{type(handoff_error).__name__}: {handoff_error}"
                    ),
                )
            finally:
                await supervisor.release_reserved(token)
            raise

        def observe_fork_runner(completed):
            if completed.cancelled():
                return
            # Retrieve the exception so a detached execution-scoped task
            # is never left as an unobserved asyncio failure.
            completed.exception()

        owned_task.add_done_callback(observe_fork_runner)
    except BaseException:
        # Pre-WIN cancellation/failure and post-WIN handoff cleanup are
        # explicitly owned above.
        raise

    latest = await store.load_execution(admission.execution_id)
    if latest is None:
        raise ForkControlError(
            "FORK_ADMISSION_CORRUPT",
            "ForkAdmission execution disappeared after activation.",
        )
    _classify_fork_replay_execution(latest)
    return {
        "task_id": task_id,
        "fork_request_id": request.fork_request_id,
        "branch_id": admission.branch_id,
        "execution_id": admission.execution_id,
        "execution_state": str(latest.state),
        "execution_revision": int(latest.revision),
        "started": True,
    }


def _classify_retry_replay_execution(execution) -> str:
    state = str(getattr(execution, "state", ""))
    try:
        revision = int(getattr(execution, "revision"))
    except (TypeError, ValueError) as exc:
        raise RetryControlError(
            "RETRY_ADMISSION_CORRUPT",
            "Retry execution has an invalid durable revision.",
        ) from exc
    if state == "RUNNING" and revision == 1:
        return "PREACTIVATION"
    if state == "RUNNING" and revision >= 2:
        return "IDENTITY_REPLAY"
    if state == "WAITING" and revision >= 3:
        return "IDENTITY_REPLAY"
    if state in {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT"} and revision >= 2:
        return "IDENTITY_REPLAY"
    raise RetryControlError(
        "RETRY_ADMISSION_CORRUPT",
        f"Retry execution has an invalid lifecycle shape: {state}@{revision}.",
    )


async def execute_retried_agent_task_control_plane(
    container,
    task_id,
    request,
    identity,
):
    """R9-G explicit retry replay/admission/activation command."""

    store = container.agent_durable_store
    principal = str(identity.user_id or "")
    if not principal:
        raise PermissionError("Authenticated principal is required.")
    replay = await store.load_retry_replay(
        task_id=task_id,
        retry_request_id=request.retry_request_id,
        branch_id=request.branch_id,
        source_execution_id=request.source_execution_id,
        source_checkpoint_id=request.source_checkpoint_id,
        target_user_id=principal,
        require_active_owner=True,
    )
    if replay is not None:
        admission = replay.admission
    else:
        plan = await container.retry_planning_service.build_retry_plan(
            retry_request_id=request.retry_request_id,
            task_id=task_id,
            branch_id=request.branch_id,
            source_execution_id=request.source_execution_id,
            source_checkpoint_id=request.source_checkpoint_id,
            target_user_id=principal,
        )
        admission = await container.task_budget_service.consume_retry_plan(plan, require_active_owner=True)
    current = await store.load_execution(admission.execution_id)
    if current is None:
        raise RetryControlError(
            "RETRY_ADMISSION_CORRUPT", "Retry execution is missing."
        )
    lifecycle = _classify_retry_replay_execution(current)
    if lifecycle == "IDENTITY_REPLAY":
        return {
            "task_id": task_id,
            "retry_request_id": request.retry_request_id,
            "branch_id": admission.branch_id,
            "execution_id": admission.execution_id,
            "execution_state": str(current.state),
            "execution_revision": int(current.revision),
            "started": False,
        }
    agent = container.agent_registry.get(current.agent_id)
    if agent is None:
        raise LookupError(f"Agent '{current.agent_id}' is not registered.")
    bootstrap = await store.prepare_retry_execution_context(
        admission.execution_id, identity=identity, agent=agent
    )
    supervisor = container.agent_execution_supervisor
    runtime = container.agent_runtime
    token = await supervisor.reserve(bootstrap.context)
    activation = None
    try:
        try:
            activation = await store.activate_retry_execution(
                bootstrap, identity=identity, require_active_owner=True
            )
        except PermissionError:
            await supervisor.release_reserved(token)
            raise
        except BaseException:
            await supervisor.release_reserved(token)
            latest = await store.load_execution(admission.execution_id)
            if latest is not None and (
                _classify_retry_replay_execution(latest)
                == "IDENTITY_REPLAY"
            ):
                return {
                    "task_id": task_id,
                    "retry_request_id": request.retry_request_id,
                    "branch_id": admission.branch_id,
                    "execution_id": admission.execution_id,
                    "execution_state": str(latest.state),
                    "execution_revision": int(latest.revision),
                    "started": False,
                }
            raise
        try:
            bootstrap.context.restore_active_budget(
                activation.remaining_active_budget_seconds
            )
            owned_task = await supervisor.start_reserved(
                token,
                bootstrap.context,
                lambda: runtime.execute(
                    bootstrap.context,
                    durable_revision=activation.activated_execution_revision,
                ),
            )
        except BaseException as handoff_error:
            try:
                await runtime.cancel_activated_retry_execution(
                    bootstrap.context,
                    activation.activated_execution_revision,
                    error_message=(
                        "RETRY_RUNTIME_HANDOFF_FAILED: "
                        f"{type(handoff_error).__name__}: {handoff_error}"
                    ),
                )
            finally:
                await supervisor.release_reserved(token)
            raise
        owned_task.add_done_callback(
            lambda completed: (
                None if completed.cancelled() else completed.exception()
            )
        )
    except BaseException:
        raise
    latest = await store.load_execution(admission.execution_id)
    if latest is None:
        raise RetryControlError(
            "RETRY_ADMISSION_CORRUPT",
            "Retry execution disappeared after activation.",
        )
    _classify_retry_replay_execution(latest)
    return {
        "task_id": task_id,
        "retry_request_id": request.retry_request_id,
        "branch_id": admission.branch_id,
        "execution_id": admission.execution_id,
        "execution_state": str(latest.state),
        "execution_revision": int(latest.revision),
        "started": True,
    }


def _classify_aggregate_replay_execution(execution) -> str:
    state = str(getattr(execution, "state", ""))
    try:
        revision = int(getattr(execution, "revision"))
    except (TypeError, ValueError) as exc:
        raise AggregateControlError(
            "AGGREGATE_ADMISSION_CORRUPT",
            "Aggregate execution has an invalid durable revision.",
        ) from exc
    if state == "RUNNING" and revision == 1:
        return "PREACTIVATION"
    if state == "RUNNING" and revision >= 2:
        return "IDENTITY_REPLAY"
    if state == "WAITING" and revision >= 3:
        return "IDENTITY_REPLAY"
    if state in {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT"} and revision >= 2:
        return "IDENTITY_REPLAY"
    raise AggregateControlError(
        "AGGREGATE_ADMISSION_CORRUPT",
        (
            "Aggregate execution has an invalid lifecycle shape: "
            f"{state}@{revision}."
        ),
    )


async def _activate_aggregate_owned(
    *,
    store,
    runtime,
    supervisor,
    token,
    bootstrap,
    identity,
):
    """Resolve aggregate activation to a known outcome across caller cancellation."""

    activation_task = asyncio.create_task(
        store.activate_aggregate_execution(
            bootstrap,
            identity=identity,
            require_active_owner=True,
        ),
        name=f"aggregate-activation:{bootstrap.execution_id}",
    )
    try:
        return await asyncio.shield(activation_task)
    except asyncio.CancelledError:
        outcome = (
            await asyncio.gather(
                activation_task,
                return_exceptions=True,
            )
        )[0]
        if not isinstance(outcome, BaseException):
            try:
                await runtime.cancel_activated_aggregate_execution(
                    bootstrap.context,
                    outcome.activated_execution_revision,
                    error_message="AGGREGATE_ACTIVATION_CALLER_CANCELLED",
                )
            finally:
                await supervisor.release_reserved(token)
        else:
            await supervisor.release_reserved(token)
        raise


async def discard_agent_task_branch_control_plane(container, task_id, request, identity):
    result = await container.task_budget_service.discard_branch(
        task_id,
        request.branch_id,
        target_user_id=str(identity.user_id or ""),
        require_active_owner=True,
    )
    task = await container.agent_durable_store.load_task(task_id)
    branch = await container.agent_durable_store.load_task_branch(
        result.branch_id
    )
    return {
        "task_id": task_id,
        "branch_id": result.branch_id,
        "resolution_state": str(branch.resolution_state),
        "task_status": str(task.status),
        "execution_id": branch.current_execution_id,
    }

async def adopt_agent_task_branch_control_plane(container, task_id, request, identity):
    result = await container.task_budget_service.adopt_branch(
        task_id,
        request.branch_id,
        target_user_id=str(identity.user_id or ""),
        require_active_owner=True,
    )
    task = await container.agent_durable_store.load_task(task_id)
    branch = await container.agent_durable_store.load_task_branch(
        result.selected_branch_id
    )
    return {
        "task_id": task_id,
        "branch_id": result.selected_branch_id,
        "resolution_state": str(branch.resolution_state),
        "task_status": str(task.status),
        "execution_id": result.selected_execution_id,
    }

async def execute_aggregated_agent_task_control_plane(
    container,
    task_id,
    request,
    identity,
):
    """R9-F/G durable AGGREGATE admission/replay/activation/handoff command."""

    store = container.agent_durable_store
    service = container.task_budget_service
    supervisor = container.agent_execution_supervisor
    runtime = container.agent_runtime
    principal = str(identity.user_id or "")
    if not principal:
        raise PermissionError("Authenticated principal is required.")

    admission = await service.aggregate_branches(
        task_id,
        aggregate_request_id=request.aggregate_request_id,
        target_branch_id=request.target_branch_id,
        source_branch_ids=tuple(request.source_branch_ids),
        target_user_id=principal,
        require_active_owner=True,
    )
    current = await store.load_execution(admission.execution_id)
    if current is None:
        raise AggregateControlError(
            "AGGREGATE_ADMISSION_CORRUPT",
            "Aggregate execution is missing.",
        )

    lifecycle = _classify_aggregate_replay_execution(current)
    if lifecycle == "IDENTITY_REPLAY":
        return {
            "task_id": task_id,
            "aggregate_request_id": request.aggregate_request_id,
            "target_branch_id": admission.target_branch_id,
            "source_branch_ids": list(admission.source_branch_ids),
            "execution_id": admission.execution_id,
            "execution_state": str(current.state),
            "execution_revision": int(current.revision),
            "started": False,
        }

    agent = container.agent_registry.get(current.agent_id)
    if agent is None:
        raise LookupError(f"Agent '{current.agent_id}' is not registered.")

    bootstrap = await store.prepare_aggregate_execution_context(
        admission.execution_id,
        identity=identity,
        agent=agent,
    )
    token = await supervisor.reserve(bootstrap.context)
    activation = None
    try:
        try:
            activation = await _activate_aggregate_owned(
                store=store,
                runtime=runtime,
                supervisor=supervisor,
                token=token,
                bootstrap=bootstrap,
                identity=identity,
            )
        except asyncio.CancelledError:
            raise
        except PermissionError:
            await supervisor.release_reserved(token)
            raise
        except BaseException:
            await supervisor.release_reserved(token)
            latest = await store.load_execution(admission.execution_id)
            if latest is None:
                raise AggregateControlError(
                    "AGGREGATE_ADMISSION_CORRUPT",
                    "Aggregate execution disappeared during activation.",
                )
            if (
                _classify_aggregate_replay_execution(latest)
                == "IDENTITY_REPLAY"
            ):
                return {
                    "task_id": task_id,
                    "aggregate_request_id": request.aggregate_request_id,
                    "target_branch_id": admission.target_branch_id,
                    "source_branch_ids": list(admission.source_branch_ids),
                    "execution_id": admission.execution_id,
                    "execution_state": str(latest.state),
                    "execution_revision": int(latest.revision),
                    "started": False,
                }
            raise

        try:
            bootstrap.context.restore_active_budget(
                activation.remaining_active_budget_seconds
            )
            owned_task = await supervisor.start_reserved(
                token,
                bootstrap.context,
                lambda: runtime.execute(
                    bootstrap.context,
                    durable_revision=(
                        activation.activated_execution_revision
                    ),
                ),
            )
        except BaseException as handoff_error:
            try:
                await runtime.cancel_activated_aggregate_execution(
                    bootstrap.context,
                    activation.activated_execution_revision,
                    error_message=(
                        "AGGREGATE_RUNTIME_HANDOFF_FAILED: "
                        f"{type(handoff_error).__name__}: {handoff_error}"
                    ),
                )
            finally:
                await supervisor.release_reserved(token)
            raise

        def observe_aggregate_runner(completed):
            if completed.cancelled():
                return
            completed.exception()

        owned_task.add_done_callback(observe_aggregate_runner)
    except BaseException:
        raise

    latest = await store.load_execution(admission.execution_id)
    if latest is None:
        raise AggregateControlError(
            "AGGREGATE_ADMISSION_CORRUPT",
            "Aggregate execution disappeared after activation.",
        )
    _classify_aggregate_replay_execution(latest)
    return {
        "task_id": task_id,
        "aggregate_request_id": request.aggregate_request_id,
        "target_branch_id": admission.target_branch_id,
        "source_branch_ids": list(admission.source_branch_ids),
        "execution_id": admission.execution_id,
        "execution_state": str(latest.state),
        "execution_revision": int(latest.revision),
        "started": True,
    }


# ==============================================================================
# BOOTSTRAP FACTORIES
# ==============================================================================

def bootstrap_observability(config: ConfigSchema | None = None) -> ConfigSchema:
    """Tải cấu hình gateway và kích hoạt hệ thống Observability (Metrics & Tracing)."""
    _config = config
    if _config is None:
        _config_manager = ConfigManager().get_instance("se/config/default.yaml")
        _config = _config_manager.initialize()
    _config.auth.validate_runtime_secrets()
    ConfigurationRegistry.set_config(_config)

    obs_config = ObservabilityConfig(
        service_name=_config.gateway.name,
        service_version=_config.gateway.version,
        logging=LoggingConfig(level=_config.logging.level),
        tracing=TracingConfig(
            enable=_config.tracing.enable,
            otlp_endpoint=_config.tracing.otlp_endpoint,
        ),
    )
    setup_gateway_observability(obs_config)
    return _config


async def bootstrap_storage(config: ConfigSchema) -> Tuple[StorageEngine, Any]:
    """Kết nối cơ sở dữ liệu và tạo Unit of Work Factory."""
    storage_engine = StorageEngine(config)
    await storage_engine.connect()
    
    db_driver = storage_engine.drivers.get("sqlite")
    uow_factory = lambda: SqlAlchemyUnitOfWork(db_driver)
    
    logger.info("Storage Engine connected successfully.")
    return storage_engine, uow_factory


async def bootstrap_skill_publication_authority():
    """Create the isolated PostgreSQL Skill publication authority when configured."""

    dsn = str(os.environ.get("ASSISTANT_SKILL_PUBLICATION_DATABASE_URL") or "").strip()
    if not dsn:
        return None, None
    if not dsn.startswith("postgresql+asyncpg://"):
        raise RuntimeError(
            "ASSISTANT_SKILL_PUBLICATION_DATABASE_URL must use postgresql+asyncpg://."
        )

    engine = create_async_engine(dsn, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    authority = CapabilityPublicationRepository(session_factory)
    try:
        await authority.ensure_ready()
    except BaseException:
        await engine.dispose()
        raise
    logger.info("Skill publication authority initialized")
    return engine, authority


async def _reserve_bootstrap_capability_namespaces(container, catalog) -> None:
    authority = getattr(container.capability_runtime, "publication_authority", None)
    if authority is None:
        return
    for definition in sorted(
        catalog.list_definitions(),
        key=lambda item: item.capability_id,
    ):
        await authority.reserve_system_namespace(definition)


async def _publish_explicit_trusted_bootstrap_skills(
    container, discovered_skill_ids
) -> tuple[str, ...]:
    """Server-operator attested publication; NEVER an Agent skill.load side effect.

    No configured list means no new public visibility. The only eligible
    definitions come from verified server manifests discovered at bootstrap,
    not caller-provided catalog entries or HTTP metadata. The PostgreSQL
    revision CAS is mandatory and legacy/no-SQL operation cannot opt in.
    """
    raw_ids = str(
        os.environ.get("ASSISTANT_SKILL_PUBLICATION_TRUSTED_IDS") or ""
    ).strip()
    if not raw_ids:
        return ()

    requested = tuple(item.strip() for item in raw_ids.split(","))
    if (
        any(not item or item == "*" for item in requested)
        or len(requested) != len(set(requested))
    ):
        raise RuntimeError(
            "Trusted Skill publisher requires unique explicit skill IDs; "
            "wildcards and empty entries are prohibited."
        )

    runtime = container.capability_runtime
    authority = runtime.publication_authority
    if authority is None:
        raise RuntimeError(
            "Trusted Skill publisher requires configured PostgreSQL authority."
        )
    loader = container.support_loader
    verified = set(discovered_skill_ids)
    # Validate and materialize the *entire* operator-approved input before
    # any SQL publish; an unknown ID must never partially publish peers.
    materialized = []
    for skill_id in requested:
        if skill_id not in verified or skill_id not in loader._skill_manifests:
            raise RuntimeError(
                f"Trusted Skill publication ID is not a server manifest: {skill_id}"
            )
        definition = loader.load_skill(skill_id)
        metadata = definition.metadata
        if (
            definition.capability_id != skill_id
            or definition.kind.value != "SKILL"
            or definition.execution_mode.value != "CONTEXT_ONLY"
            or metadata.get("provenance") != "SERVER_SKILL_MANIFEST"
            or metadata.get("server_managed") is not True
            or metadata.get("runtime_owned") is not True
            or metadata.get("loaded") is not True
            or not str(metadata.get("instruction") or "").strip()
        ):
            raise RuntimeError(
                f"Trusted Skill publication requires verified materialization: {skill_id}"
            )
        materialized.append(definition)

    # Each row was reserved as SYSTEM by bootstrap. The returned revision is
    # an actual PostgreSQL read-through (not a hard-coded expected_revision).
    # Repeated startup accepts an identical already-DIRECT digest; mutation
    # or revoked records remain CAS/tombstone-fenced and abort startup.
    for definition in materialized:
        reservation = await authority.reserve_system_namespace(definition)
        await runtime.publish_system_direct_context(
            definition, expected_revision=reservation.revision
        )
    return requested


async def _observe_legacy_waiting_residue(uow_factory: Any) -> None:
    """Emit bounded R13 rollout evidence without mutating durable state."""

    try:
        async with uow_factory() as uow:
            counts = await uow.agents.count_legacy_waiting_residue()
        logger.info(
            "ae_r13_legacy_waiting_residue",
            task_waiting_for_connection=int(
                counts["task_waiting_for_connection"]
            ),
            execution_waiting_for_connection=int(
                counts["execution_waiting_for_connection"]
            ),
            execution_waiting_agent=int(counts["execution_waiting_agent"]),
        )
    except Exception as exc:
        logger.warning(
            "ae_r13_legacy_waiting_residue_probe_failed",
            error_type=type(exc).__name__,
        )


def bootstrap_security(
    config: ConfigSchema,
    storage_engine: StorageEngine, 
    uow_factory: Any, 
    cb_manager: CircuitBreakerManager,
    eventing_manager: EventingManager,
) -> Dict[str, Any]:
    """Khởi tạo các dịch vụ Xác thực, OAuth và Rate Limiting."""
    cache_driver = storage_engine.get_cache_driver()
    
    limiter = RateLimiterManager(
        cache_driver=cache_driver,
        circuit_breaker_manager=cb_manager,
        config=config.rate_limit
    )

    session_repo = storage_engine.repositories.get("sessions")
    token_service = TokenService(uow_factory=uow_factory, session_repo=session_repo,config=config.auth)
    guest_session_service = GuestSessionService(uow_factory, token_service)
    api_key_service = APIKeyService(uow_factory=uow_factory)

    auth_manager = AuthenticationManager(
        authenticators=[
            APIKeyAuthenticator(api_key_service),
            JWTAuthenticator(token_service, uow_factory),
        ]
    )
    redis_driver = storage_engine.get_cache_driver()
    otp_service = OTPStorageService(redis_driver if redis_driver else None, uow_factory)
    registration_service = RegistrationService(
        uow_factory,
        otp_service,
        token_service,
        eventing_manager.bus,
        guest_session_service,
    )
    login_service = LoginService(uow_factory, token_service, guest_session_service)
    oauth_service = OAuthService(
        uow_factory,
        token_service,
        eventing_manager.bus,
        guest_session_service,
    )
    user_service = UserService(uow_factory)
    password_reset_service = PasswordResetService(uow_factory, otp_service)

    auth = Authentication(
        registration_service=registration_service,
        login_service=login_service,
        oauth_service=oauth_service,
        token_service=token_service,
        user_service=user_service,
        password_reset_service=password_reset_service,
    )

    oauth = create_oauth_client(config.oauth)
    logger.info("Authentication & Security Managers initialized.")
    return {
        "auth_manager": auth_manager,
        "oauth": oauth,
        "limiter": limiter,
        "auth": auth,
        "api_key_service": api_key_service,
        "guest_session_service": guest_session_service,
    }


async def bootstrap_runtime_kernel(
    config: Any,
    storage_engine: StorageEngine,
    uow_factory: Any,
    http_client: httpx.AsyncClient,
    cb_manager: CircuitBreakerManager,
    eventing_manager: EventingManager,

    security_services: Dict[str, Any] = None,
    skill_publication_authority: Any = None,
    skill_publication_engine: Any = None,
    on_container_created: Any = None,
) -> ApplicationContainer:
    """Khởi tạo EventBus, Container, các Runtimes và kích hoạt Boot Sequence cho Kernel."""
    eventing_manager.register_subscribers()
    agent_registry = AgentRegistry()
    capability_registry = CapabilityRegistry()
    capability_catalog = CapabilityCatalog()
    authorization_service = AuthorizationService()
    agent_execution_id_factory = AgentExecutionIdFactory()
    agent_execution_supervisor = AgentExecutionSupervisor()
    task_budget_settings = config.agent.task_budget
    execution_guard_settings = task_budget_settings.execution_guards
    legacy_resource_fallback_settings = (
        task_budget_settings.legacy_resource_fallback
    )
    task_budget_limits = TaskBudgetLimits(
        max_total_executions=execution_guard_settings.max_total_executions,
        max_active_executions=execution_guard_settings.max_active_executions,
        max_active_branches=execution_guard_settings.max_active_branches,
        max_parallel_agents=execution_guard_settings.max_parallel_agents,
        max_total_tool_calls=(
            legacy_resource_fallback_settings.max_total_tool_calls
        ),
        max_total_inference_calls=(
            legacy_resource_fallback_settings.max_total_inference_calls
        ),
        max_total_tokens=legacy_resource_fallback_settings.max_total_tokens,
        max_total_cost_usd=(
            legacy_resource_fallback_settings.max_total_cost_usd
        ),
        max_delegation_depth=execution_guard_settings.max_delegation_depth,
    )
    task_budget_policy = TaskBudgetPolicy(
        version=task_budget_settings.policy_version,
        deny_recursive_agent_cycle=(
            execution_guard_settings.deny_recursive_agent_cycle
        ),
    )
    dual_accounting_settings = config.user_budget.dual_accounting
    user_budget_dual_accounting = UserBudgetDualAccountingService(
        eventing_manager.uow_factory,
        DualAccountingSettings(
            enabled=dual_accounting_settings.enabled,
            policy_version=dual_accounting_settings.policy_version,
            window_duration_seconds=(
                dual_accounting_settings.window_duration_seconds
            ),
        ),
    )
    tool_quota_settings = config.user_budget.tool_quota
    user_tool_quota_service = UserToolQuotaService(
        eventing_manager.uow_factory,
        owner_authority=user_budget_dual_accounting,
        settings=ToolQuotaSettings(
            enabled=tool_quota_settings.enabled,
            max_conflict_retries=tool_quota_settings.max_conflict_retries,
        ),
    )
    inference_quota_settings = config.user_budget.inference_quota
    user_inference_quota_service = UserInferenceQuotaService(
        eventing_manager.uow_factory,
        owner_authority=user_budget_dual_accounting,
        settings=InferenceQuotaSettings(
            enabled=inference_quota_settings.enabled,
            max_conflict_retries=(
                inference_quota_settings.max_conflict_retries
            ),
            estimator_policy_version=(
                inference_quota_settings.estimator_policy_version
            ),
            usage_normalization_version=(
                inference_quota_settings.usage_normalization_version
            ),
            default_output_token_reservation=(
                inference_quota_settings.default_output_token_reservation
            ),
        ),
    )
    task_budget_service = TaskBudgetService(
        eventing_manager.uow_factory,
        default_limits=task_budget_limits,
        default_policy=task_budget_policy,
        user_budget_dual_accounting=user_budget_dual_accounting,
        user_tool_quota_enabled=tool_quota_settings.enabled,
        user_inference_quota_enabled=inference_quota_settings.enabled,
    )

    asset_service = None
    asset_storage_driver = config.assets.storage_driver
    if storage_engine.is_driver_available(asset_storage_driver):
        asset_service = AssetService(
            uow_factory,
            storage_engine.get_object_storage_driver(asset_storage_driver),
        )
    else:
        logger.warning(
            "Configured asset storage driver is unavailable; "
            "Central Asset Storage remains disabled",
            driver=asset_storage_driver,
        )

    f7t_canonicalizer = None
    if asset_service is not None:
        f7t_canonicalizer = ToolGeneratedMediaCanonicalizer(
            uow_factory=eventing_manager.uow_factory,
            asset_service=asset_service,
            enrollment=F7T_A1_ENROLLMENT,
            max_media_bytes=config.assets.max_upload_bytes,
        )

    # The existing membership/Role/Permission graph is the CR-02 owner.
    # Only active when the opt-in post-audit flag is explicitly configured;
    # legacy bootstrap does not change its public behavior.
    chat_grant_epoch_authority = ChatGrantEpochAuthority(
        catalog=capability_catalog,
        authorization_service=authorization_service,
    )
    message_service = CanonicalMessageService(
        uow_factory, grant_epoch_authority=chat_grant_epoch_authority,
    )

    # 1. Tạo ApplicationContainer trước
    container = ApplicationContainer(
        config=config,
        storage=storage_engine,
        uow_factory=uow_factory,
        http_client=http_client,
        eventing_manager=eventing_manager,
        mcp_manager=GatewayMcpManager(),
        event_bus=eventing_manager.bus,
        circuit_breaker_manager=cb_manager,
        agent_registry=agent_registry,
        tool_registry=ToolRegistry(),
        capability_registry=capability_registry,
        authorization_service=authorization_service,
        chat_grant_epoch_authority=chat_grant_epoch_authority,
        asset_service=asset_service,
        message_service=message_service,
        agent_execution_id_factory=agent_execution_id_factory,
        agent_execution_supervisor=agent_execution_supervisor,
        task_budget_service=task_budget_service,
        task_budget_policy=task_budget_policy,
        user_budget_dual_accounting=user_budget_dual_accounting,
        user_inference_quota_service=user_inference_quota_service,
        multi_agent_coordinator=MultiAgentCoordinator(
            agent_registry,
            durable_store=DurableAgentStore(eventing_manager.uow_factory),
            execution_supervisor=agent_execution_supervisor,
            execution_id_factory=agent_execution_id_factory,
            task_budget_service=task_budget_service,
        ),
        **(security_services or {}),
    )
    container.skill_publication_authority = skill_publication_authority
    container.skill_publication_engine = skill_publication_engine
    # Retain partial ownership before launching the MCP worker or Kernel.
    if on_container_created is not None:
        on_container_created(container)
    eventing_manager.set_dependency_container(container)
    await container.mcp_manager.start_health_checker()

    # 2. Tạo RuntimeKernel nhận container
    kernel = RuntimeKernel(eventing_manager, container)
    container.runtime_kernel = kernel

    # 3. Tạo các instance Runtimes và Bind vào Container trước khi Kernel Bootstrap
    connection_runtime = ConnectionRuntime()
    connection_runtime.registration_service = ClientCapabilityRegistrationService(
        capability_catalog,
        connection_runtime.registry,
    )
    capability_routing_policy = CapabilityRoutingPolicy(
        connection_availability=connection_runtime.registry,
    )

    async def publish_capability_invocation(event):
        await container.event_bus.publish(
            BaseEvent(
                event_id=event.event_id,
                event_name=event.event_name,
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload=event.model_dump(mode="json"),
            )
        )

    capability_invocation_lifecycle = CapabilityInvocationLifecycle(
        SqlCapabilityInvocationStore(eventing_manager.uow_factory),
        publish_capability_invocation,
    )

    runtimes = [
        ("event_runtime", EventRuntime()),
        ("context_runtime", ContextRuntime()),
        ("connection_runtime", connection_runtime),
        ("session_runtime", SessionRuntime()),
        ("workflow_runtime", WorkflowRuntime(agent_execution_id_factory)),
        (
            "capability_runtime",
            CapabilityRuntime(
                registry=capability_registry,
                authorization=authorization_service,
                catalog=capability_catalog,
                routing_policy=capability_routing_policy,
                connection_registry=connection_runtime.registry,
                realtime=connection_runtime.realtime,
                invocation_lifecycle=capability_invocation_lifecycle,
                tool_quota_service=user_tool_quota_service,
                publication_authority=skill_publication_authority,
            ),
        ),
        ("provider_runtime", ProviderRuntime(cb_manager)),
    ]

    for runtime_id, runtime_instance in runtimes:
        container.bind_runtime(runtime_id, runtime_instance)
        kernel.register_runtime(runtime_instance)

    sandbox_manager = SandboxManager(
        Path(tempfile.gettempdir())
        / f"assistant-agent-sandboxes-{uuid.uuid4().hex}"
    )
    sandbox_profile = SandboxProfile(profile_id="agent-file-glob-v1")

    if container.capability_runtime and hasattr(container.capability_runtime, "registry"):
        container.tool_registry = ToolRegistry(container.capability_runtime.registry)
        tools_dir = Path(__file__).resolve().parents[2] / "tools" / "v1"
        loaded_tools = register_local_tools(
            container.capability_runtime,
            container.tool_registry,
            tools_dir,
            sandbox_manager=sandbox_manager,
            sandbox_profile=sandbox_profile,
        )
        logger.info("Local tools discovered", tools=loaded_tools)

    # 4. Bootstrap Kernel (RuntimeContext tự động được khởi tạo bên trong)
    await kernel.bootstrap()

    # Establish canonical agent ports while preserving the legacy coordinator path.
    agent_tool_policy = RegistryAgentToolPolicy(
        agent_registry=container.agent_registry,
        capability_registry=container.capability_registry,
        authorization=container.authorization_service,
        capability_catalog=capability_catalog,
    )
    agent_execution_policy = DefaultAgentExecutionPolicy()
    container.agent_tool_policy = agent_tool_policy
    container.agent_execution_policy = agent_execution_policy
    container.context_assembler = DefaultAgentContextAssembler(
        DefaultAgentSystemPromptProvider(),
        RegistryAgentCapabilityResolver(
            agent_registry=container.agent_registry,
            capability_registry=container.capability_registry,
            capability_catalog=capability_catalog,
            tool_policy=agent_tool_policy,
        ),
        RegistryAgentSkillResolver(
            agent_registry=container.agent_registry,
            capability_catalog=capability_catalog,
            authorization=container.authorization_service,
            skill_loader=lambda skill_id: container.support_loader.load_skill(skill_id),
        ),
        selector=DeterministicCapabilitySelector(),
    )
    container.context_builder_port = ContextBuilderAdapter(
        container.context_runtime,
        container.capability_runtime,
        agent_tool_policy,
        context_assembler=container.context_assembler,
    )
    container.inference_port = ProviderInferenceAdapter(
        container.provider_runtime,
        container.http_client,
        inference_quota=container.user_inference_quota_service,
    )
    container.direct_chat_runtime = DirectChatRuntime(
        inference=container.inference_port,
        capability_runtime=container.capability_runtime,
    )
    container.tool_execution_port = CapabilityToolExecutionAdapter(
        container.capability_runtime,
        agent_tool_policy,
        agent_execution_policy,
    )
    container.tool_execution_port = AgentToolExecutionCoordinator(
        container.tool_execution_port,
    )
    container.agent_durable_store = DurableAgentStore(eventing_manager.uow_factory)
    container.resume_planning_service = AgentResumePlanningService(
        container.agent_durable_store,
        container.capability_runtime,
    )
    container.fork_planning_service = AgentForkPlanningService(
        container.agent_durable_store
    )
    container.retry_planning_service = AgentRetryPlanningService(
        container.agent_durable_store
    )
    container.agent_runtime = AgentRuntime(
        context_builder=container.context_builder_port,
        inference=container.inference_port,
        tool_execution=container.tool_execution_port,
        execution_policy=container.agent_execution_policy,
        durable_store=container.agent_durable_store,
        event_publisher=EventBusAgentEventPublisher(container.event_bus),
        task_budget_service=container.task_budget_service,
        f7t_canonicalizer=f7t_canonicalizer,
        sandbox_manager=sandbox_manager,
    )
    builtin_support = register_builtin_support(container)
    # Validate the operator-pinned product Agent before serving ENFORCED traffic.
    # LEGACY remains the default and incurs no extra manifest I/O.
    selection_policy = getattr(getattr(config, "agent", None), "selection_policy", None)
    if selection_policy is not None and selection_policy.mode == "ENFORCED":
        container.support_loader.verify_product_agent(selection_policy)
    await _reserve_bootstrap_capability_namespaces(container, capability_catalog)
    published_trusted_skills = await _publish_explicit_trusted_bootstrap_skills(
        container, builtin_support["skills"]
    )
    if published_trusted_skills:
        logger.info(
            "Operator-attested trusted Skills published",
            skill_ids=list(published_trusted_skills),
        )
    container.multi_agent_coordinator.agent_authorizer = (
        lambda identity, agent_id: (
            capability_catalog.contains_definition(agent_id)
            and container.authorization_service.is_allowed(
                identity, capability_catalog.get_definition(agent_id)
            )
        )
    )
    logger.info("Built-in agent support registered", support=builtin_support)

    # Cấu hình Multi-Agent Executor
    async def execute_registered_agent_task(
        task,
        *,
        identity,
        execution_id,
        correlation_id,
        parent_execution_id=None,
    ):
        agent = container.agent_registry.get(task.assigned_agent_id)
        if agent is None:
            raise LookupError(f"Agent '{task.assigned_agent_id}' is not registered.")
        # Agent context assembly reads canonical conversation history. A
        # multi-agent session has its own durable record, so ensure the paired
        # conversation record exists before entering AgentRuntime.
        async with container.uow_factory() as uow:
            conversation = await uow.sessions.get_by_id(task.session_id)
            if conversation is None:
                await uow.sessions.create_session(
                    user_id=identity.user_id,
                    organization_id=identity.organization_id,
                    session_id=task.session_id,
                )
                await uow.commit()
            elif conversation.user_id != identity.user_id:
                raise PermissionError(
                    f"Session '{task.session_id}' is not owned by this identity."
                )
        task_metadata = (
            dict(task.input.get("metadata", {}))
            if isinstance(task.input.get("metadata"), dict)
            else {}
        )
        if task.input.get("model"):
            task_metadata["model"] = task.input["model"]
        if task.client_id:
            task_metadata["client_id"] = task.client_id
        execution_context = AgentExecutionContext.create(
            execution_id=execution_id,
            agent_id=agent.name,
            session_id=task.session_id,
            correlation_id=correlation_id,
            identity=identity,
            limits=AgentExecutionLimits(),
            task_id=task.task_id,
            parent_execution_id=parent_execution_id,
            connection_id=task.connection_id,
            agent=agent,
            input=dict(task.input),
            metadata=task_metadata,
        )
        result = await container.agent_execution_supervisor.run(
            execution_context,
            lambda: container.agent_runtime.execute(execution_context),
        )
        return result.model_dump(mode="json")

    async def execute_forked_agent_task(
        task_id,
        request,
        identity,
    ):
        return await execute_forked_agent_task_control_plane(
            container,
            task_id,
            request,
            identity,
        )

    async def execute_retried_agent_task(task_id, request, identity):
        return await execute_retried_agent_task_control_plane(
            container, task_id, request, identity
        )

    async def discard_agent_task_branch(task_id, request, identity):
        return await discard_agent_task_branch_control_plane(container, task_id, request, identity)

    async def adopt_agent_task_branch(task_id, request, identity):
        return await adopt_agent_task_branch_control_plane(container, task_id, request, identity)

    async def aggregate_agent_task_branches(task_id, request, identity):
        return await execute_aggregated_agent_task_control_plane(
            container,
            task_id,
            request,
            identity,
        )

    # Multi-agent HTTP tasks enter the canonical AgentRuntime loop.
    container.multi_agent_coordinator.executor = execute_registered_agent_task
    container.multi_agent_coordinator.fork_executor = (
        execute_forked_agent_task
    )
    container.multi_agent_coordinator.retry_executor = (
        execute_retried_agent_task
    )
    container.multi_agent_coordinator.discard_executor = (
        discard_agent_task_branch
    )
    container.multi_agent_coordinator.adopt_executor = (
        adopt_agent_task_branch
    )
    container.multi_agent_coordinator.aggregate_executor = (
        aggregate_agent_task_branches
    )

    logger.info("AI Runtime Kernel & Runtimes booted successfully.")
    return container


# ==============================================================================
# APPLICATION LIFESPAN & CREATION
# ==============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Own startup resources from acquisition until final teardown."""
    logger.info("Starting AI Gateway Application...")
    config = bootstrap_observability(app.state.bootstrap_config)
    FastAPIInstrumentor.instrument_app(app)

    cb_manager = CircuitBreakerManager(config=config.circuit_breaker)
    http_client = None
    storage_engine = None
    eventing_manager = None
    skill_publication_engine = None
    container = None
    recovery_control_plane = None
    primary_error: BaseException | None = None

    def retain_container(created: ApplicationContainer) -> None:
        nonlocal container
        container = created

    try:
        # The personal server must not inherit an ambient proxy or CA override.
        # Preserve the legacy profile's existing transport configuration.
        personal_http_options = (
            {"trust_env": False, "follow_redirects": False}
            if getattr(app.state, "personal_agent_durability", False) is True else {}
        )
        http_client = httpx.AsyncClient(timeout=config.provider.timeout, **personal_http_options)
        storage_engine, uow_factory = await bootstrap_storage(config)
        await _observe_legacy_waiting_residue(uow_factory)
        eventing_manager = EventingManager(storage_engine=storage_engine)
        security_services = bootstrap_security(
            config=config, storage_engine=storage_engine,
            uow_factory=uow_factory, cb_manager=cb_manager,
            eventing_manager=eventing_manager,
        )
        skill_publication_engine, skill_publication_authority = (
            await bootstrap_skill_publication_authority()
        )
        # The personal launcher uses the canonical SQLite store only when no
        # PostgreSQL authority was configured. A PG startup failure never falls back.
        if (skill_publication_authority is None
                and getattr(app.state, "personal_agent_durability", False)):
            from .infrastructure.storage.repositories.capability_publications import (
                open_personal_sqlite_publication_authority,
            )
            driver = storage_engine.drivers.get("sqlite")
            if driver is None:
                raise RuntimeError("Personal SQLite publication requires canonical storage.")
            skill_publication_engine, skill_publication_authority = (
                await open_personal_sqlite_publication_authority(driver.db_url)
            )
        container = await bootstrap_runtime_kernel(
            config=config, storage_engine=storage_engine, uow_factory=uow_factory,
            http_client=http_client, cb_manager=cb_manager,
            security_services=security_services, eventing_manager=eventing_manager,
            skill_publication_authority=skill_publication_authority,
            skill_publication_engine=skill_publication_engine,
            on_container_created=retain_container,
        )

        if getattr(app.state, "personal_agent_durability", False):
            from .application.personal_agents import hydrate_owner_agents
            await hydrate_owner_agents(container)
            container.personal_agent_durability = True
            if config.tool_risk.enabled:
                container.capability_runtime.tool_risk_warnings = ToolRiskWarningService(
                    config.tool_risk, container.uow_factory, container.event_bus
                )
            from .infrastructure.storage.services.personal_memory_read import PersonalMemorySelection
            container.direct_chat_runtime.personal_memory_selection = PersonalMemorySelection(container.uow_factory)
            container.multi_agent_coordinator.personal_agent_admission = True
            container.multi_agent_coordinator.personal_agent_catalog = container.capability_runtime.catalog
            container.agent_runtime.personal_agent_catalog = container.capability_runtime.catalog
            container.agent_durable_store.recovery_catalog = container.capability_runtime.catalog
            personal_process = getattr(app.state, "personal_sqlite_process", None)
            if personal_process is not None:
                container.task_budget_service.personal_sqlite_process = personal_process
                container.agent_runtime.personal_sqlite_process = personal_process

        # H1-A may acquire workers before start() returns.
        recovery_control_plane = H1ARecoveryControlPlane(
            StaleLeaseScanCoordinator(container.agent_durable_store),
            container.agent_durable_store, container.task_budget_service,
        )
        await recovery_control_plane.start()
        app.state.container = container
        yield
    except BaseException as exc:
        primary_error = exc
    finally:
        # Never publish an incompletely bootstrapped container.
        if hasattr(app.state, "container"):
            del app.state.container
        logger.info("Initiating Application Shutdown sequence...")
        cleanup_errors: list[BaseException] = []

        async def clean(resource: Any, method: str) -> None:
            if resource is None:
                return
            operation = getattr(resource, method, None)
            if operation is None:
                return
            try:
                await operation()
            except BaseException as exc:
                cleanup_errors.append(exc)

        # Preserve the existing dependency-aware shutdown ordering.
        await clean(recovery_control_plane, "quiesce")
        if container is not None:
            await clean(container.agent_execution_supervisor, "quiesce")
            await clean(container.agent_runtime, "quiesce_f7t_publication")
        runtime_kernel = (
            getattr(container, "runtime_kernel", None)
            if container is not None else None
        )
        if runtime_kernel is None and callable(getattr(eventing_manager, "shutdown", None)):
            # No Kernel owns Eventing yet: release its WebSocket manager here.
            await clean(eventing_manager, "shutdown")
        else:
            # An attached Kernel owns the full Eventing shutdown.
            await clean(eventing_manager, "quiesce")
        if container is not None:
            await clean(container.multi_agent_coordinator, "shutdown")
            await clean(container.agent_execution_supervisor, "shutdown")
            await clean(container.runtime_kernel, "shutdown")
            await clean(container.mcp_manager, "stop")
        await clean(skill_publication_engine, "dispose")
        await clean(http_client, "aclose")
        await clean(storage_engine, "disconnect")

        # Never mask the initiating failure with a later teardown error.
        if primary_error is not None:
            if cleanup_errors:
                raise BaseExceptionGroup(
                    "Application failure with cleanup failures",
                    [primary_error, *cleanup_errors],
                )
            raise primary_error
        if len(cleanup_errors) == 1:
            raise cleanup_errors[0]
        if cleanup_errors:
            raise BaseExceptionGroup("Application cleanup failures", cleanup_errors)
        logger.info("Shutdown sequence completed cleanly.")


def create_app(config: ConfigSchema | None = None, *, personal_profile: bool = False) -> FastAPI:
    """Tạo instance FastAPI và đăng ký Middlewares, Routers."""
    if config is None:
        config = ConfigManager().get_instance("se/config/default.yaml").initialize()
    app_instance = FastAPI(
        title=config.gateway.name,
        version=__version__,
        lifespan=lifespan,
    )
    app_instance.state.bootstrap_config = config
    if personal_profile:
        app_instance.state.personal_agent_durability = True

    # Middleware Stack
    create_middleware_stack(app_instance, config.auth, config.assets)

    # Route Registrations: api/v1 is the sole HTTP router surface.
    app_instance.include_router(auth_router.router)
    app_instance.include_router(assets_router.router)
    app_instance.include_router(files_router.router)
    app_instance.include_router(models_router.router)
    app_instance.include_router(chat_router.router)
    app_instance.include_router(embeddings_router.router)
    app_instance.include_router(admin_router.router)
    app_instance.include_router(agent_router.router)
    app_instance.include_router(tool_router.router)
    app_instance.include_router(capability_router.router)
    app_instance.include_router(session_router.router)
    app_instance.include_router(events_router.router)
    app_instance.include_router(multi_agent_router.router)
    app_instance.include_router(health_router.router)

    return app_instance


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "se.src.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )
