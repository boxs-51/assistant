"""Renewable root Task admission; real SQLite transaction, no runtime dispatch."""
import asyncio
from datetime import timedelta
import pytest
from se.src.domain.schemas.task_budget import TaskBudgetPolicy
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.task_budget import TaskBudgetService, TaskBudgetConflictError
from se.tests.integration.test_uar01b3_projection_fence import store
from se.tests.integration.test_r8_b_atomic_root_admission import (
    _limits, _execution_values, _create_running_task,
)
from se.tests.integration.test_uar01b_fresh_lease import now, fence

def service_for(store):
    return TaskBudgetService(store.uow_factory, default_limits=_limits(),
                             default_policy=TaskBudgetPolicy(version="uar-task-lease"))

async def admit(service, task_id, execution_id, *, owner="worker-a", values=None):
    return await service.start_root_task_scoped_execution(task_id, execution_id=execution_id,
        execution_values=values or _execution_values(task_id, execution_id),
        lease_owner_instance_id=owner, lease_seconds=60)

@pytest.mark.asyncio
async def test_task_budget_atomic_lease_admission_and_replay(store):
    svc = service_for(store)
    await _create_running_task(svc, "task-root")
    v = _execution_values("task-root", "root")
    first = await admit(svc, "task-root", "root", values=v)
    row = await store.load_execution("root")
    budget = await svc.get_budget("task-root")
    assert row.state == "RUNNING" and row.revision == 1
    assert row.owner_instance_id == "worker-a" and row.lease_generation == 1
    assert row.lease_expires_at > now()
    assert budget.active_executions == budget.active_branches == budget.used_executions == 1
    assert first.lease.task_id == "task-root" and first.lease.branch_id == first.branch_id
    async with store.uow_factory() as uow:
        durable_budget = await uow.agents.get_task_budget("task-root")
        assert first.lease.task_budget_incarnation_generation == durable_budget.incarnation_generation
        await uow.commit()
    assert row.context_state["_uar_fresh_lease"] == first.lease.marker()
    assert first.lease.fence() == fence(row) and not first.already_admitted
    replay = await admit(svc, "task-root", "root", values=v)
    assert replay.already_admitted and replay.lease is None
    assert (await svc.get_budget("task-root")).revision == budget.revision
    assert (await store.load_execution("root")).lease_expires_at == row.lease_expires_at
    with pytest.raises(TaskBudgetConflictError):
        await admit(svc, "task-root", "root", owner="worker-b", values=v)
    with pytest.raises(TaskBudgetConflictError):
        await svc.start_root_task_scoped_execution("task-root", execution_id="root", execution_values=v)
@pytest.mark.asyncio
async def test_task_budget_atomic_admission_rollback(store, monkeypatch):
    svc = service_for(store)
    await _create_running_task(svc, "task-rollback")
    before = await svc.get_budget("task-rollback")
    original = AgentRepository.save_task_branch_context
    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic branch context failure")
    monkeypatch.setattr(AgentRepository, "save_task_branch_context", fail)
    with pytest.raises(RuntimeError, match="synthetic branch context failure"):
        await admit(svc, "task-rollback", "rollback")
    assert await store.load_execution("rollback") is None
    assert (await svc.get_budget("task-rollback")).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        assert await uow.agents.list_task_branches("task-rollback") == []
        await uow.commit()
    monkeypatch.setattr(AgentRepository, "save_task_branch_context", original)
    assert (await admit(svc, "task-rollback", "rollback")).lease is not None

@pytest.mark.asyncio
async def test_task_budget_renewable_lease_scope_and_no_raw_finish(store):
    svc = service_for(store)
    await _create_running_task(svc, "task-renew")
    admission = await admit(svc, "task-renew", "renew")
    row = await store.load_execution("renew")
    assert await store.has_active_fresh_execution_lease(row.id, **fence(row))
    renewed = await store.renew_fresh_execution_lease(row.id, **fence(row), lease_seconds=120)
    assert renewed.lease_expires_at > row.lease_expires_at
    assert renewed.revision == row.revision and renewed.lease_generation == row.lease_generation
    for bad in ({**fence(row), "owner_instance_id": "wrong"}, {**fence(row), "lease_generation": 2}):
        assert not await store.has_active_fresh_execution_lease(row.id, **bad)
        with pytest.raises(LeaseAuthorityConflictError):
            await store.renew_fresh_execution_lease(row.id, **bad, lease_seconds=120)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.release_execution_lease(row.id, **fence(row))
    with pytest.raises(LeaseAuthorityConflictError):
        await store.renew_execution_lease(row.id, **fence(row), now_utc=now(),
            new_lease_expires_at=now()+timedelta(seconds=180))
    with pytest.raises(LeaseAuthorityConflictError):
        await store.compare_and_set_execution(row.id, 1, {"state": "COMPLETED"}, fresh_lease=fence(row))
    assert (await svc.get_budget("task-renew")).active_executions == 1
    async with store.uow_factory() as uow:
        branch = await uow.agents.get_task_branch(admission.branch_id)
        branch.resolution_state = "DISCARDED"
        await uow.commit()
    assert not await store.has_active_fresh_execution_lease(row.id, **fence(row))
    with pytest.raises(LeaseAuthorityConflictError):
        await store.renew_fresh_execution_lease(row.id, **fence(row), lease_seconds=120)
@pytest.mark.asyncio
async def test_task_budget_competing_root_admission_one_winner(store):
    svc = service_for(store)
    await _create_running_task(svc, "task-race")
    async def attempt(eid):
        try:
            return await admit(svc, "task-race", eid, owner=eid)
        except TaskBudgetConflictError:
            return None
    results = await asyncio.gather(attempt("one"), attempt("two"))
    winners = [x for x in results if x is not None]
    assert len(winners) == 1 and winners[0].lease is not None
    budget = await svc.get_budget("task-race")
    assert budget.active_executions == budget.active_branches == budget.used_executions == 1
    loser = "two" if winners[0].execution_id == "one" else "one"
    assert await store.load_execution(loser) is None

@pytest.mark.asyncio
async def test_task_budget_legacy_admission_and_forged_fields(store):
    svc = service_for(store)
    await _create_running_task(svc, "task-legacy")
    v = _execution_values("task-legacy", "legacy")
    with pytest.raises(TaskBudgetConflictError):
        await svc.start_root_task_scoped_execution("task-legacy", execution_id="legacy",
            execution_values={**v, "owner_instance_id": "forged",
                "lease_expires_at": now()+timedelta(seconds=60), "lease_generation": 1})
    assert await store.load_execution("legacy") is None
    first = await svc.start_root_task_scoped_execution("task-legacy", execution_id="legacy", execution_values=v)
    second = await svc.start_root_task_scoped_execution("task-legacy", execution_id="legacy", execution_values=v)
    assert first == second
    row = await store.load_execution("legacy")
    assert row.owner_instance_id is None and row.lease_generation == 0
    assert not await store.has_active_fresh_execution_lease(row.id, owner_instance_id="worker-a", lease_generation=1)
