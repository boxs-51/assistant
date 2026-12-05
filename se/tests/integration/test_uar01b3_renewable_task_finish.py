"""Renewable Task finish/WAITING release: isolated real SQL, no dispatch."""
import pytest
from dataclasses import replace
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.task_budget import TaskBudgetConflictError
from se.tests.integration.test_uar01b3_renewable_task_budget import (
    store, service_for, admit, _create_running_task,
)
from se.tests.integration.test_uar01b3_projection_fence import waiting_values
from se.tests.integration.test_uar01b_fresh_lease import now

async def root(store):
    svc = service_for(store)
    await _create_running_task(svc, "task-finish")
    adm = await admit(svc, "task-finish", "finish")
    return svc, adm.lease, await store.load_execution("finish")

async def finish(svc, lease, v, **kwargs):
    return await svc.finish_task_scoped_execution("task-finish", execution_id="finish",
        source_revision=1, transition_values=v, delegated=False, renewable_lease=lease, **kwargs)

@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["COMPLETED", "FAILED", "CANCELLED", "TIMEOUT"])
async def test_task_budget_finish_releases_once(store, state):
    svc, lease, row = await root(store)
    v = {"state": state, "completed_at": now(), "result": {"ok": True}}
    assert await finish(svc, lease, v) == 2
    saved = await store.load_execution(row.id)
    assert saved.state == state and saved.revision == 2
    assert saved.owner_instance_id is None and saved.lease_expires_at is None
    assert saved.lease_generation == 1 and saved.context_state["_uar_fresh_lease"] == lease.marker()
    b = await svc.get_budget(lease.task_id)
    assert b.active_executions == 0 and b.active_branches == b.used_executions == 1
    assert await finish(svc, lease, v) == 2
    assert (await svc.get_budget(lease.task_id)).revision == b.revision
    with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError)):
        await finish(svc, replace(lease, owner_instance_id="wrong"), v)
    with pytest.raises(TaskBudgetConflictError):
        await finish(svc, lease, {**v, "result": {"ok": False}})
    with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError)):
        await svc.finish_task_scoped_execution(lease.task_id, execution_id=row.id,
            source_revision=1, transition_values=v, delegated=False)
@pytest.mark.asyncio
async def test_task_budget_waiting_release_and_replay(store):
    svc, lease, row = await root(store)
    v, cp = waiting_values(row)
    cp.update(task_id=row.task_id, branch_id=row.branch_id)
    assert await finish(svc, lease, v, checkpoint_values=cp) == 2
    saved = await store.load_execution(row.id)
    assert saved.state == "WAITING" and saved.current_checkpoint_id == cp["checkpoint_id"]
    assert saved.owner_instance_id is None and saved.lease_expires_at is None
    assert (await svc.get_budget(lease.task_id)).active_executions == 0
    assert (await store.load_current_checkpoint(row.id)).transcript_ref is not None
    assert await finish(svc, lease, v, checkpoint_values=cp) == 2
    with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError, ValueError)):
        await finish(svc, lease, v, checkpoint_values={**cp, "transcript_snapshot": []})
    with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError)):
        await svc.resume_task_scoped_execution(lease.task_id, execution_id=row.id,
            source_revision=2, transition_values={"state": "RUNNING"}, delegated=False)
    assert (await svc.get_budget(lease.task_id)).active_executions == 0

@pytest.mark.asyncio
async def test_task_budget_waiting_rollback_after_stage(store, monkeypatch):
    from se.src.runtimes.agent import task_budget
    svc, lease, row = await root(store)
    v, cp = waiting_values(row)
    cp.update(task_id=row.task_id, branch_id=row.branch_id)
    before = await svc.get_budget(lease.task_id)
    original = task_budget.stage_waiting_checkpoint
    async def fail(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("synthetic post-stage failure")
    monkeypatch.setattr(task_budget, "stage_waiting_checkpoint", fail)
    with pytest.raises(RuntimeError, match="synthetic post-stage failure"):
        await finish(svc, lease, v, checkpoint_values=cp)
    assert (await svc.get_budget(lease.task_id)).model_dump() == before.model_dump()
    saved = await store.load_execution(row.id)
    assert saved.state == "RUNNING" and saved.revision == 1 and saved.current_checkpoint_id is None
    async with store.uow_factory() as uow:
        assert await uow.agents.get_execution_checkpoint(cp["checkpoint_id"]) is None
        await uow.commit()
@pytest.mark.asyncio
async def test_task_budget_finish_wrong_scope_and_no_raw_bypass(store):
    svc, lease, row = await root(store)
    v = {"state": "COMPLETED", "completed_at": now()}
    for invalid in (replace(lease, owner_instance_id="wrong"), replace(lease, lease_generation=2),
                    replace(lease, branch_id="wrong"), replace(lease, task_budget_incarnation_generation=lease.task_budget_incarnation_generation+1)):
        with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError)):
            await finish(svc, invalid, v)
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.compare_and_set_execution(row.id, 1, v, fresh_lease=lease.fence())
        await uow.rollback()
    assert (await svc.get_budget(lease.task_id)).active_executions == 1
    assert (await store.load_execution(row.id)).state == "RUNNING"
    assert await finish(svc, lease, v) == 2

@pytest.mark.asyncio
async def test_task_budget_waiting_expiry_after_stage(store, monkeypatch):
    from datetime import datetime, timedelta
    from se.src.infrastructure.storage.repositories import agent as repository
    from se.src.runtimes.agent import task_budget
    svc, lease, row = await root(store)
    v, cp = waiting_values(row)
    cp.update(task_id=row.task_id, branch_id=row.branch_id)
    before = await svc.get_budget(lease.task_id)
    original = task_budget.stage_waiting_checkpoint

    class ExpiredClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return row.lease_expires_at + timedelta(seconds=1)

    async def expire(*args, **kwargs):
        staged = await original(*args, **kwargs)
        monkeypatch.setattr(repository, "datetime", ExpiredClock)
        return staged

    monkeypatch.setattr(task_budget, "stage_waiting_checkpoint", expire)
    with pytest.raises(LeaseAuthorityConflictError):
        await finish(svc, lease, v, checkpoint_values=cp)
    assert (await svc.get_budget(lease.task_id)).model_dump() == before.model_dump()
    saved = await store.load_execution(row.id)
    assert saved.state == "RUNNING" and saved.revision == 1 and saved.current_checkpoint_id is None
    async with store.uow_factory() as uow:
        assert await uow.agents.get_execution_checkpoint(cp["checkpoint_id"]) is None
        assert await uow.agents.get_task_budget_reservation(lease.task_id, "RELEASE_EXECUTION", "finish:2") is None
        await uow.commit()
