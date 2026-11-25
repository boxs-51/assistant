from pydantic import BaseModel, Field, StrictInt, StrictStr, model_validator
from typing import Literal
from .....context.compaction import ContextWindowExceeded, ContextLimitsUnavailable
from fastapi import APIRouter, Depends, HTTPException, Response, status
from datetime import datetime, timezone
import uuid
from .....application.container import ApplicationContainer
from .....context.memory import MemoryRecord
from .....context.source_identity import ContextSourceKind, ContextSourceRef
from .....domain.schemas.capability import SessionMessageEditRequest, SessionRegenerateRequest
from .....domain.schemas.identity import Identity
from .....domain.schemas.message import (
    contains_canonical_asset_content,
    decode_persisted_message_content,
)
from .....domain.schemas.event import BaseEvent
from .....infrastructure.storage.repositories.chat_data.sessions import (
    SessionAssetReferenceRetentionError,
)
from ...authentication.dependency import get_current_identity
from ...dependencies import get_container

router = APIRouter(prefix="/v1/sessions", tags=["Sessions"])

class SessionSummaryRequest(BaseModel):
    model: str | None = Field(default=None, max_length=200)

async def _owned_session(container, session_id, identity, *, after_sequence=None, limit=100):
    async with container.uow_factory() as uow:
        session = await uow.sessions.get_by_id(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found.")
        if session.user_id != identity.user_id:
            raise HTTPException(status_code=403, detail="Session access denied.")
        if after_sequence is None and limit == 100:
            messages = await uow.sessions.get_messages_by_session_id(session_id)
        else:
            messages = await uow.sessions.get_messages_by_session_id(
                session_id, limit=limit, after_sequence=after_sequence,
            )
        return session, messages

def _message(item):
    return {
        "id": item.id,
        "role": item.role,
        "content": item.content,
        "turn_id": item.turn_id,
        "sequence": item.sequence,
        "created_at": item.created_at,
        "completed_at": item.completed_at,
    }


def _plain_text_edit_value(value):
    if isinstance(value, str):
        return True, value
    if (
        isinstance(value, dict)
        and value.get("type") == "text"
        and isinstance(value.get("data"), str)
    ):
        return True, value["data"]
    return False, None


@router.get("")
async def list_sessions(identity: Identity = Depends(get_current_identity), container: ApplicationContainer = Depends(get_container)):
    async with container.uow_factory() as uow:
        sessions = await uow.sessions.list_by_user_id(identity.user_id)
        return [{"session_id": item.id, "title": item.title, "status": item.status, "created_at": item.created_at, "updated_at": item.updated_at} for item in sessions]

@router.get("/{session_id}")
async def get_session(session_id: str, identity: Identity = Depends(get_current_identity), container: ApplicationContainer = Depends(get_container)):
    session, messages = await _owned_session(container, session_id, identity)
    return {"session_id": session.id, "user_id": session.user_id, "organization_id": session.organization_id, "status": session.status, "title": session.title, "created_at": session.created_at, "updated_at": session.updated_at, "messages": [_message(item) for item in messages]}

@router.get("/{session_id}/messages")
async def list_session_messages(
    session_id: str,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
    after_sequence: int | None = None,
    limit: int = 100,
):
    # Retain Owner-first authorization; cursor is an exclusive SQL sequence.
    if (after_sequence is not None and
            (type(after_sequence) is not int or after_sequence < 0)):
        raise HTTPException(status_code=422, detail="Invalid history cursor.")
    if type(limit) is not int or not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="Invalid history limit.")
    _, messages = await _owned_session(
        container, session_id, identity, after_sequence=after_sequence, limit=limit,
    )
    return [_message(item) for item in messages]


@router.get("/{session_id}/summary")
async def read_session_summary(
    session_id: str,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
):
    engine = getattr(getattr(container, "context_runtime", None), "context_engine", None)
    if engine is None:
        raise HTTPException(status_code=503, detail="Summary service unavailable.")
    try:
        return await engine.read_session_summary(session_id, identity)
    except PermissionError:
        raise HTTPException(status_code=404, detail="Session not found.") from None


@router.post("/{session_id}/summary")
async def summarize_owned_session(
    session_id: str,
    body: SessionSummaryRequest,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
):
    """Owner-authorized, explicit on-demand summary. No implicit Memory promotion."""
    engine = getattr(getattr(container, "context_runtime", None), "context_engine", None)
    provider = getattr(getattr(container, "provider_runtime", None), "chat_handler", None)
    if engine is None or provider is None:
        raise HTTPException(status_code=503, detail="Summary service unavailable.")
    requested_model = body.model or container.config.provider.summary_model
    try:
        result = await engine.summarize_session(
            session_id, provider, container.http_client,
            identity=identity, model=requested_model,
        )
    except PermissionError:
        raise HTTPException(status_code=404, detail="Session not found.") from None
    except (ContextWindowExceeded, ContextLimitsUnavailable):
        raise HTTPException(status_code=413, detail="Summary exceeds model context.") from None
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid summary source or model.") from None
    except RuntimeError:
        raise HTTPException(status_code=409, detail="Session changed during summary.") from None
    return result if result is not None else {"status": "NO_MESSAGES"}




