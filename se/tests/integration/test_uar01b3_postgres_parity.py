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
