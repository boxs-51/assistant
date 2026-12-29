"""Development-only owned renewable Task runner over real SQL."""
import asyncio
from datetime import datetime, timezone, timedelta
from dataclasses import replace
from unittest.mock import AsyncMock
import pytest
from se.src.runtimes.agent.runtime import AgentRuntime
from se.src.runtimes.agent.persistence import ExecutionConflictError, LeaseAuthorityConflictError
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor, AgentExecutionOwnershipError
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.tests.integration.test_uar01b3_lineage_activation import graph, prepare
from se.tests.integration.test_uar01b2_runtime_lease import assert_drained
from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy, _ContextBuilder, _CountingInference

def runtime(svc, store, inference=None, *, f7t_canonicalizer=None):
    return AgentRuntime(context_builder=_ContextBuilder(), inference=inference or _CountingInference(),
        tool_execution=None, execution_policy=_AllowPolicy(), durable_store=store,
        f7t_canonicalizer=f7t_canonicalizer,
        task_budget_service=svc, fresh_lease_owner_instance_id="worker-a",
        fresh_lease_seconds=120, fresh_lease_interval_seconds=0.05)

async def activate(graph, kind="fork", delegated=True):
    _, svc, store = graph
    task, eid, boot, identity = await prepare(graph,kind,delegated)
    activation = await getattr(store,"activate_"+kind+"_execution")(boot,identity=identity,
        lease_owner_instance_id="worker-a",lease_seconds=120)
    boot.context.restore_active_budget(activation.remaining_active_budget_seconds)
    return svc, store, boot.context, activation

async def run(supervisor, rt, ctx, activation):
    return await supervisor.run(ctx,lambda: rt.execute(ctx,
        durable_revision=activation.activated_execution_revision,
        renewable_lease=activation.renewable_lease))

@pytest.mark.asyncio
@pytest.mark.parametrize("kind,delegated", [("retry",False),("fork",True),("aggregate",False)])
async def test_owned_task_real_loop(graph, kind, delegated):
    svc,store,ctx,activation=await activate(graph,kind,delegated)
    lease=activation.renewable_lease
    before=await svc.get_budget(ctx.task_id)
    renewed=asyncio.Event()
    original=store.renew_fresh_execution_lease
    async def renew(*args,**kwargs):
        result=await original(*args,**kwargs)
        renewed.set()
        return result
    store.renew_fresh_execution_lease=renew
    class Inference(_CountingInference):
        async def complete(self,request):
            await asyncio.wait_for(renewed.wait(),10)
            return await super().complete(request)
    inf=Inference()
    rt=runtime(svc,store,inf)
    sup=AgentExecutionSupervisor()
    result=await run(sup,rt,ctx,activation)
    assert result.state is AgentLoopState.COMPLETED and inf.calls==1
    saved=await store.load_execution(ctx.execution_id)
    assert saved.state=="COMPLETED" and saved.revision==3 and saved.owner_instance_id is None
    assert saved.context_state["_uar_fresh_lease"]==lease.marker()
    assert saved.transcript
    after=await svc.get_budget(ctx.task_id)
    assert after.active_executions==before.active_executions-1
    assert after.active_parallel_agents==before.active_parallel_agents-int(delegated)
    assert after.used_executions==before.used_executions
    assert_drained(sup,ctx.execution_id)

