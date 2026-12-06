"""Raw pending checkpoint snapshot cannot be forged or appended to history."""
import pytest
from se.src.domain.schemas.renewable_task_lease import RenewableTaskLease
from se.src.runtimes.agent.checkpoint_transcript_writer import write_transcript_representation_in_uow
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_raw_r6_authority import graph, setup, invocation
from se.tests.integration.test_uar01b3_descendant_resume_claim import seed
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
from se.tests.integration.test_uar01b3_projection_fence import waiting_values, tool_values, iteration

def pending(row, cp, **changes):
    v = tool_values(row.id)
    return dict(checkpoint_id=cp, ordinal=0, invocation_id=v["invocation_id"],
                invocation_revision=0, tool_call_id=v["tool_call_id"],
                capability_id=v["capability_id"], idempotency="UNKNOWN",
                observed_remote_outcome_state="IN_FLIGHT", **changes)

async def ref_backed(uow, cp):
    proven = await write_transcript_representation_in_uow(uow,messages=cp["transcript_snapshot"])
    return {**cp,"transcript_snapshot":None,"transcript_ref":proven.transcript_ref,
            "transcript_version":proven.transcript_version}

@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["foreign-invocation","wrong-revision"])
async def test_raw_pending_snapshot_proof(graph, damage):
    _, store, row, fence = await setup(graph)
    await invocation(store,row,"RUNNING","IN_FLIGHT",
                     **({"execution_id":"foreign"} if damage=="foreign-invocation" else {}))
    _, cp = waiting_values(row)
    cp.update(task_id=row.task_id, branch_id=row.branch_id)
    v = pending(row,cp["checkpoint_id"])
    if damage=="wrong-revision":
        v["invocation_revision"]=99
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.save_execution_checkpoint(await ref_backed(uow,cp),fresh_lease=fence)
            await uow.agents.save_checkpoint_pending_invocations([v],fresh_lease=fence)
            await uow.commit()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_execution_checkpoint(cp["checkpoint_id"]) is None
        await uow.commit()

@pytest.mark.asyncio
async def test_resumed_task_cannot_append_to_old_pending_snapshot(graph):
    svc, store, old, plan = await seed(graph,"fork",True)
    lease = (await store.consume_resume_claim(await spec_for(store,plan))).renewable_lease
    row = await store.load_execution(plan.execution_id)
    f = lease.projection_fence(row.id)
    await store.save_iteration(iteration(row.id),fresh_lease=f)
    await store.save_tool_call(tool_values(row.id),fresh_lease=f)
    await invocation(store,row,"RUNNING","IN_FLIGHT")
    v = pending(row,plan.checkpoint_id)
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.save_checkpoint_pending_invocation(v,fresh_lease=f)
            await uow.commit()
    async with store.uow_factory() as uow:
        assert await uow.agents.list_checkpoint_pending_invocations(plan.checkpoint_id)==[]
        await uow.commit()

@pytest.mark.asyncio
async def test_pending_snapshot_atomic_stage_and_orphan_denial(graph):
    svc, store, row, f = await setup(graph)
    lease = RenewableTaskLease(**f["task_lease"])
    await invocation(store,row,"RUNNING","IN_FLIGHT")
    v, cp = waiting_values(row)
    cp.update(task_id=row.task_id,branch_id=row.branch_id)
    orphan = {**cp,"checkpoint_id":"orphan"}
    async with store.uow_factory() as uow:
        await uow.agents.save_execution_checkpoint(await ref_backed(uow,orphan),fresh_lease=f)
        await uow.commit()
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.save_checkpoint_pending_invocation(pending(row,"orphan"),fresh_lease=f)
            await uow.commit()
    before = await svc.get_budget(row.task_id)
    refs = [{k:v for k,v in pending(row,cp["checkpoint_id"]).items()
             if k in ("ordinal","invocation_id","tool_call_id","capability_id")}]
    args = dict(execution_id=row.id,source_revision=row.revision,transition_values=v,
        delegated=False,checkpoint_values=cp,pending_invocations=refs,renewable_lease=lease)
    assert await svc.finish_task_scoped_execution(row.task_id,**args)==2
    after = await svc.get_budget(row.task_id)
    assert after.active_executions==before.active_executions-1
    assert await svc.finish_task_scoped_execution(row.task_id,**args)==2
    assert (await svc.get_budget(row.task_id)).model_dump()==after.model_dump()
    async with store.uow_factory() as uow:
        items=await uow.agents.list_checkpoint_pending_invocations(cp["checkpoint_id"])
        assert len(items)==1 and items[0].invocation_revision==0
        assert items[0].observed_remote_outcome_state=="IN_FLIGHT"
        assert await uow.agents.list_checkpoint_pending_invocations("orphan")==[]
        await uow.commit()
