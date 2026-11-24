"""CR-02: version the existing Auth membership grant rows.

Revision: 32d_s2_auth_grant_epoch, parent 32c_s2_chat_lifecycle_source.
SOURCE ONLY. Real PostgreSQL triggers and lock interactions require a separate
attested TEST database and explicit migration approval. SQLite test lane gets
the schema but no inter-process revocation fence.
"""
from __future__ import annotations
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "32d_s2_auth_grant_epoch"
down_revision: Union[str, None] = "32c_s2_chat_lifecycle_source"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# These are independent statements, compatible with asyncpg prepared EXECUTE.
# Existing Auth membership tables are authoritative, not a shadow grant store.
_SQL_FUNCTION_MEMBER_ROLE = """
CREATE FUNCTION public.s2_cr02_member_role_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $cr02$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION USING ERRCODE = 'PZ204',
            MESSAGE = 'Member role reassignment must be delete then insert';
    END IF;
    IF TG_OP = 'INSERT' THEN
        UPDATE public.members
           SET auth_grant_epoch = auth_grant_epoch + 1
         WHERE organization_id = NEW.member_organization_id
           AND user_id = NEW.member_user_id;
    ELSE
        UPDATE public.members
           SET auth_grant_epoch = auth_grant_epoch + 1
         WHERE organization_id = OLD.member_organization_id
           AND user_id = OLD.member_user_id;
    END IF;
    RETURN NULL;
END;
$cr02$
"""
_SQL_FUNCTION_ROLE_PERMISSION = """
CREATE FUNCTION public.s2_cr02_role_permission_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $cr02$
DECLARE affected_role text;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION USING ERRCODE = 'PZ204',
            MESSAGE = 'Role permission reassignment must be delete then insert';
    END IF;
    IF TG_OP = 'INSERT' THEN
        affected_role := NEW.role_id;
    ELSE
        affected_role := OLD.role_id;
    END IF;
    UPDATE public.members m
       SET auth_grant_epoch = auth_grant_epoch + 1
     WHERE EXISTS (
        SELECT 1 FROM public.member_roles mr
         WHERE mr.member_organization_id = m.organization_id
           AND mr.member_user_id = m.user_id
           AND mr.role_id = affected_role
     );
    RETURN NULL;
END;
$cr02$
"""
_SQL_FUNCTION_ROLE_DEFINITION = """
CREATE FUNCTION public.s2_cr02_role_definition_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $cr02$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name
        OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
    THEN
        UPDATE public.members m
           SET auth_grant_epoch = auth_grant_epoch + 1
         WHERE EXISTS (
            SELECT 1 FROM public.member_roles mr
             WHERE mr.member_organization_id = m.organization_id
               AND mr.member_user_id = m.user_id
               AND mr.role_id = NEW.id
         );
    END IF;
    RETURN NULL;
END;
$cr02$
"""
_SQL_FUNCTION_PERMISSION_DEFINITION = """
CREATE FUNCTION public.s2_cr02_permission_definition_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $cr02$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name THEN
        UPDATE public.members m
           SET auth_grant_epoch = auth_grant_epoch + 1
         WHERE EXISTS (
            SELECT 1 FROM public.member_roles mr
            JOIN public.role_permissions rp ON rp.role_id = mr.role_id
             WHERE mr.member_organization_id = m.organization_id
               AND mr.member_user_id = m.user_id
               AND rp.permission_id = NEW.id
         );
    END IF;
    RETURN NULL;
END;
$cr02$
"""
_TRIGGER_STATEMENTS = (
    """CREATE TRIGGER s2_cr02_member_role_epoch_trg
        AFTER INSERT OR UPDATE OR DELETE ON public.member_roles
        FOR EACH ROW EXECUTE FUNCTION public.s2_cr02_member_role_epoch()""",
    """CREATE TRIGGER s2_cr02_role_permission_epoch_trg
        AFTER INSERT OR UPDATE OR DELETE ON public.role_permissions
        FOR EACH ROW EXECUTE FUNCTION public.s2_cr02_role_permission_epoch()""",
    """CREATE TRIGGER s2_cr02_role_definition_epoch_trg
        AFTER UPDATE ON public.roles
        FOR EACH ROW EXECUTE FUNCTION public.s2_cr02_role_definition_epoch()""",
    """CREATE TRIGGER s2_cr02_permission_definition_epoch_trg
        AFTER UPDATE ON public.permissions
        FOR EACH ROW EXECUTE FUNCTION public.s2_cr02_permission_definition_epoch()""",
)
_FUNCTIONS = (
    _SQL_FUNCTION_MEMBER_ROLE,
    _SQL_FUNCTION_ROLE_PERMISSION,
    _SQL_FUNCTION_ROLE_DEFINITION,
    _SQL_FUNCTION_PERMISSION_DEFINITION,
)
_POSTGRES_TRIGGERS = "\n".join((*_FUNCTIONS, *_TRIGGER_STATEMENTS))


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name not in ("postgresql", "sqlite"):
        raise RuntimeError("Unsupported CR-02 migration dialect.")
    op.add_column("members", sa.Column(
        "auth_grant_epoch", sa.BigInteger(), nullable=False,
        server_default="0",
    ))
    op.add_column("chat_turn_receipts", sa.Column(
        "admitted_agent_id", sa.String(255), nullable=True,
    ))
    op.add_column("chat_turn_receipts", sa.Column(
        "active_agent_id", sa.String(255), nullable=True,
    ))
    op.add_column("chat_turn_receipts", sa.Column(
        "active_grant_epoch", sa.BigInteger(), nullable=True,
    ))
    op.add_column("chat_turn_receipts", sa.Column(
        "active_grant_organization_id", sa.String(255), nullable=True,
    ))
    if bind.dialect.name == "postgresql":
        for statement in (*_FUNCTIONS, *_TRIGGER_STATEMENTS):
            op.execute(sa.text(statement))


def downgrade() -> None:
    """Refuse automatic production downgrade without a verified writer drain."""
    bind = op.get_bind()
    if bind.dialect.name not in ("postgresql", "sqlite"):
        raise RuntimeError("Unsupported CR-02 migration dialect.")
    if bind.dialect.name == "postgresql":
        raise RuntimeError(
            "Refusing CR-02 downgrade: existing membership revoke fences "
            "and active durable workers require separate owner review."
        )
    if bind.execute(sa.text(
        "SELECT 1 FROM chat_turn_receipts WHERE active_grant_epoch "
        "IS NOT NULL LIMIT 1"
    )).scalar_one_or_none() is not None:
        raise RuntimeError("Refusing CR-02 rollback while grant receipts exist.")
    op.drop_column("chat_turn_receipts", "active_grant_organization_id")
    op.drop_column("chat_turn_receipts", "active_grant_epoch")
    op.drop_column("chat_turn_receipts", "active_agent_id")
    op.drop_column("chat_turn_receipts", "admitted_agent_id")
    op.drop_column("members", "auth_grant_epoch")
