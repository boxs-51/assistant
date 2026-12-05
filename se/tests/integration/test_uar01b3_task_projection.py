"""Task projection fences are execution-bound, not shared worker credentials."""
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_descendant_resume_claim import graph, seed
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
from se.tests.integration.test_uar01b3_descendant_waiting import active_descendant
from se.tests.integration.test_uar01b3_projection_fence import iteration, tool_values, result_values

def projection(lease, eid):
    return {"execution_id": eid, "task_lease": lease.marker()}

@pytest.mark.asyncio
@pytest.mark.parametrize("kind,delegated", [("retry",False),("fork",True),("aggregate",False)])
async def test_task_projection_write_and_raw_lifecycle_denial(graph, kind, delegated):
    svc, store, lease, row, _ = await active_descendant(graph, kind, delegated)
    f = projection(lease, row.id)
    before = await svc.get_budget(row.task_id)
    await store.update_checkpoint(row.id, {"context_state":{"test_projection":True}}, fresh_lease=f)
    await store.save_iteration(iteration(row.id), fresh_lease=f)
    await store.update_iteration(iteration(row.id)["id"], {"state":"COMPLETED"}, fresh_lease=f)
    call = await store.save_tool_call(tool_values(row.id), fresh_lease=f)
    await store.update_tool_call(call.id, {"status":"FAILED"}, fresh_lease=f)
    result = await store.save_tool_result(result_values(row.id), fresh_lease=f)
    assert result.commit_state == "COMMITTED"
    saved = await store.load_execution(row.id)
    assert saved.context_state["_uar_fresh_lease"] == lease.marker()
    assert saved.revision == 2 and saved.context_state["test_projection"] is True
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.compare_and_set_execution(row.id,2,{"state":"COMPLETED"},fresh_lease=f)
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_execution(row.id,{"context_state":{}},fresh_lease=f)
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_iteration(iteration(row.id)["id"],{"state":"FAILED"})
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_tool_call(call.id,{"status":"COMPLETED"},fresh_lease=lease.fence())
        await uow.rollback()
    assert (await svc.get_budget(row.task_id)).model_dump() == before.model_dump()
    assert (await store.load_iteration(row.id,iteration_number=1)).state == "COMPLETED"
