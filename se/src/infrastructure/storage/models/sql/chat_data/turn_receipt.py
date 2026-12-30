"""Durable chat-turn SQL representation (additive; writer adoption is gated).

Never treat one-turn unique claims as one Message: a turn may have multiple
legitimate user/assistant Messages sharing turn_id.
"""
from __future__ import annotations

from datetime import datetime
import uuid

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    BigInteger,
    JSON,
    SmallInteger,
    String,
    TIMESTAMP,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base


class ChatTurnReceipt(Base):
    """One committed inbound request claim for one Session/turn."""

    __tablename__ = "chat_turn_receipts"
    __table_args__ = (
        CheckConstraint(
            "request_message_count >= 0",
            name="ck_chat_turn_receipts_message_count_nonnegative",
        ),
        CheckConstraint(
            "canonical_version >= 1",
            name="ck_chat_turn_receipts_canonical_version_positive",
        ),
        CheckConstraint(
            "length(request_hash) = 64",
            name="ck_chat_turn_receipts_hash_length",
        ),
        CheckConstraint(
            "policy_fingerprint IS NULL OR length(policy_fingerprint) = 64",
            name="ck_chat_turn_receipts_policy_hash_length",
        ),
        CheckConstraint(
            "state IN ('REQUEST_PERSISTED','RUNNING','WAITING_FOR_CONNECTION','OUTPUT_PERSISTED','FAILED')",
            name="ck_chat_turn_receipts_state",
        ),
        CheckConstraint(
            "(recovery_claim_id IS NULL AND recovery_lease_generation IS NULL "
            "AND recovery_owner_instance_id IS NULL) OR "
            "(recovery_claim_id IS NOT NULL AND recovery_lease_generation > 0 "
            "AND recovery_owner_instance_id IS NOT NULL)",
            name="ck_chat_turn_receipt_recovery_witness",
        ),
        Index(
            "ix_chat_turn_receipts_owner_state",
            "owner_user_id", "state", "updated_at",
        ),
    )

    session_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    turn_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    # Bound to Session ownership; deliberately no FK to users so account
    # deletion/ownership changes do not add restrictive cascades.
    owner_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    admitted_agent_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_fingerprint: Mapped[str | None] = mapped_column(
        String(64), nullable=True,
    )
    canonical_version: Mapped[int] = mapped_column(
        SmallInteger, default=1, server_default="1", nullable=False,
    )
    request_message_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False,
    )
    active_execution_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    active_execution_epoch: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0", nullable=False)
    active_agent_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Witness of the existing R12 AgentExecution lease/consumed ResumeClaim.
    # No second lease owner, clock or expiration authority is created.
    recovery_claim_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recovery_lease_generation: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    recovery_owner_instance_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    active_grant_epoch: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    active_grant_organization_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    state: Mapped[str] = mapped_column(
        String(24), default="REQUEST_PERSISTED",
        server_default="REQUEST_PERSISTED", nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False,
    )


class ChatTurnOutput(Base):
    """One durable assistant output slot; optional Message tombstone link."""

    __tablename__ = "chat_turn_outputs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "turn_id"],
            ["chat_turn_receipts.session_id", "chat_turn_receipts.turn_id"],
            name="fk_chat_turn_outputs_receipt", ondelete="CASCADE",
        ),
        UniqueConstraint(
            "message_id", name="uq_chat_turn_outputs_message_id",
        ),
        CheckConstraint(
            "length(response_hash) = 64",
            name="ck_chat_turn_outputs_response_hash_length",
        ),
    )

    session_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    turn_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    output_slot: Mapped[str] = mapped_column(String(128), primary_key=True)
    response_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # A retained output receipt can outlive a deleted Message as a tombstone.
    message_id: Mapped[str | None] = mapped_column(
        String(255),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    committed_execution_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    committed_execution_epoch: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False,
    )


class ChatRequestIdempotency(Base):
    """Owner+endpoint+digested client key -> one canonical durable turn.

    The mapping is claimed before the parent Session is created. No Session
    foreign key is used here because both are atomic in one SQL UoW.
    """
    __tablename__ = "chat_request_idempotency"
    __table_args__ = (
        CheckConstraint("length(key_digest) = 64",
                        name="ck_chat_request_idempotency_key_digest"),
        CheckConstraint("length(intent_digest) = 64",
                        name="ck_chat_request_idempotency_intent_digest"),
        CheckConstraint("(digest_scheme IS NULL AND mac_key_id IS NULL AND identity_digest IS NULL) OR (digest_scheme = 'HMAC_V2' AND mac_key_id IS NOT NULL AND length(mac_key_id) BETWEEN 1 AND 64 AND identity_digest IS NOT NULL AND length(identity_digest) = 64)", name="ck_chat_request_idempotency_v2_fields"),
        Index("ix_chat_request_idempotency_session_turn", "session_id", "turn_id"),
        Index("uq_chat_request_idempotency_identity", "owner_user_id", "endpoint", "identity_digest", unique=True, postgresql_where=text("identity_digest IS NOT NULL"), sqlite_where=text("identity_digest IS NOT NULL")),
        Index("ix_chat_request_idempotency_expiry",
              "expires_at", "tombstoned_at"),
    )

    owner_user_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(128), primary_key=True)
    key_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    digest_scheme: Mapped[str | None] = mapped_column(String(16), nullable=True)
    mac_key_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    identity_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    intent_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    # No backfill: NULL means a legacy key with historical no-expiry semantics.
    # A tombstone keeps key+intent forever unless an explicit operator-
    # authorized retention change supersedes the anti-replay requirement.
    expires_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True,
    )
    tombstoned_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True,
    )
    session_id: Mapped[str] = mapped_column(String(255), nullable=False)
    turn_id: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False,
    )


class ChatTurnOutbox(Base):
    """Committed output notification intent; EventBus delivery at-least-once."""
    __tablename__ = "chat_turn_outbox"
    __table_args__ = (
        UniqueConstraint("session_id", "turn_id", "output_slot", "event_name",
                         name="uq_chat_turn_outbox_slot_event"),
        Index("ix_chat_turn_outbox_pending", "delivered_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(255), primary_key=True, default=lambda: str(uuid.uuid4()),
    )
    session_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False,
    )
    turn_id: Mapped[str] = mapped_column(String(255), nullable=False)
    output_slot: Mapped[str] = mapped_column(String(128), nullable=False)
    event_name: Mapped[str] = mapped_column(String(64), nullable=False)
    message_id: Mapped[str | None] = mapped_column(
        String(255), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True,
    )
    execution_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    execution_epoch: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False,
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0,
    )
