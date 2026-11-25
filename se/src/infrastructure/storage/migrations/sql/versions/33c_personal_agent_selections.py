"""Owner-local Agent version selections; no implicit aliases or backfill."""
from alembic import op
import sqlalchemy as sa

revision = "33c_personal_agent_selections"
down_revision = "33b_personal_skill_publications"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "personal_agent_selections",
        sa.Column("owner_user_id", sa.String(255), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("selection_id", sa.String(255), primary_key=True),
        sa.Column("agent_id", sa.String(255), sa.ForeignKey("personal_agent_definitions.agent_id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("revision > 0", name="ck_personal_agent_selection_revision"),
    )


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM personal_agent_selections LIMIT 1")).first():
        raise RuntimeError("Refusing to discard durable Agent selections.")
    op.drop_table("personal_agent_selections")
