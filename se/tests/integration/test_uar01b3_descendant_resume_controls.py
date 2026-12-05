"""Atomic rollback and competing claims for delegated renewable continuation."""
import asyncio
from dataclasses import replace
import pytest
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.runtimes.agent.contracts.resume import resume_plan_fingerprint
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_descendant_resume_claim import graph, seed
from se.tests.integration.test_uar01b3_descendant_waiting import checkpoint_for, wait
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for

@pytest.mark.asyncio
async def test_delegated_resume_claim_cas_rollback(graph, monkeypatch):
    svc, store, old, plan = await seed(graph, "fork", True)
    spec = await spec_for(store, plan)
    before = await svc.get_budget(old.task_id)
    original = AgentRepository.compare_and_set_resume_claim
    async def lose(self, claim_id, expected_revision, expected_state, values):
        if values.get("state") == "CONSUMED":
            return None
        return await original(self, claim_id, expected_revision, expected_state, values)
    monkeypatch.setattr(AgentRepository, "compare_and_set_resume_claim", lose)
    with pytest.raises(ResumeClaimRejected):
        await store.consume_resume_claim(spec)
    row = await store.load_execution(plan.execution_id)
    assert row.state == "WAITING" and row.revision == 3
    assert row.owner_instance_id is None and row.lease_expires_at is None
    assert row.context_state["_uar_fresh_lease"] == old.marker()
    assert (await svc.get_budget(old.task_id)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_task_budget_reservation(old.task_id, "RESUME_EXECUTION", f"{row.id}:3") is None
        assert (await uow.agents.get_resume_claim(spec.claim_id)).state == "CREATED"
        await uow.commit()
    monkeypatch.setattr(AgentRepository, "compare_and_set_resume_claim", original)
    assert (await store.consume_resume_claim(spec)).renewable_lease.lease_generation == 2

@pytest.mark.asyncio
async def test_delegated_resume_race_and_second_generation(graph):
    svc, store, old, plan = await seed(graph, "fork", True)
    before = await svc.get_budget(old.task_id)
    a = await spec_for(store, plan, "race-a", "worker-a")
    b = await spec_for(store, plan, "race-b", "worker-b")
    async def consume(spec):
        try:
            return await store.consume_resume_claim(spec)
        except ResumeClaimRejected:
            return None
    outcomes = await asyncio.gather(consume(a), consume(b))
    winners = [x for x in outcomes if x is not None and not x.already_consumed]
    assert len(winners) == 1
    lease = winners[0].renewable_lease
    assert lease == replace(old, owner_instance_id=lease.owner_instance_id, lease_generation=2)
    row = await store.load_execution(plan.execution_id)
    charged = await svc.get_budget(old.task_id)
    assert charged.active_executions == before.active_executions+1
    assert charged.active_parallel_agents == before.active_parallel_agents+1
    assert not await store.has_active_fresh_execution_lease(row.id, **old.fence())
    v, cp = checkpoint_for(row)
    cp["origin_connection_id"] = row.bound_connection_id
    assert await wait(svc, lease, row, v, cp) == 5
    waiting = await svc.get_budget(old.task_id)
    assert waiting.active_executions == before.active_executions
    assert waiting.active_parallel_agents == before.active_parallel_agents
    second = replace(plan, expected_execution_revision=5, checkpoint_id=cp["checkpoint_id"],
                     target_connection_id="third-connection")
    second = replace(second, plan_fingerprint=resume_plan_fingerprint(second))
    spec = await spec_for(store, second, "race-next", "worker-c")
    resumed = await store.consume_resume_claim(spec)
    new = resumed.renewable_lease
    assert new == replace(old, owner_instance_id="worker-c", lease_generation=3)
    assert not await store.has_active_fresh_execution_lease(row.id, **lease.fence())
    assert await store.has_active_fresh_execution_lease(row.id, **new.fence())
    assert (await svc.get_budget(old.task_id)).active_parallel_agents == charged.active_parallel_agents
    assert (await store.consume_resume_claim(spec)).renewable_lease is None
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.finish_task_scoped_execution(old.task_id, execution_id=row.id,
            source_revision=6, transition_values={"state":"COMPLETED"}, delegated=True, renewable_lease=lease)
    assert await svc.finish_task_scoped_execution(old.task_id, execution_id=row.id,
        source_revision=6, transition_values={"state":"COMPLETED"}, delegated=True, renewable_lease=new) == 7
    final = await svc.get_budget(old.task_id)
    assert final.active_executions == before.active_executions
    assert final.active_parallel_agents == before.active_parallel_agents
    assert final.used_executions == before.used_executions
