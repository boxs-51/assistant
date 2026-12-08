# src/runtimes/workflow/runtime.py
from dataclasses import dataclass
import hashlib
import json
import re
import secrets
from typing import Dict, Any
import uuid
import time
import structlog

from ...infrastructure.event_bus.bus import EventBus
from ...domain.schemas.event import BaseEvent
from ...kernel.base import BaseRuntime, RuntimeContext, RuntimeManifest
from ...domain.schemas.identity import Identity
from ...domain.schemas.message import contains_canonical_asset_content
from ...domain.schemas.agent_execution import AgentExecutionLimits, MAX_AGENT_PROPOSED_TASK_SECONDS
from ..agent.contracts.context import AgentExecutionContext
from ..agent.adapters.messages import jsonable
from ..agent.ids import AgentExecutionIdFactory
from ..agent.resolver import AgentResolutionError, AgentResolver, AgentSelectionError, AgentPolicyError
from ..agent.waiting_ticket import build_waiting_ticket_payload
from ..chat.direct import DirectSkillContextChangedError
from ...application.messages.idempotency import server_attempt_failure_fields
from ...application.messages.outbox import ChatOutputOutboxDispatcher
from ...context.compaction import ContextWindowExceeded, ContextLimitsUnavailable
from ...provider.exceptions import (
    ProviderDeadlineExceededError, ProviderError, ProviderTimeoutError, provider_failure_payload,
)


@dataclass(frozen=True)
class _ChatAdmission:
    """Short-lived internal receipt; never supplied by the Gateway caller."""

    digest: str
    policy: Any
    agent_id: str | None
    selection_source: str | None
    enforced: bool
    created_at: float
    foundation: bool = False


logger = structlog.get_logger(__name__)


