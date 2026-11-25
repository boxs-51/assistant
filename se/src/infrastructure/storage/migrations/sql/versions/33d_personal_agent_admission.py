"""Separate reversible admission disable from immutable definition and security revoke."""
from alembic import op
import sqlalchemy as sa

revision = "33d_personal_agent_admission"
down_revision = "33c_personal_agent_selections"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("personal_agent_definitions",
        sa.Column("admission_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("personal_agent_definitions",
        sa.Column("admission_revision", sa.Integer(), sa.CheckConstraint("admission_revision > 0",
            name="ck_personal_agent_admission_revision"), nullable=False, server_default="1"))


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM personal_agent_definitions WHERE admission_enabled = false OR admission_revision <> 1 LIMIT 1"
    )).first():
        raise RuntimeError("Refusing to discard Agent admission history.")
    with op.batch_alter_table("personal_agent_definitions") as batch:
        batch.drop_constraint("ck_personal_agent_admission_revision", type_="check")
        batch.drop_column("admission_revision")
        batch.drop_column("admission_enabled")
