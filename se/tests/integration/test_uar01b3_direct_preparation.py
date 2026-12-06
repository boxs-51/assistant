"""Direct preparation cannot bypass the owned renewable runner."""
from dataclasses import replace
import pytest
from se.src.runtimes.agent.persistence import ExecutionConflictError, LeaseAuthorityConflictError
from se.src.runtimes.agent.resume_claim import ResumeActivationError
from se.tests.integration.test_uar01b3_resume_preack import graph, prepare
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime

@pytest.mark.asyncio
@pytest.mark.parametrize("mode",["prepare","recover","legacy_receipt"])
async def test_direct_preparation_cannot_mutate_renewable_claim(graph,mode):
    svc,store,ctx,spec=await prepare(graph)
    consumed=await store.consume_resume_claim(spec)
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    rt=runtime(svc,store)
    before=await svc.get_budget(ctx.task_id)
    row=await store.load_execution(ctx.execution_id)
    with pytest.raises((ExecutionConflictError,LeaseAuthorityConflictError,ResumeActivationError)):
        if mode=="prepare":
            await rt.prepare_claimed_resume_activation(ctx,plan=spec.plan,consumed=consumed,fresh_lease=fence)
        elif mode=="recover":
            await rt.recover_claimed_resume(ctx,plan=spec.plan,consumed=consumed,error_message="forged",fresh_lease=fence)
        else:
            await rt.prepare_claimed_resume_activation(ctx,plan=spec.plan,
                consumed=replace(consumed,renewable_lease=None))
    saved=await store.load_execution(ctx.execution_id)
    assert saved.state=="RUNNING" and saved.revision==row.revision
    assert saved.context_state==row.context_state and saved.transcript==row.transcript
    assert ctx.resume_revision==spec.plan.expected_execution_revision
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()

@pytest.mark.asyncio
async def test_direct_preparation_rejects_even_after_runner_claim(graph):
    svc,store,ctx,spec=await prepare(graph)
    consumed=await store.consume_resume_claim(spec)
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    await store.require_owned_task_handoff(ctx,consumed.consumed_execution_revision,fence,
        resume_plan=spec.plan,consumed=consumed)
    rt=runtime(svc,store)
    before=await svc.get_budget(ctx.task_id)
    row=await store.load_execution(ctx.execution_id)
    with pytest.raises(ExecutionConflictError):
        await rt.prepare_claimed_resume_activation(ctx,plan=spec.plan,consumed=consumed,fresh_lease=fence)
    with pytest.raises(ExecutionConflictError):
        await rt.recover_claimed_resume(ctx,plan=spec.plan,consumed=consumed,
            error_message="foreign cancellation",fresh_lease=fence)
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.fail_claimed_resume(ctx,plan=spec.plan,
            consumed=replace(consumed,renewable_lease=None),error_message="foreign failure")
    after=await store.load_execution(ctx.execution_id)
    assert after.state=="RUNNING" and after.revision==row.revision
    assert after.context_state==row.context_state
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
