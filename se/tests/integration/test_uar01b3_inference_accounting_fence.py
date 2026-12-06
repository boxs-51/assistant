"""Renewable Task inference/usage cannot mutate after lease loss."""
from datetime import datetime, timezone, timedelta
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate, runtime, run
from se.tests.architecture.test_r2_1_stabilization_v2 import _CountingInference

@pytest.mark.asyncio
@pytest.mark.parametrize("boundary",["reserve_inference","account_usage"])
async def test_lease_loss_at_accounting_boundary(graph,boundary):
    svc,store,ctx,act=await activate(graph)
    before=await svc.get_budget(ctx.task_id)
    inf=_CountingInference()
    rt=runtime(svc,store,inf)
    # Expire at the exact SQL boundary, not via a racing heartbeat tick.
    rt._fresh_lease_interval_seconds=60
    original=getattr(svc,boundary)
    observed=[]
    async def lose(*args,**kwargs):
        observed.append(kwargs.get("request_id",kwargs.get("usage_key")))
        async with store.uow_factory() as uow:
            row=await uow.agents.get_execution(ctx.execution_id)
            row.lease_expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
            await uow.commit()
        return await original(*args,**kwargs)
    setattr(svc,boundary,lose)
    sup=AgentExecutionSupervisor()
    try:
        with pytest.raises(LeaseAuthorityConflictError):
            await run(sup,rt,ctx,act)
        assert len(observed)==1
        after=await svc.get_budget(ctx.task_id)
        expected_calls=int(boundary=="account_usage")
        assert inf.calls==expected_calls
        assert after.used_inference_calls==before.used_inference_calls+expected_calls
        assert after.used_tokens==before.used_tokens and after.used_cost_usd==before.used_cost_usd
        async with store.uow_factory() as uow:
            kind="INFERENCE" if boundary=="reserve_inference" else "USAGE"
            assert await uow.agents.get_task_budget_reservation(ctx.task_id,kind,observed[0]) is None
            await uow.rollback()
        row=await store.load_execution(ctx.execution_id)
        assert row.state=="RUNNING" and row.revision==2
        assert after.active_executions==before.active_executions
    finally:
        await sup.shutdown()

@pytest.mark.asyncio
async def test_accounting_exact_request_claim_and_replay(graph):
    from dataclasses import replace
    from se.src.runtimes.agent.task_budget import TaskBudgetConflictError
    svc,store,ctx,act=await activate(graph)
    lease=act.renewable_lease
    fence=lease.projection_fence(ctx.execution_id)
    iid=f"{ctx.execution_id}:iteration:1"
    request="inf-authority-test"
    args={"task_projection_fence":fence,"iteration_id":iid}
    before=await svc.get_budget(ctx.task_id)
    await store.save_iteration({"id":iid,"execution_id":ctx.execution_id,
        "iteration":1,"state":"PREPARING","inference_request_id":request},fresh_lease=fence)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.reserve_inference(ctx.task_id,request_id=request,**args)
    await store.require_owned_task_handoff(ctx,2,fence)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.reserve_inference(ctx.task_id,request_id=request)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.account_usage(ctx.task_id,usage_key=request,tokens=5)
    with pytest.raises(TaskBudgetConflictError):
        await svc.account_usage(ctx.task_id,usage_key=request,tokens=5,**args)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.reserve_inference(ctx.task_id,request_id="foreign",**args)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.reserve_inference(ctx.task_id,request_id=request,
            task_projection_fence=replace(lease,lease_generation=2).projection_fence(ctx.execution_id),iteration_id=iid)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_iteration(iid,{"inference_request_id":"forged"},fresh_lease=fence)
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    a=await svc.reserve_inference(ctx.task_id,request_id=request,**args)
    b=await svc.reserve_inference(ctx.task_id,request_id=request,**args)
    assert a.model_dump()==b.model_dump()
    a=await svc.account_usage(ctx.task_id,usage_key=request,tokens=5,cost_usd="0.01",**args)
    b=await svc.account_usage(ctx.task_id,usage_key=request,tokens=5,cost_usd="0.01",**args)
    assert a.model_dump()==b.model_dump()
    assert b.used_inference_calls==before.used_inference_calls+1 and b.used_tokens==before.used_tokens+5
    with pytest.raises(TaskBudgetConflictError):
        await svc.account_usage(ctx.task_id,usage_key=request,tokens=6,**args)
    assert (await svc.get_budget(ctx.task_id)).model_dump()==b.model_dump()