def _require_personal_memory_identity(container, identity):
    if getattr(container, "personal_agent_durability", False) is not True:
        raise HTTPException(status_code=503, detail="Personal Memory service unavailable.")
    if identity.auth_type != "jwt" or not identity.user_id:
        raise HTTPException(status_code=404, detail="Memory not found.")


async def _read_personal_memory(container, identity, session_id, *, limit, memory_id=None, after_id=None):
    _require_personal_memory_identity(container, identity)
    from .....infrastructure.storage.services.personal_memory_read import read_session_memory
    try:
        async with container.uow_factory() as uow:
            return await read_session_memory(uow.session, owner_user_id=identity.user_id,
                session_id=session_id, limit=limit, memory_id=memory_id, after_id=after_id)
    except PermissionError:
        raise HTTPException(status_code=404, detail="Memory not found.") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Memory readback unavailable.") from None


@router.get("/{session_id}/memory")
async def list_owned_session_memory(
    session_id: str,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
    limit: int = 20,
    after_id: str | None = None,
):
    if type(limit) is not int or not 1 <= limit <= 50:
        raise HTTPException(status_code=422, detail="Invalid Memory limit.")
    if after_id is not None and (len(after_id) != 64 or any(c not in "0123456789abcdef" for c in after_id)):
        raise HTTPException(status_code=422, detail="Invalid Memory cursor.")
    return await _read_personal_memory(container, identity, session_id, limit=limit, after_id=after_id)


@router.get("/{session_id}/memory/{memory_id}")
async def read_owned_session_memory(
    session_id: str,
    memory_id: str,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
):
    if len(memory_id) != 64 or any(c not in "0123456789abcdef" for c in memory_id):
        raise HTTPException(status_code=404, detail="Memory not found.")
    rows = await _read_personal_memory(container, identity, session_id, limit=1, memory_id=memory_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Memory not found.")
    return rows[0]


class PersonalMemoryUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    expected_revision: StrictInt = Field(ge=0, lt=2147483647)
    action: Literal["correct", "revoke"]
    content: StrictStr | None = Field(default=None, max_length=262144)

    @model_validator(mode="after")
    def validate_operation(self):
        if self.action == "correct":
            if not self.content or not self.content.strip():
                raise ValueError("Memory correction requires non-empty text.")
        elif self.content is not None:
            raise ValueError("Revocation cannot contain correction text.")
        return self


@router.patch("/{session_id}/memory/{memory_id}")
async def update_owned_session_memory(
    session_id: str, memory_id: str, body: PersonalMemoryUpdate,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
):
    _require_personal_memory_identity(container, identity)
    if len(memory_id) != 64 or any(c not in "0123456789abcdef" for c in memory_id):
        raise HTTPException(status_code=404, detail="Memory not found.")
    from .....infrastructure.storage.services.personal_memory_read import (
        update_session_memory, PersonalMemoryConflictError,
    )
    from .....context.memory import canonical_memory_bytes
    if body.content is not None and len(canonical_memory_bytes(body.content)) > 262144:
        raise HTTPException(status_code=422, detail="Memory correction too large.")
    try:
        async with container.uow_factory() as uow:
            return await update_session_memory(uow.session, owner_user_id=identity.user_id,
                session_id=session_id, memory_id=memory_id, **body.model_dump())
    except PermissionError:
        raise HTTPException(status_code=404, detail="Memory not found.") from None
    except PersonalMemoryConflictError:
        raise HTTPException(status_code=409, detail="Memory revision conflict.") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Memory update unavailable.") from None


async def _require_personal_promotion_owner(container, identity, session_id):
    _require_personal_memory_identity(container, identity)
    from .....infrastructure.storage.services.personal_memory_read import require_owned_session
    try:
        async with container.uow_factory() as uow:
            await require_owned_session(uow.session, identity.user_id, session_id)
    except PermissionError:
        raise HTTPException(status_code=404, detail="Memory not found.") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Memory service unavailable.") from None


@router.post(
    "/{session_id}/memory/promotions/tool-response",
    response_model=MemoryRecord,
)
async def promote_tool_response_payload_memory_for_session(
    session_id: str,
    source_ref: ContextSourceRef,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
) -> MemoryRecord:
    principal = str(identity.user_id or "").strip()
    if not principal:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user identity is required for Memory promotion.",
        )

    personal = getattr(container, "personal_agent_durability", False) is True
    if personal:
        await _require_personal_promotion_owner(container, identity, session_id)
    await _owned_session(container, session_id, identity)

    if source_ref.source_kind is not ContextSourceKind.TOOL_RESPONSE_PAYLOAD:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only TOOL_RESPONSE_PAYLOAD sources may be promoted to Memory.",
        )
    if source_ref.session_id != session_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Promotion source session does not match the requested session.",
        )

    record = await container.storage.promote_tool_response_payload_memory(
        source_ref=source_ref,
        owner_user_id=principal,
    )
    if personal:
        rows = await _read_personal_memory(container, identity, session_id, limit=1, memory_id=record.memory_id)
        if not rows or rows[0]["revision"] != 0:
            raise HTTPException(status_code=409, detail="Memory view has changed.")
    return record


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
):
    async with container.uow_factory() as uow:
        try:
            deleted = await uow.sessions.delete_owned_session(
                session_id,
                identity.user_id,
            )
        except SessionAssetReferenceRetentionError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        if not deleted:
            # Do not disclose whether a foreign-owned session exists.
            raise HTTPException(status_code=404, detail="Session not found.")
        await uow.commit()
    await container.event_bus.publish(
        BaseEvent(
            event_name="session.deleted",
            session_id=session_id,
            payload={"session_id": session_id, "owner_user_id": identity.user_id},
        )
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.patch("/{session_id}/messages/{message_id}")
async def edit_session_message(
    session_id: str,
    message_id: str,
    body: SessionMessageEditRequest,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
):
    await _owned_session(container, session_id, identity)
    is_plain_text, text_value = _plain_text_edit_value(body.content)
    if not is_plain_text:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Structured or asset-bearing message edits are blocked "
                "until durable reference release authority exists."
            ),
        )

    async with container.uow_factory() as uow:
        existing = await uow.sessions.get_message(session_id, message_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Message not found.")
        if await uow.assets.message_has_references(message_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Message edit is blocked while canonical asset "
                    "references must be retained."
                ),
            )
        message = await uow.sessions.update_message_content(
            session_id,
            message_id,
            text_value,
        )
        await uow.commit()
        return _message(message)

