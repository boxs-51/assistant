"""Lineage-aware activation and release using existing admission planners."""
import asyncio
from dataclasses import replace
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.task_budget import TaskBudgetPolicy
from se.src.infrastructure.storage.models.sql import agent as models
from se.src.infrastructure.storage.models.sql.capability.invocation import (
    CapabilityInvocationAttemptRecord,
    CapabilityInvocationRecord,
)
from se.src.runtimes.agent.persistence import (DurableAgentStore, LeaseAuthorityConflictError,
    RetryControlError, ForkControlError, AggregateControlError)
from se.src.runtimes.agent.task_budget import TaskBudgetService, TaskBudgetConflictError
from se.src.runtimes.agent.fork_planning import AgentForkPlanningService
from se.src.runtimes.agent.retry_planning import AgentRetryPlanningService
from se.tests.integration.test_r8_d_atomic_fork_consume import _Uow, _limits, _seed_source
from se.tests.integration.test_r9_b_atomic_retry_admission import _seed_failed_source
from se.tests.integration.test_r9_de_branch_resolution import _seed_two_completed_branches

@pytest_asyncio.fixture
async def graph(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "lineage.sqlite").as_posix())
    names = ("AgentExecutionRecord", "AgentIterationRecord", "AgentToolCallRecord",
        "AgentToolResultRecord", "AgentTaskRecord", "AgentTaskBranchRecord",
        "AgentTaskBranchContextRecord", "TaskBudgetIncarnationAllocatorRecord",
        "TaskBudgetRecord", "TaskBudgetReservationRecord", "AgentExecutionCheckpointRecord",
        "AgentCheckpointPendingInvocationRecord", "AgentResumeClaimRecord",
        "AgentTaskForkAdmissionRecord", "AgentTaskRetryAdmissionRecord",
        "AgentTaskAggregateAdmissionRecord", "AgentTranscriptChunkRecord",
        "AgentTranscriptPayloadNodeRecord", "AgentTranscriptRepresentationRecord")
    async with engine.begin() as conn:
        for model in [getattr(models, n) for n in names] + [CapabilityInvocationRecord, CapabilityInvocationAttemptRecord]:
            await conn.run_sync(model.__table__.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    factory = lambda: _Uow(sessions)
    store = DurableAgentStore(factory, allow_sqlite_fixture_runner=True)
    service = TaskBudgetService(factory, default_limits=_limits(),
                                default_policy=TaskBudgetPolicy(version="uar-lineage"))
    try:
        yield sessions, service, store
    finally:
        await engine.dispose()

async def prepare(graph, kind, delegated=False, task_id="task-lineage"):
    sessions, svc, store = graph
    user = "user-r9" if kind == "retry" else "user-r8-d"
    agent_id = "agent-r9" if kind == "retry" else "agent-r8-d"
    identity = Identity(user_id=user, auth_type="api_key", scopes={"*"})
    agent = AgentDefinition(name=agent_id, goal="lineage", instruction="canonical-system")
    if kind == "retry":
        _, plan = await _seed_failed_source(sessions, svc, AgentRetryPlanningService(store), task_id=task_id)
        admission = await svc.consume_retry_plan(plan)
    elif kind == "fork":
        source = await _seed_source(sessions, svc, AgentForkPlanningService(store), task_id=task_id,
                                    delegated_source=delegated)
        admission = await svc.consume_fork_plan(source["plan"])
    else:
        source, fork = await _seed_two_completed_branches(sessions, svc, AgentForkPlanningService(store), task_id=task_id)
        admission = await svc.aggregate_branches(task_id, aggregate_request_id="aggregate-lineage",
            target_branch_id=fork.branch_id, source_branch_ids=(source["source_branch_id"], fork.branch_id),
            target_user_id=user)
    bootstrap = await getattr(store, "prepare_"+kind+"_execution_context")(admission.execution_id, identity=identity, agent=agent)
    return task_id, admission.execution_id, bootstrap, identity

@pytest.mark.asyncio
@pytest.mark.parametrize("kind, delegated", [("retry", False), ("fork", False),
    ("aggregate", False), ("fork", True)], ids=["retry", "fork", "aggregate", "delegated-fork"])
async def test_lineage_activation_and_release(graph, kind, delegated):
    _, svc, store = graph
    task, eid, bootstrap, identity = await prepare(graph, kind, delegated)
    before = await svc.get_budget(task)
    activate = getattr(store, "activate_"+kind+"_execution")
    async def attempt(owner):
        return await activate(bootstrap, identity=identity,
            lease_owner_instance_id=owner, lease_seconds=120, sql_only_publication=True)
    outcomes = await asyncio.gather(attempt("worker-a"), attempt("worker-b"), return_exceptions=True)
    winners = [item for item in outcomes if not isinstance(item, BaseException)]
    if not winners:
        raise outcomes[0]
    assert len(winners) == 1
    losers = [item for item in outcomes if isinstance(item, BaseException)]
    assert len(losers) == 1 and isinstance(losers[0], (RetryControlError, ForkControlError, AggregateControlError, LeaseAuthorityConflictError))
    lease = winners[0].renewable_lease
    row = await store.load_execution(eid)
    assert row.revision == 2 and row.state == "RUNNING"
    assert lease.activation_kind == kind.upper() and lease.execution_id == eid
    assert lease.delegated is delegated
    if delegated:
        assert before.active_parallel_agents == 1
    assert lease.parent_execution_id == row.parent_execution_id
    assert lease.retry_of_execution_id == row.retry_of_execution_id
    assert lease.base_execution_id == row.base_execution_id
    assert lease.base_checkpoint_id == row.base_checkpoint_id
    assert row.context_state["_uar_fresh_lease"] == lease.marker()
    assert (await svc.get_budget(task)).model_dump() == before.model_dump()
    assert await store.has_active_fresh_execution_lease(eid, **lease.fence())
    assert not await store.has_active_fresh_execution_lease(eid, owner_instance_id="foreign", lease_generation=1)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.renew_fresh_execution_lease(eid, owner_instance_id="foreign", lease_generation=1, lease_seconds=180)
    renewed = await store.renew_fresh_execution_lease(eid, **lease.fence(), lease_seconds=180)
    assert renewed.revision == 2 and renewed.lease_generation == 1
    with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError)):
        await svc.finish_task_scoped_execution(task, execution_id=eid, source_revision=2,
            transition_values={"state":"COMPLETED"}, delegated=not lease.delegated, renewable_lease=lease)
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.compare_and_set_execution(eid, 2, {"state":"COMPLETED"}, fresh_lease=lease.fence())
        await uow.rollback()
    v = {"state":"COMPLETED", "result":{"ok":True}}
    assert await svc.finish_task_scoped_execution(task, execution_id=eid, source_revision=2,
        transition_values=v, delegated=lease.delegated, renewable_lease=lease) == 3
    after = await svc.get_budget(task)
    assert after.active_executions == before.active_executions - 1
    assert after.active_parallel_agents == before.active_parallel_agents - int(lease.delegated)
    assert after.used_executions == before.used_executions and after.active_branches == before.active_branches
    assert await svc.finish_task_scoped_execution(task, execution_id=eid, source_revision=2,
        transition_values=v, delegated=lease.delegated, renewable_lease=lease) == 3
    assert (await svc.get_budget(task)).revision == after.revision
    assert not await store.has_active_fresh_execution_lease(eid, **lease.fence())
