"""Renewable root ResumeClaim authority, isolated SQL; no dispatch/handoff."""
import asyncio
from dataclasses import replace
from datetime import timedelta
import pytest
from se.src.runtimes.agent.contracts.resume import ResumeClaimConsumeSpec, resume_plan_fingerprint
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.tests.integration.test_uar01b3_renewable_task_finish import store, root, finish
from se.tests.integration.test_uar01b3_projection_fence import waiting_values
from se.tests.integration.test_r7_f_resume_claim_atomicity import _plan, _intent, CLIENT, K1
from se.tests.integration.test_uar01b_fresh_lease import now

async def seed(store):
    svc, lease, row = await root(store)
    v, cp = waiting_values(row)
    cp.update(task_id=row.task_id, branch_id=row.branch_id, origin_client_id=CLIENT,
              origin_connection_id=K1)
    await finish(svc, lease, v, checkpoint_values=cp)
    plan = replace(_plan(), execution_id=row.id, checkpoint_id=cp["checkpoint_id"],
        task_id=row.task_id, branch_id=row.branch_id, session_id=row.session_id,
        agent_id=row.agent_id, correlation_id=row.correlation_id, iteration=0,
        remaining_active_budget_seconds=10.0, target_user_id="user-r8-b",
        ordered_tool_call_ids=(), invocation_actions=(), transcript_snapshot=())
    plan = replace(plan, plan_fingerprint=resume_plan_fingerprint(plan))
    return svc, lease, plan

async def spec_for(store, plan, key="resume-a", owner="worker-b"):
    claim = await store.get_or_create_resume_claim(_intent(plan, key, expires_at=now()+timedelta(minutes=10)))
    return ResumeClaimConsumeSpec(plan=plan, claim_id=claim.claim_id,
        resume_request_id=key, expected_claim_revision=claim.revision, now_utc=now(),
        lease_owner_instance_id=owner, lease_seconds=120)

@pytest.mark.asyncio
async def test_task_budget_waiting_resume_claim_atomic_and_replay(store):
    svc, old, plan = await seed(store)
    spec = await spec_for(store, plan)
    result = await store.consume_resume_claim(spec)
    lease = result.renewable_lease
    assert not result.already_consumed and lease.lease_generation == old.lease_generation + 1
    assert lease.owner_instance_id == "worker-b" and lease.task_id == old.task_id
    assert lease.branch_id == old.branch_id and lease.task_budget_incarnation_generation == old.task_budget_incarnation_generation
    row = await store.load_execution(plan.execution_id)
    assert row.state == "RUNNING" and row.revision == 3
    assert row.context_state["_uar_fresh_lease"] == lease.marker()
    assert await store.has_active_fresh_execution_lease(row.id, **lease.fence())
    assert not await store.has_active_fresh_execution_lease(row.id, **old.fence())
    b = await svc.get_budget(old.task_id)
    assert b.active_executions == b.used_executions == 1
    replay = await store.consume_resume_claim(spec)
    assert replay.already_consumed and replay.renewable_lease is None
    assert (await svc.get_budget(old.task_id)).revision == b.revision
    assert (await store.load_execution(row.id)).lease_expires_at == row.lease_expires_at
    assert await svc.finish_task_scoped_execution(old.task_id, execution_id=row.id,
        source_revision=3, transition_values={"state":"COMPLETED"}, delegated=False, renewable_lease=lease) == 4
    assert (await svc.get_budget(old.task_id)).active_executions == 0

@pytest.mark.asyncio
async def test_task_budget_waiting_resume_claim_rollback(store, monkeypatch):
    svc, lease, plan = await seed(store)
    spec = await spec_for(store, plan)
    original = AgentRepository.compare_and_set_resume_claim
    async def lose(self, claim_id, expected_revision, expected_state, values):
        if values.get("state") == "CONSUMED":
            return None
        return await original(self, claim_id, expected_revision, expected_state, values)
    monkeypatch.setattr(AgentRepository, "compare_and_set_resume_claim", lose)
    with pytest.raises(ResumeClaimRejected):
        await store.consume_resume_claim(spec)
    row = await store.load_execution(plan.execution_id)
    assert row.state == "WAITING" and row.revision == 2 and row.owner_instance_id is None
    assert row.context_state["_uar_fresh_lease"] == lease.marker()
    assert (await svc.get_budget(lease.task_id)).active_executions == 0
    async with store.uow_factory() as uow:
        assert await uow.agents.get_task_budget_reservation(lease.task_id, "RESUME_EXECUTION", f"{row.id}:2") is None
        assert (await uow.agents.get_resume_claim(spec.claim_id)).state == "CREATED"
        await uow.commit()

@pytest.mark.asyncio
async def test_task_budget_waiting_resume_claim_competing_claims(store):
    svc, lease, plan = await seed(store)
    a = await spec_for(store, plan, "resume-a", "worker-a")
    b = await spec_for(store, plan, "resume-b", "worker-b")
    async def consume(spec):
        try:
            return await store.consume_resume_claim(spec)
        except ResumeClaimRejected:
            return None
    results = await asyncio.gather(consume(a), consume(b))
    winners = [r for r in results if r is not None and not r.already_consumed]
    assert len(winners) == 1 and winners[0].renewable_lease is not None
    row = await store.load_execution(plan.execution_id)
    assert row.revision == 3 and row.lease_generation == 2
    assert row.owner_instance_id == winners[0].renewable_lease.owner_instance_id
    assert (await svc.get_budget(lease.task_id)).active_executions == 1

@pytest.mark.asyncio
async def test_task_budget_waiting_resume_claim_requires_explicit_authority(store):
    svc, old, plan = await seed(store)
    spec = await spec_for(store, plan)
    with pytest.raises(ResumeClaimRejected):
        await store.consume_resume_claim(replace(spec, lease_owner_instance_id=None, lease_seconds=None))
    async with store.uow_factory() as uow:
        assert await uow.agents.compare_and_set_waiting_execution(
            plan.execution_id, 2, plan.checkpoint_id, "CONNECTION", {"state": "RUNNING"}) is None
        assert (await uow.agents.get_resume_claim(spec.claim_id)).state == "CREATED"
        await uow.rollback()
    assert (await svc.get_budget(old.task_id)).active_executions == 0
    assert (await store.load_execution(plan.execution_id)).state == "WAITING"
    assert (await store.consume_resume_claim(spec)).renewable_lease.lease_generation == 2
