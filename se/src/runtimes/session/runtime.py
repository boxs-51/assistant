# src/runtimes/session/runtime.py
from typing import Dict, Any
from datetime import datetime, timezone
import uuid
import structlog
from sqlalchemy.exc import SQLAlchemyError

from ...kernel.base import BaseRuntime, RuntimeContext, RuntimeManifest
from ...infrastructure.event_bus.bus import EventBus
from ...domain.schemas.event import BaseEvent
from ...domain.schemas.identity import Identity
from ...application.messages import (
    CanonicalMessageService,
    DurableRequestOutcome,
    MessageAccessDeniedError,
    MessageSessionAccessDeniedError,
    MessageAssetAccessDeniedError,
    MessagePersistenceError,
    MessageTurnConflictError,
    MessageTurnLegacyCollisionError,
    MessageTurnNotReadyError,
    NonCanonicalAssetContentError,
)

logger = structlog.get_logger(__name__)


class SessionRuntime(BaseRuntime):
    def __init__(self):
        manifest = RuntimeManifest(
            id="session_runtime",
            name="SessionRuntime",
            version="1.0.0"
        )
        super().__init__(manifest=manifest)
        self.event_bus = None
        self.uow_factory = None
        self.message_service = None
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._stream_buffers: Dict[tuple[str, str], Dict[str, Any]] = {}
        self._subscribed = False

    async def initialize(self, context: RuntimeContext) -> None:
        await super().initialize(context)
        # Subscribe các event theo chuẩn tên mới
        self.event_bus = context.event_bus
        self.uow_factory = context.uow_factory
        self.message_service = (
            getattr(context.container, "message_service", None)
            or CanonicalMessageService(context.uow_factory)
        )
        if self.uow_factory is None:
            raise ValueError("SessionRuntime requires uow_factory.")
        if not self._subscribed:
            self.event_bus.subscribe(
                "chat.command.persist_admitted", self._on_admitted_request
            )
            self.event_bus.subscribe("provider.chat.responded", self._on_provider_responded)
            self.event_bus.subscribe("provider.stream.chunk_emitted", self._on_stream_chunk)
            self.event_bus.subscribe("provider.stream.completed", self._on_stream_completed)
            self._subscribed = True
        self._is_initialized = True
        logger.info("SessionRuntime initialized")

    async def start(self) -> None:
        self._is_running = True

    async def stop(self) -> None:
        self._is_running = False
        if self.event_bus is not None and self._subscribed:
            self.event_bus.unsubscribe(
                "chat.command.persist_admitted", self._on_admitted_request
            )
            self.event_bus.unsubscribe("provider.chat.responded", self._on_provider_responded)
            self.event_bus.unsubscribe("provider.stream.chunk_emitted", self._on_stream_chunk)
            self.event_bus.unsubscribe("provider.stream.completed", self._on_stream_completed)
            self._stream_buffers.clear()
            self._subscribed = False

    def _message_authority(self):
        if self.message_service is None:
            if self.uow_factory is None:
                raise RuntimeError(
                    "SessionRuntime message authority is unavailable."
                )
            self.message_service = CanonicalMessageService(self.uow_factory)
        return self.message_service

    def _durable_writer_enabled(self) -> bool:
        # This is SERVER configuration, never request metadata. LEGACY stays
        # default even when schema 32a is present.
        container = getattr(self.context, "container", None)
        config = getattr(container, "config", None)
        agent = getattr(config, "agent", None)
        return getattr(agent, "durable_turn_writer_enabled", False) is True

    async def _on_admitted_request(self, event: BaseEvent) -> None:
        """Only one-time Workflow-issued admission can enter the SQL authority."""
        workflow = getattr(
            getattr(self.context, "container", None),
            "workflow_runtime",
            None,
        )
        consume = getattr(workflow, "consume_chat_admission", None)
        receipt = consume(event) if callable(consume) else None
        if receipt is None:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={
                    "error": "Request was not admitted.",
                    "error_code": "AGENT_ADMISSION_REQUIRED",
                    "failure_domain": "AGENT_ROUTING",
                    "retryable": False,
                    "status_code": 403,
                },
            ))
            return

        payload = dict(event.payload)
        payload.pop("_server_admission_ticket", None)
        payload.pop("admission", None)
        payload.pop("_server_durable_turn", None)
        # Only ENFORCED Agent turns carry an internal route binding.
        # DIRECT/LEGACY retain their pre-existing event payload contract.
        if receipt.enforced:
            payload["_server_route"] = {
                "enforced": True,
                "agent_id": receipt.agent_id,
                "source": receipt.selection_source,
                "version": getattr(receipt.policy, "version", None),
                "policy_fingerprint": workflow._policy_fingerprint(receipt.policy),
            }
        else:
            payload.pop("_server_route", None)
        await self._persist_admitted_request(
            event.model_copy(update={"payload": payload})
        )

    async def _persist_admitted_request(self, event: BaseEvent):
        session_id = event.session_id
        identity_data = event.payload.get("identity")
        if not session_id or not identity_data:
            return
        identity = (
            identity_data
            if isinstance(identity_data, Identity)
            else Identity.model_validate(identity_data)
        )
        turn_id = (
            event.turn_id
            or event.payload.get("turn_id")
            or f"turn_{uuid.uuid4().hex}"
        )
        request_body = event.payload.get("request_body", {})
        messages = request_body.get("messages", [])
        route = event.payload.get("_server_route")
        durable = (
            isinstance(route, dict) and route.get("enforced") is True
            and self._durable_writer_enabled()
        )
        persist_kwargs = dict(
            session_id=session_id,
            owner_user_id=identity.user_id,
            organization_id=identity.organization_id,
            messages=messages,
            turn_id=turn_id,
        )
        if durable:
            # All route values came from the consumed server admission ticket.
            persist_kwargs.update(
                durable_turn=True,
                policy_fingerprint=route.get("policy_fingerprint"),
                agent_id=route.get("agent_id"),
            )
        try:
            outcome = await self._message_authority().persist_request_messages(
                **persist_kwargs
            )
            if isinstance(outcome, DurableRequestOutcome) and not outcome.created:
                # Never dispatch Context/Agent again after committed replay.
                # A durable outbox/re-attach contract is needed to serve an
                # already-committed result after restart.
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.failed",
                    session_id=event.session_id, turn_id=event.turn_id,
                    payload={
                        "error": "Turn was already accepted.",
                        "error_code": "TURN_ALREADY_ADMITTED",
                        "failure_domain": "MESSAGE_PERSISTENCE",
                        "retryable": False, "status_code": 409,
                    },
                ))
                return
        except MessageTurnConflictError:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id, turn_id=event.turn_id,
                payload={
                    "error": "Turn conflicts with an accepted request.",
                    "error_code": "TURN_PAYLOAD_CONFLICT",
                    "failure_domain": "MESSAGE_PERSISTENCE",
                    "retryable": False, "status_code": 409,
                },
            ))
            return
        except MessageTurnLegacyCollisionError:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id, turn_id=event.turn_id,
                payload={
                    "error": "Existing turn cannot be re-admitted.",
                    "error_code": "TURN_UNTRACKED_LEGACY",
                    "failure_domain": "MESSAGE_PERSISTENCE",
                    "retryable": False, "status_code": 409,
                },
            ))
            return
        except MessageTurnNotReadyError:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id, turn_id=event.turn_id,
                payload={
                    "error": "Durable request is not available.",
                    "error_code": "DURABLE_TURN_UNAVAILABLE",
                    "failure_domain": "MESSAGE_PERSISTENCE",
                    "retryable": False, "status_code": 503,
                },
            ))
            return
        except SQLAlchemyError as exc:
            if not durable:
                raise
            logger.error(
                "Durable turn SQL authority is unavailable",
                error_type=type(exc).__name__,
            )
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id, turn_id=event.turn_id,
                payload={
                    "error": "Durable request storage is unavailable.",
                    "error_code": "DURABLE_TURN_STORAGE_UNAVAILABLE",
                    "failure_domain": "MESSAGE_PERSISTENCE",
                    "retryable": False, "status_code": 503,
                },
            ))
            return
        except MessageAccessDeniedError as exc:
            # No foreign owner, resource ID or SQL exception crosses transport.
            route = event.payload.get("_server_route")
            enforced = isinstance(route, dict) and route.get("enforced") is True
            logger.warning(
                "Canonical message access denied",
                enforced=enforced,
                error_type=type(exc).__name__,
            )
            if enforced:
                if isinstance(exc, MessageSessionAccessDeniedError):
                    error_code = "SESSION_NOT_ACCESSIBLE"
                    failure_domain = "SESSION_ACCESS"
                    public_error = "Session is not accessible."
                elif isinstance(exc, MessageAssetAccessDeniedError):
                    error_code = "ASSET_NOT_ACCESSIBLE"
                    failure_domain = "MESSAGE_ASSET"
                    public_error = "Asset is not accessible."
                else:
                    error_code = "MESSAGE_ACCESS_DENIED"
                    failure_domain = "MESSAGE_PERSISTENCE"
                    public_error = "Message is not accessible."
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.failed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={
                        "error": public_error,
                        "error_code": error_code,
                        "failure_domain": failure_domain,
                        "retryable": False,
                        "status_code": 404,
                    },
                ))
            # Preserve LEGACY/DIRECT silent-denial compatibility explicitly.
            return
        except (MessagePersistenceError, ValueError) as exc:
            await self._publish_persistence_failure(event, exc, status_code=400)
            return

        async with self.uow_factory() as uow:
            session = await uow.sessions.get_by_id(session_id)
            messages_db = await uow.sessions.get_messages_by_session_id(
                session_id
            )
            session_payload = {
                "session": {
                    "session_id": session.id,
                    "user_id": session.user_id,
                    "organization_id": session.organization_id,
                    "messages": [
                        {
                            "role": message.role,
                            "content": message.content,
                            "turn_id": message.turn_id,
                            "sequence": message.sequence,
                            "created_at": message.created_at,
                            "completed_at": message.completed_at,
                        }
                        for message in messages_db
                    ],
                }
            }

        loaded_payload = dict(event.payload)
        loaded_payload.pop("_server_durable_turn", None)
        if durable and isinstance(outcome, DurableRequestOutcome) and outcome.created:
            loaded_payload["_server_durable_turn"] = True
        await self.event_bus.publish(
            BaseEvent(
                event_name="session.event.loaded",
                session_id=session_id,
                turn_id=turn_id,
                payload={
                    **loaded_payload,
                    "session_id": session_id,
                    **session_payload,
                },
            )
        )

    async def _publish_persistence_failure(
        self,
        event: BaseEvent,
        exc: Exception,
        *,
        status_code: int,
    ) -> None:
        logger.warning(
            "Canonical message persistence rejected request",
            session_id=event.session_id,
            error=str(exc),
        )
        await self.event_bus.publish(
            BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={
                    "error": str(exc),
                    "error_code": type(exc).__name__,
                    "failure_domain": "MESSAGE_PERSISTENCE",
                    "retryable": False,
                    "status_code": status_code,
                },
            )
        )

    async def _on_provider_responded(self, event: BaseEvent):
        """Lưu câu trả lời/lịch sử mới của LLM vào Memory hoặc Storage Engine."""
        logger.debug("Saving provider response to session memory", session_id=event.session_id)
        response = event.payload.get("response", {})
        choices = response.get("choices", [])
        if not event.session_id or not choices:
            return

        message = choices[0].get("message", {})
        content = message.get("content")
        if content is None:
            return

        await self._persist_assistant_message(
            event.session_id,
            message.get("role", "assistant"),
            content,
            event.turn_id,
            completed_at=datetime.now(timezone.utc),
            strict_durable=event.payload.get("_server_durable_turn") is True,
        )

    async def _on_stream_chunk(self, event: BaseEvent):
        if not event.session_id or not event.turn_id:
            return

        chunk = event.payload.get("chunk", {})
        choices = chunk.get("choices", []) if isinstance(chunk, dict) else []
        if not choices:
            return

        delta = choices[0].get("delta", {})
        content = delta.get("content") if isinstance(delta, dict) else None
        if content:
            key = (event.session_id, event.turn_id)
            buffer = self._stream_buffers.setdefault(
                key,
                {"chunks": [], "created_at": datetime.now(timezone.utc)},
            )
            buffer["chunks"].append(content)

    async def _on_stream_completed(self, event: BaseEvent):
        if not event.session_id or not event.turn_id:
            return

        key = (event.session_id, event.turn_id)
        buffer = self._stream_buffers.get(key)
        if not buffer:
            return
        content = "".join(buffer["chunks"])
        if content:
            persisted = await self._persist_assistant_message(
                event.session_id,
                "assistant",
                content,
                event.turn_id,
                created_at=buffer["created_at"],
                completed_at=datetime.now(timezone.utc),
                strict_durable=event.payload.get("_server_durable_turn") is True,
            )
            if persisted is False:
                return
        # Remove only after content assembly/persistence succeeded. If either
        # fails, retain the buffer so a retry cannot silently lose the turn.
        self._stream_buffers.pop(key, None)

    async def _persist_assistant_message(
        self,
        session_id: str,
        role: str,
        content: Any,
        turn_id: str | None,
        *,
        created_at: datetime | None = None,
        completed_at: datetime | None = None,
        strict_durable: bool = False,
    ):
        if not turn_id:
            logger.warning(
                "Ignoring assistant message without turn correlation",
                session_id=session_id,
            )
            return
        persist_kwargs = dict(
            session_id=session_id, role=role,
            content=content, turn_id=turn_id,
            created_at=created_at, completed_at=completed_at,
        )
        if strict_durable:
            # Provenance followed the committed request across Workflow;
            # do not bypass the SQL receipt if the rollout flag changed.
            persist_kwargs["durable_output"] = True
        elif self._durable_writer_enabled():
            # Legacy/direct replies without a receipt retain old behavior,
            # while any existing durable turn still gets an output slot.
            persist_kwargs["durable_output_if_present"] = True
        try:
            await self._message_authority().persist_message(**persist_kwargs)
            return True
        except NonCanonicalAssetContentError as exc:
            logger.warning(
                "Skipping non-canonical assistant media persistence",
                session_id=session_id,
                error=str(exc),
            )
            return False
        except MessagePersistenceError as exc:
            logger.error(
                "Assistant message persistence failed",
                session_id=session_id,
                error_type=type(exc).__name__,
            )
            return False
        except SQLAlchemyError as exc:
            if not (strict_durable or self._durable_writer_enabled()):
                raise
            # The provider response may already have been published; record
            # the persistence failure without printing raw SQL or credentials.
            logger.error(
                "Durable assistant persistence unavailable",
                error_type=type(exc).__name__,
            )
            return False
