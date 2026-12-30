# src/transport/gateway/api/v1/chat_router.py
import time
import json
import hmac
import uuid
import asyncio
import structlog
from typing import AsyncGenerator, Any

from fastapi import APIRouter, Request, HTTPException, Depends, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from .....domain.schemas import GatewayChatRequest
from .....domain.schemas.agent_execution import AgentExecutionLimits, MAX_AGENT_PROPOSED_TASK_SECONDS
from .....domain.schemas.identity import Identity
from ...authentication.dependency import get_current_identity
from .....domain.schemas.event import BaseEvent
from .....domain.schemas.tool_risk import TOOL_RISK_WARNING_EVENT
from .....runtimes.agent.stream import (
    AGENT_STREAM_EVENT_NAMES,
    AgentStreamEvent,
    project_agent_event,
)
from ...dependencies import get_event_bus, get_config
from .....infrastructure.config.core import ConfigSchema
from .....infrastructure.event_bus.bus import EventBus
from .....application.container import ApplicationContainer
from .....application.messages.idempotency import digest_idempotency_key, fingerprint_client_intent
from .....application.messages.idempotency_v2 import IdempotencyKeyAuthorityUnavailable
from .....application.messages.status import ChatTurnStatusService
from .....application.messages.sql_failure import classify_sql_failure
from .....application.messages.errors import (
    MessageSessionAccessDeniedError, MessageTurnConflictError,
    MessageTurnNotReadyError,
)
from .....infrastructure.storage.repositories.chat_data.turn_receipts import TurnReceiptRepository
from .....application.connection_affinity import (
    ConnectionAffinityError,
    validate_connection_affinity,
)
from ...dependencies import get_container


router = APIRouter(tags=["LLM APIs Transport Layer"])
logger = structlog.get_logger(__name__)


_FAILURE_METADATA_FIELDS = (
    "error_code",
    "failure_domain",
    "retryable",
    "execution_id",
    "provider",
    "timeout_scope",
    "timeout_seconds",
)


_RESPONSE_TIMEOUT_POLL_SECONDS = 1.0


def _gateway_response_timeouts(config: ConfigSchema) -> tuple[float | None, float | None]:
    gateway = getattr(config, "gateway", None)
    if gateway is None:
        return None, None
    return (
        getattr(gateway, "response_idle_timeout_seconds", None),
        getattr(gateway, "response_hard_timeout_seconds", None),
    )


def _response_timeout_payload(
    *,
    error_code: str,
    timeout_scope: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    label = "idle" if timeout_scope == "response_idle" else "hard"
    return {
        "error": f"Gateway response {label} timeout expired.",
        "error_code": error_code,
        "timeout_scope": timeout_scope,
        "timeout_seconds": timeout_seconds,
    }


def _response_timeout_deadline(
    *,
    response_started_at: float,
    last_progress_at: float,
    response_idle_timeout_seconds: float | None,
    response_hard_timeout_seconds: float | None,
) -> tuple[float, str, str, float] | None:
    candidates: list[tuple[float, str, str, float]] = []
    if response_idle_timeout_seconds is not None:
        candidates.append(
            (
                last_progress_at + response_idle_timeout_seconds,
                "RESPONSE_IDLE_TIMEOUT",
                "response_idle",
                response_idle_timeout_seconds,
            )
        )
    if response_hard_timeout_seconds is not None:
        candidates.append(
            (
                response_started_at + response_hard_timeout_seconds,
                "RESPONSE_HARD_TIMEOUT",
                "response_hard",
                response_hard_timeout_seconds,
            )
        )
    return min(candidates, key=lambda item: item[0]) if candidates else None


def _provider_chunk_has_response_progress(chunk: Any) -> bool:
    if chunk is None:
        return False

    def get(value: Any, key: str, default: Any = None) -> Any:
        if isinstance(value, dict):
            return value.get(key, default)
        return getattr(value, key, default)

    for choice in get(chunk, "choices", []) or []:
        if get(choice, "finish_reason") is not None:
            return True
        delta = get(choice, "delta")
        if delta is None:
            continue
        if get(delta, "content"):
            return True
        if get(delta, "reasoning_content"):
            return True
        if get(delta, "tool_calls"):
            return True

    metadata = get(chunk, "metadata")
    return bool(get(metadata, "content_parts")) if metadata is not None else False


def _agent_stream_event_has_response_progress(event: AgentStreamEvent) -> bool:
    if event.channel == "tool":
        return True
    return bool(event.data.get("content") or event.data.get("tool_calls"))


def _consume_background_dispatch_result(future: asyncio.Future) -> None:
    if future.cancelled():
        return
    try:
        error = future.exception()
    except Exception:
        logger.warning(
            "Gateway background request dispatch result could not be read",
            exc_info=True,
        )
        return
    if error is not None:
        logger.warning(
            "Gateway request dispatch failed after response lifecycle ended",
            error=str(error),
            error_type=type(error).__name__,
        )


def _transport_failure_payload(payload: dict[str, Any], *, default_error: str) -> dict[str, Any]:
    result = {"error": payload.get("error", default_error)}
    for field in _FAILURE_METADATA_FIELDS:
        if field in payload:
            result[field] = payload[field]
    return result


def _transport_failure_detail(payload: dict[str, Any]) -> str | dict[str, Any]:
    result = _transport_failure_payload(
        payload,
        default_error="Provider execution failed",
    )
    # Keep the legacy non-streaming detail string when no structured metadata
    # exists. R2.1 only widens the wire shape for classified failures.
    return result["error"] if len(result) == 1 else result


async def parse_and_validate_request(request: Request) -> GatewayChatRequest:
    try:
        raw_body = await request.json()
        return GatewayChatRequest(**raw_body)
    except ValidationError as val_err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Invalid request schema",
                "errors": val_err.errors(
                    include_input=False,
                    include_context=False,
                    include_url=False,
                ),
            },
        )
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed JSON.")


