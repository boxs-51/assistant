import time
import httpx
import structlog
from typing import Dict, Any, Optional

from ...kernel.base import BaseRuntime, RuntimeContext, RuntimeManifest

from ...provider.registry import ProviderRegistry
from ...provider.discovery import ProviderDiscovery
from ...provider.policies.routing_policy import RoutingPolicy
from ...provider.executor import ProviderExecutor
from ...provider.exceptions import (
    NoAvailableProviderError,
    ProviderError,
    ProviderTimeoutError,
)
from ...infrastructure.event_bus.bus import EventBus
from ...domain.schemas.event import BaseEvent
from ...application.assets.generated import GeneratedAssetCanonicalizer
from ...context.compaction import ContextWindowExceeded, ContextLimitsUnavailable
from ...application.assets.hydration import CanonicalAssetHydrationService
from ...application.assets.projection import CanonicalAssetProviderProjectionHook
from ...application.user_inference_quota import (
    UserBudgetUnsupportedGovernedOperationError,
)
from ...domain.schemas.identity import Identity

# Import các Handlers mới tách
from ...provider.handlers.chat_handler import ChatExecutionHandler
from ...provider.handlers.embedding_handler import EmbeddingExecutionHandler
from ...provider.handlers.model_handler import ModelOperationHandler
from ...provider.handlers.file_handler import FileOperationHandler

logger = structlog.get_logger(__name__)


def _provider_failure_payload(
    error: Exception,
    *,
    status_code: int,
) -> Dict[str, Any]:
    """Preserve legacy transport status while exposing stable provider metadata."""

    # Exception text can contain upstream response bodies, credentials or
    # personal content. Expose only server-defined messages and typed metadata.
    messages = {
        "PROVIDER_AUTHENTICATION_FAILED": "Provider authentication failed.",
        "PROVIDER_RATE_LIMITED": "Provider rate limit exceeded.",
        "PROVIDER_UNAVAILABLE": "Provider temporarily unavailable.",
        "PROVIDER_MODEL_UNAVAILABLE": "Provider model unavailable.",
        "PROVIDER_RESPONSE_INVALID": "Provider response invalid.",
        "PROVIDER_FALLBACK_EXHAUSTED": "No available provider.",
        "PROVIDER_DEADLINE_EXCEEDED": "Provider deadline exceeded.",
        "PROVIDER_CALL_TIMEOUT": "Provider call timed out.",
        "PROVIDER_FIRST_RESPONSE_TIMEOUT": "Provider first response timed out.",
        "PROVIDER_STREAM_IDLE_TIMEOUT": "Provider stream timed out.",
    }
    message = ("Provider resource not found." if status_code == 404 else
               "Provider operation not supported." if status_code == 501 else
               "Provider operation failed.")
    if isinstance(error, (ProviderError, ProviderTimeoutError)):
        message = messages.get(error.code, message)
    payload: Dict[str, Any] = {
        "error": message,
        "status_code": status_code,
    }
    if isinstance(error, (ProviderError, ProviderTimeoutError)):
        payload.update(
            error_code=error.code,
            failure_domain=error.failure_domain,
            retryable=bool(error.retryable),
        )
        if error.provider_name:
            payload["provider"] = error.provider_name
        if isinstance(error, ProviderTimeoutError):
            payload["timeout_scope"] = error.timeout_scope
            payload["timeout_seconds"] = error.timeout_seconds
    return payload

