"""Execution-scoped projection controls for renewable Tasks."""
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_descendant_resume_claim import graph, seed
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
from se.tests.integration.test_uar01b3_descendant_waiting import active_descendant
from se.tests.integration.test_uar01b3_projection_fence import iteration, tool_values, result_values

@pytest.mark.asyncio
async def test_task_projection_same_worker_cross_execution_and_rollback(graph):
    svc, store, a, ra, _ = await active_descendant(graph, "retry")
    _, _, b, rb, _ = await active_descendant(graph, "fork", task_id="other-task")
    assert a.fence() == b.fence()
    fa, fb = a.projection_fence(ra.id), b.projection_fence(rb.id)
    await store.save_iteration(iteration(ra.id), fresh_lease=fa)
    await store.save_iteration(iteration(rb.id), fresh_lease=fb)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_iteration(iteration(rb.id)["id"], {"state":"FAILED"}, fresh_lease=fa)
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.save_tool_call(tool_values(ra.id), fresh_lease=fa)
            await uow.agents.update_iteration(iteration(rb.id)["id"], {"state":"FAILED"}, fresh_lease=fa)
            await uow.commit()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_tool_call(ra.id,"tc") is None
        await uow.commit()
    assert (await store.load_iteration(rb.id,iteration_number=1)).state == "THINKING"
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.save_tool_call({**tool_values(ra.id),"iteration_id":iteration(rb.id)["id"]},fresh_lease=fa)
        await uow.rollback()

@pytest.mark.asyncio
async def test_task_projection_stale_generation_after_resume(graph):
    svc, store, old, plan = await seed(graph, "fork", True)
    spec = await spec_for(store, plan, owner=old.owner_instance_id)
    new = (await store.consume_resume_claim(spec)).renewable_lease
    eid = plan.execution_id
    f0, f1 = old.projection_fence(eid), new.projection_fence(eid)
    assert new.lease_generation == 2
    await store.save_iteration(iteration(eid), fresh_lease=f1)
    await store.update_checkpoint(eid,{"context_state":{"resumed":True}},fresh_lease=f1)
    for fence in (f0, new.fence()):
        with pytest.raises(LeaseAuthorityConflictError):
            await store.update_iteration(iteration(eid)["id"],{"state":"FAILED"},fresh_lease=fence)
    assert (await store.load_iteration(eid,iteration_number=1)).state == "THINKING"
    assert (await store.load_execution(eid)).context_state["_uar_fresh_lease"] == new.marker()

@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["foreign-result", "arguments", "committed-result"])
async def test_task_raw_tool_projection_integrity(graph, damage):
    _, store, lease, row, _ = await active_descendant(graph,"retry")
    fence = lease.projection_fence(row.id)
    await store.save_iteration(iteration(row.id),fresh_lease=fence)
    call = await store.save_tool_call(tool_values(row.id),fresh_lease=fence)
    if damage == "committed-result":
        await store.save_tool_result(result_values(row.id),fresh_lease=fence)
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            if damage == "foreign-result":
                await uow.agents.save_tool_result({**result_values(row.id),"invocation_id":"foreign"},fresh_lease=fence)
            elif damage == "arguments":
                await uow.agents.update_tool_call(call.id,{"arguments":{"a":99}},fresh_lease=fence)
            else:
                await uow.agents.update_tool_result(row.id,"tc",{"success":True,"output":{"forged":True}},fresh_lease=fence)
        await uow.rollback()
    async with store.uow_factory() as uow:
        assert (await uow.agents.get_tool_call(row.id,"tc")).arguments == {"a":1}
        await uow.commit()
    result = await store.load_tool_result(row.id,"tc")
    if damage == "committed-result":
        assert result.success is False and result.commit_state == "COMMITTED"
    else:
        assert result is None
