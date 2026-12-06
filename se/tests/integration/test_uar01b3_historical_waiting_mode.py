"""Unknown historical WAITING authority cannot downgrade to SQL-only."""
from dataclasses import replace
import pytest
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.tests.integration.test_uar01b3_resume_preack import graph, prepare

@pytest.mark.asyncio
async def test_historical_waiting_without_seed_requires_principal(graph):
    svc,store,ctx,spec=await prepare(graph)
    # Reproduce pre-mode release: durable lease and release receipts remain,
    # but no seed exists to classify the historical execution.
    async with store.uow_factory() as uow:
        row=await uow.agents.get_execution(ctx.execution_id)
        row.context_state={k:v for k,v in row.context_state.items()
                           if k!="_uar_runner_seed"}
        await uow.commit()
    before=await svc.get_budget(ctx.task_id)
    saved=await store.load_execution(ctx.execution_id)
    with pytest.raises(ResumeClaimRejected):
        await store.consume_resume_claim(replace(spec,runner_principal_fingerprint=None))
    after=await store.load_execution(ctx.execution_id)
    assert after.state=="WAITING" and after.revision==saved.revision
    assert after.context_state==saved.context_state
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    async with store.uow_factory() as uow:
        claim=await uow.agents.get_resume_claim(spec.claim_id)
        assert claim.state=="CREATED"
        await uow.rollback()
    consumed=await store.consume_resume_claim(spec)
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    row=await store.load_execution(ctx.execution_id)
    assert row.context_state["_uar_runner_seed"]["publication_mode"]=="RUNTIME"
    await store.require_owned_task_handoff(ctx,consumed.consumed_execution_revision,fence,
        resume_plan=spec.plan,consumed=consumed)

@pytest.mark.asyncio
async def test_sql_only_waiting_retains_mode_and_resumes(graph):
    from se.tests.integration.test_uar01b3_descendant_resume_claim import seed
    from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
    svc,store,old,plan=await seed(graph,"fork",True)
    row=await store.load_execution(plan.execution_id)
    assert row.context_state["_uar_runner_seed"]["publication_mode"]=="SQL_ONLY"
    assert row.context_state["_uar_runner_seed"]["lease_generation"]==old.lease_generation
    assert row.context_state["_uar_runner_seed"]["execution_revision"]==row.revision-1
    assert "_uar_runner_claim" not in row.context_state
    spec=await spec_for(store,plan,owner=old.owner_instance_id)
    consumed=await store.consume_resume_claim(spec)
    resumed=await store.load_execution(row.id)
    assert resumed.context_state["_uar_runner_seed"]["publication_mode"]=="SQL_ONLY"
    assert resumed.context_state["_uar_runner_seed"]["lease_generation"]==old.lease_generation+1
