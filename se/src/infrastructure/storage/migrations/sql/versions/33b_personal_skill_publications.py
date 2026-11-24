"""Personal canonical SQL publication authority (separate from Stage-A PG schema)."""
from alembic import op
import sqlalchemy as sa

revision = "33b_personal_skill_publications"
down_revision = "33a_personal_agent_definitions"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "capability_publications",
        sa.Column("capability_id", sa.String(255), primary_key=True),
        sa.Column("capability_kind", sa.String(32), nullable=False),
        sa.Column("origin_class", sa.String(64), nullable=False),
        sa.Column("origin_fingerprint", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(64), nullable=False),
        sa.Column("publisher_type", sa.String(32), nullable=False),
        sa.Column("publisher_id", sa.String(255), nullable=False),
        sa.Column("visibility", sa.String(32), nullable=False),
        sa.Column("recipient_user_id", sa.String(255), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("canonical_definition", sa.JSON(), nullable=True),
        sa.Column("instruction", sa.Text(), nullable=True),
        sa.Column("payload_digest", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision > 0",name="ck_personal_pub_revision"),
        sa.CheckConstraint("state IN ('ACTIVE','REVOKED')",name="ck_personal_pub_state"),
    )
    op.create_table("alembic_version_skill_publications",
        sa.Column("version_num",sa.String(32),primary_key=True))
    op.execute("INSERT INTO alembic_version_skill_publications (version_num) VALUES ('skillpub_0001')")

def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM capability_publications LIMIT 1")).first():
        raise RuntimeError("Refusing to discard durable publication reservations or tombstones.")
    op.drop_table("alembic_version_skill_publications")
    op.drop_table("capability_publications")