class _DurableReplayResponse(JSONResponse):
    """Reprove cached HTTP results before sending response headers."""
    def __init__(self, *, revalidate, **kwargs):
        super().__init__(**kwargs)
        self._revalidate = revalidate

    async def __call__(self, scope, receive, send):
        try:
            await self._revalidate()
        except HTTPException as exc:
            await JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})(
                scope, receive, send)
            return
        await super().__call__(scope, receive, send)


def _durable_replay_sse(prior, revalidate):
    """Semantic replay via SSE; no Agent/Tool or provider re-execution.

    Original chunk timing cannot be reconstructed from canonical Message.
    Return one complete delta plus DONE for committed output, one pending
    frame WITHOUT DONE, or the same sanitized failure frame as live SSE.
    """
    async def frames():
        try:
            await revalidate()
        except HTTPException as exc:
            yield f"data: {json.dumps(exc.detail)}\n\n"
            return
        if prior.status_code == 200:
            original = prior.body["response"]
            choice = original["choices"][0]
            message = choice["message"]
            chunk = {
                "id": original["id"],
                "object": "chat.completion.chunk",
                "choices": [{
                    "index": choice["index"],
                    "delta": {
                        "role": message["role"],
                        "content": message["content"],
                    },
                    "finish_reason": choice.get("finish_reason", "stop"),
                }],
            }
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        elif prior.status_code == 202:
            yield f"data: {json.dumps(prior.body, ensure_ascii=False)}\n\n"
        else:
            yield (
                "data: "
                + json.dumps(prior.body["detail"], ensure_ascii=False)
                + "\n\n"
            )
        if prior.status_code != 202:
            try:
                await revalidate()
            except HTTPException as exc:
                yield f"data: {json.dumps(exc.detail)}\n\n"
                return
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        frames(), media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache", "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _resolve_server_idempotency_identity(container, *, owner: str, raw_key: str) -> dict:
    """Use one server-pinned resolver for POST and GET; default remains v1."""
    resolver = getattr(container, "chat_key_identity_resolver", None)
    if resolver is None:
        digest = digest_idempotency_key(raw_key)
        return {
            "key_digest": digest,
            "legacy_key_digest": digest,
            "digest_scheme": None,
            "mac_key_id": None,
            "identity_digest": None,
        }
    try:
        resolved = resolver.resolve(
            owner=owner, endpoint="/v1/chat/completions", raw=raw_key,
        )
    except IdempotencyKeyAuthorityUnavailable:
        raise HTTPException(status_code=503, detail={
            "error_code": "IDEMPOTENCY_KEY_AUTHORITY_UNAVAILABLE",
        }) from None
    return {
        "key_digest": resolved.writer_digest,
        "legacy_key_digest": resolved.legacy_v1_digest,
        "digest_scheme": resolved.digest_scheme,
        "mac_key_id": resolved.active_kid,
        "identity_digest": resolved.identity_digest,
    }


async def _require_v2_writer_cutover_authority(container) -> None:
    """Fail closed until a separately reviewed legacy-writer cutover is attested."""
    cutover = getattr(container, "chat_idempotency_v2_writer_cutover_authority", None)
    if cutover is None:
        raise HTTPException(status_code=503, detail={
            "error_code": "IDEMPOTENCY_V2_CUTOVER_HOLD",
        })
    try:
        ready = await cutover.assert_ready()
    except Exception:
        ready = False
    if ready is not True:
        raise HTTPException(status_code=503, detail={
            "error_code": "IDEMPOTENCY_V2_CUTOVER_HOLD",
        })


