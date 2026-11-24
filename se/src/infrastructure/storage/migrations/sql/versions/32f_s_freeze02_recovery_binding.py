"""S-FREEZE-02: bind canonical Chat receipt to R12-F2 recovery activation.

SOURCE ONLY; no DDL was applied on a live PostgreSQL database. The R12 Agent
execution lease and ResumeClaim remain the only actual lease/claim authorities.
"""
from alembic import op
import sqlalchemy as sa

revision = "32f_s_freeze02_recovery_binding"
down_revision = "32e_s_freeze01_terminal_states"
branch_labels = None
depends_on = None

_CONSTRAINT = "ck_chat_turn_receipt_recovery_witness"
_RECOVERY_PAIR = (
    "(recovery_claim_id IS NULL AND recovery_lease_generation IS NULL "
    "AND recovery_owner_instance_id IS NULL) OR "
    "(recovery_claim_id IS NOT NULL AND recovery_lease_generation > 0 "
    "AND recovery_owner_instance_id IS NOT NULL)"
)

def upgrade():
    dialect = op.get_bind().dialect.name
    if dialect not in {"postgresql", "sqlite"}:
        raise RuntimeError("Unsupported recovery witness dialect.")
    with op.batch_alter_table("chat_turn_receipts") as batch:
        batch.add_column(sa.Column("recovery_claim_id",sa.String(255),nullable=True))
        batch.add_column(sa.Column("recovery_lease_generation",sa.BigInteger(),nullable=True))
        batch.add_column(sa.Column("recovery_owner_instance_id",sa.String(255),nullable=True))
        batch.create_check_constraint(_CONSTRAINT,_RECOVERY_PAIR)

def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        raise RuntimeError("Recovery witness downgrade requires owner-reviewed worker drain.")
    if op.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Unsupported recovery witness dialect.")
    witness = op.get_bind().execute(sa.text(
        "SELECT 1 FROM chat_turn_receipts WHERE recovery_claim_id IS NOT NULL LIMIT 1"
    )).scalar_one_or_none()
    if witness is not None:
        raise RuntimeError("Recovery witness cannot be downgraded while populated.")
    with op.batch_alter_table("chat_turn_receipts") as batch:
        batch.drop_constraint(_CONSTRAINT,type_="check")
        batch.drop_column("recovery_owner_instance_id")
        batch.drop_column("recovery_lease_generation")
        batch.drop_column("recovery_claim_id")
