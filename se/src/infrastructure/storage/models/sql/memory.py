from __future__ import annotations

from typing import Any, Dict

from sqlalchemy import CheckConstraint, Integer, JSON, String, UniqueConstraint, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class MemoryRecordRow(Base):
    """Durable CTX-F5-2 representation of one immutable Memory record."""

    __tablename__ = "memory_records"
    __table_args__ = (
        UniqueConstraint(
            "promotion_authority_id",
            name="uq_memory_records_promotion_authority",
        ),
        CheckConstraint(
            "memory_schema_version >= 1",
            name="ck_memory_records_schema_version_positive",
        ),
        CheckConstraint(
            "canonical_bytes >= 0",
            name="ck_memory_records_canonical_bytes_nonnegative",
        ),
        CheckConstraint(
            "memory_scope IS NULL OR memory_scope = 'USER_WIDE'",
            name="ck_memory_records_scope",
        ),
    )

    memory_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    promotion_authority_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    memory_schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    memory_scope: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_context_source_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    source_ref_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class PersonalMemoryStateRow(Base):
    """Owner-controlled view state, separate from immutable promotion evidence."""
    __tablename__ = "personal_memory_states"
    __table_args__ = (
        CheckConstraint("revision > 0", name="ck_personal_memory_revision"),
        CheckConstraint(
            "(state = 'CORRECTED' AND correction_text IS NOT NULL AND correction_digest IS NOT NULL) "
            "OR (state = 'REVOKED' AND correction_text IS NULL AND correction_digest IS NULL)",
            name="ck_personal_memory_state",
        ),
    )
    memory_id: Mapped[str] = mapped_column(ForeignKey("memory_records.memory_id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    correction_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    correction_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