async def _durable_http_idempotency_preflight(
    request: Request, chat_request: GatewayChatRequest, identity: Identity,
    config: ConfigSchema, container: ApplicationContainer,
):
    """Read-only pre-admission lookup; SQL claim happens after Agent admission."""
    agent = getattr(config, "agent", None)
    selection = getattr(agent, "selection_policy", None)
    if not (
        chat_request.agent_enabled
        and getattr(selection, "mode", None) == "ENFORCED"
        and getattr(agent, "durable_turn_writer_enabled", False) is True
        and getattr(agent, "post_audit_lifecycle_enabled", False) is True
    ):
        return None, None
    # CR-02 has no canonical SQL grant-revocation epoch owner yet. Never
    # disclose an existing turn status before this authority is installed.
    if getattr(container, "chat_grant_epoch_authority", None) is None:
        raise HTTPException(status_code=503, detail={
            "error_code": "CHAT_GRANT_EPOCH_UNAVAILABLE",
        })
    keys = request.headers.getlist("Idempotency-Key")
    if len(keys) != 1:
        raise HTTPException(status_code=428, detail={
            "error_code": "IDEMPOTENCY_KEY_REQUIRED",
        })
    owner = str(identity.user_id or "")
    try:
        key_identity = _resolve_server_idempotency_identity(container, owner=owner, raw_key=keys[0])
        key_hash = key_identity["key_digest"]
        legacy_key_hash = key_identity["legacy_key_digest"]
        intent_hash = fingerprint_client_intent(
            chat_request.model_dump(mode="json", exclude_none=True)
        )
    except ValueError:
        raise HTTPException(status_code=400, detail={
            "error_code": "IDEMPOTENCY_KEY_INVALID",
        }) from None
    owner = str(identity.user_id or "")
    if not owner:
        raise HTTPException(status_code=403, detail={
            "error_code": "AGENT_OWNER_REQUIRED",
        })
    if identity.auth_type != "jwt":
        raise HTTPException(status_code=403, detail={
            "error_code": "AGENT_OWNER_REQUIRED",
        })
    status_service = ChatTurnStatusService(
        container.uow_factory, container.chat_grant_epoch_authority,
    )
    try:
        prior = await status_service.find(
            owner_user_id=owner,
            organization_id=identity.organization_id,
            key_digest=legacy_key_hash,
            identity_digest=key_identity["identity_digest"],
            expected_intent_digest=intent_hash,
        )
    except MessageSessionAccessDeniedError:
        raise HTTPException(status_code=403, detail={
            "error_code": "CHAT_STATUS_NOT_ACCESSIBLE",
        }) from None
    except MessageTurnConflictError:
        raise HTTPException(status_code=409, detail={
            "error_code": "IDEMPOTENCY_KEY_CONFLICT",
        }) from None
    except MessageTurnNotReadyError:
        raise HTTPException(status_code=503, detail={
            "error_code": "CHAT_STATUS_UNAVAILABLE",
        }) from None
    except SQLAlchemyError as exc:
        failure = classify_sql_failure(exc)
        raise HTTPException(
            status_code=failure.status_code,
            detail={"error_code": failure.error_code},
        ) from None
    if prior is not None:
        async def revalidate():
            current = await _read_durable_delivery(
                container, identity,
                {**key_identity, "intent_digest": intent_hash},
            )
            if current != prior:
                raise HTTPException(status_code=403, detail={
                    "error_code": "CURRENT_GRANT_REVOKED",
                })
        if (
            chat_request.config is not None
            and chat_request.config.stream
            and (
                prior.status_code in (200, 202)
                or (
                    prior.body.get("status") == "FAILED"
                    and isinstance(prior.body.get("detail"), dict)
                )
            )
        ):
            return _durable_replay_sse(prior, revalidate), None
        if prior.status_code == 200:
            # The identical object already sent by the committed outbox.
            response_content = prior.body["response"]
        elif (
            prior.status_code >= 400
            and prior.body.get("status")
                in {"FAILED", "IDEMPOTENCY_KEY_EXPIRED", "RESULT_EXPIRED"}
            and isinstance(prior.body.get("detail"), dict)
        ):
            # Match the first request's HTTPException detail envelope while
            # the dedicated /status API retains its owner-scoped metadata.
            response_content = {"detail": prior.body["detail"]}
        else:
            response_content = prior.body
        return _DurableReplayResponse(
            revalidate=revalidate,
            status_code=prior.status_code,
            content=response_content,
            headers=(
                {"Retry-After": "2"}
                if prior.status_code == 202 else {}
            ),
        ), None
    if key_identity["digest_scheme"] == "HMAC_V2":
        await _require_v2_writer_cutover_authority(container)
    return None, {
        **key_identity, "intent_digest": intent_hash,
        "endpoint": "/v1/chat/completions",
        "attempt_id": str(uuid.uuid4()),
    }


async def _read_durable_delivery(container, identity, server_idempotency,
                                 *, expected_delivery=None):
    """Reprove current SQL grant at egress, outside producer callbacks."""
    try:
        current = await ChatTurnStatusService(
            container.uow_factory, container.chat_grant_epoch_authority,
        ).find(
            owner_user_id=identity.user_id,
            organization_id=identity.organization_id,
            key_digest=server_idempotency.get("legacy_key_digest", server_idempotency["key_digest"]),
            identity_digest=server_idempotency.get("identity_digest"),
            expected_intent_digest=server_idempotency["intent_digest"],
            expected_delivery=expected_delivery,
        )
        if current is None:
            raise MessageSessionAccessDeniedError("Current delivery unavailable.")
        return current
    except (MessageSessionAccessDeniedError, MessageTurnConflictError):
        raise HTTPException(status_code=403, detail={
            "error_code": "CURRENT_GRANT_REVOKED",
        }) from None
    except (MessageTurnNotReadyError, SQLAlchemyError, AttributeError, KeyError):
        raise HTTPException(status_code=503, detail={
            "error_code": "CHAT_STATUS_UNAVAILABLE",
        }) from None


async def _require_durable_delivery(container, identity, server_idempotency,
                                    session_id, turn_id, execution_id, execution_epoch,
                                    *, terminal=False, outcome=None):
    current = await _read_durable_delivery(
        container, identity, server_idempotency,
        expected_delivery=(session_id, turn_id, execution_id, execution_epoch),
    )
    if outcome == "pending":
        valid = current.status_code == 202 and current.body.get("status") == "WAITING_FOR_CONNECTION"
    elif outcome == "failure":
        valid = current.body.get("status") == "FAILED" and current.status_code >= 400
    else:
        valid = current.status_code in ((200,) if terminal else (200, 202))
    if not valid:
        raise HTTPException(status_code=403, detail={"error_code": "CURRENT_GRANT_REVOKED"})
    return current


async def _require_duplicate_pending(container, identity, server_idempotency, payload):
    """A losing attempt owns no execution, only an authorized canonical pointer."""
    current = await _read_durable_delivery(container, identity, server_idempotency)
    if (payload.get("status") != "PENDING_OR_COMMITTED"
            or (payload.get("session_id"), payload.get("turn_id")) != (
                current.body.get("session_id"), current.body.get("turn_id"))
            or current.status_code == 410):
        raise HTTPException(status_code=403, detail={"error_code": "CURRENT_GRANT_REVOKED"})


