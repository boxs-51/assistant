"""A revoked runner accounts incurred usage but cannot publish a response."""
import pytest
from sqlalchemy import update
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.contracts.inference import InferenceUsage
from se.tests.integration.test_uar01b3_live_grant import graph, admitted
from se.tests.architecture.test_r2_1_stabilization_v2 import _RecordingPublisher

@pytest.mark.asyncio
@pytest.mark.parametrize("boundary",["response","accounting"])
async def test_post_inference_revocation_preserves_usage(graph,boundary):
    svc,store,ctx,rt,lease=await admitted(graph)
    sessions,_,_=graph
    before=await svc.get_budget(ctx.task_id)
    pub=_RecordingPublisher()
    rt._event_publisher=pub
    rt._fresh_lease_interval_seconds=60
    async def revoke():
        async with sessions() as db:
            await db.execute(update(User).where(User.id==ctx.identity.user_id).values(status="inactive"))
            await db.commit()
    original=rt._inference.complete
    async def complete(request):
        result=await original(request)
        if boundary=="response":
            await revoke()
        return result.model_copy(update={"usage":InferenceUsage(total_tokens=7)})
    rt._inference.complete=complete
    if boundary=="accounting":
        original_account=svc.account_usage
        async def account(*args,**kwargs):
            result=await original_account(*args,**kwargs)
            await revoke()
            return result
        svc.account_usage=account
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.execute(ctx,durable_revision=1,renewable_lease=lease)
    assert rt._inference.calls==1
    after=await svc.get_budget(ctx.task_id)
    assert after.used_tokens==before.used_tokens+7
    assert after.used_inference_calls==before.used_inference_calls+1
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="RUNNING" and not row.result and not row.inference_response
    assert not any("done" in str(item) for item in (row.transcript or []))
    assert not any("completed" in str(e.event_name).lower() for e in pub.events)
