"""Exact seed binding at the durable runner handoff, isolated SQLite."""
from dataclasses import replace
import pytest
from se.src.domain.schemas.renewable_task_lease import runner_principal_fingerprint
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.contracts.inference import InferenceUsage
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate
from se.tests.integration.test_uar01b3_resume_preack import prepare as prepare_resume

@pytest.mark.asyncio
@pytest.mark.parametrize("kind",["fork","retry","aggregate"])
async def test_descendant_seed_cannot_drift_after_activation(graph,kind):
    svc,store,ctx,act=await activate(graph,kind,False)
    fence=act.renewable_lease.projection_fence(ctx.execution_id)
    before=await svc.get_budget(ctx.task_id)
    for invalid in (
        replace(ctx,input={"prompt":"forged"}),
        replace(ctx,metadata={**ctx.metadata,"model":"forged"}),
        replace(ctx,branch_base_transcript=[{"role":"user","content":"forged"}]),
        replace(ctx,branch_runtime_seed_fingerprint="forged"),
        replace(ctx,limits=ctx.limits.model_copy(update={"timeout_seconds":999})),
        replace(ctx,remaining_active_budget_seconds=999),
        replace(ctx,iteration=9),
    ):
        with pytest.raises(LeaseAuthorityConflictError):
            await store.require_owned_task_handoff(invalid,act.activated_execution_revision,fence)
        assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    await store.require_owned_task_handoff(ctx,act.activated_execution_revision,fence)

@pytest.mark.asyncio
async def test_resume_seed_cannot_mint_usage_or_mutate_input(graph):
    svc,store,ctx,spec=await prepare_resume(graph)
    consumed=await store.consume_resume_claim(spec)
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    for invalid in (replace(ctx,input={"prompt":"forged"}),
                    replace(ctx,metadata={**ctx.metadata,"model":"forged"}),
                    replace(ctx,usage=InferenceUsage(total_tokens=999)),
                    replace(ctx,tool_calls_used=99),replace(ctx,retry_attempts_used=99),
                    replace(ctx,limits=ctx.limits.model_copy(update={"timeout_seconds":999}))):
        with pytest.raises(LeaseAuthorityConflictError):
            await store.require_owned_task_handoff(invalid,consumed.consumed_execution_revision,fence,
                resume_plan=spec.plan,consumed=consumed)
        assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
    await store.require_owned_task_handoff(ctx,consumed.consumed_execution_revision,fence,
        resume_plan=spec.plan,consumed=consumed)

@pytest.mark.asyncio
async def test_root_seed_cannot_drift_after_admission(graph):
    from se.tests.integration.test_uar01b3_root_runtime import root_context
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
    svc,store,ctx=await root_context(graph)
    rt=runtime(svc,store)
    values=rt._new_execution_values(ctx)
    values.update(state="RUNNING",revision=1,started_at=ctx.clock.now_utc())
    admitted=await svc.start_root_task_scoped_execution(ctx.task_id,
        execution_id=ctx.execution_id,execution_values=values,
        owner_user_id=ctx.identity.user_id,lease_owner_instance_id="worker-a",lease_seconds=120,
        principal_fingerprint=runner_principal_fingerprint(ctx.agent,ctx.identity))
    ctx.branch_id=admitted.branch_id
    fence=admitted.lease.projection_fence(ctx.execution_id)
    for invalid in (replace(ctx,input={"prompt":"forged"}),replace(ctx,metadata={"model":"forged"}),
                    replace(ctx,resume_transcript=[{"role":"user","content":"forged"}]),
                    replace(ctx,branch_base_transcript=[])):
        with pytest.raises(LeaseAuthorityConflictError):
            await store.require_owned_task_handoff(invalid,1,fence)
        assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
    await store.require_owned_task_handoff(ctx,1,fence)

@pytest.mark.asyncio
async def test_runner_seed_cannot_extend_active_deadline(graph):
    svc,store,ctx,act=await activate(graph,"fork",False)
    fence=act.renewable_lease.projection_fence(ctx.execution_id)
    forged=replace(ctx,deadline=ctx.clock.monotonic()+3600)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(forged,act.activated_execution_revision,fence)
    assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
    await store.require_owned_task_handoff(ctx,act.activated_execution_revision,fence)
