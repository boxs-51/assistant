"""Owned renewable ResumeClaim preparation before accepted ACK; B4 HOLD."""
import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock
import pytest
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.agent import AgentDefinition
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError, ExecutionConflictError
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.tests.integration.test_uar01b3_descendant_resume_claim import graph, seed
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
from se.tests.integration.test_uar01b2_runtime_lease import assert_drained

async def prepare(graph):
    svc,store,old,plan=await seed(graph,"fork",True)
    ctx=await store.prepare_resume_plan_context(plan,
        identity=Identity(user_id=plan.target_user_id,auth_type="api_key",scopes={"*"}),
        agent=AgentDefinition(name=plan.agent_id,goal="resume",instruction="canonical-system"))
    spec=await spec_for(store,plan,owner=old.owner_instance_id)
    spec=replace(spec,runner_principal_fingerprint=ctx.prepared_principal_fingerprint)
    return svc,store,ctx,spec

@pytest.mark.asyncio
@pytest.mark.parametrize("mode",["success","cancel_preack"])
async def test_owned_resume_preack(graph,mode):
    svc,store,ctx,spec=await prepare(graph)
    before=await svc.get_budget(ctx.task_id)
    rt=runtime(svc,store)
    rt._execute_loop=AsyncMock(return_value=AgentExecutionResult(
        execution_id=ctx.execution_id,agent_id=ctx.agent_id,state=AgentLoopState.COMPLETED))
    sup=AgentExecutionSupervisor()
    ready,release=asyncio.Event(),asyncio.Event()
    async def ack(consumed):
        row=await store.load_execution(ctx.execution_id)
        assert row.state=="RUNNING" and row.revision==4 and row.lease_generation==2
        assert row.context_state["_uar_runner_claim"]=={"lease_generation":2,"execution_revision":4}
        assert ctx.resume_revision==4 and consumed.claim_id==spec.claim_id
        rt._execute_loop.assert_not_awaited()
        ready.set()
        if mode=="cancel_preack":
            await release.wait()
    caller=asyncio.create_task(rt.run_owned_task_resume(sup,ctx,spec,on_ready=ack))
    try:
        await asyncio.wait_for(ready.wait(),10)
        if mode=="cancel_preack":
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
            rt._execute_loop.assert_not_awaited()
        else:
            assert (await caller).state is AgentLoopState.COMPLETED
            rt._execute_loop.assert_awaited_once()
        row=await store.load_execution(ctx.execution_id)
        assert row.state==("WAITING" if mode=="cancel_preack" else "COMPLETED") and row.revision==5
        if mode=="cancel_preack":
            assert row.wait_reason=="RECOVERY"
        assert row.owner_instance_id is None and "_uar_runner_claim" not in row.context_state
        after=await svc.get_budget(ctx.task_id)
        assert after.active_executions==before.active_executions
        assert after.active_parallel_agents==before.active_parallel_agents
        assert_drained(sup,ctx.execution_id)
    finally:
        release.set()
        await sup.shutdown()
        await asyncio.gather(caller,return_exceptions=True)


@pytest.mark.asyncio
async def test_resume_preack_rejects_pending_tools_before_consumption(graph):
    svc,store,ctx,spec=await prepare(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    ack=AsyncMock()
    before=await svc.get_budget(ctx.task_id)
    try:
        invalid=replace(spec,plan=replace(spec.plan,ordered_tool_call_ids=("held-tool",)))
        with pytest.raises(ExecutionConflictError):
            await rt.run_owned_task_resume(sup,ctx,invalid,on_ready=ack)
        row=await store.load_execution(ctx.execution_id)
        assert row.state=="WAITING" and row.revision==spec.plan.expected_execution_revision
        assert (await svc.get_budget(ctx.task_id)).active_executions==before.active_executions
        ack.assert_not_awaited()
        assert_drained(sup,ctx.execution_id)
    finally:
        await sup.shutdown()


@pytest.mark.asyncio
async def test_resume_runner_claim_requires_exact_consumed_receipt(graph):
    svc,store,ctx,spec=await prepare(graph)
    consumed=await store.consume_resume_claim(spec)
    revision=consumed.consumed_execution_revision
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    for kwargs in ({}, {"resume_plan":spec.plan,"consumed":replace(consumed,resume_request_id="forged")},
                   {"resume_plan":spec.plan,"consumed":replace(consumed,already_consumed=True)}):
        with pytest.raises(LeaseAuthorityConflictError):
            await store.require_owned_task_handoff(ctx,revision,fence,**kwargs)
        row=await store.load_execution(ctx.execution_id)
        assert "_uar_runner_claim" not in row.context_state
    await store.require_owned_task_handoff(ctx,revision,fence,resume_plan=spec.plan,consumed=consumed)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(ctx,revision,fence,resume_plan=spec.plan,consumed=consumed)
