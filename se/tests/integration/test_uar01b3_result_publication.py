"""Revoke between boundary check and SQL publication."""
import pytest
from sqlalchemy import update
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_live_grant import graph, admitted
from se.tests.architecture.test_r2_1_stabilization_v2 import _RecordingPublisher

@pytest.mark.asyncio
@pytest.mark.parametrize("boundary",["checkpoint","terminal"])
async def test_result_publication_rechecks_grant_in_writer(graph,boundary):
    svc,store,ctx,rt,lease=await admitted(graph)
    sessions,_,_=graph
    rt._fresh_lease_interval_seconds=60
    pub=_RecordingPublisher()
    rt._event_publisher=pub
    async def revoke():
        async with sessions() as db:
            await db.execute(update(User).where(User.id==ctx.identity.user_id).values(status="inactive"))
            await db.commit()
    if boundary=="checkpoint":
        original=store.update_checkpoint
        async def write(eid,values,**kwargs):
            if "inference_response" in values:
                await revoke()
            return await original(eid,values,**kwargs)
        store.update_checkpoint=write
    else:
        original=svc.finish_task_scoped_execution
        async def finish(*args,**kwargs):
            if kwargs["transition_values"]["state"]=="COMPLETED":
                await revoke()
            return await original(*args,**kwargs)
        svc.finish_task_scoped_execution=finish
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.execute(ctx,durable_revision=1,renewable_lease=lease)
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="RUNNING" and not row.result
    if boundary=="checkpoint":
        assert not row.inference_response
    assert not any("execution.completed" in str(e.event_name).lower() for e in pub.events)

@pytest.mark.asyncio
async def test_completion_event_follows_durable_commit(graph):
    svc,store,ctx,rt,lease=await admitted(graph)
    from se.src.runtimes.agent.contracts import AgentLoopState
    class Publisher(_RecordingPublisher):
        async def publish(self,event):
            if str(event.event_name)=="agent.execution.completed":
                row=await store.load_execution(ctx.execution_id)
                observed.append((row.state,row.revision,row.owner_instance_id))
            await super().publish(event)
    observed=[]
    rt._event_publisher=Publisher()
    rt._fresh_lease_interval_seconds=60
    result=await rt.execute(ctx,durable_revision=1,renewable_lease=lease)
    assert result.state is AgentLoopState.COMPLETED
    assert observed==[("COMPLETED",2,None)]
