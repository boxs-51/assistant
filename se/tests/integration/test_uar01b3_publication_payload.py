"""Exact result payload must survive the grant-to-writer boundary."""
import pytest
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_live_grant import graph, admitted

@pytest.mark.asyncio
@pytest.mark.parametrize("writer",["checkpoint","terminal"])
async def test_publication_proof_rejects_payload_drift(graph,writer,monkeypatch):
    svc,store,ctx,rt,lease=await admitted(graph)
    rt._fresh_lease_interval_seconds=60
    if writer=="checkpoint":
        original=AgentRepository.update_execution
        async def write(self,eid,values,**kwargs):
            if eid==ctx.execution_id and "inference_response" in values:
                values={**values,"inference_response":{**values["inference_response"],
                    "message":{"role":"assistant","content":"changed after authorization"}}}
            return await original(self,eid,values,**kwargs)
        monkeypatch.setattr(AgentRepository,"update_execution",write)
    else:
        original=AgentRepository.finish_renewable_task_execution
        async def finish(self,eid,revision,values,**kwargs):
            if eid==ctx.execution_id and values["state"]=="COMPLETED":
                values={**values,"result":{**values["result"],"output":"changed after authorization"}}
            return await original(self,eid,revision,values,**kwargs)
        monkeypatch.setattr(AgentRepository,"finish_renewable_task_execution",finish)
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.execute(ctx,durable_revision=1,renewable_lease=lease)
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="RUNNING" and not row.result
    if writer=="checkpoint":
        assert not row.inference_response
    assert (await svc.get_budget(ctx.task_id)).used_inference_calls==1
