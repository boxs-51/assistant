"""S-FREEZE-01: add an explicit durable WAITING state.

Source only. Real DDL/rollback/PG worker cutover is held for the user-approved
consolidated PostgreSQL acceptance wave.
"""
from __future__ import annotations
from alembic import op

revision = "32e_s_freeze01_terminal_states"
down_revision = "32d_s2_auth_grant_epoch"
branch_labels = None
depends_on = None

OLD_STATE = (
    "state IN ('REQUEST_PERSISTED','RUNNING','OUTPUT_PERSISTED','FAILED')"
)
NEW_STATE = (
    "state IN ('REQUEST_PERSISTED','RUNNING','WAITING_FOR_CONNECTION',"
    "'OUTPUT_PERSISTED','FAILED')"
)
CONSTRAINT = "ck_chat_turn_receipts_state"


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect not in {"postgresql", "sqlite"}:
        raise RuntimeError("S-FREEZE-01 migration dialect unavailable.")
    with op.batch_alter_table("chat_turn_receipts") as batch:
        batch.drop_constraint(CONSTRAINT, type_="check")
        batch.create_check_constraint(CONSTRAINT, NEW_STATE)


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        raise RuntimeError(
            "Refusing PostgreSQL state downgrade without a drained worker "
            "and proof of zero WAITING_FOR_CONNECTION receipts."
        )
    if dialect != "sqlite":
        raise RuntimeError("S-FREEZE-01 migration dialect unavailable.")
    from sqlalchemy import text
    bind = op.get_bind()
    found = bind.execute(text(
        "SELECT 1 FROM chat_turn_receipts "
        "WHERE state = 'WAITING_FOR_CONNECTION' LIMIT 1"
    )).scalar_one_or_none()
    if found is not None:
        raise RuntimeError("Cannot downgrade an active durable WAITING state.")
    with op.batch_alter_table("chat_turn_receipts") as batch:
        batch.drop_constraint(CONSTRAINT, type_="check")
        batch.create_check_constraint(CONSTRAINT, OLD_STATE)
