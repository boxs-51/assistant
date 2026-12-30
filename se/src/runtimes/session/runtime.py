# src/runtimes/session/runtime.py
from typing import Dict, Any
from datetime import datetime, timezone
import uuid
import asyncio
from contextlib import suppress
import structlog
from sqlalchemy.exc import SQLAlchemyError
from pydantic import ValidationError
from ...domain.schemas.message import GatewayMessage, decode_persisted_message_content

from ...kernel.base import BaseRuntime, RuntimeContext, RuntimeManifest
from ...infrastructure.event_bus.bus import EventBus
from ...domain.schemas.event import BaseEvent
from ...domain.schemas.identity import Identity
from ...application.messages.outbox import ChatOutputOutboxDispatcher
from ...application.messages.idempotency import server_attempt_failure_fields
from ...application.messages.sql_failure import classify_sql_failure
from ...application.messages.response import expired_key_detail
from ...application.messages import (
    CanonicalMessageService,
    DurableRequestOutcome,
    MessageAccessDeniedError,
    MessageSessionAccessDeniedError,
    MessageAssetAccessDeniedError,
    MessagePersistenceError,
    MessageTurnConflictError,
    MessageStaleExecutionError,
    MessageTurnLegacyCollisionError,
    MessageTurnResultExpiredError,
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
        self._outbox_task = None
        self._outbox_dispatcher = None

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
        self._outbox_dispatcher = ChatOutputOutboxDispatcher(
            self.uow_factory, self.event_bus,
            grant_epoch_authority=getattr(
                context.container, "chat_grant_epoch_authority", None
            ),
            require_grant_epoch=self._post_audit_lifecycle_enabled(),
        )
        if not self._subscribed:
            self.event_bus.subscribe(
                "chat.command.persist_admitted", self._on_admitted_request
            )
            self.event_bus.subscribe("provider.chat.responded", self._on_provider_responded)
            self.event_bus.subscribe("provider.stream.chunk_emitted", self._on_stream_chunk)
            self.event_bus.subscribe("provider.stream.completed", self._on_stream_completed)
            self.event_bus.subscribe("chat.command.persist_structured_direct", self._on_stream_completed)
            self.event_bus.subscribe("chat.command.persist_legacy_agent_final", self._on_stream_completed)
            self.event_bus.subscribe("provider.failed", self._on_provider_stream_aborted)
            self._subscribed = True
        self._is_initialized = True
        logger.info("SessionRuntime initialized")

    def _post_audit_lifecycle_enabled(self) -> bool:
        container = getattr(self.context, "container", None)
        agent = getattr(getattr(container, "config", None), "agent", None)
        return (
            getattr(agent, "post_audit_lifecycle_enabled", False) is True
            and getattr(agent, "durable_turn_writer_enabled", False) is True
        )

    async def start(self) -> None:
        self._is_running = True
        if self._post_audit_lifecycle_enabled() and self._outbox_task is None:
            if self._outbox_dispatcher is None:
                raise RuntimeError("Durable outbox recovery is unavailable.")
            self._outbox_task = asyncio.create_task(
                self._recover_pending_outputs(),
                name="chat-output-outbox-recovery",
            )

    async def _recover_pending_outputs(self) -> None:
        while self._is_running:
            try:
                delivered = await self._outbox_dispatcher.drain_once(limit=25)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Do not include DB exception SQL, credentials or messages.
                logger.warning(
                    "Durable output recovery unavailable",
                    error_type=type(exc).__name__,
                )
                delivered = 0
            await asyncio.sleep(1.0 if delivered else 5.0)

    async def stop(self) -> None:
        self._is_running = False
        if self._outbox_task is not None:
            self._outbox_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._outbox_task
            self._outbox_task = None
        if self.event_bus is not None and self._subscribed:
            self.event_bus.unsubscribe(
                "chat.command.persist_admitted", self._on_admitted_request
            )
            self.event_bus.unsubscribe("provider.chat.responded", self._on_provider_responded)
            self.event_bus.unsubscribe("provider.stream.chunk_emitted", self._on_stream_chunk)
            self.event_bus.unsubscribe("provider.stream.completed", self._on_stream_completed)
            self.event_bus.unsubscribe("chat.command.persist_structured_direct", self._on_stream_completed)
            self.event_bus.unsubscribe("chat.command.persist_legacy_agent_final", self._on_stream_completed)
            self.event_bus.unsubscribe("provider.failed", self._on_provider_stream_aborted)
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
        # Bind opted-in Agent foundation turns without activating durable writer.
        if receipt.enforced or getattr(receipt, "foundation", False) is True:
            payload["_server_route"] = {
                "enforced": receipt.enforced,
                "agent_id": receipt.agent_id,
                "source": receipt.selection_source,
                "version": getattr(receipt.policy, "version", None),
                "policy_fingerprint": workflow._policy_fingerprint(receipt.policy),
            }
            if getattr(receipt, "foundation", False) is True:
                payload["_server_route"]["foundation"] = True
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
            settings = getattr(
                getattr(getattr(self.context, "container", None), "config", None),
                "agent", None,
            )
            persist_kwargs.update(
                durable_turn=True,
                policy_fingerprint=route.get("policy_fingerprint"),
                agent_id=route.get("agent_id"),
                require_grant_epoch=(
                    getattr(settings, "post_audit_lifecycle_enabled", False)
                    is True
                ),
            )
            idem = event.payload.get("_server_idempotency")
            if isinstance(idem, dict):
                persist_kwargs.update(
                    idempotency_key_digest=idem.get("key_digest"),
                    client_intent_digest=idem.get("intent_digest"),
                    idempotency_endpoint=idem.get("endpoint"),
                    idempotency_digest_scheme=idem.get("digest_scheme"),
                    idempotency_mac_key_id=idem.get("mac_key_id"),
                    idempotency_identity_digest=idem.get("identity_digest"),
                    legacy_idempotency_key_digest=idem.get("legacy_key_digest"),
                )
        try:
            outcome = await self._message_authority().persist_request_messages(
                **persist_kwargs
            )
            if (
                isinstance(outcome, DurableRequestOutcome)
                and outcome.idempotency_replay
            ):
                # This is the losing HTTP attempt. Reply to its own turn ID;
                # never publish a failure on the canonical leader's turn.
                await self.event_bus.publish(BaseEvent(
                    event_name="chat.request.pending",
                    session_id=event.session_id, turn_id=event.turn_id,
                    payload={
                        "attempt_id": (
                            event.payload.get("_server_idempotency") or {}
                        ).get("attempt_id"),
                        "status": "PENDING_OR_COMMITTED",
                        "session_id": outcome.canonical_session_id,
                        "turn_id": outcome.canonical_turn_id,
                        "retryable": True,
                    },
                ))
                return
            if isinstance(outcome, DurableRequestOutcome) and not outcome.created:
                # Never dispatch Context/Agent again after committed replay.
                # A durable outbox/re-attach contract is needed to serve an
                # already-committed result after restart.
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.failed",
                    session_id=event.session_id, turn_id=event.turn_id,
                    payload={**server_attempt_failure_fields(event.payload),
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
                payload={**server_attempt_failure_fields(event.payload),
                    "error": "Turn conflicts with an accepted request.",
                    "error_code": "TURN_PAYLOAD_CONFLICT",
                    "failure_domain": "MESSAGE_PERSISTENCE",
                    "retryable": False, "status_code": 409,
                },
            ))
            return
        except MessageTurnResultExpiredError:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id, turn_id=event.turn_id,
                payload={
                    **server_attempt_failure_fields(event.payload),
                    **expired_key_detail(),
                    "status_code": 410,
                },
            ))
            return
        except MessageTurnLegacyCollisionError:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id, turn_id=event.turn_id,
                payload={**server_attempt_failure_fields(event.payload),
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
                payload={**server_attempt_failure_fields(event.payload),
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
            # The canonical SQL UoW must already have rolled back. Never
            # expose SQL query/params/orig driver exception to transport.
            safe = classify_sql_failure(exc)
            logger.error(
                "Durable turn SQL authority rejected transaction",
                error_type=type(exc).__name__,
                public_code=safe.error_code,
            )
            wire_failure = safe.transport_payload()
            if safe.error_code == "SQL_AUTHORITY_UNAVAILABLE":
                # Preserve the previously published wire contract for
                # SQLite/unmigrated/unknown driver errors (LEGACY callers).
                # Only recognized PZ20x and PostgreSQL errors get new codes.
                wire_failure.update({
                    "error_code": "DURABLE_TURN_STORAGE_UNAVAILABLE",
                    "error": "Durable request storage is unavailable.",
                })
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id, turn_id=event.turn_id,
                payload={
                    **server_attempt_failure_fields(event.payload),
                    **wire_failure,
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
                    payload={**server_attempt_failure_fields(event.payload),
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
                payload={**server_attempt_failure_fields(event.payload),
                    "error": str(exc),
                    "error_code": type(exc).__name__,
                    "failure_domain": "MESSAGE_PERSISTENCE",
                    "retryable": False,
                    "status_code": status_code,
                },
            )
        )

    async def _publish_direct_terminal(
        self, event: BaseEvent, *, committed: bool, response: Any = None,
    ) -> None:
        """Legacy/DIRECT SQL outcome. Never imply advanced receipt/outbox authority."""
        if self.event_bus is None:
            # Standalone SessionRuntime unit tests may have no EventBus.
            return
        if committed:
            payload = {"response": response}
            name = "chat.output.committed"
        else:
            payload = {
                "error": "Assistant result could not be committed.",
                "error_code": "DIRECT_OUTPUT_COMMIT_FAILED",
                "failure_domain": "MESSAGE_PERSISTENCE",
                "retryable": False,
                "status_code": 503,
            }
            name = "chat.output.failed"
        if event.event_name == "chat.command.persist_legacy_agent_final":
            if not committed:
                payload["error_code"] = "AGENT_OUTPUT_COMMIT_FAILED"
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.failed", session_id=event.session_id,
                    turn_id=event.turn_id, payload=payload,
                ))
            elif event.payload.get("stream") is True:
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.stream.completed", session_id=event.session_id,
                    turn_id=event.turn_id, payload={"_server_committed_projection": True},
                ))
        # Legacy Agent-to-DIRECT fallback waits for raw stream terminal.
        if event.event_name == "chat.command.persist_structured_direct":
            direct = event.payload.get("_server_direct_structured_response") or {}
            if direct.get("metadata", {}).get("agent_fallback"):
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.stream.completed" if committed else "provider.failed",
                    session_id=event.session_id, turn_id=event.turn_id,
                    payload={"_server_committed_projection": True} if committed else payload,
                ))
        await self.event_bus.publish(BaseEvent(
            event_name=name, session_id=event.session_id,
            turn_id=event.turn_id, payload=payload,
        ))

    async def _on_provider_responded(self, event: BaseEvent):
        """Lưu câu trả lời/lịch sử mới của LLM vào Memory hoặc Storage Engine."""
        if event.payload.get("_server_committed_projection") is True:
            return
        logger.debug("Saving provider response to session memory", session_id=event.session_id)
        response = event.payload.get("response", {})
        choices = response.get("choices", [])
        if not event.session_id:
            return
        strict = event.payload.get("_server_durable_turn") is True
        if not choices:
            if strict:
                await self._publish_durable_terminal(event, committed=False)
            else:
                await self._publish_direct_terminal(event, committed=False)
            return

        message = choices[0].get("message", {})
        content = message.get("content")
        if content is None:
            if strict:
                await self._publish_durable_terminal(event, committed=False)
            else:
                await self._publish_direct_terminal(event, committed=False)
            return

        try:
            persisted = await self._persist_assistant_message(
                event.session_id,
                message.get("role", "assistant"),
                content,
                event.turn_id,
                completed_at=datetime.now(timezone.utc),
                strict_durable=strict,
                execution_id=event.payload.get("_server_execution_id"),
                execution_epoch=event.payload.get("_server_execution_epoch"),
                attempt_id=event.payload.get("_server_attempt_id"),
            )
        except SQLAlchemyError as exc:
            if strict:
                raise
            logger.warning("DIRECT assistant commit failed", error_type=type(exc).__name__)
            await self._publish_direct_terminal(event, committed=False)
            return
        if strict and persisted is not None:
            await self._publish_durable_terminal(
                event, committed=persisted is True,
                response=event.payload.get("response"),
            )
        elif not strict and persisted is not None:
            await self._publish_direct_terminal(
                event, committed=persisted is True,
                response=response if persisted is True else None,
            )

    async def _on_provider_stream_aborted(self, event: BaseEvent):
        """Discard partial legacy output, not a completed SQL retry buffer."""
        if not event.session_id or not event.turn_id:
            return
        payload = event.payload
        if payload.get("_server_stream_aborted") is not True:
            return
        # ProviderRuntime owns the unmarked legacy stream only. A raw
        # failure cannot discard any durable execution/attempt buffer.
        if any(key in payload for key in (
            "_server_durable_turn", "_server_execution_id", "_server_execution_epoch",
            "_server_attempt_id", "execution_id", "execution_epoch", "attempt_id",
        )):
            return
        key = (event.session_id, event.turn_id)
        buffer = self._stream_buffers.get(key)
        if buffer is not None and not buffer.get("completion_seen"):
            self._stream_buffers.pop(key, None)

    @staticmethod
    def _stream_media_parts(chunk, content):
        """Use ordered metadata only for media-bearing chunks; text is mirrored."""
        metadata = chunk.get("metadata") or {}
        if not isinstance(metadata, dict):
            raise ValueError("Invalid stream metadata.")
        parts = metadata.get("content_parts")
        if parts is None:
            return None
        if not isinstance(parts, list) or any(not isinstance(p, dict) for p in parts):
            raise ValueError("Invalid stream content parts.")
        media_types = {"image", "audio", "video", "file"}
        if not any(p.get("type") in media_types for p in parts):
            return None
        selected = [p for p in parts if p.get("type") in media_types | {"text", "url"}]
        for part in selected:
            if part.get("type") not in media_types:
                continue
            data = part.get("data")
            attachment = data.get("attachment", data) if isinstance(data, dict) else None
            if not isinstance(attachment, dict):
                raise ValueError("Missing stream attachment.")
            asset_id = attachment.get("asset_id")
            if (not isinstance(asset_id, str) or not asset_id
                    or attachment.get("source") != "asset"
                    or attachment.get("uri") != f"asset://{asset_id}"
                    or any(attachment.get(k) not in (None, "")
                           for k in ("base64_data", "bytes_data", "provider_file_id"))):
                raise ValueError("Noncanonical stream attachment.")
        normalized = GatewayMessage(role="assistant", content=selected).model_dump(
            mode="json", exclude_none=True)["content"]
        mirrored = "".join(p.get("text") or "" for p in normalized if p["type"] == "text")
        if mirrored and mirrored != (content or ""):
            raise ValueError("Inconsistent stream text projection.")
        if content and not mirrored:
            normalized.insert(0, {"type": "text", "text": content})
        return normalized

    async def _on_stream_chunk(self, event: BaseEvent):
        if not event.session_id or not event.turn_id:
            return
        if event.payload.get("_server_committed_projection") is True:
            return
        chunk = event.payload.get("chunk", {})
        choices = chunk.get("choices", []) if isinstance(chunk, dict) else []
        if not choices:
            return
        delta = choices[0].get("delta", {})
        content = delta.get("content") if isinstance(delta, dict) else None
        epoch = event.payload.get("_server_execution_epoch")
        key = ((event.session_id, event.turn_id, epoch) if epoch is not None
               else (event.session_id, event.turn_id))
        buffer = self._stream_buffers.get(key)
        if buffer is not None and buffer.get("completion_seen"):
            return
        try:
            if content is not None and not isinstance(content, str):
                raise ValueError("Invalid stream text.")
            parts = self._stream_media_parts(chunk, content)
        except (ValueError, TypeError):
            buffer = self._stream_buffers.setdefault(
                key, {"chunks": [], "created_at": datetime.now(timezone.utc)})
            buffer["invalid_content"] = True
            return
        if not content and not parts:
            return
        buffer = self._stream_buffers.setdefault(
            key, {"chunks": [], "created_at": datetime.now(timezone.utc)})
        if parts is not None:
            if "parts" not in buffer:
                previous = "".join(buffer["chunks"])
                buffer["parts"] = [{"type": "text", "text": previous}] if previous else []
            buffer["parts"].extend(parts)
        elif "parts" in buffer and content:
            buffer["parts"].append({"type": "text", "text": content})
        if content:
            buffer["chunks"].append(content)

    async def _on_stream_completed(self, event: BaseEvent):
        if not event.session_id or not event.turn_id:
            return
        if event.payload.get("_server_committed_projection") is True:
            return

        epoch = event.payload.get("_server_execution_epoch")
        key = (
            (event.session_id, event.turn_id, epoch)
            if epoch is not None else (event.session_id, event.turn_id)
        )
        buffer = self._stream_buffers.get(key)
        direct_response = event.payload.get("_server_direct_structured_response")
        if (event.event_name == "chat.command.persist_structured_direct"
                and direct_response is not None
                and set(event.payload) == {"_server_direct_structured_response"}):
            if buffer is None:
                buffer = self._stream_buffers.setdefault(key, {
                    "chunks": [], "created_at": datetime.now(timezone.utc),
                    "direct_response": direct_response,
                })
            if buffer.get("direct_response") != direct_response:
                buffer["invalid_content"] = True
        legacy_agent = event.event_name == "chat.command.persist_legacy_agent_final"
        if legacy_agent:
            if (set(event.payload) != {"response", "stream"}
                    or not isinstance(event.payload["response"], dict)
                    or type(event.payload["stream"]) is not bool):
                await self._publish_direct_terminal(event, committed=False)
                return
            response = event.payload["response"]
            if buffer is None:
                buffer = self._stream_buffers.setdefault(key, {
                    "chunks": [], "created_at": datetime.now(timezone.utc),
                    "direct_response": response, "legacy_agent": True,
                    "legacy_stream": event.payload["stream"],
                })
            if (not buffer.get("legacy_agent") or buffer.get("direct_response") != response
                    or buffer.get("legacy_stream") != event.payload["stream"]):
                buffer["invalid_content"] = True
        if not buffer:
            if event.payload.get("_server_durable_turn") is True:
                await self._publish_durable_terminal(event, committed=False)
            else:
                await self._publish_direct_terminal(event, committed=False)
            return
        if "direct_response" in buffer:
            expected_event = ("chat.command.persist_legacy_agent_final" if buffer.get("legacy_agent")
                              else "chat.command.persist_structured_direct")
            if event.event_name != expected_event:
                return
        buffer["completion_seen"] = True
        strict = event.payload.get("_server_durable_turn") is True
        direct_response = buffer.get("direct_response")
        content = buffer.get("parts", "".join(buffer["chunks"]))
        if direct_response is not None:
            try:
                content = direct_response["choices"][0]["message"]["content"]
                if not isinstance(content, (str, list) if legacy_agent else list):
                    raise ValueError("Invalid final content.")
            except (KeyError, IndexError, TypeError, ValueError):
                buffer["invalid_content"] = True
        if buffer.get("invalid_content"):
            content = None
        if content:
            try:
                persisted = await self._persist_assistant_message(
                    event.session_id,
                    "assistant",
                    content,
                    event.turn_id,
                    created_at=buffer["created_at"],
                    completed_at=datetime.now(timezone.utc),
                    strict_durable=strict,
                    execution_id=event.payload.get("_server_execution_id"),
                    execution_epoch=epoch,
                    attempt_id=event.payload.get("_server_attempt_id"),
                    **({"committed_content": buffer} if direct_response is not None else {}),
                ) if "committed_content" not in buffer else True
            except ValidationError:
                if strict:
                    await self._publish_durable_terminal(event, committed=False)
                else:
                    await self._publish_direct_terminal(event, committed=False)
                return
            except SQLAlchemyError as exc:
                if strict:
                    raise
                logger.warning("DIRECT stream commit failed", error_type=type(exc).__name__)
                await self._publish_direct_terminal(event, committed=False)
                return
            if persisted is None:
                # Stale execution callbacks must NOT terminate a newer
                # live epoch or publish a misleading terminal failure.
                return
            if persisted is False:
                if strict:
                    await self._publish_durable_terminal(event, committed=False)
                else:
                    await self._publish_direct_terminal(event, committed=False)
                return
            if strict:
                await self._publish_durable_terminal(event, committed=True)
            else:
                if direct_response is not None and not buffer.get("projection_emitted"):
                    canonical = decode_persisted_message_content(buffer["committed_content"])
                    if legacy_agent and not buffer["legacy_stream"]:
                        response = {
                            **direct_response,
                            "session_id": event.session_id,
                            "choices": [{
                                "index": 0,
                                "message": {"role": "assistant", "content": canonical},
                                "finish_reason": direct_response["choices"][0].get("finish_reason"),
                            }],
                        }
                        await self.event_bus.publish(BaseEvent(
                            event_name="provider.chat.responded",
                            session_id=event.session_id, turn_id=event.turn_id,
                            payload={"_server_committed_projection": True, "response": response},
                        ))
                    else:
                        metadata = {"provider": direct_response["metadata"]["provider"]}
                        delta = {}
                        if isinstance(canonical, list):
                            metadata["content_parts"] = canonical
                            if not any(p.get("type") in {"image", "audio", "video", "file"} for p in canonical):
                                delta["content"] = "".join(p.get("text") or "" for p in canonical)
                        else:
                            delta["content"] = canonical
                        if legacy_agent:
                            metadata["agent_id"] = direct_response["metadata"]["agent_id"]
                        await self.event_bus.publish(BaseEvent(
                            event_name="provider.stream.chunk_emitted",
                            session_id=event.session_id, turn_id=event.turn_id,
                            payload={"_server_committed_projection": True, "chunk": {
                                "id": direct_response["id"], "model": direct_response["model"],
                                "session_id": event.session_id, "turn_id": event.turn_id,
                                "object": "gateway_stream_chunk",
                                "choices": [{"index": 0, "delta": delta,
                                             "finish_reason": direct_response["choices"][0].get("finish_reason")}],
                                "metadata": metadata,
                            }},
                        ))
                    buffer["projection_emitted"] = True
                await self._publish_direct_terminal(event, committed=True)
        else:
            if strict:
                await self._publish_durable_terminal(event, committed=False)
            else:
                await self._publish_direct_terminal(event, committed=False)
            return
        # Remove only after content assembly/persistence succeeded. If either
        # fails, retain the buffer so a retry cannot silently lose the turn.
        self._stream_buffers.pop(key, None)

    async def _publish_durable_terminal(
        self, event: BaseEvent, *, committed: bool,
        response: Any = None,
    ) -> None:
        """Notify transport only after canonical Message/output UoW commits."""
        if self._post_audit_lifecycle_enabled():
            # The SQL receipt/outbox is the only advanced terminal owner.
            # Never emit an uncommitted failure on a provider callback.
            if not committed:
                marker = event.payload
                try:
                    if (
                        not event.session_id or not event.turn_id
                        or not marker.get("_server_execution_id")
                        or type(marker.get("_server_execution_epoch")) is not int
                        or not marker.get("_server_attempt_id")
                    ):
                        raise RuntimeError("No canonical execution witness.")
                    async with self.uow_factory() as uow:
                        session = await uow.sessions.get_by_id(event.session_id)
                        if session is None:
                            raise RuntimeError("Canonical Session unavailable.")
                        canonical_owner = session.user_id
                    await self._message_authority().persist_execution_terminal(
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        owner_user_id=canonical_owner,
                        execution_id=marker["_server_execution_id"],
                        execution_epoch=marker["_server_execution_epoch"],
                        attempt_id=marker["_server_attempt_id"],
                        terminal_state="FAILED",
                        failure_code="DURABLE_OUTPUT_COMMIT_FAILED",
                        failure_status_code=503,
                        require_grant_epoch=True,
                    )
                except MessageStaleExecutionError:
                    # A delayed provider callback cannot close a new epoch.
                    return
                except Exception as exc:
                    logger.warning(
                        "Advanced failure remains uncommitted",
                        error_type=type(exc).__name__,
                    )
                    return
            try:
                await self._outbox_dispatcher.drain_once(limit=25)
            except Exception as exc:
                logger.warning(
                    "Durable terminal remains pending in outbox",
                    error_type=type(exc).__name__,
                )
            return
        if committed:
            payload = {
                "response": response,
                "_server_durable_turn": True,
                "execution_id": event.payload.get("_server_execution_id"),
                "execution_epoch": event.payload.get("_server_execution_epoch"),
            }
            name = "chat.output.committed"
        else:
            payload = {
                "error": "Durable assistant result could not be committed.",
                "error_code": "DURABLE_OUTPUT_COMMIT_FAILED",
                "failure_domain": "MESSAGE_PERSISTENCE",
                "retryable": True,
                "status_code": 503,
                "attempt_id": event.payload.get("_server_attempt_id"),
                "execution_id": event.payload.get("_server_execution_id"),
                "execution_epoch": event.payload.get("_server_execution_epoch"),
            }
            name = "chat.output.failed"
        await self.event_bus.publish(BaseEvent(
            event_name=name, session_id=event.session_id,
            turn_id=event.turn_id, payload=payload,
        ))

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
        execution_id: str | None = None,
        execution_epoch: int | None = None,
        attempt_id: str | None = None,
        committed_content: dict | None = None,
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
            persist_kwargs["durable_output"] = True
            if self._post_audit_lifecycle_enabled():
                if (
                    not isinstance(execution_id, str) or not execution_id
                    or type(execution_epoch) is not int or execution_epoch < 1
                    or not isinstance(attempt_id, str) or not attempt_id
                ):
                    logger.warning("Advanced output missing execution provenance")
                    return False
                persist_kwargs.update(
                    execution_id=execution_id,
                    execution_epoch=execution_epoch,
                    attempt_id=attempt_id,
                    require_grant_epoch=True,
                )
            elif execution_id is not None:
                persist_kwargs["execution_id"] = execution_id
                persist_kwargs["execution_epoch"] = execution_epoch
        elif self._durable_writer_enabled():
            # Legacy/direct replies without a receipt retain old behavior,
            # while any existing durable turn still gets an output slot.
            persist_kwargs["durable_output_if_present"] = True
        try:
            record = await self._message_authority().persist_message(**persist_kwargs)
            if committed_content is not None:
                committed_content["committed_content"] = record.content
            return True
        except MessageStaleExecutionError:
            logger.warning(
                "Ignored stale durable Assistant output",
                session_id=session_id,
            )
            return None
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
            safe = classify_sql_failure(exc)
            logger.error(
                "Durable assistant persistence unavailable",
                error_type=type(exc).__name__,
                public_code=safe.error_code,
            )
            # Output is NOT committed: no success or raw SQL failure event.
            # The separate durable FAILED writer must commit first, or the
            # client sees timeout/status until storage recovers.
            return False
