"""S-FREEZE-04: opt-in idempotency TTL and non-destructive tombstones.

Linear child of 32g. Schema only, no backfill and no automatic GC.
Never deletes key digests, canonical Message, receipts or output history.
PostgreSQL upgrade/downgrade is HELD for the final owner-approved wave.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "32h_s_freeze04_key_retention"
down_revision = "32g_s_freeze03_sql_grant_contract"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name not in {"postgresql", "sqlite"}:
        raise RuntimeError("S-FREEZE-04 requires an approved SQL dialect.")
    op.add_column(
        "chat_request_idempotency",
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.add_column(
        "chat_request_idempotency",
        sa.Column("tombstoned_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_chat_request_idempotency_expiry",
        "chat_request_idempotency",
        ["expires_at", "tombstoned_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        raise RuntimeError(
            "Refusing live PostgreSQL retention downgrade without "
            "owner-reviewed writer drain and anti-replay tombstone plan."
        )
    if bind.dialect.name != "sqlite":
        raise RuntimeError("S-FREEZE-04 SQL dialect unavailable.")
    from sqlalchemy import text
    evidence = bind.execute(text(
        "SELECT 1 FROM chat_request_idempotency "
        "WHERE expires_at IS NOT NULL OR tombstoned_at IS NOT NULL LIMIT 1"
    )).scalar_one_or_none()
    if evidence is not None:
        raise RuntimeError(
            "Refusing rollback: retained idempotency TTL/tombstone evidence."
        )
    op.drop_index(
        "ix_chat_request_idempotency_expiry",
        table_name="chat_request_idempotency",
    )
    op.drop_column("chat_request_idempotency", "tombstoned_at")
    op.drop_column("chat_request_idempotency", "expires_at")
