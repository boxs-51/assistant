"""B3 renewable SQL parity on explicitly isolated PostgreSQL; no fallback."""
import pytest
import pytest_asyncio
from sqlalchemy import insert
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord
from se.tests.integration.test_r14_pg01_postgres_races import _postgres_store
from se.tests.integration.test_uar01b3_renewable_task_budget import (
    test_task_budget_competing_root_admission_one_winner as _root_race,
)
from se.tests.integration.test_uar01b3_renewable_resume_claim import (
    test_task_budget_waiting_resume_claim_atomic_and_replay as _resume_replay,
    test_task_budget_waiting_resume_claim_rollback as _resume_rollback,
    test_task_budget_waiting_resume_claim_competing_claims as _resume_race,
)


@pytest_asyncio.fixture
async def pg_store():
    async with _postgres_store() as (sessions, _, store):
        async with sessions() as db:
            assert db.get_bind().dialect.name == "postgresql"
            await db.execute(insert(AgentSessionRecord), [
                dict(id="session-task-race", owner_user_id="user-r8-b"),
                dict(id="session-task-finish", owner_user_id="user-r8-b"),
            ])
            await db.commit()
        yield store


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["root_race", "resume_replay", "resume_rollback", "resume_race"])
async def test_pg_b3_renewable_contract(pg_store, case, monkeypatch):
    if case == "resume_rollback":
        await _resume_rollback(pg_store, monkeypatch)
    else:
        await {"root_race": _root_race, "resume_replay": _resume_replay,
               "resume_race": _resume_race}[case](pg_store)


@pytest.mark.asyncio
async def test_pg_renewable_root_expiry_records_one_capacity_release(pg_store):
    from se.tests.integration.test_r12_h1a_stale_running_evacuation import (
        _control_plane,
        _expire_renewable_fixture,
    )
    from se.tests.integration.test_uar01b3_renewable_task_finish import root

    service, lease, source = await root(pg_store)
    assert (await service.get_budget(lease.task_id)).active_executions == 1
    expiry = await _expire_renewable_fixture(pg_store, source.id)
    recovery = _control_plane(pg_store, service)
    report = await recovery.sweep_once()
    assert (report.failed, report.waiting, report.deferred) == (1, 0, 0), report
    saved = await pg_store.load_execution(source.id)
    assert saved.state == "FAILED" and saved.revision == source.revision + 1
    assert saved.lease_generation == lease.lease_generation
    assert saved.owner_instance_id is None and saved.lease_expires_at is None
    receipt = saved.context_state["r12_h1a_terminal_receipt_v1"]
    assert receipt["observed_lease_expires_at"] == expiry.isoformat()
    before_recheck = await service.get_budget(lease.task_id)
    assert (before_recheck.active_executions, before_recheck.used_executions) == (0, 1)
    assert (await recovery.sweep_once()).observed == 0
    assert (await service.get_budget(lease.task_id)).revision == before_recheck.revision
