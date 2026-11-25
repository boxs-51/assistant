"""Owner Memory correction/revocation state; original promotions remain immutable."""
from alembic import op
import sqlalchemy as sa

revision = "33e_personal_memory_state"
down_revision = "33d_personal_agent_admission"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("personal_memory_states",
        sa.Column("memory_id", sa.String(64), sa.ForeignKey("memory_records.memory_id"), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("correction_text", sa.Text(), nullable=True),
        sa.Column("correction_digest", sa.String(64), nullable=True),
        sa.Column("updated_at", sa.String(64), nullable=False),
        sa.CheckConstraint("revision > 0", name="ck_personal_memory_revision"),
        sa.CheckConstraint(
            "(state = 'CORRECTED' AND correction_text IS NOT NULL AND correction_digest IS NOT NULL) "
            "OR (state = 'REVOKED' AND correction_text IS NULL AND correction_digest IS NULL)",
            name="ck_personal_memory_state"),
    )


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM personal_memory_states LIMIT 1")).first():
        raise RuntimeError("Refusing to discard Owner Memory correction or revocation.")
    op.drop_table("personal_memory_states")
