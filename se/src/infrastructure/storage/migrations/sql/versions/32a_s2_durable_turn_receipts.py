"""Add durable Chat turn receipts and assistant output slots.

Revision ID: 32a_s2_durable_turn_receipts
Revises: 31t_direct_terminal_permission

Additive schema only. No automatic runtime adoption or historical backfill.
Rollback refuses to erase any committed turn receipt or output slot.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "32a_s2_durable_turn_receipts"
down_revision: Union[str, None] = "31t_direct_terminal_permission"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chat_turn_receipts",
        sa.Column("session_id", sa.String(length=255), nullable=False),
        sa.Column("turn_id", sa.String(length=255), nullable=False),
        sa.Column("owner_user_id", sa.String(length=255), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("policy_fingerprint", sa.String(length=64), nullable=True),
        sa.Column(
            "canonical_version", sa.SmallInteger(),
            nullable=False, server_default="1",
        ),
        sa.Column(
            "request_message_count", sa.Integer(),
            nullable=False, server_default="0",
        ),
        sa.Column(
            "state", sa.String(length=24),
            nullable=False, server_default="REQUEST_PERSISTED",
        ),
        sa.Column(
            "created_at", sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "session_id", "turn_id", name="pk_chat_turn_receipts",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"],
            name="fk_chat_turn_receipts_session", ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "request_message_count >= 0",
            name="ck_chat_turn_receipts_message_count_nonnegative",
        ),
        sa.CheckConstraint(
            "canonical_version >= 1",
            name="ck_chat_turn_receipts_canonical_version_positive",
        ),
        sa.CheckConstraint(
            "length(request_hash) = 64",
            name="ck_chat_turn_receipts_hash_length",
        ),
        sa.CheckConstraint(
            "policy_fingerprint IS NULL OR length(policy_fingerprint) = 64",
            name="ck_chat_turn_receipts_policy_hash_length",
        ),
        sa.CheckConstraint(
            "state IN ('REQUEST_PERSISTED','RUNNING','OUTPUT_PERSISTED','FAILED')",
            name="ck_chat_turn_receipts_state",
        ),
    )
    op.create_index(
        "ix_chat_turn_receipts_owner_state",
        "chat_turn_receipts",
        ["owner_user_id", "state", "updated_at"],
    )

    op.create_table(
        "chat_turn_outputs",
        sa.Column("session_id", sa.String(length=255), nullable=False),
        sa.Column("turn_id", sa.String(length=255), nullable=False),
        sa.Column("output_slot", sa.String(length=128), nullable=False),
        sa.Column("response_hash", sa.String(length=64), nullable=False),
        sa.Column("message_id", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at", sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "session_id", "turn_id", "output_slot",
            name="pk_chat_turn_outputs",
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "turn_id"],
            ["chat_turn_receipts.session_id", "chat_turn_receipts.turn_id"],
            name="fk_chat_turn_outputs_receipt",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"], ["messages.id"],
            name="fk_chat_turn_outputs_message",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "message_id", name="uq_chat_turn_outputs_message_id",
        ),
        sa.CheckConstraint(
            "length(response_hash) = 64",
            name="ck_chat_turn_outputs_response_hash_length",
        ),
    )


def downgrade() -> None:
    bind = op.get_bind()
    # Fail closed. If records exist, keep both tables and upgrade marker;
    # a runtime rollback can disable receipt adoption without erasing evidence.
    for table in ("chat_turn_outputs", "chat_turn_receipts"):
        found = bind.execute(
            sa.text(f"SELECT 1 FROM {table} LIMIT 1")
        ).scalar_one_or_none()
        if found is not None:
            raise RuntimeError(
                "Refusing durable-turn downgrade: nonempty receipt/output "
                "tables require explicit retention and rollback review."
            )

    op.drop_table("chat_turn_outputs")
    op.drop_index(
        "ix_chat_turn_receipts_owner_state",
        table_name="chat_turn_receipts",
    )
    op.drop_table("chat_turn_receipts")