@router.post("/{session_id}/regenerate")
async def regenerate_session_response(
    session_id: str,
    body: SessionRegenerateRequest,
    identity: Identity = Depends(get_current_identity),
    container: ApplicationContainer = Depends(get_container),
):
    """Ask the provider again only for history legal before F5 hydration."""
    _, messages = await _owned_session(container, session_id, identity)
    request_messages = []
    for item in messages:
        content = decode_persisted_message_content(item.content)
        if contains_canonical_asset_content(content):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Regeneration with canonical asset history is blocked "
                    "until provider hydration is available."
                ),
            )
        request_messages.append({"role": item.role, "content": content})

    payload = {
        "model": body.model,
        "messages": request_messages,
        "session_id": session_id,
        "config": body.config,
        "metadata": body.metadata,
        "tools": body.tools or None,
    }
    quota_kwargs = {}
    inference_quota = getattr(
        container,
        "user_inference_quota_service",
        None,
    )
    if (
        inference_quota is not None
        and getattr(inference_quota, "enabled", False)
    ):
        logical_request_id = (
            f"regenerate:{session_id}:{uuid.uuid4().hex}"
        )
        quota_kwargs["quota_context"] = inference_quota.build_context(
            budget_identity=identity,
            logical_request_id=logical_request_id,
            source_surface="SESSION_REGENERATE",
            session_id=session_id,
        )
    response = await container.provider_runtime.chat_handler.execute_with_fallback(
        container.http_client,
        payload,
        **quota_kwargs,
    )
    response_payload = response.model_dump(mode="json")
    choices = response_payload.get("choices") or []
    if choices:
        message = choices[0].get("message") or {}
        content = message.get("content")
        if content is not None:
            message_service = getattr(container, "message_service", None)
            if message_service is not None:
                await message_service.persist_message(
                    session_id=session_id,
                    role=message.get("role", "assistant"),
                    content=content,
                    turn_id=f"turn_{uuid.uuid4().hex}",
                    completed_at=datetime.now(timezone.utc),
                )
            elif isinstance(content, str):
                # Compatibility for minimal test/embedding containers that do
                # not install the application message service.
                async with container.uow_factory() as uow:
                    await uow.sessions.add_message(
                        session_id=session_id,
                        role=message.get("role", "assistant"),
                        content={"type": "text", "data": content},
                        turn_id=f"turn_{uuid.uuid4().hex}",
                        completed_at=datetime.now(timezone.utc),
                    )
                    await uow.commit()
    return response_payload
