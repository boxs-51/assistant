"""Compensation authority must not become inference runner authority."""
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_live_grant import graph, admitted

@pytest.mark.asyncio
@pytest.mark.parametrize("operation",["grant","accounting"])
async def test_compensation_claim_cannot_authorize_execution(graph,operation):
    svc,store,ctx,rt,lease=await admitted(graph)
    fence=lease.projection_fence(ctx.execution_id)
    iid=f"{ctx.execution_id}:iteration:1"
    request="compensation-inference"
    await store.save_iteration({"id":iid,"execution_id":ctx.execution_id,
        "iteration":1,"state":"PREPARING","inference_request_id":request},fresh_lease=fence)
    before=await svc.get_budget(ctx.task_id)
    await store.require_owned_task_handoff(ctx,1,fence,compensation_only=True)
    with pytest.raises(LeaseAuthorityConflictError):
        if operation=="grant":
            await store.require_live_task_runner_grant(ctx,fence)
        else:
            await svc.reserve_inference(ctx.task_id,request_id=request,
                task_projection_fence=fence,iteration_id=iid)
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
        source_revision=1,transition_values={"state":"CANCELLED"},
        delegated=False,renewable_lease=lease)
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="CANCELLED" and "_uar_runner_claim" not in row.context_state

@pytest.mark.asyncio
async def test_resume_prestart_compensation_releases_capacity(graph):
    from unittest.mock import AsyncMock
    from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
    from se.tests.integration.test_uar01b3_resume_preack import prepare
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
    svc,store,ctx,spec=await prepare(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    before=await svc.get_budget(ctx.task_id)
    sup.start_reserved=AsyncMock(side_effect=RuntimeError("synthetic start failure"))
    ack=AsyncMock()
    rt._execute_loop=AsyncMock()
    try:
        with pytest.raises(RuntimeError,match="synthetic start failure"):
            await rt.run_owned_task_resume(sup,ctx,spec,on_ready=ack)
        row=await store.load_execution(ctx.execution_id)
        assert row.state=="WAITING" and row.wait_reason=="RECOVERY" and row.revision==5
        assert row.owner_instance_id is None and "_uar_runner_claim" not in row.context_state
        after=await svc.get_budget(ctx.task_id)
        assert after.active_executions==before.active_executions
        assert after.active_parallel_agents==before.active_parallel_agents
        ack.assert_not_awaited()
        rt._execute_loop.assert_not_awaited()
        assert not sup._handles and not sup._reservations and not rt._owned_resume_operations
    finally:
        await sup.shutdown()
