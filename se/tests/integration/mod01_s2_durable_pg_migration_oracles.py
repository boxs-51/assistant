"""Explicit opt-in PostgreSQL tests of the REAL additive migration operations.

Test uses S2's existing dedicated-empty-loopback DB ownership fixture. It is
not auto-collected. No Main/production DB, no remote endpoint and no global
Alembic upgrade head action are permitted.
"""
from __future__ import annotations

import importlib
from unittest.mock import patch

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from se.tests.integration.mod01_s2_fix02c_durable_pg_red_oracles import (
    _seed_user_and_session,
    isolated_postgres,
)


MIGRATION = importlib.import_module(
    "se.src.infrastructure.storage.migrations.sql.versions."
    "32a_s2_durable_turn_receipts"
)


async def run_migration(session, action):
    """Apply only a pinned migration to a verified fixture connection."""
    assert action in ("upgrade", "downgrade")
    conn = await session.connection()

    def apply(sync):
        context = MigrationContext.configure(sync)
        operations = Operations(context)
        with patch.object(MIGRATION, "op", operations):
            getattr(MIGRATION, action)()

    await conn.run_sync(apply)


@pytest.mark.asyncio
async def test_pg_migration_additive_upgrade_preserves_existing_messages_and_downgrades_when_empty():
    async with isolated_postgres(include_receipts=False) as factory:
        await _seed_user_and_session(factory)
        async with factory() as session:
            await session.execute(text(
                "INSERT INTO messages "
                "(id,session_id,role,content,turn_id,sequence) "
                "VALUES (:id,:session,'user','{}',:turn,1)"
            ), {
                "id": "pg-s2-existing-message",
                "session": "s2-pg-synthetic-session",
                "turn": "pg-s2-existing-turn",
            })
            await session.commit()

        async with factory() as session:
            await run_migration(session, "upgrade")
            await session.commit()

        async with factory() as session:
            tables = (await session.execute(text(
                "SELECT to_regclass('public.chat_turn_receipts'), "
                "to_regclass('public.chat_turn_outputs')"
            ))).one()
            assert all(x is not None for x in tables)
            fk_names = set((await session.execute(text(
                "SELECT c.conname FROM pg_catalog.pg_constraint c "
                "WHERE c.conrelid IN "
                "('chat_turn_receipts'::regclass, 'chat_turn_outputs'::regclass)"
            ))).scalars().all())
            assert {
                "fk_chat_turn_receipts_session",
                "fk_chat_turn_outputs_receipt",
                "fk_chat_turn_outputs_message",
                "pk_chat_turn_receipts",
                "pk_chat_turn_outputs",
                "uq_chat_turn_outputs_message_id",
            } <= fk_names
            assert (await session.execute(text(
                "SELECT COUNT(*) FROM messages "
                "WHERE id='pg-s2-existing-message'"
            ))).scalar_one() == 1
            await session.rollback()

        async with factory() as session:
            await run_migration(session, "downgrade")
            await session.commit()
        async with factory() as session:
            assert (await session.execute(text(
                "SELECT to_regclass('public.chat_turn_receipts')"
            ))).scalar_one() is None
            assert (await session.execute(text(
                "SELECT COUNT(*) FROM messages "
                "WHERE id='pg-s2-existing-message'"
            ))).scalar_one() == 1
            await session.rollback()


@pytest.mark.asyncio
async def test_pg_migration_nonempty_downgrade_refused_without_erasing_receipt():
    async with isolated_postgres(include_receipts=False) as factory:
        await _seed_user_and_session(factory)
        async with factory() as session:
            await run_migration(session, "upgrade")
            await session.commit()

        async with factory() as session:
            await session.execute(text(
                "INSERT INTO chat_turn_receipts "
                "(session_id,turn_id,owner_user_id,request_hash,state) "
                "VALUES (:session,:turn,:owner,:hash,:state)"
            ), {
                "session": "s2-pg-synthetic-session",
                "turn": "pg-s2-committed-turn",
                "owner": "s2-pg-synthetic-owner",
                "hash": "a"*64,
                "state": "REQUEST_PERSISTED",
            })
            await session.commit()

        async with factory() as session:
            with pytest.raises(RuntimeError, match="Refusing durable-turn downgrade"):
                await run_migration(session, "downgrade")
            await session.rollback()
        async with factory() as session:
            count = (await session.execute(text(
                "SELECT COUNT(*) FROM chat_turn_receipts "
                "WHERE turn_id='pg-s2-committed-turn'"
            ))).scalar_one()
            assert count == 1
            assert (await session.execute(text(
                "SELECT to_regclass('public.chat_turn_outputs')"
            ))).scalar_one() is not None
            await session.rollback()
        # The shared isolated fixture drops only test-created tables after
        # verifying the database was empty and owned by the test-only role.
