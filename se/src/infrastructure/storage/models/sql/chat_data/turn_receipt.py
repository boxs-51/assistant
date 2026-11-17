"""Durable chat-turn SQL representation (additive; writer adoption is gated).

Never treat one-turn unique claims as one Message: a turn may have multiple
legitimate user/assistant Messages sharing turn_id.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    TIMESTAMP,
    UniqueConstraint,
    func,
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
            "state IN ('REQUEST_PERSISTED','RUNNING','OUTPUT_PERSISTED','FAILED')",
            name="ck_chat_turn_receipts_state",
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
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False,
    )
