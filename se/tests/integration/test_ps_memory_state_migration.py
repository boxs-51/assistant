"""33e additive migration: preserve base Memory and never discard revocation."""
import importlib

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from se.src.infrastructure.storage.models.sql.memory import MemoryRecordRow, PersonalMemoryStateRow


def test_memory_state_migration_is_additive_and_downgrade_fails_closed():
    migration=importlib.import_module("se.src.infrastructure.storage.migrations.sql.versions.33e_personal_memory_state")
    engine=sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            conn.execute(sa.text("PRAGMA foreign_keys=ON"))
            MemoryRecordRow.__table__.create(conn)
            conn.execute(MemoryRecordRow.__table__.insert().values(
                memory_id="a"*64, promotion_authority_id="qa", memory_schema_version=1,
                owner_user_id="qa", source_context_source_id="b"*64, source_ref_json={},
                content_digest="c"*64, canonical_bytes=2, content_json={}, metadata_json={},
                created_at="2026-11-25T00:00:00+00:00"))
            original=conn.execute(sa.select(MemoryRecordRow.__table__)).one()
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                assert conn.execute(sa.select(MemoryRecordRow.__table__)).one()==original
                migration.downgrade()  # empty overlay can be removed
                migration.upgrade()
                with pytest.raises(sa.exc.IntegrityError):
                    conn.execute(PersonalMemoryStateRow.__table__.insert().values(
                        memory_id="a"*64, revision=1, state="REVOKED",
                        correction_text="not allowed",updated_at="qa"))
                conn.execute(PersonalMemoryStateRow.__table__.insert().values(
                    memory_id="a"*64, revision=1, state="REVOKED",updated_at="qa"))
                with pytest.raises(RuntimeError,match="Refusing"):
                    migration.downgrade()
                assert conn.execute(sa.select(MemoryRecordRow.__table__)).one()==original
    finally:
        engine.dispose()
