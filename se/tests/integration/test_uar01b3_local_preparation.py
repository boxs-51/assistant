"""Local task ownership and post-claim context drift controls."""
import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock
import pytest
from se.src.runtimes.agent.persistence import ExecutionConflictError, LeaseAuthorityConflictError
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.tests.integration.test_uar01b3_resume_preack import graph, prepare
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime, activate

@pytest.mark.asyncio
@pytest.mark.parametrize("op",["prepare","recover","activate"])
async def test_private_resume_method_requires_local_owner(graph,op):
    svc,store,ctx,spec=await prepare(graph)
    consumed=await store.consume_resume_claim(spec)
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    await store.require_owned_task_handoff(ctx,4,fence,resume_plan=spec.plan,consumed=consumed)
    rt=runtime(svc,store)
    row=await store.load_execution(ctx.execution_id)
    with pytest.raises((ExecutionConflictError,LeaseAuthorityConflictError)):
        if op=="prepare":
            await rt._prepare_claimed_resume_activation(ctx,plan=spec.plan,consumed=consumed,fresh_lease=fence)
        elif op=="recover":
            await rt._recover_claimed_resume(ctx,plan=spec.plan,consumed=consumed,error_message="foreign",fresh_lease=fence)
        else:
            await rt._activate_claimed_resume_context(ctx,spec.plan,consumed,fresh_lease=fence)
    saved=await store.load_execution(ctx.execution_id)
    assert saved.revision==row.revision and saved.context_state==row.context_state
    assert ctx.resume_revision==spec.plan.expected_execution_revision

@pytest.mark.asyncio
async def test_post_claim_seed_drift_cannot_start_loop(graph):
    svc,store,ctx,act=await activate(graph,"fork",False)
    rt=runtime(svc,store)
    original=store.require_owned_task_handoff
    async def drift(context,*args,**kwargs):
        result=await original(context,*args,**kwargs)
        context.input={"prompt":"rewritten after claim"}
        return result
    store.require_owned_task_handoff=drift
    rt._execute_loop=AsyncMock(return_value=AgentExecutionResult(
        execution_id=ctx.execution_id,agent_id=ctx.agent_id,state=AgentLoopState.COMPLETED))
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.execute(ctx,durable_revision=2,renewable_lease=act.renewable_lease)
    rt._execute_loop.assert_not_awaited()

@pytest.mark.asyncio
async def test_ack_callback_cannot_rewrite_runner_seed(graph):
    svc,store,ctx,spec=await prepare(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    rt._execute_loop=AsyncMock()
    async def ack(consumed):
        ctx.metadata["model"]="forged"
        with pytest.raises(LeaseAuthorityConflictError):
            await rt._recover_claimed_resume(ctx,plan=spec.plan,consumed=consumed,
                error_message="foreign",fresh_lease=consumed.renewable_lease.projection_fence(ctx.execution_id))
    try:
        with pytest.raises(LeaseAuthorityConflictError):
            await rt.run_owned_task_resume(sup,ctx,spec,on_ready=ack)
        rt._execute_loop.assert_not_awaited()
        assert not rt._owned_resume_operations and not rt._owned_task_handoffs
    finally:
        await sup.shutdown()
