"""Durable admission mode distinguishes runtime from SQL-only publication."""
import pytest
from se.src.runtimes.agent.persistence import DurableAgentStore, LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate
from se.tests.integration.test_uar01b3_lineage_activation import prepare

@pytest.mark.asyncio
@pytest.mark.parametrize("kind",["retry","fork","aggregate","resume"])
async def test_runtime_preclaim_publication_denied(graph,kind):
    if kind=="resume":
        from se.tests.integration.test_uar01b3_resume_preack import prepare as prepare_resume
        svc,store,ctx,spec=await prepare_resume(graph)
        consumed=await store.consume_resume_claim(spec)
        lease=consumed.renewable_lease
        revision=consumed.consumed_execution_revision
    else:
        svc,store,ctx,act=await activate(graph,kind,False)
        lease,revision=act.renewable_lease,act.activated_execution_revision
    fence=lease.projection_fence(ctx.execution_id)
    before=await svc.get_budget(ctx.task_id)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(ctx.execution_id,{"transcript":[]},fresh_lease=fence)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
            source_revision=revision,transition_values={"state":"COMPLETED","result":{"forged":True}},
            delegated=lease.delegated,renewable_lease=lease)
    row=await store.load_execution(ctx.execution_id)
    assert row.context_state["_uar_runner_seed"]["publication_mode"]=="RUNTIME"
    assert row.state=="RUNNING" and "_uar_runner_claim" not in row.context_state
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
        source_revision=revision,transition_values={"state":"CANCELLED"},
        delegated=lease.delegated,renewable_lease=lease)
    assert (await store.load_execution(ctx.execution_id)).state=="CANCELLED"

@pytest.mark.asyncio
async def test_sql_only_descendant_requires_explicit_fixture_and_cannot_claim(graph):
    from se.src.domain.schemas.renewable_task_lease import runner_principal_fingerprint
    _,svc,store=graph
    task,eid,boot,identity=await prepare(graph,"fork")
    default=DurableAgentStore(store.uow_factory)
    kwargs=dict(identity=identity,lease_owner_instance_id="worker-a",lease_seconds=120,sql_only_publication=True)
    with pytest.raises(LeaseAuthorityConflictError):
        await default.activate_fork_execution(boot,**kwargs)
    act=await store.activate_fork_execution(boot,**kwargs)
    lease=act.renewable_lease
    fence=lease.projection_fence(eid)
    row=await store.load_execution(eid)
    assert row.context_state["_uar_runner_seed"]["publication_mode"]=="SQL_ONLY"
    assert row.context_state["_uar_runner_seed"]["principal_fingerprint"] is None
    async with store.uow_factory() as uow:
        raw=await uow.agents.lock_task_projection_lease(eid,fence)
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.consume_task_runner_claim(raw,fence,2,
                principal_fingerprint=runner_principal_fingerprint(boot.context.agent,identity))
        await uow.rollback()
    await store.update_checkpoint(eid,{"transcript":[]},fresh_lease=fence)
    await svc.finish_task_scoped_execution(task,execution_id=eid,source_revision=2,
        transition_values={"state":"COMPLETED"},delegated=False,renewable_lease=lease)
    assert (await store.load_execution(eid)).state=="COMPLETED"

@pytest.mark.asyncio
async def test_runtime_waiting_cannot_downgrade_resume(graph):
    from dataclasses import replace
    from se.src.runtimes.agent.contracts.resume import resume_plan_fingerprint
    from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
    from se.tests.integration.test_uar01b3_descendant_waiting import checkpoint_for,wait
    from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
    from se.tests.integration.test_r7_f_resume_claim_atomicity import _plan
    svc,store,ctx,act=await activate(graph,"fork",True)
    lease=act.renewable_lease
    row=await store.load_execution(ctx.execution_id)
    v,cp=checkpoint_for(row)
    await wait(svc,lease,row,v,cp)
    saved=await store.load_execution(row.id)
    assert saved.context_state["_uar_runner_seed"]["publication_mode"]=="RUNTIME"
    plan=replace(_plan(revision=3),execution_id=row.id,checkpoint_id=cp["checkpoint_id"],
        task_id=row.task_id,branch_id=row.branch_id,session_id=row.session_id,agent_id=row.agent_id,
        correlation_id=row.correlation_id,parent_execution_id=row.parent_execution_id,
        retry_of_execution_id=row.retry_of_execution_id,base_execution_id=row.base_execution_id,
        base_checkpoint_id=row.base_checkpoint_id,iteration=0,remaining_active_budget_seconds=10.0,
        target_user_id=ctx.identity.user_id,ordered_tool_call_ids=(),invocation_actions=(),transcript_snapshot=())
    plan=replace(plan,plan_fingerprint=resume_plan_fingerprint(plan))
    spec=await spec_for(store,plan,owner=lease.owner_instance_id)
    before=await svc.get_budget(ctx.task_id)
    with pytest.raises(ResumeClaimRejected):
        await store.consume_resume_claim(spec)
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    assert (await store.load_execution(row.id)).state=="WAITING"
