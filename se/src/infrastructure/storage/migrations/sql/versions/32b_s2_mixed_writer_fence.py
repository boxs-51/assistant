"""Add a PostgreSQL hard fence for mixed-version chat Message writers.

Revision ID: 32b_s2_mixed_writer_fence
Revises: 32a_s2_durable_turn_receipts

Source-only migration. Does not enable durable routing; no historical backfill.
PostgreSQL blocks legacy INSERTs into receipt-owned turns and rejects ALL
Message identity/origin UPDATEs to prevent legacy reclassification. SQLite
receives only the nullable column for offline/application compatibility; it
does NOT claim any database-level mixed-writer enforcement.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "32b_s2_mixed_writer_fence"
down_revision: Union[str, None] = "32a_s2_durable_turn_receipts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TRIGGER = "s2_guard_message_durable_origin_v1_trg"
_FUNCTION = "public.s2_guard_message_durable_origin_v1"

# VOLATILE ensures receipt lookup is evaluated at trigger execution time:
# after SELECT FOR UPDATE waits for the Session-row writer transaction.
# Exact PostgreSQL isolation/visibility is still a mandatory live test gate.
_PG_TRIGGER_FUNCTION = """
CREATE FUNCTION public.s2_guard_message_durable_origin_v1()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
SECURITY INVOKER
SET search_path = pg_catalog, public
AS $s2_guard$
DECLARE
    has_receipt boolean;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        -- PostgreSQL has already locked OLD Message before a row-level
        -- BEFORE UPDATE trigger fires. Reject reclassification immediately:
        -- acquiring the parent Session here could invert Session->Message.
        -- Using BEFORE UPDATE (not UPDATE OF columns) also detects changes
        -- to NEW made by an earlier row-level BEFORE UPDATE trigger.
        IF NEW.session_id IS DISTINCT FROM OLD.session_id
            OR NEW.turn_id IS DISTINCT FROM OLD.turn_id
            OR NEW.durable_writer_marker IS DISTINCT FROM OLD.durable_writer_marker
        THEN
            RAISE EXCEPTION USING
                ERRCODE = 'PZ203',
                MESSAGE = 'Message identity/origin is immutable';
        END IF;
        RETURN NEW;
    END IF;

    -- Only the versioned server-origin marker is recognized. It is NOT
    -- an authorization capability; the caller must still pass admission.
    IF NEW.durable_writer_marker IS NOT NULL
        AND NEW.durable_writer_marker <> 'S2_DURABLE_V1'
    THEN
        RAISE EXCEPTION USING
            ERRCODE = 'PZ202',
            MESSAGE = 'Unknown durable writer marker';
    END IF;

    -- Shared with old SessionRepository sequence UPDATE and new durable
    -- request ownership/claim: parent Session row is the serialization key.
    PERFORM 1 FROM public.sessions
        WHERE id = NEW.session_id
        FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING
            ERRCODE = 'PZ202',
            MESSAGE = 'Message parent Session is unavailable';
    END IF;

    -- PL/pgSQL VOLATILE statements under READ COMMITTED receive a fresh
    -- snapshot after the parent lock wait. Prove on the isolated PG test.
    SELECT EXISTS (
        SELECT 1 FROM public.chat_turn_receipts
        WHERE session_id = NEW.session_id
          AND turn_id = NEW.turn_id
    ) INTO has_receipt;

    IF has_receipt AND NEW.durable_writer_marker IS DISTINCT FROM 'S2_DURABLE_V1' THEN
        RAISE EXCEPTION USING
            ERRCODE = 'PZ201',
            MESSAGE = 'Legacy Message cannot enter a durable turn';
    END IF;
    IF NOT has_receipt AND NEW.durable_writer_marker IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = 'PZ202',
            MESSAGE = 'Durable Message requires a committed or in-flight receipt';
    END IF;
    RETURN NEW;
END;
$s2_guard$
"""

_PG_TRIGGER = """
CREATE TRIGGER s2_guard_message_durable_origin_v1_trg
BEFORE INSERT OR UPDATE ON public.messages
FOR EACH ROW
EXECUTE FUNCTION public.s2_guard_message_durable_origin_v1()
"""


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name not in ("postgresql", "sqlite"):
        raise RuntimeError("32b mixed-writer migration dialect unavailable")

    # No default: old ORM versions must produce NULL without modification.
    op.add_column(
        "messages",
        sa.Column("durable_writer_marker", sa.String(length=24), nullable=True),
    )
    if bind.dialect.name == "postgresql":
        # Fixed object names/schema; no SECURITY DEFINER, trigger disable,
        # dynamic SQL, global session flags or privileged bypass.
        op.execute(sa.text(_PG_TRIGGER_FUNCTION))
        op.execute(sa.text(_PG_TRIGGER))


def downgrade() -> None:
    """Refusing destructive downgrade while durable evidence or writers exist.

    Runtime rollback retains the schema/trigger. PostgreSQL cannot attest
    drained external workers from within a single Alembic process; therefore
    physical 32b->32a rollback always requires a separate operator-reviewed
    offline procedure. This method never silently removes a live SQL fence.
    """
    bind = op.get_bind()
    if bind.dialect.name not in ("postgresql", "sqlite"):
        raise RuntimeError("32b mixed-writer downgrade dialect unavailable")
    for sql in (
        "SELECT 1 FROM chat_turn_receipts LIMIT 1",
        "SELECT 1 FROM chat_turn_outputs LIMIT 1",
        "SELECT 1 FROM messages WHERE durable_writer_marker IS NOT NULL LIMIT 1",
    ):
        if bind.execute(sa.text(sql)).scalar_one_or_none() is not None:
            raise RuntimeError(
                "Refusing 32b downgrade: durable receipts/outputs/markers "
                "require retention and explicit rollback review."
            )
    # Do not let even an empty Postgres schema lose the trigger without
    # externally verified zero active writers and Owner-approved cutover.
    if bind.dialect.name == "postgresql":
        raise RuntimeError(
            "Refusing automatic PostgreSQL 32b downgrade: "
            "offline writer-drain attestation and retention review required."
        )
    # SQLite never installed a hard fence, and is only an offline test lane.
    op.drop_column("messages", "durable_writer_marker")
