"""S-FREEZE-03: canonical Auth epoch monotonicity and deterministic grant locks.

Linear child of 32f. Source only; NO role privilege GRANT auto-apply.
Review the explicit GRANT plan in sql_contracts/chat_permissions.py and
run on an isolated PG Test only after separately authorized cutover.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "32g_s_freeze03_sql_grant_contract"
down_revision = "32f_s_freeze02_recovery_binding"
branch_labels = None
depends_on = None

_POSTGRES_EPOCH_FENCE = """
CREATE FUNCTION public.s2_cr02_monotonic_grant_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $epoch$
BEGIN
    -- SECURITY INVOKER requires UPDATE(auth_grant_epoch) on members.
    -- Never allow an invoker to roll an epoch back after a role revoke.
    IF NEW.auth_grant_epoch IS DISTINCT FROM OLD.auth_grant_epoch + 1 THEN
        RAISE EXCEPTION USING ERRCODE = 'PZ204',
            MESSAGE = 'Canonical grant epoch must advance exactly once';
    END IF;
    RETURN NEW;
END;
$epoch$
"""
_POSTGRES_EPOCH_TRIGGER = """
CREATE TRIGGER s2_cr02_monotonic_grant_epoch_trg
BEFORE UPDATE OF auth_grant_epoch ON public.members
FOR EACH ROW EXECUTE FUNCTION public.s2_cr02_monotonic_grant_epoch()
"""

# Roles touched by a permission mutation can share many members. The helper
# obtains every affected Member row in the same canonical key order before
# bumping its grant epoch; never UPDATE a set in unspecified row order.
_POSTGRES_SORTED_GRANT_EPOCH = """
CREATE FUNCTION public.s2_cr02_bump_role_members(target_role_id text)
RETURNS void LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $role$
DECLARE target record;
BEGIN
    FOR target IN
        SELECT m.organization_id, m.user_id
        FROM public.members m
        WHERE EXISTS (
            SELECT 1 FROM public.member_roles mr
            WHERE mr.member_organization_id = m.organization_id
              AND mr.member_user_id = m.user_id
              AND mr.role_id = target_role_id
        )
        ORDER BY m.organization_id, m.user_id
        FOR UPDATE OF m
    LOOP
        UPDATE public.members SET auth_grant_epoch = auth_grant_epoch + 1
        WHERE organization_id = target.organization_id
          AND user_id = target.user_id;
    END LOOP;
END;
$role$
"""
_POSTGRES_SORTED_PERMISSION_EPOCH = """
CREATE FUNCTION public.s2_cr02_bump_permission_members(target_permission_id text)
RETURNS void LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $permission$
DECLARE target record;
BEGIN
    FOR target IN
        SELECT m.organization_id, m.user_id
        FROM public.members m
        WHERE EXISTS (
            SELECT 1
            FROM public.member_roles mr
            JOIN public.role_permissions rp ON rp.role_id = mr.role_id
            WHERE mr.member_organization_id = m.organization_id
              AND mr.member_user_id = m.user_id
              AND rp.permission_id = target_permission_id
        )
        ORDER BY m.organization_id, m.user_id
        FOR UPDATE OF m
    LOOP
        UPDATE public.members SET auth_grant_epoch = auth_grant_epoch + 1
        WHERE organization_id = target.organization_id
          AND user_id = target.user_id;
    END LOOP;
END;
$permission$
"""

_REPLACE_ROLE_PERMISSION = """
CREATE OR REPLACE FUNCTION public.s2_cr02_role_permission_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $cr02$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION USING ERRCODE = 'PZ204',
            MESSAGE = 'Role permission reassignment must delete then insert';
    END IF;
    IF TG_OP = 'INSERT' THEN
        PERFORM public.s2_cr02_bump_role_members(NEW.role_id);
    ELSE
        PERFORM public.s2_cr02_bump_role_members(OLD.role_id);
    END IF;
    RETURN NULL;
END;
$cr02$
"""
_REPLACE_ROLE = """
CREATE OR REPLACE FUNCTION public.s2_cr02_role_definition_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $cr02$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name
       OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
    THEN
        PERFORM public.s2_cr02_bump_role_members(NEW.id);
    END IF;
    RETURN NULL;
END;
$cr02$
"""
_REPLACE_PERMISSION = """
CREATE OR REPLACE FUNCTION public.s2_cr02_permission_definition_epoch()
RETURNS trigger LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public AS $cr02$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name THEN
        PERFORM public.s2_cr02_bump_permission_members(NEW.id);
    END IF;
    RETURN NULL;
END;
$cr02$
"""

def upgrade():
    dialect = op.get_bind().dialect.name
    if dialect not in {"postgresql", "sqlite"}:
        raise RuntimeError("S-FREEZE-03 migration requires PostgreSQL/SQLite.")
    if dialect == "postgresql":
        for statement in (
            _POSTGRES_EPOCH_FENCE, _POSTGRES_EPOCH_TRIGGER,
            _POSTGRES_SORTED_GRANT_EPOCH, _POSTGRES_SORTED_PERMISSION_EPOCH,
            _REPLACE_ROLE_PERMISSION, _REPLACE_ROLE, _REPLACE_PERMISSION,
        ):
            op.execute(sa.text(statement))

def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        raise RuntimeError(
            "Refusing S-FREEZE-03 PG downgrade without owner-reviewed "
            "active-writer drain, SQL role privilege and grant-epoch audit."
        )
    if op.get_bind().dialect.name != "sqlite":
        raise RuntimeError("S-FREEZE-03 migration dialect unavailable.")
    # SQLite never installed the PG-only trigger/function authority.
