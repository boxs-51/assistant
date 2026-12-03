"""Explicit, bounded Owner-only Memory readback; no model retrieval authority."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from sqlalchemy import or_, select, text

from se.src.context.memory import canonical_memory_bytes, create_memory_record, memory_records_replay_equivalent, memory_content_digest
from se.src.infrastructure.storage.models.sql.chat_data.session import Session
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.memory import MemoryRecordRow, PersonalMemoryStateRow
from se.src.infrastructure.storage.models.sql.promotion_reservation import PromotionReservationRow
from se.src.infrastructure.storage.repositories.memory import DurableMemoryRecordRepository, sqlite_memory_admission_transaction
from se.src.infrastructure.storage.repositories.promotion_reservation import (
    DurablePromotionReservationRepository, DurablePromotionReservationState,
)
from se.src.infrastructure.storage.services.tool_response_payload_source_authority import (
    DurableToolResponsePayloadSourceAuthority, ToolResponsePayloadSourceRejectedError,
)


async def read_session_memory(db, *, owner_user_id: str, session_id: str,
                              limit: int, memory_id: str | None = None,
                              after_id: str | None = None):
    # Fresh request-scoped SQL session. SQLite legacy transaction mode does not
    # begin on SELECT; establish one read snapshot for the entire proof.
    if db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Personal Memory readback requires SQLite.")
    if db.in_transaction():
        raise RuntimeError("Personal Memory readback requires a fresh transaction.")
    await db.execute(text("BEGIN"))
    return await _read_snapshot(db, owner_user_id=owner_user_id, session_id=session_id,
                                limit=limit, memory_id=memory_id, after_id=after_id)


async def require_owned_session(db, owner_user_id: str, session_id: str):
    owned = select(Session.id).join(User, User.id == Session.user_id).where(
        Session.id == session_id, Session.user_id == owner_user_id, User.status == "active")
    if (await db.execute(owned)).scalar_one_or_none() is None:
        raise PermissionError("Memory access denied.")


async def _read_snapshot(db, *, owner_user_id, session_id, limit, memory_id=None, after_id=None):
    await require_owned_session(db, owner_user_id, session_id)

    memory = MemoryRecordRow
    reservation = PromotionReservationRow
    state = PersonalMemoryStateRow
    query = select(memory.memory_id).join(
        reservation, reservation.promotion_authority_id == memory.promotion_authority_id
    ).outerjoin(state, state.memory_id == memory.memory_id).where(
        or_(state.memory_id.is_(None), state.state != "REVOKED"),
        memory.owner_user_id == owner_user_id,
        memory.source_ref_json["session_id"].as_string() == session_id,
        memory.source_ref_json["source_kind"].as_string() == "TOOL_RESPONSE_PAYLOAD",
        reservation.state == "CONSUMED",
        memory.canonical_bytes <= 262144,
    )
    if memory_id is not None:
        query = query.where(memory.memory_id == memory_id)
    if after_id is not None:
        query = query.where(memory.memory_id > after_id)
    ids = (await db.execute(query.order_by(memory.memory_id).limit(limit))).scalars().all()

    @asynccontextmanager
    async def same_snapshot():
        yield db

    source = DurableToolResponsePayloadSourceAuthority(same_snapshot)
    records = DurableMemoryRecordRepository(db)
    reservations = DurablePromotionReservationRepository(db)
    result = []
    for key in ids:
        record = await records.get(key)
        if record is None or record.owner_user_id != owner_user_id or record.source_ref_snapshot.session_id != session_id:
            raise PermissionError("Memory access denied.")
        receipt = await reservations.get(record.promotion_authority_id)
        if receipt is None or receipt.state is not DurablePromotionReservationState.CONSUMED:
            raise PermissionError("Memory access denied.")
        try:
            material = await source.read_trusted_promotion_material(
                source_ref=record.source_ref_snapshot, owner_user_id=owner_user_id)
        except ToolResponsePayloadSourceRejectedError:
            raise PermissionError("Memory source unavailable.") from None
        intent = receipt.intent
        if (intent.owner_user_id != owner_user_id or
            canonical_memory_bytes(intent.source_proof.model_dump(mode="json")) !=
            canonical_memory_bytes(material.source_proof.model_dump(mode="json")) or
            intent.content_digest != material.content_digest):
            raise PermissionError("Memory source unavailable.")
        expected = create_memory_record(
            source_ref=intent.source_ref_snapshot, promotion_authority_id=receipt.promotion_authority_id,
            memory_scope=record.memory_scope, content=material.content_snapshot,
            metadata=intent.model_dump(mode="json")["metadata"], memory_schema_version=intent.memory_schema_version)
        if not memory_records_replay_equivalent(record, expected):
            raise PermissionError("Memory source unavailable.")
        payload = record.model_dump(mode="json")
        item = {name: payload[name] for name in ("memory_id", "memory_scope", "created_at", "content_digest", "canonical_bytes")}
        item["source_ref"] = payload["source_ref_snapshot"]
        lifecycle = await db.get(PersonalMemoryStateRow, key)
        item["original_content_digest"] = record.content_digest
        item["revision"] = 0
        item["state"] = "ORIGINAL"
        if lifecycle is not None:
            value = lifecycle.correction_text
            if (lifecycle.state != "CORRECTED" or lifecycle.revision < 1
                    or not isinstance(value, str) or not value.strip()
                    or len(canonical_memory_bytes(value)) > 262144
                    or memory_content_digest(value) != lifecycle.correction_digest):
                raise RuntimeError("Memory correction is inconsistent.")
            item.update(revision=lifecycle.revision, state=lifecycle.state,
                        content_digest=lifecycle.correction_digest,
                        canonical_bytes=len(canonical_memory_bytes(value)),
                        updated_at=lifecycle.updated_at)
            if memory_id is not None:
                item["content"] = value
        elif memory_id is not None:
            item["content"] = payload["content"]
        result.append(item)
    return result


class PersonalMemoryConflictError(RuntimeError):
    """Owner view revision is stale or terminally revoked."""


async def update_session_memory(db, *, owner_user_id, session_id, memory_id,
                                expected_revision, action, content):
    if type(expected_revision) is not int or not 0 <= expected_revision < 2147483647:
        raise ValueError("Invalid Memory revision.")
    if action == "correct":
        if not isinstance(content, str) or not content.strip() or len(canonical_memory_bytes(content)) > 262144:
            raise ValueError("Invalid Memory correction.")
    elif action != "revoke" or content is not None:
        raise ValueError("Invalid Memory operation.")
    # Reuse the canonical SQLite writer fence: acquire write intent before
    # checking Owner, original record and current revision.
    async with sqlite_memory_admission_transaction(db) as records:
        await require_owned_session(db, owner_user_id, session_id)
        record = await records.get(memory_id)
        if (record is None or record.owner_user_id != owner_user_id
                or record.source_ref_snapshot.session_id != session_id
                or record.source_ref_snapshot.source_kind.value != "TOOL_RESPONSE_PAYLOAD"):
            raise PermissionError("Memory access denied.")
        state = await db.get(PersonalMemoryStateRow, memory_id)
        current = state.revision if state else 0
        if current != expected_revision or (state is not None and state.state == "REVOKED"):
            raise PersonalMemoryConflictError("Memory revision conflict.")
        if action == "correct":
            verified = await _read_snapshot(db, owner_user_id=owner_user_id, session_id=session_id,
                                            limit=1, memory_id=memory_id)
            if not verified:
                raise PermissionError("Memory source unavailable.")
        # Revocation does not require a still-live tool result: the Owner can
        # hide a stale Memory without restoring its underlying source.
        if state is None:
            state = PersonalMemoryStateRow(memory_id=memory_id)
            db.add(state)
        state.revision = current + 1
        state.state = "CORRECTED" if action == "correct" else "REVOKED"
        state.correction_text = content
        state.correction_digest = memory_content_digest(content) if action == "correct" else None
        state.updated_at = datetime.now(timezone.utc).isoformat()
        await db.flush()
        result = {"memory_id": memory_id, "revision": state.revision, "state": state.state,
                  "updated_at": state.updated_at}
    return result


class PersonalMemorySelection:
    """One explicit turn's revision-pinned reference data, never a search."""
    def __init__(self, uow_factory):
        self._uow_factory = uow_factory

    async def resolve(self, identity, session_id, refs):
        from se.src.domain.schemas.request import MemorySelectionRef
        if identity.auth_type != "jwt" or not identity.user_id or not session_id:
            raise PermissionError("Memory selection denied.")
        if not isinstance(refs, (list, tuple)) or not 1 <= len(refs) <= 4:
            raise PermissionError("Memory selection denied.")
        refs = [MemorySelectionRef.model_validate(ref) for ref in refs]
        if len({ref.memory_id for ref in refs}) != len(refs):
            raise PermissionError("Memory selection denied.")
        async with self._uow_factory() as uow:
            db = uow.session
            if db.get_bind().dialect.name != "sqlite" or db.in_transaction():
                raise RuntimeError("Memory selection unavailable.")
            await db.execute(text("BEGIN"))
            selected = []
            for ref in refs:
                rows = await _read_snapshot(db, owner_user_id=identity.user_id,
                    session_id=session_id, limit=1, memory_id=ref.memory_id)
                if not rows or rows[0]["revision"] != ref.expected_revision:
                    raise PermissionError("Memory selection changed or unavailable.")
                row = rows[0]
                selected.append({key: row[key] for key in (
                    "memory_id", "revision", "state", "content_digest",
                    "source_ref", "content")})
            # Entire rendered reference envelope counts towards the bound.
            if len(canonical_memory_bytes(selected)) > 16384:
                raise PermissionError("Memory selection exceeds the reference limit.")
            return selected
