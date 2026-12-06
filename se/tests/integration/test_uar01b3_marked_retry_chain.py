"""Renewable Fork terminal seed and identity-only Retry replay."""
import pytest
from se.src.runtimes.agent.task_budget import RetryConsumeError
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.retry_planning import AgentRetryPlanningService
from se.tests.integration.test_uar01b3_lineage_activation import graph, prepare
from se.tests.integration.test_r9_b_atomic_retry_admission import _seed_failed_source

async def consume_and_replay(store, svc, plan, identity, agent):
    admitted = await svc.consume_retry_plan(plan)
    args = dict(task_id=plan.task_id, retry_request_id=plan.retry_request_id,
                branch_id=plan.branch_id, source_execution_id=plan.source_execution_id,
                source_checkpoint_id=plan.source_checkpoint_id, target_user_id=identity.user_id)
    replay = await store.load_retry_replay(**args)
    assert replay.preactivation and replay.admission.execution_id == admitted.execution_id
    boot = await store.prepare_retry_execution_context(admitted.execution_id, identity=identity, agent=agent)
    active = await store.activate_retry_execution(boot, identity=identity,
        lease_owner_instance_id="retry-worker", lease_seconds=120, sql_only_publication=True)
    running = await store.load_execution(admitted.execution_id)
    budget = await svc.get_budget(plan.task_id)
    replay = await store.load_retry_replay(**args)
    assert not replay.preactivation and replay.admission.execution_id == admitted.execution_id
    assert replay.execution_revision == 2
    assert await store.has_active_fresh_execution_lease(admitted.execution_id, **active.renewable_lease.fence())
    assert (await store.load_execution(admitted.execution_id)).lease_expires_at == running.lease_expires_at
    assert (await svc.get_budget(plan.task_id)).model_dump() == budget.model_dump()
    await svc.finish_task_scoped_execution(plan.task_id, execution_id=admitted.execution_id,
        source_revision=2, transition_values={"state":"COMPLETED","result":{"ok":True}},
        delegated=active.renewable_lease.delegated, renewable_lease=active.renewable_lease)
    released = await svc.get_budget(plan.task_id)
    replay = await store.load_retry_replay(**args)
    assert not replay.preactivation and replay.execution_revision == 3
    assert replay.execution_state == "COMPLETED"
    assert not await store.has_active_fresh_execution_lease(admitted.execution_id, **active.renewable_lease.fence())
    assert (await svc.get_budget(plan.task_id)).model_dump() == released.model_dump()
    return admitted, active.renewable_lease

@pytest.mark.asyncio
async def test_retry_identity_replay_from_marked_root(graph):
    sessions, svc, store = graph
    _, plan = await _seed_failed_source(sessions, svc, AgentRetryPlanningService(store),
        task_id="marked-replay", renewable_source=True)
    identity = Identity(user_id="user-r9", auth_type="api_key", scopes={"*"})
    agent = AgentDefinition(name="agent-r9", goal="retry", instruction="canonical-system")
    await consume_and_replay(store, svc, plan, identity, agent)

@pytest.mark.asyncio
async def test_retry_from_marked_fork_seed(graph):
    _, svc, store = graph
    task, eid, boot, identity = await prepare(graph, "fork")
    active = await store.activate_fork_execution(boot, identity=identity,
        lease_owner_instance_id="fork-worker", lease_seconds=120)
    await svc.finish_task_scoped_execution(task, execution_id=eid, source_revision=2,
        transition_values={"state":"FAILED","error":"synthetic failure"},
        delegated=False, renewable_lease=active.renewable_lease)
    source = await store.load_execution(eid)
    assert set(source.context_state) == {"_uar_fresh_lease"}
    plan = await AgentRetryPlanningService(store).build_retry_plan(
        retry_request_id="retry-marked-fork", task_id=task, branch_id=source.branch_id,
        source_execution_id=eid, source_checkpoint_id=None, target_user_id=identity.user_id)
    async with store.uow_factory() as uow:
        receipt = await uow.agents.get_task_fork_admission_by_execution(eid)
        original = dict(receipt.runtime_seed_json)
        receipt.runtime_seed_json = {**original, "request_id": "corrupted"}
        await uow.commit()
    before = await svc.get_budget(task)
    with pytest.raises(RetryConsumeError):
        await svc.consume_retry_plan(plan)
    assert (await svc.get_budget(task)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        receipt = await uow.agents.get_task_fork_admission_by_execution(eid)
        receipt.runtime_seed_json = original
        await uow.commit()
    agent = AgentDefinition(name="agent-r8-d", goal="retry", instruction="canonical-system")
    adm, lease = await consume_and_replay(store, svc, plan, identity, agent)
    assert lease.retry_of_execution_id == source.id
    assert (await store.load_execution(eid)).context_state == source.context_state
