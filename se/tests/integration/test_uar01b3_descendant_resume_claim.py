"""Lineage-aware renewable ResumeClaim over real descendant admissions."""
import asyncio
from dataclasses import replace
import pytest
from se.src.runtimes.agent.contracts.resume import resume_plan_fingerprint
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.tests.integration.test_uar01b3_descendant_waiting import graph, active_descendant, checkpoint_for, wait
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
from se.tests.integration.test_r7_f_resume_claim_atomicity import _plan

async def seed(graph, kind, delegated):
    svc, store, lease, row, identity = await active_descendant(graph, kind, delegated)
    v, cp = checkpoint_for(row)
    await wait(svc, lease, row, v, cp)
    return svc, store, lease, plan_for_waiting(row, cp, identity)

def plan_for_waiting(row, cp, identity):
    plan = replace(_plan(revision=row.revision+1), execution_id=row.id,
        checkpoint_id=cp["checkpoint_id"], task_id=row.task_id, branch_id=row.branch_id,
        session_id=row.session_id, agent_id=row.agent_id, correlation_id=row.correlation_id,
        parent_execution_id=row.parent_execution_id, retry_of_execution_id=row.retry_of_execution_id,
        base_execution_id=row.base_execution_id, base_checkpoint_id=row.base_checkpoint_id,
        iteration=0, remaining_active_budget_seconds=10.0, target_user_id=identity.user_id,
        ordered_tool_call_ids=(), invocation_actions=(), transcript_snapshot=())
    return replace(plan, plan_fingerprint=resume_plan_fingerprint(plan))

@pytest.mark.asyncio
@pytest.mark.parametrize("kind,delegated", [("retry",False),("fork",True),("aggregate",False)])
async def test_descendant_resume_generation_and_replay(graph, kind, delegated):
    svc, store, old, plan = await seed(graph, kind, delegated)
    before = await svc.get_budget(old.task_id)
    spec = await spec_for(store, plan, owner=old.owner_instance_id)
    result = await store.consume_resume_claim(spec)
    lease = result.renewable_lease
    assert lease == replace(old, lease_generation=2)
    assert not result.already_consumed
    row = await store.load_execution(plan.execution_id)
    assert row.state == "RUNNING" and row.revision == 4
    assert row.context_state["_uar_fresh_lease"] == lease.marker()
    assert not await store.has_active_fresh_execution_lease(row.id, **old.fence())
    assert await store.has_active_fresh_execution_lease(row.id, **lease.fence())
    after = await svc.get_budget(old.task_id)
    assert after.active_executions == before.active_executions+1
    assert after.active_parallel_agents == before.active_parallel_agents+int(delegated)
    assert after.used_executions == before.used_executions and after.active_branches == before.active_branches
    replay = await store.consume_resume_claim(spec)
    assert replay.already_consumed and replay.renewable_lease is None
    assert (await svc.get_budget(old.task_id)).model_dump() == after.model_dump()
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.finish_task_scoped_execution(old.task_id, execution_id=row.id, source_revision=4,
            transition_values={"state":"COMPLETED"}, delegated=delegated, renewable_lease=old)
    assert await svc.finish_task_scoped_execution(old.task_id, execution_id=row.id, source_revision=4,
        transition_values={"state":"COMPLETED"}, delegated=delegated, renewable_lease=lease) == 5
    final = await svc.get_budget(old.task_id)
    assert final.active_executions == before.active_executions
    assert final.active_parallel_agents == before.active_parallel_agents


@pytest.mark.asyncio
async def test_resumed_fork_releases_its_parallel_slot_on_lease_expiry(graph):
    from se.tests.integration.test_r12_h1a_stale_running_evacuation import (
        _control_plane,
        _expire_renewable_fixture,
    )

    service, store, old_lease, plan = await seed(graph, "fork", True)
    spec = await spec_for(store, plan, owner=old_lease.owner_instance_id)
    resumed = await store.consume_resume_claim(spec)
    lease = resumed.renewable_lease
    before = await service.get_budget(lease.task_id)
    await _expire_renewable_fixture(store, plan.execution_id)

    report = await _control_plane(store, service).sweep_once()
    assert (report.failed, report.waiting, report.deferred) == (1, 0, 0), report
    saved = await store.load_execution(plan.execution_id)
    assert saved.state == "FAILED" and saved.revision == 5
    assert saved.lease_generation == lease.lease_generation == 2
    assert saved.owner_instance_id is None and saved.lease_expires_at is None
    assert saved.current_checkpoint_id == plan.checkpoint_id
    after = await service.get_budget(lease.task_id)
    assert after.active_executions == before.active_executions - 1
    assert after.active_parallel_agents == before.active_parallel_agents - 1
    assert after.active_branches == before.active_branches
    assert after.used_executions == before.used_executions
    async with store.uow_factory() as uow:
        assert await uow.agents.require_released_task_source(saved) == lease
        await uow.commit()