class WorkflowRuntime(BaseRuntime):
    def __init__(
        self,
        execution_id_factory: AgentExecutionIdFactory | None = None,
    ):
        manifest = RuntimeManifest(
            id="workflow_runtime",
            name="WorkflowRuntime",
            version="1.0.0"
        )
        super().__init__(manifest=manifest)
        self.event_bus = None
        self.container = None
        self._pending_chat_admissions: dict[str, _ChatAdmission] = {}
        self._execution_id_factory = (
            execution_id_factory or AgentExecutionIdFactory()
        )

    async def initialize(self, context: RuntimeContext) -> None:
        self.container = context.container
        self.event_bus = context.event_bus
        # The composition root binds this already; isolated runtime harnesses
        # may omit that binding, but may not replace an existing owner.
        bound = getattr(self.container, "workflow_runtime", None)
        if bound is None:
            self.container.workflow_runtime = self
        elif bound is not self:
            raise RuntimeError("Workflow admission owner mismatch")
        self.event_bus.subscribe(
            "transport.event.request_received", self._on_chat_request_received
        )
        self.event_bus.subscribe("session.event.loaded", self._handle_session_loaded)
        self.event_bus.subscribe("context.event.built", self._handle_context_built)
        self.event_bus.subscribe("capability.event.executed", self._handle_capability_executed)
        
        self._is_initialized = True
        logger.info("WorkflowRuntime initialized with updated event subscriptions")

    async def start(self) -> None:
        self._is_running = True

    async def stop(self) -> None:
        self._is_running = False
        if self.event_bus is not None:
            self.event_bus.unsubscribe(
                "transport.event.request_received", self._on_chat_request_received
            )
        self._pending_chat_admissions.clear()

    @staticmethod
    def _admission_digest(event: BaseEvent) -> str:
        # Bind the receipt to the exact caller identity and request contents.
        raw = json.dumps(
            {
                "session_id": event.session_id,
                "turn_id": event.turn_id,
                "identity": event.payload.get("identity"),
                "request_body": event.payload.get("request_body"),
                "_server_idempotency": event.payload.get("_server_idempotency"),
            },
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _selection_policy(self):
        agent_settings = getattr(getattr(self.container, "config", None), "agent", None)
        return getattr(agent_settings, "selection_policy", None)

    @staticmethod
    def _policy_fingerprint(policy) -> str | None:
        if policy is None:
            return None
        # Retain historical fingerprints when the additive opt-in is inactive.
        if getattr(policy, "server_default_enabled", False) is True:
            serialized = policy.model_dump_json()
        else:
            serialized = policy.model_dump_json(exclude={"server_default_enabled"})
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def _foundation_enabled(policy) -> bool:
        return (policy is not None and policy.mode == "LEGACY"
                and getattr(policy, "server_default_enabled", False) is True)

    def _select_authorized_agent(self, body: dict, identity_data):
        """Shared pre-persist and pre-execution authorization; no Agent loading."""
        resolver = AgentResolver(self.container.agent_registry)
        policy = self._selection_policy()
        enforced = policy is not None and policy.mode == "ENFORCED"
        foundation = self._foundation_enabled(policy)
        if foundation and getattr(self.container, "personal_agent_durability", False) is not True:
            raise AgentPolicyError("AGENT_ADMISSION_UNAVAILABLE", 503)
        agent_settings = getattr(
            getattr(self.container, "config", None), "agent", None
        )
        if enforced and getattr(
            agent_settings, "post_audit_lifecycle_enabled", False
        ):
            if getattr(self.container, "chat_grant_epoch_authority", None) is None:
                raise AgentPolicyError("CHAT_GRANT_EPOCH_UNAVAILABLE", 503)
        selection = (
            resolver.select_product(body, policy)
            if (enforced or foundation) else resolver.select(body)
        )
        identity = None
        if enforced or foundation:
            try:
                identity = (
                    identity_data if isinstance(identity_data, Identity)
                    else Identity.model_validate(identity_data)
                )
            except (ValueError, TypeError):
                raise AgentPolicyError("AGENT_OWNER_REQUIRED", 403) from None
            if not str(identity.user_id or "").strip() or (foundation and identity.auth_type != "jwt"):
                raise AgentPolicyError("AGENT_OWNER_REQUIRED", 403)
            if getattr(self.container, "agent_runtime", None) is None:
                raise AgentPolicyError("AGENT_RUNTIME_UNAVAILABLE", 503)
            if enforced:
                verifier = getattr(getattr(self.container, "support_loader", None),
                                   "verify_product_agent", None)
                if not callable(verifier):
                    raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
                verifier(policy)
        if selection.agent_id is not None:
            catalog = getattr(
                getattr(self.container, "capability_runtime", None),
                "catalog", None,
            )
            if (enforced or foundation) and (
                catalog is None
                or not catalog.contains_definition(selection.agent_id)
            ):
                raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
            if catalog is not None and catalog.contains_definition(selection.agent_id):
                if identity is None:
                    identity = (
                        identity_data if isinstance(identity_data, Identity)
                        else Identity.model_validate(identity_data)
                    )
                definition = catalog.get_definition(selection.agent_id)
                if not self.container.authorization_service.is_allowed(identity, definition):
                    if enforced or foundation:
                        raise AgentPolicyError("AGENT_NOT_PERMITTED", 403)
                    raise PermissionError("Agent is not permitted for this identity.")
        return selection, identity, enforced

    async def _authorize_personal_agent_execution(self, agent_id, identity, *, agent=None):
        if (agent_id is None
                or getattr(self.container, "personal_agent_durability", False) is not True):
            return
        from ...application.personal_agents import authorize_new_agent_execution
        try:
            await authorize_new_agent_execution(
                self.container, identity, agent_id, agent=agent)
        except PermissionError:
            raise AgentPolicyError("AGENT_NOT_PERMITTED", 403) from None
        except Exception:
            raise AgentPolicyError("AGENT_ADMISSION_UNAVAILABLE", 503) from None

    def consume_chat_admission(self, event: BaseEvent) -> _ChatAdmission | None:
        """One-time proof: only the Workflow owner can mint an admission receipt."""
        token = event.payload.get("_server_admission_ticket")
        if not isinstance(token, str):
            return None
        receipt = self._pending_chat_admissions.pop(token, None)
        if receipt is None or time.monotonic() - receipt.created_at > 60.0:
            return None
        if not secrets.compare_digest(receipt.digest, self._admission_digest(event)):
            return None
        if self._selection_policy() is not receipt.policy:
            return None
        if receipt.enforced or receipt.foundation:
            try:
                body = event.payload["request_body"]
                if body.get("_chat_execution_mode") != "AGENT":
                    return None
                selection, _identity, enforced = self._select_authorized_agent(
                    body, event.payload.get("identity"),
                )
                if (
                    enforced != receipt.enforced
                    or self._foundation_enabled(self._selection_policy()) != receipt.foundation
                    or selection.agent_id != receipt.agent_id
                    or selection.source != receipt.selection_source
                ):
                    return None
            except (AgentPolicyError, AgentSelectionError, ValueError, TypeError):
                return None
        return receipt

    async def _publish_chat_admission_failure(
        self, event: BaseEvent, error: Exception,
    ) -> None:
        if isinstance(error, (AgentPolicyError, AgentSelectionError)):
            payload = {
                "error": str(error),
                "error_code": error.code,
                "failure_domain": error.failure_domain,
                "retryable": bool(getattr(error, "retryable", False)),
                "status_code": error.status_code,
            }
            if isinstance(error, AgentSelectionError):
                payload["selection_source"] = error.source
                payload["selection_field"] = error.field
        else:
            # Do not send request data, exception text, SQL state or credentials.
            payload = {
                "error": "Agent admission is unavailable.",
                "error_code": "AGENT_ADMISSION_UNAVAILABLE",
                "failure_domain": "AGENT_ROUTING",
                "retryable": True,
                "status_code": 503,
            }
            logger.error(
                "Agent pre-persistence admission failed",
                error_type=type(error).__name__,
            )
        payload.update(server_attempt_failure_fields(event.payload))
        await self.event_bus.publish(BaseEvent(
            event_name="provider.failed",
            session_id=event.session_id,
            turn_id=event.turn_id,
            payload=payload,
        ))

    async def _publish_memory_selection_failure(self, event, status_code):
        await self.event_bus.publish(BaseEvent(
            event_name="provider.failed", session_id=event.session_id, turn_id=event.turn_id,
            payload={**server_attempt_failure_fields(event.payload),
                "error": "Selected Memory is unavailable.",
                "error_code": "MEMORY_SELECTION_UNAVAILABLE",
                "failure_domain": "CONTEXT", "retryable": False, "status_code": status_code},
        ))

    async def _on_chat_request_received(self, event: BaseEvent) -> None:
        """Only ingress owner: authorize before publishing any Session write."""
        ticket = None
        try:
            if not event.session_id or not event.turn_id or not event.payload.get("identity"):
                raise AgentPolicyError("AGENT_OWNER_REQUIRED", 403)
            body = event.payload.get("request_body")
            if not isinstance(body, dict):
                raise AgentSelectionError(source="REQUEST", field="request_body")
            policy = self._selection_policy()
            mode = body.get("_chat_execution_mode", "DIRECT")
            if body.get("memory_selection"):
                if (mode != "DIRECT"
                        or getattr(self.container, "personal_agent_durability", False) is not True
                        or getattr(getattr(self.container, "direct_chat_runtime", None),
                                   "personal_memory_selection", None) is None):
                    await self._publish_memory_selection_failure(event, 403)
                    return
                raw = event.payload["identity"]
                owner = raw if isinstance(raw, Identity) else Identity.model_validate(raw)
                try:
                    await self.container.direct_chat_runtime.personal_memory_selection.resolve(
                        owner, event.session_id, body["memory_selection"])
                except PermissionError:
                    await self._publish_memory_selection_failure(event, 403)
                    return
                except Exception:
                    await self._publish_memory_selection_failure(event, 503)
                    return
            selected_agent = None
            selected_source = None
            enforced = bool(
                mode == "AGENT" and policy is not None
                and policy.mode == "ENFORCED"
            )
            if enforced:
                selection, _identity, _ = self._select_authorized_agent(
                    body, event.payload["identity"],
                )
                selected_agent = selection.agent_id
                selected_source = selection.source
                settings = getattr(
                    getattr(self.container, "config", None), "agent", None
                )
                if getattr(settings, "post_audit_lifecycle_enabled", False):
                    if _identity is None or _identity.auth_type != "jwt":
                        raise AgentPolicyError("AGENT_OWNER_REQUIRED", 403)
                    if selected_agent is None:
                        raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
                    authority = self.container.chat_grant_epoch_authority
                    try:
                        async with self.container.uow_factory() as uow:
                            await authority.lock_current(
                                uow=uow,
                                user_id=_identity.user_id,
                                organization_id=_identity.organization_id,
                                agent_id=selected_agent,
                            )
                    except PermissionError:
                        raise AgentPolicyError(
                            "CHAT_GRANT_EPOCH_UNAVAILABLE", 503,
                        ) from None

            foundation = mode == "AGENT" and self._foundation_enabled(policy)
            if foundation or (mode == "AGENT" and getattr(self.container, "personal_agent_durability", False) is True):
                try:
                    personal_selection, personal_identity, _ = self._select_authorized_agent(
                        body, event.payload["identity"])
                except PermissionError:
                    raise AgentPolicyError("AGENT_NOT_PERMITTED", 403) from None
                if personal_identity is None and personal_selection.agent_id is not None:
                    raw = event.payload["identity"]
                    personal_identity = raw if isinstance(raw, Identity) else Identity.model_validate(raw)
                if foundation:
                    selected_agent = personal_selection.agent_id
                    selected_source = personal_selection.source
                    try:
                        resolution = AgentResolver(self.container.agent_registry).resolve(personal_selection)
                    except AgentResolutionError:
                        raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503) from None
                    if resolution is None:
                        raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
                    await self._authorize_personal_agent_execution(
                        selected_agent, personal_identity, agent=resolution.agent)
                else:
                    await self._authorize_personal_agent_execution(
                        personal_selection.agent_id, personal_identity)

            # Bounded admission leases, without a second persistent store.
            now = time.monotonic()
            for key, lease in tuple(self._pending_chat_admissions.items()):
                if now - lease.created_at > 60.0:
                    self._pending_chat_admissions.pop(key, None)
            if len(self._pending_chat_admissions) >= 1024:
                raise RuntimeError("Admission capacity exhausted")
            ticket = secrets.token_urlsafe(24)
            self._pending_chat_admissions[ticket] = _ChatAdmission(
                digest=self._admission_digest(event),
                policy=policy,
                agent_id=selected_agent,
                selection_source=selected_source,
                enforced=enforced,
                created_at=now,
                foundation=foundation,
            )
            payload = dict(event.payload)
            payload.pop("admission", None)
            payload.pop("_server_route", None)
            payload["_server_admission_ticket"] = ticket
            await self.event_bus.publish(BaseEvent(
                event_name="chat.command.persist_admitted",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload=payload,
            ))
        except Exception as exc:
            await self._publish_chat_admission_failure(event, exc)
        finally:
            if ticket is not None:
                self._pending_chat_admissions.pop(ticket, None)

    @staticmethod
    def _stream_text(content: Any) -> str:
        """Normalize message content to canonical SSE delta.content text."""
        value = jsonable(content)
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        if not isinstance(value, list):
            raise TypeError(
                "Stream content must be a string or a list of content parts, "
                f"got {type(value).__name__}."
            )

        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
                continue
            if not isinstance(item, dict):
                continue

            text = item.get("text")
            if isinstance(text, str):
                parts.append(text)

            data = item.get("data")
            if isinstance(data, str):
                parts.append(data)
            elif isinstance(data, dict) and isinstance(data.get("data"), str):
                parts.append(data["data"])
        return "".join(parts)

    async def _handle_session_loaded(self, event: BaseEvent):
        """Bước 1: Sau khi Session tải xong -> Yêu cầu Context Runtime xây dựng Prompt."""
        logger.debug("Handling session loaded, triggering context build", session_id=event.session_id)
        
        await self.event_bus.publish(BaseEvent(
            event_name="context.command.build",
            session_id=event.session_id,
            turn_id=event.turn_id,
            payload=event.payload
        ))

    def _canonical_asset_dispatch_ready(
        self,
        event: BaseEvent,
        mode: str,
    ) -> bool:
        """Release canonical assets only onto explicitly activated surfaces."""

        if mode not in {"DIRECT", "AGENT"}:
            return False

        runtime_attr = (
            "direct_chat_runtime" if mode == "DIRECT" else "agent_runtime"
        )
        if getattr(self.container, runtime_attr, None) is None:
            return False

        provider_runtime = getattr(self.container, "provider_runtime", None)
        if provider_runtime is None or not bool(
            getattr(provider_runtime, "asset_projection_ready", False)
        ):
            return False

        identity_data = event.payload.get("identity")
        try:
            identity = (
                identity_data
                if isinstance(identity_data, Identity)
                else Identity.model_validate(identity_data)
            )
        except Exception:
            return False
        return bool(str(identity.user_id or "").strip())

    async def _handle_context_built(self, event: BaseEvent):
        """Bước 2: Sau khi Context dựng xong -> Yêu cầu Provider Runtime gọi LLM."""
        logger.debug(
            "Handling context built, triggering provider execution",
            session_id=event.session_id,
        )

        body = dict(event.payload.get("request_body", {}))
        mode = body.pop("_chat_execution_mode", "DIRECT")
        event.payload["request_body"] = body
        if body.get("memory_selection") and (
            mode != "DIRECT" or getattr(self.container, "personal_agent_durability", False) is not True
            or getattr(getattr(self.container, "direct_chat_runtime", None),
                       "personal_memory_selection", None) is None
        ):
            await self._publish_memory_selection_failure(event, 403)
            return
        approved_route = event.payload.get("_server_route")
        if (mode == "AGENT" and self._foundation_enabled(self._selection_policy())
                and not (isinstance(approved_route, dict) and approved_route.get("foundation") is True)):
            await self._publish_chat_admission_failure(
                event, AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503),
            )
            return
        if (
            isinstance(approved_route, dict)
            and (approved_route.get("enforced") or approved_route.get("foundation"))
            and mode != "AGENT"
        ):
            await self._publish_chat_admission_failure(
                event, AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503),
            )
            return

        if (
            contains_canonical_asset_content(body.get("messages", []))
            and not self._canonical_asset_dispatch_ready(event, mode)
        ):
            await self.event_bus.publish(
                BaseEvent(
                    event_name="provider.failed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={**server_attempt_failure_fields(event.payload),
                        "error": (
                            "Canonical asset content requires provider hydration "
                            "before inference."
                        ),
                        "error_code": "ASSET_HYDRATION_REQUIRED",
                        "failure_domain": "MESSAGE_ASSET",
                        "retryable": False,
                        "status_code": 409,
                    },
                )
            )
            return

        if mode == "DIRECT" and getattr(
            self.container,
            "direct_chat_runtime",
            None,
        ):
            await self._execute_direct(event, body)
            return
        if mode == "AGENT":
            if getattr(self.container, "agent_runtime", None) is None:
                # Do not downgrade a requested Agent into direct inference.
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.failed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={**server_attempt_failure_fields(event.payload),
                        "error": "Agent execution runtime is unavailable.",
                        "error_code": "AGENT_RUNTIME_UNAVAILABLE",
                        "failure_domain": "AGENT_ROUTING",
                        "retryable": True,
                        "status_code": 503,
                    },
                ))
            else:
                await self._execute_agent(event, body)
            return
        await self.event_bus.publish(
            BaseEvent(
                event_name="provider.chat.execute",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload=event.payload,
            )
        )

    @staticmethod
    def _response_payload(response, extra_metadata: dict | None = None) -> dict:
        return {
            "id": response.execution_id,
            "model": response.model,
            "object": "gateway_response",
            "choices": [{
                "index": 0,
                "message": jsonable(response.message),
                "finish_reason": response.finish_reason,
            }],
            "usage": response.usage.model_dump(mode="json"),
            "metadata": {"provider": response.provider, **(extra_metadata or {})},
        }

    async def _execute_direct(
        self,
        event: BaseEvent,
        body: dict,
        *,
        fallback_notice: dict | None = None,
    ) -> None:
        try:
            if body.get("memory_selection"):
                messages = body.get("messages") or []
                latest = messages[-1] if messages else None
                if (fallback_notice is not None or not event.turn_id
                        or not isinstance(latest, dict)
                        or latest.get("role") != "user"
                        or latest.get("turn_id") != event.turn_id):
                    # A concurrent canonical turn must never receive the
                    # reference selection belonging to a different question.
                    await self._publish_memory_selection_failure(event, 409)
                    return
            identity_data = event.payload.get("identity")
            identity = identity_data if isinstance(identity_data, Identity) else Identity.model_validate(identity_data)
            metadata = body.get("metadata", {})
            user_metadata = metadata.get("user", {}) if isinstance(metadata, dict) else {}
            response = await self.container.direct_chat_runtime.execute(
                messages=body.get("messages", []),
                identity=identity,
                session_id=event.session_id,
                turn_id=event.turn_id,
                connection_id=body.get("connection_id"),
                model=body.get("model", ""),
                timezone_name=user_metadata.get("timezone"),
                metadata=metadata,
                **({"memory_selection": body["memory_selection"]} if body.get("memory_selection") else {}),
            )
            payload = self._response_payload(
                response,
                {"agent_fallback": fallback_notice} if fallback_notice else None,
            )
            if body.get("config", {}).get("stream"):
                if fallback_notice:
                    await self.event_bus.publish(BaseEvent(
                        event_name="provider.stream.chunk_emitted",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={"chunk": fallback_notice},
                    ))
                content = payload["choices"][0]["message"]["content"]
                if isinstance(content, list) and (
                    contains_canonical_asset_content(content)
                    or any(isinstance(part, dict) and part.get("type") in
                           {"image", "audio", "video", "file"} for part in content)
                ):
                    # The complete DIRECT response is already available.
                    # Keep it private until Session commits message + asset edges.
                    await self.event_bus.publish(BaseEvent(
                        event_name="chat.command.persist_structured_direct",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={"_server_direct_structured_response": payload},
                    ))
                    return
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.stream.chunk_emitted",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={"chunk": {
                        "id": payload["id"],
                        "model": payload["model"],
                        "metadata": {"provider": payload["metadata"]["provider"]},
                        "choices": [{
                            "index": 0,
                            "delta": {"content": self._stream_text(response.message.content)},
                        }],
                    }},
                ))
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.stream.completed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={},
                ))
            else:
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.chat.responded",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={"response": payload},
                ))
        except (ContextWindowExceeded, ContextLimitsUnavailable) as exc:
            exceeded = isinstance(exc, ContextWindowExceeded)
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={
                    "error": ("Model context window exceeded." if exceeded
                              else "Model context limits are unavailable."),
                    "error_code": ("CONTEXT_WINDOW_EXCEEDED" if exceeded
                                   else "CONTEXT_LIMITS_UNAVAILABLE"),
                    "status_code": 413 if exceeded else 503,
                },
            ))
        except (ProviderError, ProviderTimeoutError) as exc:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload=provider_failure_payload(
                    exc, status_code=(
                        504 if isinstance(exc, (ProviderTimeoutError, ProviderDeadlineExceededError)) else 503
                    ),
                ),
            ))
        except DirectSkillContextChangedError as exc:
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={
                    **server_attempt_failure_fields(event.payload),
                    "error": str(exc),
                    "error_code": exc.reason_code,
                    "failure_domain": "CONTEXT",
                    "retryable": False,
                    "status_code": 409,
                },
            ))
        except Exception as exc:
            if body.get("memory_selection"):
                await self._publish_memory_selection_failure(event, 403 if isinstance(exc, PermissionError) else 503)
                return
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload={"error": str(exc), "status_code": 500},
            ))

    async def _settle_failed_claimed_execution(
        self, event: BaseEvent, marker: dict, *,
        failure_code: str, status_code: int,
    ) -> None:
        """Never publish an advanced failure before its SQL receipt commits."""
        from re import fullmatch
        code = (
            failure_code if isinstance(failure_code, str)
            and fullmatch(r"[A-Z][A-Z0-9_]{0,63}", failure_code)
            else "AGENT_EXECUTION_FAILED"
        )
        status = (
            status_code if type(status_code) is int
            and 400 <= status_code <= 599 else 503
        )
        identity = event.payload.get("identity")
        identity = (
            identity if isinstance(identity, Identity)
            else Identity.model_validate(identity)
        )
        try:
            await self.container.message_service.persist_execution_terminal(
                session_id=event.session_id, turn_id=event.turn_id,
                owner_user_id=identity.user_id,
                execution_id=marker["_server_execution_id"],
                execution_epoch=marker["_server_execution_epoch"],
                terminal_state="FAILED", failure_code=code,
                failure_status_code=status,
                attempt_id=marker["_server_attempt_id"],
                require_grant_epoch=True,
            )
        except Exception as exc:
            logger.warning(
                "Durable Agent failure not committed",
                error_type=type(exc).__name__,
            )
            # No raw success/failure acknowledgment may bypass SQL.
            return
        try:
            await ChatOutputOutboxDispatcher(
                self.container.uow_factory, self.event_bus,
                grant_epoch_authority=self.container.chat_grant_epoch_authority,
                require_grant_epoch=True,
            ).drain_once(limit=25)
        except Exception as exc:
            logger.warning(
                "Committed failed Agent turn awaits outbox recovery",
                error_type=type(exc).__name__,
            )

    async def _execute_agent(self, event: BaseEvent, body: dict) -> None:
        durable_output_marker = {}
        advanced_execution = False
        # Set the sanitized-failure lane BEFORE selector/grant resolution:
        # those early exceptions must never echo raw SQL/provider details.
        route_hint = event.payload.get("_server_route")
        agent_settings_hint = getattr(
            getattr(self.container, "config", None), "agent", None
        )
        preclaim_advanced_intent = bool(
            isinstance(route_hint, dict)
            and route_hint.get("enforced") is True
            and event.payload.get("_server_durable_turn") is True
            and getattr(agent_settings_hint, "post_audit_lifecycle_enabled", False)
        )
        try:
            selection, identity, enforced = self._select_authorized_agent(
                body, event.payload.get("identity"),
            )
            selection_policy = self._selection_policy()
            agent_id = selection.agent_id
            approved_route = event.payload.get("_server_route")
            if isinstance(approved_route, dict) and (approved_route.get("enforced") or approved_route.get("foundation")):
                if (
                    enforced != bool(approved_route.get("enforced"))
                    or self._foundation_enabled(selection_policy) != bool(approved_route.get("foundation"))
                    or selection.agent_id != approved_route.get("agent_id")
                    or selection.source != approved_route.get("source")
                    or self._policy_fingerprint(selection_policy)
                    != approved_route.get("policy_fingerprint")
                ):
                    raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
            durable_output_marker = (
                {"_server_durable_turn": True}
                if (
                    isinstance(approved_route, dict)
                    and approved_route.get("enforced") is True
                    and event.payload.get("_server_durable_turn") is True
                )
                else {}
            )
            if agent_id is None:
                if self._foundation_enabled(selection_policy):
                    raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
                await self._execute_direct(
                    event,
                    body,
                    fallback_notice={
                        "status": "AGENT_FALLBACK",
                        "reason": "AGENT_NOT_SPECIFIED",
                        "message": "No agent_id was specified; chat_direct handled this request.",
                        "fallback": "DIRECT",
                    },
                )
                return
            resolver = AgentResolver(self.container.agent_registry)
            try:
                resolution = resolver.resolve(selection)
            except AgentResolutionError as exc:
                if enforced or self._foundation_enabled(selection_policy):
                    raise AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503) from None
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.failed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={
                        "error": str(exc),
                        "error_code": exc.code,
                        "failure_domain": "AGENT_RESOLUTION",
                        "retryable": False,
                        "status_code": 404,
                        "requested_agent_id": exc.agent_id,
                        "resolution_source": exc.source,
                    },
                ))
                return
            if resolution is None:
                raise RuntimeError("Agent resolution unexpectedly returned no Agent.")
            agent = resolution.agent
            if identity is None:
                identity_data = event.payload.get("identity")
                identity = identity_data if isinstance(identity_data, Identity) else Identity.model_validate(identity_data)
            await self._authorize_personal_agent_execution(agent_id, identity, agent=agent)
            messages = body.get("messages", [])
            prompt = next((item.get("content") for item in reversed(messages) if item.get("role") == "user"), "")
            requested_limits = body.get("agent_limits")
            limits = (
                AgentExecutionLimits.model_validate(requested_limits)
                if requested_limits is not None
                else AgentExecutionLimits(
                    timeout_seconds=120,
                    iteration_timeout_seconds=60,
                    inference_timeout_seconds=45,
                    tool_timeout_seconds=30,
                )
            )
            task_started_at = time.time()
            task_max_timeout_seconds = (
                limits.task_timeout_seconds
                or (limits.timeout_seconds if requested_limits is not None else MAX_AGENT_PROPOSED_TASK_SECONDS)
            )
            task_deadline_at = (
                task_started_at + limits.task_timeout_seconds
                if limits.task_timeout_seconds is not None
                else None
            )
            context = AgentExecutionContext.create(
                execution_id=self._execution_id_factory.new_id(),
                agent_id=agent_id,
                session_id=event.session_id,
                correlation_id=event.turn_id or f"corr_{uuid.uuid4().hex}",
                identity=identity,
                limits=limits,
                request_id=event.turn_id,
                chat_turn_id=event.turn_id,
                connection_id=body.get("connection_id"),
                agent=agent,
                input={"prompt": prompt},
                metadata={
                    **body.get("metadata", {}),
                    "model": body.get("model", ""),
                    "max_output_tokens": body.get("config", {}).get("max_tokens"),
                    "agent_time_budget_enabled": True,
                    "task_started_at": task_started_at,
                    "task_max_timeout_seconds": task_max_timeout_seconds,
                    "task_deadline_at": task_deadline_at,
                    "task_proposed_seconds": limits.task_timeout_seconds,
                    "timezone": body.get("metadata", {}).get("user", {}).get("timezone"),
                    **(
                        {"agent_selection_policy_version": selection_policy.version}
                        if enforced else {}
                    ),
                },
            )
            # FIX-04: claim this server-owned Agent execution only after
            # request receipt persistence and fresh CR-02 SQL authorization.
            agent_settings = getattr(
                getattr(self.container, "config", None), "agent", None
            )
            advanced_execution = bool(
                durable_output_marker
                and getattr(agent_settings, "post_audit_lifecycle_enabled", False)
            )
            if advanced_execution:
                message_service = getattr(self.container, "message_service", None)
                if (
                    message_service is None or identity is None
                    or identity.auth_type != "jwt"
                ):
                    raise AgentPolicyError("CHAT_GRANT_EPOCH_UNAVAILABLE", 503)
                idem = event.payload.get("_server_idempotency")
                attempt_id = (
                    idem.get("attempt_id") if isinstance(idem, dict) else None
                )
                try:
                    if not isinstance(attempt_id, str):
                        raise ValueError("attempt ID missing")
                    if str(uuid.UUID(attempt_id)) != attempt_id:
                        raise ValueError("attempt ID malformed")
                except (ValueError, AttributeError):
                    raise AgentPolicyError("CHAT_ATTEMPT_UNAVAILABLE", 503) from None
                try:
                    epoch = await message_service.claim_execution(
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        owner_user_id=identity.user_id,
                        organization_id=identity.organization_id,
                        agent_id=agent_id,
                        execution_id=context.execution_id,
                        require_grant_epoch=True,
                    )
                except Exception as error:
                    logger.warning(
                        "Durable Agent execution claim rejected",
                        error_type=type(error).__name__,
                    )
                    raise AgentPolicyError(
                        "CHAT_GRANT_EPOCH_UNAVAILABLE", 503
                    ) from None
                durable_output_marker.update({
                    "_server_execution_id": context.execution_id,
                    "_server_execution_epoch": epoch,
                    "_server_attempt_id": attempt_id,
                })
                # Subscribe-before-dispatch Gateway gets the active epoch
                # before any Provider chunk or final terminal is emitted.
                await self.event_bus.publish(BaseEvent(
                    event_name="chat.execution.claimed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={
                        "attempt_id": attempt_id,
                        "execution_id": context.execution_id,
                        "execution_epoch": epoch,
                    },
                ))
            supervisor = getattr(
                self.container,
                "agent_execution_supervisor",
                None,
            )
            if supervisor is None:
                result = await self.container.agent_runtime.execute(context)
            else:
                result = await supervisor.run(
                    context,
                    lambda: self.container.agent_runtime.execute(context),
                )
            if result.error_code == "WAITING_FOR_CONNECTION":
                durable_store = getattr(
                    self.container,
                    "agent_durable_store",
                    None,
                )
                current_loader = getattr(
                    durable_store,
                    "load_current_checkpoint",
                    None,
                )
                pending_loader = getattr(
                    durable_store,
                    "load_checkpoint_pending_invocations",
                    None,
                )
                execution_loader = getattr(
                    durable_store,
                    "load_execution",
                    None,
                )
                if not (
                    callable(current_loader)
                    and callable(pending_loader)
                    and callable(execution_loader)
                ):
                    raise RuntimeError(
                        "NORMALIZED_WAITING_AUTHORITY_UNAVAILABLE: "
                        "workflow WAITING projection requires the canonical R7 store."
                    )

                checkpoint = await current_loader(result.execution_id)
                if checkpoint is None:
                    raise RuntimeError(
                        "NORMALIZED_WAITING_AUTHORITY_UNAVAILABLE: "
                        "WAITING execution has no normalized current checkpoint."
                    )
                pending = await pending_loader(checkpoint.checkpoint_id)
                execution = await execution_loader(result.execution_id)
                if execution is None:
                    raise RuntimeError(
                        "NORMALIZED_WAITING_AUTHORITY_UNAVAILABLE: "
                        "WAITING execution disappeared before projection."
                    )

                pending_capability_ids = [
                    item.capability_id
                    for item in pending
                ]
                waiting = build_waiting_ticket_payload(
                    execution,
                    checkpoint,
                    pending,
                )
                waiting.update(
                    {
                        "status": "WAITING_FOR_CONNECTION",
                        "retry_policy": "AUTO"
                        if waiting["auto_resume_allowed"]
                        else "USER_CONFIRM",
                        "pending_capability_id": (
                            pending_capability_ids[0]
                            if pending_capability_ids
                            else None
                        ),
                    }
                )
                if advanced_execution:
                    if result.execution_id != context.execution_id:
                        raise AgentPolicyError("STALE_EXECUTION_OUTPUT", 409)
                    await self.container.message_service.persist_execution_terminal(
                        session_id=event.session_id, turn_id=event.turn_id,
                        owner_user_id=identity.user_id,
                        execution_id=context.execution_id,
                        execution_epoch=durable_output_marker["_server_execution_epoch"],
                        terminal_state="WAITING_FOR_CONNECTION",
                        attempt_id=durable_output_marker["_server_attempt_id"],
                        require_grant_epoch=True,
                    )
                    await self.event_bus.publish(BaseEvent(
                        event_name="chat.request.pending",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={
                            **waiting,
                            "status": "WAITING_FOR_CONNECTION",
                            "session_id": event.session_id,
                            "turn_id": event.turn_id,
                            "retryable": True,
                            "attempt_id": durable_output_marker["_server_attempt_id"],
                            "execution_id": context.execution_id,
                            "execution_epoch": durable_output_marker["_server_execution_epoch"],
                        },
                    ))
                    return
                if body.get("config", {}).get("stream"):
                    await self.event_bus.publish(BaseEvent(
                        event_name="provider.stream.chunk_emitted",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={"chunk": waiting},
                    ))
                    await self.event_bus.publish(BaseEvent(
                        event_name="provider.stream.completed",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={},
                    ))
                else:
                    await self.event_bus.publish(BaseEvent(
                        event_name="provider.chat.responded",
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={"response": waiting, "_http_status": 202},
                    ))
                return
            if result.final_message is None:
                if result.error_code:
                    timeout_fields = {
                        "AGENT_TASK_TIMEOUT": ("task", "task_timeout_seconds"),
                        "AGENT_EXECUTION_TIMEOUT": ("execution", "timeout_seconds"),
                        "AGENT_ITERATION_TIMEOUT": ("iteration", "iteration_timeout_seconds"),
                        "AGENT_INFERENCE_TIMEOUT": ("inference", "inference_timeout_seconds"),
                        "AGENT_TOOL_TIMEOUT": ("tool", "tool_timeout_seconds"),
                        "AGENT_CONTEXT_TIMEOUT": ("context", "iteration_timeout_seconds"),
                    }
                    timeout_info = timeout_fields.get(result.error_code)
                    if advanced_execution:
                        await self._settle_failed_claimed_execution(
                            event, durable_output_marker,
                            failure_code=result.error_code,
                            status_code=504 if timeout_info else 500,
                        )
                        return
                    status_code = 500
                    if timeout_info:
                        status_code = 504
                    elif result.failure_domain == "PROVIDER":
                        status_code = 503
                    await self.event_bus.publish(BaseEvent(
                        event_name="provider.failed",  # compatibility event name
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        payload={
                            "error": result.error_message or result.error_code,
                            "error_code": result.error_code,
                            "failure_domain": result.failure_domain or "AGENT",
                            "retryable": result.retryable,
                            "execution_id": result.execution_id,
                            "status_code": status_code,
                            **(
                                {
                                    "timeout_scope": timeout_info[0],
                                    "timeout_seconds": (
                                        context.metadata.get("task_proposed_seconds")
                                        if timeout_info[0] == "task"
                                        else getattr(context.limits, timeout_info[1])
                                    ),
                                }
                                if timeout_info else {}
                            ),
                        },
                    ))
                    return
                raise RuntimeError("Agent produced no final message.")
            legacy_final = not enforced and not durable_output_marker
            if legacy_final and (
                result.execution_id != context.execution_id
                or result.agent_id != context.agent_id
                or result.state != "COMPLETED"
                or result.final_message.role != "assistant"
                or result.final_message.tool_calls
            ):
                raise ValueError("Invalid Agent final result.")
            if (
                advanced_execution
                and result.execution_id != context.execution_id
            ):
                raise AgentPolicyError("STALE_EXECUTION_OUTPUT", 409)
            response = {
                "id": result.execution_id,
                "model": getattr(agent, "model", None) or body.get("model", ""),
                "object": "gateway_response",
                "choices": [{"index": 0, "message": jsonable(result.final_message), "finish_reason": "stop"}],
                "usage": result.usage.model_dump(mode="json"),
                "metadata": {"provider": "agent", "agent_id": agent_id},
            }
            if legacy_final:
                # Final Agent output is already complete. Let the existing
                # Session writer settle it before any public response/terminal.
                await self.event_bus.publish(BaseEvent(
                    event_name="chat.command.persist_legacy_agent_final",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={"response": response, "stream": bool(body.get("config", {}).get("stream"))},
                ))
                return
            if body.get("config", {}).get("stream"):
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.stream.chunk_emitted",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={"chunk": {
                        "id": response["id"],
                        "model": response["model"],
                        "choices": [{
                            "index": 0,
                            "delta": {"content": self._stream_text(result.final_message.content)},
                        }],
                    }, **durable_output_marker},
                ))
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.stream.completed",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload=dict(durable_output_marker),
                ))
            else:
                await self.event_bus.publish(BaseEvent(
                    event_name="provider.chat.responded",
                    session_id=event.session_id,
                    turn_id=event.turn_id,
                    payload={"response": response, **durable_output_marker},
                ))
        except Exception as exc:
            error_code = (
                getattr(exc, "code", None)
                or getattr(exc, "error_code", None)
                or type(exc).__name__
            )
            if advanced_execution and durable_output_marker.get(
                "_server_execution_epoch"
            ) is not None:
                await self._settle_failed_claimed_execution(
                    event, durable_output_marker,
                    failure_code=error_code,
                    status_code=getattr(exc, "status_code", None) or 500,
                )
                return
            failure = {
                # Advanced failures MUST NOT expose raw provider/SQL/Agent
                # exception strings before an execution has been claimed.
                # Keep established LEGACY transport messages unchanged.
                "error": (
                    "Durable Agent request could not be completed."
                    if (advanced_execution or preclaim_advanced_intent) else str(exc)
                ),
                "error_code": (
                    error_code if not (advanced_execution or preclaim_advanced_intent)
                    else (
                        error_code
                        if isinstance(error_code, str)
                        and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", error_code)
                        else "AGENT_PRECLAIM_FAILED"
                    )
                ),
                "failure_domain": (
                    "AGENT" if (advanced_execution or preclaim_advanced_intent)
                    else getattr(exc, "failure_domain", "AGENT")
                ),
                "retryable": (
                    False if (advanced_execution or preclaim_advanced_intent)
                    else bool(getattr(exc, "retryable", False))
                ),
                "status_code": getattr(exc, "status_code", None) or (
                    403 if isinstance(exc, PermissionError)
                    else 400 if isinstance(exc, (ValueError, LookupError))
                    else 500
                ),
            }
            if (advanced_execution or preclaim_advanced_intent) and (
                type(failure["status_code"]) is not int
                or not 400 <= failure["status_code"] <= 599
            ):
                failure["status_code"] = 500
            if isinstance(exc, AgentSelectionError) and not (advanced_execution or preclaim_advanced_intent):
                failure["selection_source"] = exc.source
                failure["selection_field"] = exc.field
            failure.update(server_attempt_failure_fields(event.payload))
            await self.event_bus.publish(BaseEvent(
                event_name="provider.failed",
                session_id=event.session_id,
                turn_id=event.turn_id,
                payload=failure,
            ))

    async def _handle_capability_executed(self, event: BaseEvent):
        """Bước 3: Sau khi Capability/Tool chạy xong -> Gửi kết quả về Context Runtime để build lại Prompt."""
        logger.debug("Handling capability executed, re-triggering context build", session_id=event.session_id)
        
        await self.event_bus.publish(BaseEvent(
            event_name="context.command.build",
            session_id=event.session_id,
            turn_id=event.turn_id,
            payload={"tool_result": event.payload.get("result")}
        ))
