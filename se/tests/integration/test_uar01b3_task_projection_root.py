"""Root Task projection and R6 promotion through the existing Store."""
import pytest
from se.src.infrastructure.storage.models.sql.capability import CapabilityInvocationRecord
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_lineage_activation import graph
from se.tests.integration.test_uar01b3_renewable_task_finish import root
from se.tests.integration.test_uar01b3_projection_fence import iteration, tool_values, result_values

@pytest.mark.asyncio
async def test_task_root_projection_and_remote_promotion(graph):
    _, _, store = graph
    svc, lease, row = await root(store)
    f = lease.projection_fence(row.id)
    before = await svc.get_budget(row.task_id)
    await store.update_checkpoint(row.id, {"context_state":{"projection":"root"}},fresh_lease=f)
    await store.save_iteration(iteration(row.id),fresh_lease=f)
    await store.save_tool_call(tool_values(row.id),fresh_lease=f)
    v = result_values(row.id)
    v["extra_metadata"] = {}
    assert (await store.save_tool_result(v,fresh_lease=f)).commit_state == "PROVISIONAL"
    async with store.uow_factory() as uow:
        uow.session.add(CapabilityInvocationRecord(
            invocation_id=v["invocation_id"],capability_id=v["capability_id"],
            execution_id=row.id,tool_call_id=v["tool_call_id"],
            kind="TOOL",execution_mode="REMOTE",state="COMPLETED",
            remote_outcome_state="TERMINAL_COMMITTED",output={"trusted":True}))
        await uow.commit()
    with pytest.raises(LeaseAuthorityConflictError):
        await store.load_committed_tool_result(row.id,"tc")
    assert (await store.load_tool_result(row.id,"tc")).commit_state == "PROVISIONAL"
    result = await store.load_committed_tool_result(row.id,"tc",fresh_lease=f)
    assert result.commit_state == "COMMITTED" and result.output == {"trusted":True}
    assert (await svc.get_budget(row.task_id)).model_dump() == before.model_dump()
    assert (await store.load_execution(row.id)).revision == 1
