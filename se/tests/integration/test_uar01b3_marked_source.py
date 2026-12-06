"""Actual renewable source -> fresh descendant admission (isolated SQL)."""
import pytest
from sqlalchemy import delete
from se.src.infrastructure.storage.models.sql.agent import TaskBudgetReservationRecord
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.task_budget import RetryConsumeError
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.retry_planning import AgentRetryPlanningService
from se.src.runtimes.agent.fork_planning import AgentForkPlanningService
from se.tests.integration.test_uar01b3_lineage_activation import graph
from se.tests.integration.test_r9_b_atomic_retry_admission import _seed_failed_source
from se.tests.integration.test_r8_d_atomic_fork_consume import _seed_source
from se.tests.integration.test_r9_de_branch_resolution import _seed_two_completed_branches

@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["retry", "fork", "aggregate"])
async def test_marked_source_admission(graph, kind):
    sessions, svc, store = graph
    task = "marked-source"
    user = "user-r9" if kind == "retry" else "user-r8-d"
    identity = Identity(user_id=user, auth_type="api_key", scopes={"*"})
    agent = AgentDefinition(name="agent-r9" if kind == "retry" else "agent-r8-d",
                            goal="lineage", instruction="canonical-system")
    if kind == "retry":
        _, plan = await _seed_failed_source(sessions, svc, AgentRetryPlanningService(store),
                                           task_id=task, renewable_source=True)
        source_id = plan.source_execution_id
        async def consume():
            return await svc.consume_retry_plan(plan)
    elif kind == "fork":
        seed = await _seed_source(sessions, svc, AgentForkPlanningService(store),
                                  task_id=task, renewable_source=True)
        source_id = seed["source_execution_id"]
        async def consume():
            return await svc.consume_fork_plan(seed["plan"])
    else:
        seed, fork = await _seed_two_completed_branches(sessions, svc, AgentForkPlanningService(store), task_id=task)
        kwargs = dict(target_branch_id=fork.branch_id,
                      source_branch_ids=(seed["source_branch_id"], fork.branch_id), target_user_id=user)
        first = await svc.aggregate_branches(task, aggregate_request_id="first", **kwargs)
        boot = await store.prepare_aggregate_execution_context(first.execution_id, identity=identity, agent=agent)
        active = await store.activate_aggregate_execution(boot, identity=identity,
            lease_owner_instance_id="source-worker", lease_seconds=120, sql_only_publication=True)
        await svc.finish_task_scoped_execution(task, execution_id=first.execution_id, source_revision=2,
            transition_values={"state":"COMPLETED","result":{"winner":"aggregate"}},
            delegated=False, renewable_lease=active.renewable_lease)
        source_id = first.execution_id
        async def consume():
            return await svc.aggregate_branches(task, aggregate_request_id="second", **kwargs)
    source = await store.load_execution(source_id)
    marker = source.context_state["_uar_fresh_lease"]
    assert source.owner_instance_id is None and source.lease_expires_at is None
    before = await svc.get_budget(task)
    adm = await consume()
    child = await store.load_execution(adm.execution_id)
    assert "_uar_fresh_lease" not in (child.context_state or {})
    assert child.owner_instance_id is None and child.lease_generation == 0
    replay = await consume()
    assert replay.execution_id == adm.execution_id
    charged = await svc.get_budget(task)
    assert charged.used_executions == before.used_executions + 1
    assert charged.active_executions == before.active_executions + 1
    boot = await getattr(store, "prepare_"+kind+"_execution_context")(child.id, identity=identity, agent=agent)
    active = await getattr(store, "activate_"+kind+"_execution")(boot, identity=identity,
        lease_owner_instance_id="new-worker", lease_seconds=120)
    lease = active.renewable_lease
    assert lease.execution_id == child.id
    assert not await store.has_active_fresh_execution_lease(child.id, owner_instance_id=marker["owner_instance_id"],
                                                          lease_generation=marker["lease_generation"])
    assert await store.has_active_fresh_execution_lease(child.id, **lease.fence())
    saved = await store.load_execution(source_id)
    assert saved.context_state == source.context_state and saved.revision == source.revision
    assert (await svc.get_budget(task)).model_dump() == charged.model_dump()

@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["missing-release", "changed-marker"])
async def test_marked_retry_source_denied(graph, damage):
    sessions, svc, store = graph
    task = "marked-denied"
    _, plan = await _seed_failed_source(sessions, svc, AgentRetryPlanningService(store),
                                       task_id=task, renewable_source=True)
    before = await svc.get_budget(task)
    async with store.uow_factory() as uow:
        source = await uow.agents.get_execution(plan.source_execution_id)
        if damage == "missing-release":
            await uow.session.execute(delete(TaskBudgetReservationRecord).where(
                TaskBudgetReservationRecord.task_id == task,
                TaskBudgetReservationRecord.kind == "RELEASE_EXECUTION"))
        else:
            source.context_state = {**source.context_state, "_uar_fresh_lease": {
                **source.context_state["_uar_fresh_lease"], "owner_instance_id": "changed-owner"}}
        await uow.commit()
    expected = LeaseAuthorityConflictError if damage == "missing-release" else RetryConsumeError
    with pytest.raises(expected):
        await svc.consume_retry_plan(plan)
    assert (await svc.get_budget(task)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_task_retry_admission(task, plan.retry_request_id) is None
        await uow.commit()