@router.post("/v1/chat/completions")
async def chat_completions_proxy(
    request: Request, 
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config),
    container: ApplicationContainer = Depends(get_container),
):
    start_time = time.perf_counter()
    chat_request = await parse_and_validate_request(request)
    cached, server_idempotency = await _durable_http_idempotency_preflight(
        request, chat_request, identity, config, container,
    )
    if cached is not None:
        return cached
    durable_http = server_idempotency is not None
    accepted_attempt_id = (
        server_idempotency["attempt_id"] if durable_http else None
    )
    accepted_execution_epoch: int | None = None
    accepted_execution_id: str | None = None

    async def _on_execution_claimed(evt: BaseEvent):
        nonlocal accepted_execution_epoch, accepted_execution_id
        if not (
            durable_http and evt.session_id == session_id
            and evt.turn_id == turn_id
            and evt.payload.get("attempt_id") == accepted_attempt_id
        ):
            return
        epoch = evt.payload.get("execution_epoch")
        execution_id = evt.payload.get("execution_id")
        if (
            not isinstance(epoch, int) or isinstance(epoch, bool)
            or epoch < 1 or not isinstance(execution_id, str) or not execution_id
        ):
            return
        if accepted_execution_epoch is None or epoch > accepted_execution_epoch:
            accepted_execution_epoch = epoch
            accepted_execution_id = execution_id

    def _matches_raw_failure(evt: BaseEvent) -> bool:
        if evt.session_id != session_id or evt.turn_id != turn_id:
            return False
        if not durable_http:
            return True
        # Before the SQL execution claim, admission/storage failure may be
        # returned by provider.failed only with the exact server attempt.
        # After claim, raw provider failure is not an authoritative terminal:
        # ONLY committed chat.output.failed may settle the HTTP/SSE attempt.
        return (
            accepted_execution_epoch is None
            and evt.payload.get("_server_attempt_id") == accepted_attempt_id
        )

    def _matches_pending(evt: BaseEvent) -> bool:
        if evt.session_id != session_id or evt.turn_id != turn_id:
            return False
        if not durable_http:
            return True
        if evt.payload.get("attempt_id") != accepted_attempt_id:
            return False
        # Unclaimed duplicate request returns 202 for its own attempt.
        if accepted_execution_epoch is None:
            return evt.payload.get("execution_epoch") is None
        return (
            evt.payload.get("execution_epoch") == accepted_execution_epoch
            and evt.payload.get("execution_id") == accepted_execution_id
        )

    def _matches_advanced_terminal(evt: BaseEvent) -> bool:
        return (
            durable_http and accepted_execution_epoch is not None
            and evt.session_id == session_id and evt.turn_id == turn_id
            and evt.payload.get("attempt_id") == accepted_attempt_id
            and evt.payload.get("execution_epoch") == accepted_execution_epoch
            and evt.payload.get("execution_id") == accepted_execution_id
        )
    def _matches_direct_terminal(evt: BaseEvent) -> bool:
        # Correlate one HTTP turn, not merely a shared Session.
        return (
            requires_direct_commit
            and evt.session_id == session_id and evt.turn_id == turn_id
        )

    connection_snapshot = None
    if chat_request.connection_id:
        try:
            connection_snapshot = validate_connection_affinity(
                container.connection_runtime.registry,
                chat_request.connection_id,
                identity.user_id or "",
            )
        except ConnectionAffinityError as error:
            raise HTTPException(
                status_code=error.status_code,
                detail={"code": error.code, "message": error.message},
            ) from error
    if connection_snapshot is not None:
        chat_request.metadata.routing["client_id"] = (
            connection_snapshot.metadata.get("client_id")
        )
    session_id = (
        chat_request.session_id
        if hasattr(chat_request, "session_id") and chat_request.session_id
        else str(uuid.uuid4())
    )
    turn_id = f"turn_{uuid.uuid4().hex}"
    is_stream = bool(chat_request.config and chat_request.config.stream)
    # DIRECT does not use the ENFORCED Agent receipt/outbox. Its transport
    # terminal is nevertheless owned by SessionRuntime after Message commit.
    requires_direct_commit = not chat_request.agent_enabled and not durable_http
    agent_activity_stream = bool(
        is_stream
        and chat_request.agent_enabled
        and chat_request.config.agent_activity_stream
        and not durable_http
    )
    request_payload = chat_request.model_dump(exclude_none=True)
    request_payload["_chat_execution_mode"] = chat_request.execution_mode.value
    identity_data = identity.model_dump() if hasattr(identity, "model_dump") else str(identity)
    observe_tool_risk = (
        getattr(container, "personal_agent_durability", False) is True and not durable_http
    )

    def risk_warning_for_turn(evt: BaseEvent):
        if (
            evt.session_id == session_id
            and evt.turn_id == turn_id
            and evt.payload.get("owner_user_id") == identity.user_id
        ):
            return evt.payload.get("warning")
        return None

    # ------------------------------------------------------------------
    # 1. STREAMING RESPONSE VIA SSE BRIDGE
    # ------------------------------------------------------------------
    if is_stream:
        async def event_stream_bridge() -> AsyncGenerator[str, None]:
            queue: asyncio.Queue = asyncio.Queue()
            (
                response_idle_timeout_seconds,
                response_hard_timeout_seconds,
            ) = _gateway_response_timeouts(config)
            response_started_at = time.monotonic()
            last_progress_at = response_started_at

            async def _on_chunk(evt: BaseEvent):
                if evt.session_id == session_id and evt.turn_id == turn_id:
                    if durable_http and not (
                        accepted_execution_epoch is not None
                        and evt.payload.get("_server_attempt_id")
                            == accepted_attempt_id
                        and evt.payload.get("_server_execution_epoch")
                            == accepted_execution_epoch
                        and evt.payload.get("_server_execution_id")
                            == accepted_execution_id
                    ):
                        return
                    chunk = evt.payload.get("chunk")
                    sse = evt.payload.get("sse")
                    if requires_direct_commit and isinstance(chunk, dict):
                        # A client may have omitted session_id on initial DIRECT request.
                        chunk = {**chunk, "session_id": session_id, "turn_id": turn_id}
                        sse = None
                    if not sse:
                        sse = f"data: {json.dumps(chunk)}\n\n" if chunk else None
                    if sse:
                        arrived_at = time.monotonic()
                        await queue.put(
                            (
                                "frame",
                                sse,
                                _provider_chunk_has_response_progress(chunk),
                                arrived_at,
                                *((accepted_execution_id, accepted_execution_epoch) if durable_http else ()),
                            )
                        )

            async def _on_complete(evt: BaseEvent):
                if durable_http or requires_direct_commit:
                    # Raw Provider completion is not a committed Assistant output.
                    return
                if evt.session_id == session_id and evt.turn_id == turn_id:
                    await queue.put(("done", None, False, time.monotonic()))

            async def _on_fail(evt: BaseEvent):
                if _matches_raw_failure(evt):
                    await queue.put(
                        (
                            "error",
                            _transport_failure_payload(
                                evt.payload,
                                default_error="Unknown stream error",
                            ),
                            False,
                            time.monotonic(),
                        )
                    )

            async def _on_committed(evt: BaseEvent):
                if _matches_advanced_terminal(evt) or _matches_direct_terminal(evt):
                    await queue.put(("done", None, False, time.monotonic(),
                        *((evt.payload["execution_id"], evt.payload["execution_epoch"]) if durable_http else ())))

            async def _on_durable_failed(evt: BaseEvent):
                if _matches_advanced_terminal(evt) or _matches_direct_terminal(evt):
                    await queue.put((
                        "durable_error" if durable_http else "error",
                        _transport_failure_payload(
                            evt.payload, default_error="Durable output failed"
                        ),
                        False, time.monotonic(),
                        *((evt.payload["execution_id"], evt.payload["execution_epoch"]) if durable_http else ()),
                    ))

            async def _on_pending(evt: BaseEvent):
                if _matches_pending(evt):
                    await queue.put((
                        "pending", evt.payload, False, time.monotonic(),
                        *((evt.payload["execution_id"], evt.payload["execution_epoch"])
                          if durable_http and accepted_execution_epoch is not None else ()),
                    ))

            async def _on_agent_event(evt: BaseEvent):
                if evt.session_id != session_id or evt.turn_id != turn_id:
                    return
                arrived_at = time.monotonic()
                projected = project_agent_event(evt)
                await queue.put(
                    (
                        "frame",
                        f"data: {projected.model_dump_json(exclude_none=True)}\n\n",
                        _agent_stream_event_has_response_progress(projected),
                        arrived_at,
                    )
                )

            async def _on_tool_risk(evt: BaseEvent):
                warning = risk_warning_for_turn(evt)
                if warning is not None:
                    await queue.put((
                        "frame", f"data: {json.dumps(warning)}\n\n", False, time.monotonic(),
                    ))

            yield ": ping\n\n"
            last_heartbeat = time.monotonic()

            try:
                event_bus.subscribe("provider.stream.chunk_emitted", _on_chunk)
                event_bus.subscribe("provider.stream.completed", _on_complete)
                event_bus.subscribe("provider.failed", _on_fail)
                event_bus.subscribe("chat.request.pending", _on_pending)
                if observe_tool_risk:
                    event_bus.subscribe(TOOL_RISK_WARNING_EVENT, _on_tool_risk)
                if durable_http:
                    event_bus.subscribe("chat.execution.claimed", _on_execution_claimed)
                if durable_http or requires_direct_commit:
                    event_bus.subscribe("chat.output.committed", _on_committed)
                    event_bus.subscribe("chat.output.failed", _on_durable_failed)
                if agent_activity_stream:
                    for event_name in AGENT_STREAM_EVENT_NAMES:
                        event_bus.subscribe(event_name, _on_agent_event)

                event_bus.publish(
                    BaseEvent(
                        event_name="transport.event.request_received",
                        session_id=session_id,
                        turn_id=turn_id,
                        payload={
                            "request_body": request_payload,
                            "identity": identity_data,
                            "turn_id": turn_id,
                            **(
                                {"_server_idempotency": server_idempotency}
                                if server_idempotency is not None else {}
                            ),
                        },
                    )
                )

                while True:
                    if await request.is_disconnected():
                        duration = round(time.perf_counter() - start_time, 4)
                        logger.warning(
                            "Client disconnected from SSE stream",
                            session_id=session_id,
                            duration_seconds=duration,
                        )
                        break

                    queued_item = None
                    try:
                        queued_item = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass

                    if queued_item is None:
                        now = time.monotonic()
                        deadline = _response_timeout_deadline(
                            response_started_at=response_started_at,
                            last_progress_at=last_progress_at,
                            response_idle_timeout_seconds=response_idle_timeout_seconds,
                            response_hard_timeout_seconds=response_hard_timeout_seconds,
                        )
                        wait_timeout = _RESPONSE_TIMEOUT_POLL_SECONDS
                        if deadline is not None:
                            wait_timeout = min(
                                wait_timeout,
                                max(0.0, deadline[0] - now),
                            )

                        if wait_timeout > 0:
                            try:
                                queued_item = await asyncio.wait_for(
                                    queue.get(),
                                    timeout=wait_timeout,
                                )
                            except asyncio.TimeoutError:
                                pass

                        if queued_item is None:
                            try:
                                queued_item = queue.get_nowait()
                            except asyncio.QueueEmpty:
                                pass

                    if queued_item is None:
                        now = time.monotonic()
                        deadline = _response_timeout_deadline(
                            response_started_at=response_started_at,
                            last_progress_at=last_progress_at,
                            response_idle_timeout_seconds=response_idle_timeout_seconds,
                            response_hard_timeout_seconds=response_hard_timeout_seconds,
                        )
                        if deadline is not None and deadline[0] <= now:
                            _, error_code, timeout_scope, timeout_seconds = deadline
                            payload = _response_timeout_payload(
                                error_code=error_code,
                                timeout_scope=timeout_scope,
                                timeout_seconds=timeout_seconds,
                            )
                            logger.warning(
                                "Gateway streaming response timeout expired",
                                session_id=session_id,
                                error_code=error_code,
                                timeout_scope=timeout_scope,
                                timeout_seconds=timeout_seconds,
                            )
                            yield f"data: {json.dumps(payload)}\n\n"
                            yield "data: [DONE]\n\n"
                            break
                        if now - last_heartbeat >= 15:
                            yield ": ping\n\n"
                            last_heartbeat = now
                        continue

                    item_kind, item, meaningful_progress, item_arrived_at, *delivery = queued_item
                    deadline = _response_timeout_deadline(
                        response_started_at=response_started_at,
                        last_progress_at=last_progress_at,
                        response_idle_timeout_seconds=response_idle_timeout_seconds,
                        response_hard_timeout_seconds=response_hard_timeout_seconds,
                    )
                    if deadline is not None and item_arrived_at > deadline[0]:
                        _, error_code, timeout_scope, timeout_seconds = deadline
                        payload = _response_timeout_payload(
                            error_code=error_code,
                            timeout_scope=timeout_scope,
                            timeout_seconds=timeout_seconds,
                        )
                        logger.warning(
                            "Gateway streaming response timeout expired before queued item",
                            session_id=session_id,
                            error_code=error_code,
                            timeout_scope=timeout_scope,
                            timeout_seconds=timeout_seconds,
                            item_kind=item_kind,
                            item_arrived_at=item_arrived_at,
                        )
                        yield f"data: {json.dumps(payload)}\n\n"
                        yield "data: [DONE]\n\n"
                        break

                    if durable_http and (item_kind in {"frame", "done", "durable_error"}
                                         or (item_kind == "pending" and delivery)):
                        if tuple(delivery) != (accepted_execution_id, accepted_execution_epoch):
                            # A newer claim may arrive after the older frame was queued.
                            continue
                        try:
                            current = await _require_durable_delivery(
                                container, identity, server_idempotency,
                                session_id, turn_id, *delivery,
                                terminal=item_kind == "done",
                                **({"outcome": "pending" if item_kind == "pending" else "failure"}
                                   if item_kind in {"pending", "durable_error"} else {}),
                            )
                        except HTTPException as exc:
                            yield f"data: {json.dumps(exc.detail)}\n\n"
                            break
                        if tuple(delivery) != (accepted_execution_id, accepted_execution_epoch):
                            continue

                    if durable_http and item_kind == "pending" and not delivery:
                        if accepted_execution_epoch is not None:
                            continue
                        try:
                            await _require_duplicate_pending(container, identity, server_idempotency, item)
                        except HTTPException as exc:
                            yield f"data: {json.dumps(exc.detail)}\n\n"
                            break
                        if accepted_execution_epoch is not None:
                            continue
                    if item_kind == "durable_error":
                        item = current.body["detail"]
                    if item_kind == "pending":
                        # Status is not a committed completion. Do not emit a
                        # successful SSE [DONE] for the losing attempt.
                        yield f"data: {json.dumps(item)}\n\n"
                        break
                    if item_kind == "done":
                        duration = round(time.perf_counter() - start_time, 4)
                        logger.info(
                            "Chat completion stream finished successfully",
                            session_id=session_id,
                            duration_seconds=duration,
                        )
                        yield "data: [DONE]\n\n"
                        break
                    if item_kind in {"error", "durable_error"}:
                        duration = round(time.perf_counter() - start_time, 4)
                        logger.error(
                            "Chat completion stream failed",
                            session_id=session_id,
                            error=item.get("error"),
                            duration_seconds=duration,
                        )
                        yield f"data: {json.dumps(item)}\n\n"
                        yield "data: [DONE]\n\n"
                        break

                    now = time.monotonic()
                    last_heartbeat = now
                    if meaningful_progress:
                        last_progress_at = item_arrived_at
                    yield item

            finally:
                event_bus.unsubscribe("provider.stream.chunk_emitted", _on_chunk)
                event_bus.unsubscribe("provider.stream.completed", _on_complete)
                event_bus.unsubscribe("provider.failed", _on_fail)
                event_bus.unsubscribe("chat.request.pending", _on_pending)
                if observe_tool_risk:
                    event_bus.unsubscribe(TOOL_RISK_WARNING_EVENT, _on_tool_risk)
                if durable_http:
                    event_bus.unsubscribe("chat.execution.claimed", _on_execution_claimed)
                if durable_http or requires_direct_commit:
                    event_bus.unsubscribe("chat.output.committed", _on_committed)
                    event_bus.unsubscribe("chat.output.failed", _on_durable_failed)
                if agent_activity_stream:
                    for event_name in AGENT_STREAM_EVENT_NAMES:
                        event_bus.unsubscribe(event_name, _on_agent_event)

        return StreamingResponse(
            event_stream_bridge(), 
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            }
        )

    # ------------------------------------------------------------------
    # 2. NON-STREAMING RESPONSE VIA FUTURE WAIT
    # ------------------------------------------------------------------
    else:
        tool_risk_warnings = []

        async def _collect_tool_risk(evt: BaseEvent):
            warning = risk_warning_for_turn(evt)
            if warning is not None and len(tool_risk_warnings) < 64:
                tool_risk_warnings.append(warning)

        loop = asyncio.get_running_loop()
        future = loop.create_future()

        async def _on_response(evt: BaseEvent):
            if durable_http or requires_direct_commit:
                return
            if evt.session_id == session_id and evt.turn_id == turn_id and not future.done():
                future.set_result(evt.payload)

        async def _on_pending_response(evt: BaseEvent):
            if _matches_pending(evt) and not future.done():
                future.set_result({
                    "_http_status": 202,
                    "response": evt.payload,
                })

        async def _on_committed_response(evt: BaseEvent):
            if (_matches_advanced_terminal(evt) or _matches_direct_terminal(evt)) and not future.done():
                future.set_result(evt.payload)

        async def _on_durable_failure_response(evt: BaseEvent):
            if (_matches_advanced_terminal(evt) or _matches_direct_terminal(evt)) and not future.done():
                if durable_http:
                    future.set_result({"_http_status": 503, "_durable_failure": True,
                                       "response": evt.payload})
                else:
                    future.set_exception(HTTPException(
                        status_code=evt.payload.get("status_code", 503),
                        detail=_transport_failure_detail(evt.payload),
                    ))

        async def _on_failure(evt: BaseEvent):
            if _matches_raw_failure(evt) and not future.done():
                future.set_exception(
                    HTTPException(
                        status_code=evt.payload.get("status_code", 500),
                        detail=_transport_failure_detail(evt.payload),
                    )
                )

        event_bus.subscribe("provider.chat.responded", _on_response)
        event_bus.subscribe("provider.failed", _on_failure)
        event_bus.subscribe("chat.request.pending", _on_pending_response)
        if observe_tool_risk:
            event_bus.subscribe(TOOL_RISK_WARNING_EVENT, _collect_tool_risk)
        if durable_http:
            event_bus.subscribe("chat.execution.claimed", _on_execution_claimed)
        if durable_http or requires_direct_commit:
            event_bus.subscribe("chat.output.committed", _on_committed_response)
            event_bus.subscribe("chat.output.failed", _on_durable_failure_response)

        legacy_timeout_val = config.provider.timeout or 60
        if chat_request.agent_enabled:
            limits = chat_request.agent_limits or AgentExecutionLimits()
            task_cap = (
                limits.task_timeout_seconds
                or (limits.timeout_seconds if chat_request.agent_limits else MAX_AGENT_PROPOSED_TASK_SECONDS)
            )
            legacy_timeout_val = max(legacy_timeout_val, task_cap + 5)

        (
            response_idle_timeout_seconds,
            response_hard_timeout_seconds,
        ) = _gateway_response_timeouts(config)
        canonical_response_timeout_enabled = (
            response_idle_timeout_seconds is not None
            or response_hard_timeout_seconds is not None
        )
        timeout_candidates = []
        if response_idle_timeout_seconds is not None:
            timeout_candidates.append(
                (
                    response_idle_timeout_seconds,
                    "RESPONSE_IDLE_TIMEOUT",
                    "response_idle",
                )
            )
        if response_hard_timeout_seconds is not None:
            timeout_candidates.append(
                (
                    response_hard_timeout_seconds,
                    "RESPONSE_HARD_TIMEOUT",
                    "response_hard",
                )
            )
        if not timeout_candidates:
            timeout_candidates.append(
                (
                    legacy_timeout_val,
                    "GATEWAY_RESPONSE_TIMEOUT",
                    "response_wait",
                )
            )
        timeout_val, timeout_error_code, timeout_scope = min(
            timeout_candidates,
            key=lambda item: item[0],
        )

        request_event = BaseEvent(
            event_name="transport.event.request_received",
            session_id=session_id,
            turn_id=turn_id,
            payload={
                "request_body": request_payload,
                "identity": identity_data,
                "turn_id": turn_id,
                **(
                    {"_server_idempotency": server_idempotency}
                    if server_idempotency is not None else {}
                ),
            },
        )

        try:
            if canonical_response_timeout_enabled:
                async def _dispatch_and_wait_for_response() -> dict[str, Any]:
                    dispatch_future = asyncio.ensure_future(
                        event_bus.publish(request_event)
                    )
                    try:
                        while True:
                            done, _ = await asyncio.wait(
                                {dispatch_future, future},
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                            if future in done:
                                response_error = (
                                    None
                                    if future.cancelled()
                                    else future.exception()
                                )
                                if response_error is not None:
                                    return future.result()
                                await dispatch_future
                                return future.result()
                            dispatch_future.result()
                            return await future
                    finally:
                        if not dispatch_future.done():
                            dispatch_future.add_done_callback(
                                _consume_background_dispatch_result
                            )

                response_payload = await asyncio.wait_for(
                    _dispatch_and_wait_for_response(),
                    timeout=timeout_val,
                )
            else:
                # Compatibility path: preserve the pre-UBQ-5D sequencing when
                # canonical response timeout settings are not configured.
                await event_bus.publish(request_event)
                response_payload = await asyncio.wait_for(
                    future,
                    timeout=timeout_val,
                )

            duration = round(time.perf_counter() - start_time, 4)

            response_body = response_payload.get("response", response_payload)
            http_status = int(response_payload.get("_http_status", 200))
            if durable_http and (http_status == 200 or accepted_execution_epoch is not None):
                failure = response_payload.get("_durable_failure") is True
                witness_payload = response_payload if http_status == 200 else response_body
                witness = (witness_payload.get("execution_id"), witness_payload.get("execution_epoch"))
                if witness != (accepted_execution_id, accepted_execution_epoch) or witness[0] is None:
                    raise HTTPException(status_code=403, detail={"error_code": "CURRENT_GRANT_REVOKED"})
                current = await _require_durable_delivery(
                    container, identity, server_idempotency, session_id, turn_id, *witness,
                    terminal=http_status == 200,
                    **({"outcome": "failure" if failure else "pending"} if http_status != 200 else {}),
                )
                if witness != (accepted_execution_id, accepted_execution_epoch):
                    raise HTTPException(status_code=403, detail={"error_code": "CURRENT_GRANT_REVOKED"})
                if failure:
                    raise HTTPException(status_code=current.status_code, detail=current.body["detail"])
                if http_status == 200:
                    return current.body["response"]
            if durable_http and http_status == 202 and accepted_execution_epoch is None:
                await _require_duplicate_pending(container, identity, server_idempotency, response_body)
                if accepted_execution_epoch is not None:
                    raise HTTPException(status_code=403, detail={"error_code": "CURRENT_GRANT_REVOKED"})
            if http_status != 200:
                return JSONResponse(
                    status_code=http_status, content=response_body,
                    headers={"Retry-After": "2"} if http_status == 202 else {},
                )
            if tool_risk_warnings and isinstance(response_body, dict):
                response_body = {**response_body, "tool_risk_warnings": tool_risk_warnings}
            if requires_direct_commit and isinstance(response_body, dict):
                # Additive DIRECT wire field: lets an API client find the
                # newly created canonical Session even if it supplied no ID.
                return {**response_body, "session_id": session_id}
            return response_body

        except asyncio.TimeoutError:
            duration = round(time.perf_counter() - start_time, 4)
            logger.error(
                "Gateway response wait timed out",
                session_id=session_id,
                error_code=timeout_error_code,
                timeout_scope=timeout_scope,
                duration_seconds=duration,
            )
            if timeout_error_code == "GATEWAY_RESPONSE_TIMEOUT":
                detail = {
                    "error": "Gateway response wait timed out.",
                    "error_code": timeout_error_code,
                    "timeout_scope": timeout_scope,
                    "timeout_seconds": timeout_val,
                }
            else:
                detail = _response_timeout_payload(
                    error_code=timeout_error_code,
                    timeout_scope=timeout_scope,
                    timeout_seconds=timeout_val,
                )
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=detail,
            )
        except HTTPException as exc:
            duration = round(time.perf_counter() - start_time, 4)
            logger.error(
                "Chat completion execution failed with HTTP exception",
                session_id=session_id,
                status_code=exc.status_code,
                detail=exc.detail,
                duration_seconds=duration,
            )
            raise
        finally:
            if canonical_response_timeout_enabled and not future.done():
                future.cancel()
            event_bus.unsubscribe("provider.chat.responded", _on_response)
            event_bus.unsubscribe("provider.failed", _on_failure)
            event_bus.unsubscribe("chat.request.pending", _on_pending_response)
            if observe_tool_risk:
                event_bus.unsubscribe(TOOL_RISK_WARNING_EVENT, _collect_tool_risk)
            if durable_http:
                event_bus.unsubscribe("chat.execution.claimed", _on_execution_claimed)
            if durable_http or requires_direct_commit:
                event_bus.unsubscribe("chat.output.committed", _on_committed_response)
                event_bus.unsubscribe("chat.output.failed", _on_durable_failure_response)


