"""Runtime-capable root admission is not a publication claim."""
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_live_grant import graph, admitted

@pytest.mark.asyncio
@pytest.mark.parametrize("writer",["checkpoint","finish"])
async def test_unclaimed_root_cannot_publish(graph,writer):
    svc,store,ctx,rt,lease=await admitted(graph)
    fence=lease.projection_fence(ctx.execution_id)
    before=await svc.get_budget(ctx.task_id)
    with pytest.raises(LeaseAuthorityConflictError):
        if writer=="checkpoint":
            await store.update_checkpoint(ctx.execution_id,{"transcript":[{"role":"assistant","content":"forged"}]},fresh_lease=fence)
        else:
            await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
                source_revision=1,transition_values={"state":"COMPLETED","result":{"output":"forged"}},
                delegated=False,renewable_lease=lease)
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="RUNNING" and not row.result and not row.transcript
    assert "_uar_runner_claim" not in row.context_state
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
        source_revision=1,transition_values={"state":"CANCELLED"},
        delegated=False,renewable_lease=lease)
    assert (await store.load_execution(ctx.execution_id)).state=="CANCELLED"