class ProviderRuntime(BaseRuntime):
    """
    PROVIDER RUNTIME
    Sở hữu: Provider Registry, Discovery, Circuit Breakers, Fallback Chains.
    Ủy quyền xử lý chi tiết cho các Handlers chuyên biệt.
    """

    def __init__(self, circuit_breaker_manager: Any):
        manifest = RuntimeManifest(
            id="provider_runtime",
            name="ProviderRuntime",
            version="1.0.0",
            dependencies=["event_runtime"]  # Khai báo dependency nếu cần
        )
        super().__init__(manifest)
        self.circuit_breaker_manager = circuit_breaker_manager
        
        self.provider_registry: Optional[ProviderRegistry] = None
        self.executor: Optional[ProviderExecutor] = None
        self.routing_policy: Optional[RoutingPolicy] = None
        self.providers: Dict[str, Any] = {}
        self._http_client: Optional[httpx.AsyncClient] = None

        # CAS-F5-D activation state. Readiness is server-owned and remains
        # false until the exact hydration/projection dependency chain is
        # constructed and injected into the production chat handler.
        self._asset_hydration_service: Optional[CanonicalAssetHydrationService] = None
        self._asset_projection_hook: Optional[CanonicalAssetProviderProjectionHook] = None
        self._asset_projection_configured = False
        self._asset_projection_ready = False
        self._generated_asset_canonicalizer: Optional[GeneratedAssetCanonicalizer] = None
        self._inference_quota = None

        # Handlers
        self.chat_handler: Optional[ChatExecutionHandler] = None
        self.embedding_handler: Optional[EmbeddingExecutionHandler] = None
        self.model_handler: Optional[ModelOperationHandler] = None
        self.file_handler: Optional[FileOperationHandler] = None

        self.event_bus: Optional[EventBus] = None
        self._subscribed = False

    @property
    def asset_projection_ready(self) -> bool:
        return bool(
            self._asset_projection_ready
            and self._asset_projection_configured
            and self.chat_handler is not None
            and self._asset_projection_hook is not None
            and getattr(self.chat_handler, "asset_projection_hook", None)
            is self._asset_projection_hook
        )

    def _build_asset_projection_hook(
        self,
        context: RuntimeContext,
    ) -> Optional[CanonicalAssetProviderProjectionHook]:
        """Build the bounded CAS-F5-D activation chain or remain fail-closed."""

        self._asset_hydration_service = None
        self._asset_projection_hook = None
        self._asset_projection_configured = False
        self._asset_projection_ready = False

        try:
            storage_driver = context.config.assets.storage_driver
            is_available = getattr(context.storage, "is_driver_available", None)
            get_object_store = getattr(
                context.storage,
                "get_object_storage_driver",
                None,
            )
            if not callable(is_available) or not is_available(storage_driver):
                logger.warning(
                    "CAS-F5-D asset projection remains unavailable: "
                    "configured object storage is not ready.",
                    driver=storage_driver,
                )
                return None
            if not callable(get_object_store):
                logger.warning(
                    "CAS-F5-D asset projection remains unavailable: "
                    "object storage lookup is not supported."
                )
                return None
            if self.provider_registry is None:
                logger.warning(
                    "CAS-F5-D asset projection remains unavailable: "
                    "provider registry is not initialized."
                )
                return None
            if self._http_client is None:
                logger.warning(
                    "CAS-F5-D asset projection remains unavailable: "
                    "shared application HTTP client is missing."
                )
                return None
            if not callable(context.uow_factory):
                logger.warning(
                    "CAS-F5-D asset projection remains unavailable: "
                    "application UoW factory is missing."
                )
                return None

            object_store = get_object_store(storage_driver)
            hydration = CanonicalAssetHydrationService(
                uow_factory=context.uow_factory,
                object_store=object_store,
                provider_registry=self.provider_registry,
                http_client=self._http_client,
                timeout=getattr(context.config.provider, "timeout", None),
            )
            hook = CanonicalAssetProviderProjectionHook(hydration)
            self._asset_hydration_service = hydration
            self._asset_projection_hook = hook
            return hook
        except Exception as exc:
            # Asset activation is optional for ordinary text inference. A
            # dependency/configuration failure therefore degrades only the
            # canonical-asset surface and must never fall through to raw
            # provider inference.
            logger.warning(
                "CAS-F5-D asset projection initialization failed; "
                "canonical assets remain fail-closed.",
                error_type=type(exc).__name__,
            )
            return None

    def _build_generated_asset_canonicalizer(
        self,
        context: RuntimeContext,
    ) -> GeneratedAssetCanonicalizer:
        """Build the always-installed CAS-F7-P1 response fence.

        Ordinary text inference must stay available when CAS persistence is
        unavailable, so dependency/readiness failures degrade to an explicit
        unavailable canonicalizer rather than failing ProviderRuntime startup.
        """

        try:
            asset_service = getattr(context.container, "asset_service", None)
            max_bytes = getattr(context.config.assets, "max_upload_bytes", None)
            return GeneratedAssetCanonicalizer(
                asset_service=asset_service,
                max_bytes=max_bytes,
            )
        except Exception as exc:
            logger.warning(
                "CAS-F7-P1 generated-media canonicalizer unavailable; "
                "ordinary text inference remains enabled.",
                error_type=type(exc).__name__,
            )
            return GeneratedAssetCanonicalizer.unavailable()

    async def initialize(self, context: RuntimeContext) -> None:
        """Khởi tạo Discovery, Registry & khởi tạo Handlers."""
        await super().initialize(context)
        self._http_client = context.http_client
        self._inference_quota = getattr(
            context.container,
            "user_inference_quota_service",
            None,
        )

        self.provider_registry = ProviderRegistry()
        discovery = ProviderDiscovery(registry=self.provider_registry, config=context.config.provider)
        discovery.run()

        self.providers = self.provider_registry.list_all_providers()
        if not self.providers:
            raise RuntimeError("Configuration Error: No LLM providers are enabled.")

        self.routing_policy = RoutingPolicy(providers=self.providers, config=context.config.provider)
        self.executor = ProviderExecutor(self.circuit_breaker_manager, config=context.config)

        asset_projection_hook = self._build_asset_projection_hook(context)
        generated_asset_canonicalizer = self._build_generated_asset_canonicalizer(
            context
        )
        self._generated_asset_canonicalizer = generated_asset_canonicalizer

        # Khởi tạo các Sub-handlers
        handler_kwargs = {
            "providers": self.providers,
            "routing_policy": self.routing_policy,
            "executor": self.executor,
            "circuit_breaker_manager": self.circuit_breaker_manager,
            "timeout": context.config.provider.timeout,
        }
        self.chat_handler = ChatExecutionHandler(**handler_kwargs)
        self.chat_handler.context_compaction_enabled = bool(
            context.config.provider.context_compaction_enabled
        )
        if self.chat_handler.context_compaction_enabled:
            context_engine = getattr(
                getattr(context.container, "context_runtime", None),
                "context_engine", None,
            )
            if context_engine is not None:
                self.chat_handler.context_summary_resolver = (
                    context_engine.get_verified_compaction_summary
                )
        summary_model = context.config.provider.summary_model
        if summary_model:
            engine = getattr(context.container.context_runtime, "context_engine", None)
            if engine is None:
                raise RuntimeError("ContextEngine unavailable for summary binding.")
            engine.configure_summary(
                model_router=self.chat_handler, http_client=self._http_client,
                model=summary_model,
            )
        self.chat_handler.inference_quota = self._inference_quota
        self.chat_handler.provider_first_response_timeout_seconds = getattr(
            context.config.provider,
            "provider_first_response_timeout_seconds",
            None,
        )
        self.chat_handler.provider_stream_idle_timeout_seconds = getattr(
            context.config.provider,
            "provider_stream_idle_timeout_seconds",
            None,
        )
        self.chat_handler.generated_asset_canonicalizer = (
            generated_asset_canonicalizer
        )
        self.chat_handler.asset_projection_hook = asset_projection_hook
        self._asset_projection_configured = bool(
            asset_projection_hook is not None
            and self.chat_handler.asset_projection_hook is asset_projection_hook
        )
        self.embedding_handler = EmbeddingExecutionHandler(**handler_kwargs)
        self.model_handler = ModelOperationHandler(**handler_kwargs)
        self.file_handler = FileOperationHandler(**handler_kwargs)

        # Đăng ký Event Handlers
        self.event_bus = context.event_bus

        if not self._subscribed:
            self.event_bus.subscribe("provider.chat.execute", self._handle_execute_chat)
            self.event_bus.subscribe("provider.embeddings.execute", self._handle_execute_embeddings)
            self.event_bus.subscribe("provider.model.execute", self._handle_model_operation)
            self.event_bus.subscribe("provider.file.execute", self._handle_file_operation)
            self._subscribed = True

        self._is_initialized = True
        logger.info("ProviderRuntime initialized", providers=list(self.providers.keys()))

    async def start(self) -> None:
        self._is_running = True
        self._asset_projection_ready = self._asset_projection_configured
        logger.info(
            "ProviderRuntime started.",
            asset_projection_ready=self.asset_projection_ready,
        )

    async def stop(self) -> None:
        self._is_running = False
        self._asset_projection_ready = False
        if self.event_bus is not None and self._subscribed:
            self.event_bus.unsubscribe("provider.chat.execute", self._handle_execute_chat)
            self.event_bus.unsubscribe("provider.embeddings.execute", self._handle_execute_embeddings)
            self.event_bus.unsubscribe("provider.model.execute", self._handle_model_operation)
            self.event_bus.unsubscribe("provider.file.execute", self._handle_file_operation)
            self._subscribed = False
        # _http_client is injected and owned by ApplicationContainer/main.
        # Runtime stop/recovery must not close shared application resources.
        logger.info("ProviderRuntime stopped.")

    # ------------------------------------------------------------------
    # EVENT HANDLERS (Chỉ đóng vai trò Router điều hướng đến Handlers)
    # ------------------------------------------------------------------

    async def _handle_execute_chat(self, event: BaseEvent) -> None:
        body = event.payload.get("request_body", {})
        config = body.get("config", {})
        is_stream = config.get("stream", False)
        session_id = event.session_id
        start_time = time.time()
        stream_aborted = False

        try:
            quota_kwargs = {}
            quota = self._inference_quota
            if quota is not None and getattr(quota, "enabled", False):
                identity_data = event.payload.get("identity")
                identity = (
                    identity_data
                    if isinstance(identity_data, Identity)
                    else Identity.model_validate(identity_data)
                )
                quota_kwargs["quota_context"] = quota.build_context(
                    budget_identity=identity,
                    logical_request_id=(
                        f"chat:{event.session_id}:{event.turn_id}"
                    ),
                    source_surface="PUBLIC_CHAT_EVENT",
                    session_id=event.session_id,
                )

            if not is_stream:
                response = await self.chat_handler.execute_with_fallback(
                    self._http_client,
                    body,
                    **quota_kwargs,
                )
                latency = time.time() - start_time
                response_metadata = response.metadata.model_dump() if hasattr(response.metadata, "model_dump") else (response.metadata or {})
                provider_name = response_metadata.get("provider", "unknown")
                
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.chat.responded",
                    session_id=session_id,
                    turn_id=event.turn_id,
                    payload={
                        "response": response.model_dump(),
                        "provider": provider_name,
                        "model": response.model,
                        "latency": latency
                    }
                ))
            else:
                stream = self.chat_handler.stream_with_fallback(
                    self._http_client,
                    body,
                    **quota_kwargs,
                )
                try:
                    async for chunk in stream:
                        await self.event_bus.publish(BaseEvent(
                            event_name="provider.stream.chunk_emitted",
                            session_id=session_id,
                            turn_id=event.turn_id,
                            payload={
                                "chunk": chunk.model_dump(),
                                "sse": chunk.to_sse(),
                            },
                        ))
                except Exception:
                    # Only an interrupted producer/iteration owns this
                    # signal, never a failed completion/SQL dispatch.
                    stream_aborted = True
                    raise
                finally:
                    aclose = getattr(stream, "aclose", None)
                    if callable(aclose):
                        try:
                            await aclose()
                        except Exception as cleanup_error:
                            logger.warning(
                                "Provider runtime stream cleanup failed.",
                                error_type=type(cleanup_error).__name__,
                            )

                await self.event_bus.publish(BaseEvent(
                    event_name="provider.stream.completed",
                    session_id=session_id,
                    turn_id=event.turn_id,
                    payload={"latency": time.time() - start_time}
                ))

        except (ContextWindowExceeded, ContextLimitsUnavailable) as exc:
            exceeded = isinstance(exc, ContextWindowExceeded)
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                turn_id=event.turn_id,
                payload={
                    "error": ("Model context window exceeded." if exceeded
                              else "Model context limits are unavailable."),
                    "error_code": ("CONTEXT_WINDOW_EXCEEDED" if exceeded
                                   else "CONTEXT_LIMITS_UNAVAILABLE"),
                    "status_code": 413 if exceeded else 503,
                    **({"_server_stream_aborted": True} if stream_aborted else {}),
                },
            ))
        except NoAvailableProviderError as e:
            logger.critical("Provider execution failed: No provider available", error_type=type(e).__name__)
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                turn_id=event.turn_id,
                payload={
                    **_provider_failure_payload(e, status_code=503),
                    **({"_server_stream_aborted": True} if stream_aborted else {}),
                }
            ))
        except Exception as e:
            logger.error("Unhandled error in ProviderRuntime", error_type=type(e).__name__)
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                turn_id=event.turn_id,
                payload={
                    **_provider_failure_payload(e, status_code=500),
                    **({"_server_stream_aborted": True} if stream_aborted else {}),
                }
            ))

    async def _handle_execute_embeddings(self, event: BaseEvent) -> None:
        body = event.payload.get("request_body", {})
        session_id = event.session_id
        try:
            if (
                self._inference_quota is not None
                and getattr(self._inference_quota, "enabled", False)
            ):
                identity_data = event.payload.get("identity")
                if identity_data is None:
                    raise UserBudgetUnsupportedGovernedOperationError(
                        "embedding execution lacks trusted identity for UBQ policy fencing"
                    )
                identity = (
                    identity_data
                    if isinstance(identity_data, Identity)
                    else Identity.model_validate(identity_data)
                )
                await self._inference_quota.require_embedding_allowed(
                    budget_identity=identity,
                )
            response = await self.embedding_handler.execute(self._http_client, body)
            await self.event_bus.publish(BaseEvent(
                event_name="provider.embeddings.responded",
                session_id=session_id,
                payload={"response": response}
            ))
        except Exception as e:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                payload=_provider_failure_payload(e, status_code=503 if isinstance(e, NoAvailableProviderError) else 500)
            ))

    async def _handle_model_operation(self, event: BaseEvent) -> None:
        provider_name = event.payload.get("provider_name")
        model_id = event.payload.get("model_id")
        session_id = event.session_id

        try:
            result = await self.model_handler.execute(
                provider_name=provider_name,
                model_id=model_id,
                http_client=self._http_client
            )
            await self.event_bus.publish(BaseEvent(
                event_name="provider.model.responded",
                session_id=session_id,
                payload={"result": result}
            ))
        except KeyError as e:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                payload=_provider_failure_payload(e, status_code=404)
            ))
        except NotImplementedError as e:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                payload=_provider_failure_payload(e, status_code=501)
            ))
        except Exception as e:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                payload=_provider_failure_payload(e, status_code=500)
            ))

    async def _handle_file_operation(self, event: BaseEvent) -> None:
        session_id = event.session_id
        try:
            res = await self.file_handler.execute(
                payload=event.payload,
                http_client=self._http_client
            )
            await self.event_bus.publish(BaseEvent(
                event_name="provider.file.responded",
                session_id=session_id,
                payload={"result": res}
            ))
        except KeyError as e:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                payload=_provider_failure_payload(e, status_code=404)
            ))
        except Exception as e:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=session_id,
                payload=_provider_failure_payload(e, status_code=500)
            ))