@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["cancel","lost","duplicate","failure"])
async def test_owned_task_controls(graph,mode):
    svc,store,ctx,activation=await activate(graph)
    lease=activation.renewable_lease
    before=await svc.get_budget(ctx.task_id)
    rt=runtime(svc,store)
    sup,other=AgentExecutionSupervisor(),AgentExecutionSupervisor()
    entered,proceed,stopped=asyncio.Event(),asyncio.Event(),asyncio.Event()
    async def loop(context,**kwargs):
        assert kwargs["fresh_lease"]==lease.projection_fence(ctx.execution_id)
        entered.set()
        try:
            await proceed.wait()
            if mode=="failure":
                raise RuntimeError("synthetic failure")
            return AgentExecutionResult(execution_id=ctx.execution_id,agent_id=ctx.agent_id,
                state=AgentLoopState.COMPLETED)
        finally:
            stopped.set()
    rt._execute_loop=loop
    task=asyncio.create_task(run(sup,rt,ctx,activation))
    entry=asyncio.create_task(entered.wait())
    try:
        done,_=await asyncio.wait({task,entry},timeout=10,return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            await task
        assert entered.is_set()
        if mode=="cancel":
            await sup.cancel_execution(ctx.execution_id)
            with pytest.raises(asyncio.CancelledError):
                await task
        elif mode=="lost":
            async with store.uow_factory() as uow:
                row=await uow.agents.get_execution(ctx.execution_id)
                row.lease_expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
                await uow.commit()
            with pytest.raises(LeaseAuthorityConflictError):
                await asyncio.wait_for(task,15)
        elif mode=="duplicate":
            duplicate=replace(ctx,cancellation_event=asyncio.Event())
            with pytest.raises(AgentExecutionOwnershipError):
                await run(sup,rt,duplicate,activation)
            with pytest.raises((ExecutionConflictError,LeaseAuthorityConflictError)):
                await run(other,rt,duplicate,activation)
            proceed.set()
            assert (await task).state is AgentLoopState.COMPLETED
        else:
            proceed.set()
            with pytest.raises(RuntimeError,match="synthetic failure"):
                await task
        assert stopped.is_set()
        row=await store.load_execution(ctx.execution_id)
        after=await svc.get_budget(ctx.task_id)
        if mode=="lost":
            assert row.state=="RUNNING" and row.revision==2
            assert after.model_dump()==before.model_dump()
            assert ctx.cancellation_event.is_set()
        else:
            assert row.state=={"cancel":"CANCELLED","duplicate":"COMPLETED","failure":"FAILED"}[mode]
            assert row.revision==3 and row.owner_instance_id is None
            assert after.active_executions==before.active_executions-1
            assert after.active_parallel_agents==before.active_parallel_agents-1
        assert_drained(sup,ctx.execution_id)
    finally:
        entry.cancel()
        await asyncio.gather(entry,return_exceptions=True)
        proceed.set()
        await sup.shutdown()
        await other.shutdown()
        await asyncio.gather(task,return_exceptions=True)

@pytest.mark.asyncio
async def test_handoff_rejects_wrong_scope_revision_and_pending_dispatch(graph):
    svc,store,ctx,activation=await activate(graph)
    lease=activation.renewable_lease
    before=await svc.get_budget(ctx.task_id)
    rt=runtime(svc,store)
    rt._execute_loop=AsyncMock()
    for invalid, revision, supplied in (
        (replace(ctx,agent_id="foreign-agent"),2,lease),
        (replace(ctx,session_id="foreign-session"),2,lease),
        (replace(ctx,branch_id="foreign-branch"),2,lease),
        (replace(ctx,execution_id="foreign-execution"),2,lease),
        (ctx,1,lease),
        (ctx,2,replace(lease,lease_generation=2)),
        (ctx,2,replace(lease,owner_instance_id="foreign")),
        (replace(ctx,resume_pending_tool_calls=[{"id":"pending"}]),2,lease),
        (ctx,2,None),
    ):
        with pytest.raises((ExecutionConflictError,LeaseAuthorityConflictError)):
            await rt.execute(invalid,durable_revision=revision,renewable_lease=supplied)
    rt._execute_loop.assert_not_awaited()
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="RUNNING" and row.revision==2
    assert row.context_state["_uar_fresh_lease"]==lease.marker()

@pytest.mark.asyncio
async def test_owned_task_tool_dispatch_hold(graph):
    from se.src.runtimes.agent.contracts.inference import InferenceToolCall
    svc,store,ctx,activation=await activate(graph)
    class Inference(_CountingInference):
        async def complete(self,request):
            response=await super().complete(request)
            message=response.message.model_copy(update={"tool_calls":(
                InferenceToolCall(id="tc",name="synthetic.tool",arguments={}),)})
            return response.model_copy(update={"message":message})
    rt=runtime(svc,store,Inference())
    rt._persist_tool_call=AsyncMock()
    result=await run(AgentExecutionSupervisor(),rt,ctx,activation)
    assert result.state is AgentLoopState.FAILED
    assert "FRESH_LEASE_TOOL_DISPATCH_UNSUPPORTED" in result.error_message
    rt._persist_tool_call.assert_not_awaited()
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="FAILED" and row.owner_instance_id is None
