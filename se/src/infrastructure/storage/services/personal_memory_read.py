"""Explicit, bounded Owner-only Memory readback; no model retrieval authority."""
from contextlib import asynccontextmanager

from sqlalchemy import select, text

from se.src.context.memory import canonical_memory_bytes, create_memory_record, memory_records_replay_equivalent
from se.src.infrastructure.storage.models.sql.chat_data.session import Session
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.memory import MemoryRecordRow
from se.src.infrastructure.storage.models.sql.promotion_reservation import PromotionReservationRow
from se.src.infrastructure.storage.repositories.memory import DurableMemoryRecordRepository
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
    owned = select(Session.id).join(User, User.id == Session.user_id).where(
        Session.id == session_id, Session.user_id == owner_user_id, User.status == "active")
    if (await db.execute(owned)).scalar_one_or_none() is None:
        raise PermissionError("Memory access denied.")

    memory = MemoryRecordRow
    reservation = PromotionReservationRow
    query = select(memory.memory_id).join(
        reservation, reservation.promotion_authority_id == memory.promotion_authority_id
    ).where(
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
        if memory_id is not None:
            item["content"] = payload["content"]
        result.append(item)
    return result
