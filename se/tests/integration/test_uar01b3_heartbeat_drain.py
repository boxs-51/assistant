"""Cancellation must drain an already-started bounded SQL renewal."""
import asyncio
import pytest
from se.src.runtimes.agent.lease_heartbeat import FreshExecutionLeaseHeartbeat
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate

@pytest.mark.asyncio
@pytest.mark.parametrize("repeat",[False,True])
async def test_cancel_drains_locked_renewal_before_return(graph,repeat):
    svc,store,ctx,act=await activate(graph)
    lease=act.renewable_lease
    locked,release,committed=asyncio.Event(),asyncio.Event(),asyncio.Event()
    cancelled=[]
    async def renew(*args,**kwargs):
        async with store.uow_factory() as uow:
            await uow.agents.lock_task_projection_lease(ctx.execution_id,lease.projection_fence(ctx.execution_id))
            locked.set()
            try:
                await release.wait()
                await uow.commit()
                committed.set()
            except asyncio.CancelledError:
                cancelled.append(True)
                raise
    store.renew_fresh_execution_lease=renew
    hb=FreshExecutionLeaseHeartbeat(store,ctx.execution_id,**lease.fence(),
        task_projection_fence=lease.projection_fence(ctx.execution_id),lease_seconds=30,interval_seconds=.01)
    task=asyncio.create_task(hb.run(lambda: asyncio.Event().wait(),cancellation_event=ctx.cancellation_event))
    try:
        await asyncio.wait_for(locked.wait(),10)
        task.cancel()
        for _ in range(10):
            await asyncio.sleep(0)
        if repeat:
            task.cancel()
        await asyncio.sleep(.05)
        assert not cancelled and not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task,10)
        assert committed.is_set() and not cancelled
        await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
            source_revision=2,transition_values={"state":"CANCELLED"},
            delegated=lease.delegated,renewable_lease=lease)
        assert (await store.load_execution(ctx.execution_id)).state=="CANCELLED"
    finally:
        release.set()
        await asyncio.gather(task,return_exceptions=True)
