"""Renewable descendant WAITING and release, real isolated SQL."""
import pytest
from dataclasses import replace
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.task_budget import TaskBudgetConflictError
from se.tests.integration.test_uar01b3_lineage_activation import graph, prepare
from se.tests.integration.test_uar01b3_projection_fence import waiting_values
from se.tests.integration.test_r7_f_resume_claim_atomicity import CLIENT, K1

async def active_descendant(graph, kind, delegated=False, task_id="task-lineage"):
    sessions, svc, store = graph
    task, eid, boot, identity = await prepare(graph, kind, delegated, task_id=task_id)
    # Only the isolated SQLite fixture admits SQL-only publication. PostgreSQL
    # uses the normal renewable runner seed with the prepared principal.
    sqlite_fixture = sessions.kw["bind"].dialect.name == "sqlite"
    active = await getattr(store, "activate_"+kind+"_execution")(boot, identity=identity,
        lease_owner_instance_id="worker-a", lease_seconds=120, sql_only_publication=sqlite_fixture)
    row = await store.load_execution(eid)
    return svc, store, active.renewable_lease, row, identity

def checkpoint_for(row):
    v, cp = waiting_values(row)
    cp.update(checkpoint_id=f"{row.id}:cp:{row.revision+1}",
        execution_revision=row.revision+1, task_id=row.task_id, branch_id=row.branch_id,
        origin_client_id=CLIENT, origin_connection_id=K1)
    return v, cp

async def wait(svc, lease, row, v, cp, **kwargs):
    return await svc.finish_task_scoped_execution(row.task_id, execution_id=row.id,
        source_revision=row.revision, transition_values=v, checkpoint_values=cp,
        delegated=lease.delegated, renewable_lease=lease, **kwargs)

@pytest.mark.asyncio
@pytest.mark.parametrize("kind,delegated", [("retry",False),("fork",False),
    ("aggregate",False),("fork",True)], ids=["retry","fork","aggregate","delegated-fork"])
async def test_descendant_waiting(graph, kind, delegated):
    svc, store, lease, row, _ = await active_descendant(graph, kind, delegated)
    v, cp = checkpoint_for(row)
    before = await svc.get_budget(row.task_id)
    assert await wait(svc, lease, row, v, cp) == 3
    saved = await store.load_execution(row.id)
    assert saved.state == "WAITING" and saved.revision == 3
    assert saved.owner_instance_id is None and saved.lease_expires_at is None
    # WAITING retains historical mode, not a live claim.
    assert row.context_state["_uar_runner_seed"]["publication_mode"] == "SQL_ONLY"
    assert "_uar_runner_claim" not in saved.context_state
    assert saved.context_state == row.context_state
    assert (await store.load_current_checkpoint(row.id)).transcript_ref
    after = await svc.get_budget(row.task_id)
    assert after.active_executions == before.active_executions-1
    assert after.active_parallel_agents == before.active_parallel_agents-int(delegated)
    assert after.used_executions == before.used_executions
    assert after.active_branches == before.active_branches
    assert await wait(svc, lease, row, v, cp) == 3
    assert (await svc.get_budget(row.task_id)).model_dump() == after.model_dump()
    assert not await store.has_active_fresh_execution_lease(row.id, **lease.fence())
    with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError)):
        await wait(svc, replace(lease, owner_instance_id="wrong"), row, v, cp)
    with pytest.raises(TaskBudgetConflictError):
        await wait(svc, lease, row, v, {**cp, "transcript_snapshot":[]})