@router.get("/v1/chat/completions/status")
async def durable_chat_turn_status(
    request: Request,
    identity: Identity = Depends(get_current_identity),
    config: ConfigSchema = Depends(get_config),
    container: ApplicationContainer = Depends(get_container),
):
    """Read committed result/pending status by header; never execute an Agent.

    The key is a header, not a URL query parameter (which may be logged).
    This resource is off unless the owner enabled post-audit lifecycle and
    canonical PostgreSQL grant-epoch authorization is wired.
    """
    settings = getattr(config, "agent", None)
    policy = getattr(settings, "selection_policy", None)
    if not (
        getattr(policy, "mode", None) == "ENFORCED"
        and getattr(settings, "durable_turn_writer_enabled", False) is True
        and getattr(settings, "post_audit_lifecycle_enabled", False) is True
        and getattr(container, "chat_grant_epoch_authority", None) is not None
    ):
        raise HTTPException(status_code=503, detail={
            "error_code": "CHAT_STATUS_UNAVAILABLE",
        })
    if identity.auth_type != "jwt" or not identity.user_id:
        raise HTTPException(status_code=403, detail={
            "error_code": "CHAT_STATUS_NOT_ACCESSIBLE",
        })
    keys = request.headers.getlist("Idempotency-Key")
    if len(keys) != 1:
        raise HTTPException(status_code=428, detail={
            "error_code": "IDEMPOTENCY_KEY_REQUIRED",
        })
    try:
        key_identity = _resolve_server_idempotency_identity(container, owner=str(identity.user_id), raw_key=keys[0])
        status_result = await ChatTurnStatusService(
            container.uow_factory, container.chat_grant_epoch_authority,
        ).find(
            owner_user_id=identity.user_id,
            organization_id=identity.organization_id,
            key_digest=key_identity["legacy_key_digest"],
            identity_digest=key_identity["identity_digest"],
        )
    except ValueError:
        raise HTTPException(status_code=400, detail={
            "error_code": "IDEMPOTENCY_KEY_INVALID",
        }) from None
    except MessageSessionAccessDeniedError:
        raise HTTPException(status_code=403, detail={
            "error_code": "CHAT_STATUS_NOT_ACCESSIBLE",
        }) from None
    except MessageTurnConflictError:
        raise HTTPException(status_code=409, detail={
            "error_code": "IDEMPOTENCY_KEY_CONFLICT",
        }) from None
    except MessageTurnNotReadyError:
        raise HTTPException(status_code=503, detail={
            "error_code": "CHAT_STATUS_UNAVAILABLE",
        }) from None
    except SQLAlchemyError as exc:
        failure = classify_sql_failure(exc)
        raise HTTPException(
            status_code=failure.status_code,
            detail={"error_code": failure.error_code},
        ) from None
    if status_result is None:
        raise HTTPException(status_code=404, detail={
            "error_code": "CHAT_TURN_NOT_FOUND",
        })
    return JSONResponse(
        status_code=status_result.status_code,
        content=status_result.body,
        headers=(
            {"Retry-After": "2"}
            if status_result.status_code == 202 else {}
        ),
    )
