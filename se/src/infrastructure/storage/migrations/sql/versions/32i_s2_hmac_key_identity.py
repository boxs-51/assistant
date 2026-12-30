"""MOD01 S2 HMAC v2 stable identity and rotatable writer digest metadata."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "32i_s2_hmac_key_identity"
down_revision = "32h_s_freeze04_key_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name not in {"postgresql", "sqlite"}:
        raise RuntimeError("HMAC v2 identity requires an approved SQL dialect.")
    op.add_column("chat_request_idempotency",
                  sa.Column("digest_scheme", sa.String(16), nullable=True))
    op.add_column("chat_request_idempotency",
                  sa.Column("mac_key_id", sa.String(64), nullable=True))
    op.add_column("chat_request_idempotency",
                  sa.Column("identity_digest", sa.String(64), nullable=True))
    with op.batch_alter_table("chat_request_idempotency") as batch:
        batch.create_check_constraint(
            "ck_chat_request_idempotency_v2_fields",
            "((digest_scheme IS NULL AND mac_key_id IS NULL AND identity_digest IS NULL) "
            "OR (digest_scheme = 'HMAC_V2' AND mac_key_id IS NOT NULL "
            "AND length(mac_key_id) BETWEEN 1 AND 64 "
            "AND identity_digest IS NOT NULL AND length(identity_digest) = 64))",
        )
    op.create_index(
        "uq_chat_request_idempotency_identity",
        "chat_request_idempotency",
        ["owner_user_id", "endpoint", "identity_digest"],
        unique=True,
        postgresql_where=sa.text("identity_digest IS NOT NULL"),
        sqlite_where=sa.text("identity_digest IS NOT NULL"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        raise RuntimeError(
            "Refusing PostgreSQL HMAC identity downgrade: retained mappings "
            "may depend on the stable anti-replay identity."
        )
    if bind.dialect.name != "sqlite":
        raise RuntimeError("HMAC v2 identity downgrade requires SQLite test data.")
    from sqlalchemy import text
    evidence = bind.execute(text(
        "SELECT 1 FROM chat_request_idempotency "
        "WHERE identity_digest IS NOT NULL LIMIT 1"
    )).scalar_one_or_none()
    if evidence is not None:
        raise RuntimeError(
            "Refusing downgrade while HMAC v2 identity mappings are retained."
        )
    op.drop_index("uq_chat_request_idempotency_identity",
                  table_name="chat_request_idempotency")
    with op.batch_alter_table("chat_request_idempotency") as batch:
        batch.drop_constraint("ck_chat_request_idempotency_v2_fields", type_="check")
        batch.drop_column("identity_digest")
        batch.drop_column("mac_key_id")
        batch.drop_column("digest_scheme")
