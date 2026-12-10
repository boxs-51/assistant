"""B5 marked Task PG parity, gated exclusively by R14-PG01 isolated DB fixture.

No SQLite fallback. Requires explicit dedicated local PostgreSQL opt-in.
Reuse existing B5 behavior tests without duplicating their assertions.
"""

import pytest
import pytest_asyncio

from se.src.domain.schemas.task_budget import TaskBudgetPolicy
from se.src.runtimes.agent.task_budget import TaskBudgetService
from se.tests.integration.test_r8_d_atomic_fork_consume import _limits
from se.tests.integration.test_r14_pg01_postgres_races import _postgres_store
from se.tests.integration import test_b5_marked_lease_takeover as b5


@pytest_asyncio.fixture
async def b5_pg_graph():
    async with _postgres_store() as (sessions, factory, store):
        service = TaskBudgetService(
            factory, default_limits=_limits(),
            default_policy=TaskBudgetPolicy(version="uar-lineage"),
        )
        yield sessions, service, store


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "e_takeover", "e_replay", "e_rollback", "e_aba",
    "e_duplicate", "f1_plan", "f2_renew", "f3_reuse",
])
async def test_b5_marked_task_postgres_parity(b5_pg_graph, monkeypatch, case):
    """Passes only on PG01-owned empty DB with real SQL locks and cleanup."""
    fn = {
        "e_takeover": b5.test_b5_expired_marked_task_takeover_emits_proven_recovery_receipt,
        "e_replay": b5.test_b5_marked_takeover_replay_preserves_single_release,
        "e_rollback": b5.test_b5_marked_takeover_lost_final_cas_rolls_back_all,
        "e_aba": b5.test_b5_marked_takeover_rejects_stale_generation_aba,
        "e_duplicate": b5.test_b5_e_duplicate_recoverers_one_release_no_quota_drift,
        "f1_plan": b5.test_b5_f1_rebuilds_marked_source_recovery_plan_after_takeover,
        "f2_renew": b5.test_b5_f2_recovery_reissues_marked_renewable_runner_not_legacy,
        "f3_reuse": b5.test_b5_f3_reuses_committed_r6_results_without_new_driver_send,
    }[case]
    if case == "e_rollback":
        await fn(b5_pg_graph, monkeypatch)
    else:
        await fn(b5_pg_graph)
