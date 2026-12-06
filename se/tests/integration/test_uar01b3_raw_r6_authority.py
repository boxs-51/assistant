"""Raw Task projection must prove R6 outcome and unique invocation binding."""
import pytest
from se.src.infrastructure.storage.models.sql.capability import CapabilityInvocationRecord
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_lineage_activation import graph
from se.tests.integration.test_uar01b3_renewable_task_finish import root
from se.tests.integration.test_uar01b3_projection_fence import iteration, tool_values, result_values

async def setup(graph):
    _, _, store = graph
    svc, lease, row = await root(store)
    f = lease.projection_fence(row.id)
    await store.save_iteration(iteration(row.id), fresh_lease=f)
    await store.save_tool_call(tool_values(row.id), fresh_lease=f)
    return svc, store, row, f

async def invocation(store, row, state, remote, **changes):
    v = tool_values(row.id)
    async with store.uow_factory() as uow:
        uow.session.add(CapabilityInvocationRecord(**{
            "invocation_id":v["invocation_id"],"capability_id":v["capability_id"],
            "execution_id":row.id,"tool_call_id":v["tool_call_id"],"kind":"TOOL",
            "execution_mode":"REMOTE" if remote else "LOCAL","state":state,
            "remote_outcome_state":remote,"output":{"trusted":True},**changes}))
        await uow.commit()

@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["absent-success","inflight","terminal-forged","foreign-invocation","local-running"])
async def test_raw_result_requires_r6_outcome(graph, damage):
    svc, store, row, f = await setup(graph)
    before = await svc.get_budget(row.task_id)
    if damage == "inflight":
        await invocation(store,row,"RUNNING","IN_FLIGHT")
    elif damage == "terminal-forged":
        await invocation(store,row,"COMPLETED","TERMINAL_COMMITTED")
    elif damage == "foreign-invocation":
        await invocation(store,row,"COMPLETED","TERMINAL_COMMITTED",execution_id="foreign")
    elif damage == "local-running":
        await invocation(store,row,"RUNNING",None)
    values = {**result_values(row.id),"success":True,"output":{"forged":True},
              "error_code":None,"commit_state":"COMMITTED"}
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.save_tool_result(values,fresh_lease=f)
            await uow.commit()
    assert await store.load_tool_result(row.id,"tc") is None
    assert (await svc.get_budget(row.task_id)).model_dump() == before.model_dump()

@pytest.mark.asyncio
async def test_raw_promotion_requires_terminal_proof(graph):
    _, store, row, f = await setup(graph)
    v = result_values(row.id)
    v["extra_metadata"] = {}
    await store.save_tool_result(v,fresh_lease=f)
    await invocation(store,row,"COMPLETED","TERMINAL_COMMITTED")
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.update_tool_result(row.id,"tc",{"commit_state":"COMMITTED","success":True,"output":{"forged":True}},fresh_lease=f)
            await uow.commit()
    assert (await store.load_tool_result(row.id,"tc")).commit_state == "PROVISIONAL"
    result = await store.load_committed_tool_result(row.id,"tc",fresh_lease=f)
    assert result.commit_state == "COMMITTED" and result.output == {"trusted":True}

@pytest.mark.asyncio
@pytest.mark.parametrize("collision", ["existing-invocation","existing-binding"])
async def test_raw_tool_call_unique_invocation_binding(graph, collision):
    _, store, row, fence = await setup(graph)
    if collision == "existing-invocation":
        await invocation(store,row,"RUNNING","IN_FLIGHT",invocation_id="reserved-inv")
        inv = "reserved-inv"
    else:
        inv = tool_values(row.id)["invocation_id"]
    v = {**tool_values(row.id),"id":row.id+":other","tool_call_id":"other","invocation_id":inv}
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.save_tool_call(v,fresh_lease=fence)
            await uow.commit()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_tool_call(row.id,"other") is None
        await uow.commit()
