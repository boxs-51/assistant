"""Add Owner Agent definitions; no backfill or production auto-migration."""
from alembic import op
import sqlalchemy as sa

revision = "33a_personal_agent_definitions"
down_revision = "32h_s_freeze04_key_retention"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "personal_agent_definitions",
        sa.Column("agent_id", sa.String(255), primary_key=True),
        sa.Column("owner_user_id", sa.String(255), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("definition_json", sa.JSON(), nullable=False),
        sa.Column("canonical_digest", sa.String(64), nullable=False),
        sa.Column("format_version", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("format_version = 1 AND revision > 0", name="ck_personal_agent_version"),
        sa.CheckConstraint("state IN ('ACTIVE', 'REVOKED')", name="ck_personal_agent_state"),
        sa.CheckConstraint("origin = 'HTTP_CALLER'", name="ck_personal_agent_origin"),
    )


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM personal_agent_definitions LIMIT 1")).first():
        raise RuntimeError("Refusing to drop durable Owner Agent definitions.")
    op.drop_table("personal_agent_definitions")
