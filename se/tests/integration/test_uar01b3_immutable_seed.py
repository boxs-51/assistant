"""Generation-bound seed evidence, isolated SQL."""
from dataclasses import replace
import pytest
from se.src.domain.schemas.renewable_task_lease import runner_principal_fingerprint
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate

@pytest.mark.asyncio
@pytest.mark.parametrize("kind",["retry","aggregate"])
async def test_projection_and_context_cannot_rewrite_seed(graph,kind):
    svc,store,ctx,act=await activate(graph,kind,False)
    fence=act.renewable_lease.projection_fence(ctx.execution_id)
    before=await svc.get_budget(ctx.task_id)
    row=await store.load_execution(ctx.execution_id)
    changed=[{"role":"user","content":"rewritten seed"}]
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(ctx.execution_id,{"transcript":changed},fresh_lease=fence)
    async with store.uow_factory() as uow:
        raw=await uow.agents.get_execution(ctx.execution_id)
        raw.transcript=changed
        await uow.commit()
    forged=replace(ctx,branch_base_transcript=changed)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(forged,act.activated_execution_revision,fence)
    assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()

@pytest.mark.asyncio
async def test_seed_receipt_is_reserved(graph):
    svc,store,ctx,act=await activate(graph,"fork",False)
    fence=act.renewable_lease.projection_fence(ctx.execution_id)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(ctx.execution_id,{"context_state":{"_uar_runner_seed":{"forged":True}}},fresh_lease=fence)
    row=await store.load_execution(ctx.execution_id)
    assert row.context_state["_uar_runner_seed"]["lease_generation"]==1
    assert row.context_state["_uar_runner_seed"]["execution_revision"]==2
    await store.require_owned_task_handoff(ctx,2,fence)

@pytest.mark.asyncio
async def test_resume_receipt_rotates_with_generation(graph):
    from se.tests.integration.test_uar01b3_resume_preack import prepare
    svc,store,ctx,spec=await prepare(graph)
    row=await store.load_execution(ctx.execution_id)
    assert row.context_state["_uar_runner_seed"]["publication_mode"]=="SQL_ONLY"
    assert row.context_state["_uar_runner_seed"]["lease_generation"]==1
    consumed=await store.consume_resume_claim(spec)
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    row=await store.load_execution(ctx.execution_id)
    receipt=row.context_state["_uar_runner_seed"]
    assert receipt["lease_generation"]==2 and receipt["execution_revision"]==4
    await store.require_owned_task_handoff(ctx,4,fence,resume_plan=spec.plan,consumed=consumed)
    await store.update_checkpoint(ctx.execution_id,{"context_state":{"progress":True}},fresh_lease=fence)
    assert (await store.load_execution(ctx.execution_id)).context_state["_uar_runner_seed"]==receipt
    await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,source_revision=4,
        transition_values={"state":"CANCELLED"},delegated=True,renewable_lease=consumed.renewable_lease)
    assert "_uar_runner_seed" not in (await store.load_execution(ctx.execution_id)).context_state

@pytest.mark.asyncio
async def test_root_receipt_rejects_rewritten_metadata(graph):
    from se.tests.integration.test_uar01b3_root_runtime import root_context
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
    svc,store,ctx=await root_context(graph)
    values=runtime(svc,store)._new_execution_values(ctx)
    values.update(state="RUNNING",revision=1,started_at=ctx.clock.now_utc())
    admitted=await svc.start_root_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
        execution_values=values,owner_user_id=ctx.identity.user_id,
        lease_owner_instance_id="worker-a",lease_seconds=120,
        principal_fingerprint=runner_principal_fingerprint(ctx.agent,ctx.identity))
    ctx.branch_id=admitted.branch_id
    fence=admitted.lease.projection_fence(ctx.execution_id)
    row=await store.load_execution(ctx.execution_id)
    assert row.context_state["_uar_runner_seed"]["execution_revision"]==1
    changed={**ctx.metadata,"model":"forged"}
    await store.update_checkpoint(ctx.execution_id,{"context_state":{"metadata":changed}},fresh_lease=fence)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(replace(ctx,metadata=changed),1,fence)
    assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
