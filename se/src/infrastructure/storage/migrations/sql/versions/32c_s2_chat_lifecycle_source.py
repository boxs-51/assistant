"""Additive chat idempotency, execution generations and terminal outbox.

Revision ID: 32c_s2_chat_lifecycle_source
Revises: 32b_s2_mixed_writer_fence

SOURCE ONLY. No automatic adoption, DDL deployment or ENFORCED activation.
Requires one coordinated migration/worker-drain plan for 32b + 32c.
"""
from __future__ import annotations

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "32c_s2_chat_lifecycle_source"
down_revision: Union[str, None] = "32b_s2_mixed_writer_fence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name not in ("postgresql", "sqlite"):
        raise RuntimeError("Unsupported 32c chat lifecycle dialect.")
    op.add_column("chat_turn_receipts", sa.Column(
        "active_execution_id", sa.String(255), nullable=True,
    ))
    op.add_column("chat_turn_receipts", sa.Column(
        "active_execution_epoch", sa.BigInteger(), nullable=False,
        server_default="0",
    ))
    op.add_column("chat_turn_outputs", sa.Column(
        "committed_execution_id", sa.String(255), nullable=True,
    ))
    op.add_column("chat_turn_outputs", sa.Column(
        "committed_execution_epoch", sa.BigInteger(), nullable=True,
    ))
    op.create_table(
        "chat_request_idempotency",
        sa.Column("owner_user_id", sa.String(255), nullable=False),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("key_digest", sa.String(64), nullable=False),
        sa.Column("intent_digest", sa.String(64), nullable=False),
        sa.Column("session_id", sa.String(255), nullable=False),
        sa.Column("turn_id", sa.String(255), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True),
                  nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("owner_user_id", "endpoint", "key_digest"),
        sa.CheckConstraint("length(key_digest) = 64",
                           name="ck_chat_request_idempotency_key_digest"),
        sa.CheckConstraint("length(intent_digest) = 64",
                           name="ck_chat_request_idempotency_intent_digest"),
    )
    op.create_index(
        "ix_chat_request_idempotency_session_turn",
        "chat_request_idempotency", ["session_id", "turn_id"],
    )
    op.create_table(
        "chat_turn_outbox",
        sa.Column("id", sa.String(255), nullable=False),
        sa.Column("session_id", sa.String(255), nullable=False),
        sa.Column("turn_id", sa.String(255), nullable=False),
        sa.Column("output_slot", sa.String(128), nullable=False),
        sa.Column("event_name", sa.String(64), nullable=False),
        sa.Column("message_id", sa.String(255), nullable=True),
        sa.Column("execution_id", sa.String(255), nullable=True),
        sa.Column("execution_epoch", sa.BigInteger(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True),
                  nullable=False, server_default=sa.func.now()),
        sa.Column("delivered_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"],
                                ondelete="SET NULL"),
        sa.UniqueConstraint("session_id", "turn_id", "output_slot",
                            "event_name", name="uq_chat_turn_outbox_slot_event"),
    )
    op.create_index("ix_chat_turn_outbox_pending", "chat_turn_outbox",
                    ["delivered_at", "created_at"])


def downgrade() -> None:
    """Refuse automatic PostgreSQL rollback without a drained-writer witness."""
    bind = op.get_bind()
    if bind.dialect.name not in ("postgresql", "sqlite"):
        raise RuntimeError("Unsupported 32c chat lifecycle dialect.")
    if bind.dialect.name == "postgresql":
        raise RuntimeError(
            "Refusing automatic 32c PostgreSQL downgrade without an "
            "approved writer drain and outbox/receipt retention plan."
        )
    for stmt in (
        "SELECT 1 FROM chat_request_idempotency LIMIT 1",
        "SELECT 1 FROM chat_turn_outbox LIMIT 1",
        "SELECT 1 FROM chat_turn_receipts "
        "WHERE active_execution_id IS NOT NULL LIMIT 1",
        "SELECT 1 FROM chat_turn_outputs "
        "WHERE committed_execution_id IS NOT NULL LIMIT 1",
    ):
        if bind.execute(sa.text(stmt)).scalar_one_or_none() is not None:
            raise RuntimeError(
                "Refusing 32c downgrade while chat lifecycle data survives."
            )
    op.drop_index("ix_chat_turn_outbox_pending", table_name="chat_turn_outbox")
    op.drop_table("chat_turn_outbox")
    op.drop_index("ix_chat_request_idempotency_session_turn",
                  table_name="chat_request_idempotency")
    op.drop_table("chat_request_idempotency")
    op.drop_column("chat_turn_outputs", "committed_execution_epoch")
    op.drop_column("chat_turn_outputs", "committed_execution_id")
    op.drop_column("chat_turn_receipts", "active_execution_epoch")
    op.drop_column("chat_turn_receipts", "active_execution_id")
