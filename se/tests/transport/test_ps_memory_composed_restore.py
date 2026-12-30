"""Same synthetic Owner Memory and CAS data through storage reopen/restore."""
import asyncio
from contextlib import asynccontextmanager, closing
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.config.schemas import DriverConfig
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.infrastructure.storage.drivers.sqlite.driver import SQLiteDriver
from se.src.infrastructure.storage.services.personal_memory_read import PersonalMemorySelection
from se.src.personal_storage import backup_personal_bundle, restore_personal_bundle
from se.src.transport.gateway.api.v1 import session_router as api
from se.tests.integration import test_ctx_f5_3i_b5_tool_response_payload_memory_promotion as lineage
from se.tests.transport.test_ps_f05_sql_cas_bundle_red import seeded_sql_and_cas, OWNER_ID, PAYLOAD


@pytest.mark.asyncio
async def test_memory_restore(tmp_path, monkeypatch):
    db, assets, key, _ = await asyncio.to_thread(seeded_sql_and_cas, tmp_path)
    monkeypatch.setattr(lineage, "OWNER", OWNER_ID)
    owner = Identity(user_id=OWNER_ID, auth_type="jwt")
    sid = lineage.SESSION_ID

    @asynccontextmanager
    async def opened(path):
        driver = SQLiteDriver(DriverConfig(enabled=True, required=True,
                                           options={"path": path.as_posix()}))
        try:
            yield SimpleNamespace(uow_factory=lambda: SqlAlchemyUnitOfWork(driver),
                                  personal_agent_durability=True), driver
        finally:
            await driver.disconnect()

    async with opened(db) as (c, driver):
        await lineage._seed_lineage(driver.get_session)
        record = await lineage._service(driver.get_session, lambda: "qa-restore").promote(
            source_ref=lineage._source_ref(), owner_user_id=OWNER_ID)
        mid = record.memory_id
        await api.update_owned_session_memory(sid, mid, api.PersonalMemoryUpdate(
            expected_revision=0, action="correct", content="QA correction"), owner, c)

    async def corrected(c):
        detail = await api.read_owned_session_memory(sid, mid, owner, c)
        assert (detail["revision"], detail["state"], detail["content"]) == (1, "CORRECTED", "QA correction")
        assert detail["original_content_digest"] == record.content_digest
        selection = PersonalMemorySelection(c.uow_factory)
        assert (await selection.resolve(owner, sid, [{"memory_id": mid, "expected_revision": 1}]))[0]["content"] == "QA correction"
        with pytest.raises(PermissionError):
            await selection.resolve(owner, sid, [{"memory_id": mid, "expected_revision": 0}])

    async with opened(db) as (c, _):
        await corrected(c)

    async def restore(source_db, source_assets, label):
        bundle = tmp_path / (label + ".bundle")
        target_db = tmp_path / (label + ".sqlite")
        target_assets = tmp_path / (label + "-assets")
        await asyncio.to_thread(backup_personal_bundle, source_db, source_assets,
                                bundle, writers_quiesced=True)
        await asyncio.to_thread(restore_personal_bundle, bundle, target_db, target_assets)
        assert (target_assets / key).read_bytes() == PAYLOAD
        with closing(sqlite3.connect(target_db)) as sql:
            assert sql.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert sql.execute("PRAGMA foreign_key_check").fetchall() == []
            assert sql.execute("SELECT content_digest FROM memory_records WHERE memory_id=?", (mid,)).fetchone() == (record.content_digest,)
            assert sql.execute("SELECT count(*) FROM agent_tool_results WHERE id=?", (lineage.RESULT_ID,)).fetchone() == (1,)
        return target_db, target_assets

    db2, assets2 = await restore(db, assets, "corrected")
    async with opened(db2) as (c, _):
        await corrected(c)
        revoked = await api.update_owned_session_memory(sid, mid, api.PersonalMemoryUpdate(
            expected_revision=1, action="revoke"), owner, c)
        assert (revoked["revision"], revoked["state"]) == (2, "REVOKED")

    db3, _ = await restore(db2, assets2, "revoked")
    with closing(sqlite3.connect(db3)) as sql:
        assert sql.execute("SELECT revision,state FROM personal_memory_states WHERE memory_id=?", (mid,)).fetchone() == (2, "REVOKED")
    async with opened(db3) as (c, _):
        assert await api.list_owned_session_memory(sid, owner, c) == []
        with pytest.raises(HTTPException) as denied:
            await api.read_owned_session_memory(sid, mid, owner, c)
        assert denied.value.status_code == 404
        selection = PersonalMemorySelection(c.uow_factory)
        for rev in (0, 1, 2):
            with pytest.raises(PermissionError):
                await selection.resolve(owner, sid, [{"memory_id": mid, "expected_revision": rev}])
