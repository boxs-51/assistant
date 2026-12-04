"""Raw repository authority and continuation admission RED-first (isolated SQL)."""
import pytest
from se.tests.integration.test_uar01b3_projection_fence import (
    store, create, fence, values, iteration, tool_values, result_values, waiting_values,
)
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError

@pytest.mark.asyncio
@pytest.mark.parametrize("op", ["update", "cas", "insert_iteration"])
async def test_raw_writer_rejects_fresh_without_fence(store, op):
    row = await create(store)
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            if op == "update":
                await uow.agents.update_execution(row.id, {"context_state": None})
            elif op == "cas":
                await uow.agents.compare_and_set_execution(row.id, 1, {"state": "FAILED"})
            else:
                await uow.agents.save_iteration(iteration())
        await uow.rollback()
    saved = await store.load_execution(row.id)
    assert saved.state == "RUNNING" and saved.revision == 1
    assert saved.context_state["_uar_fresh_lease"] == fence(row)
    assert await store.load_iteration(row.id, iteration_number=1) is None

@pytest.mark.asyncio
async def test_raw_save_rejects_forged_marker(store):
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.save_execution({**values(), "state": "RUNNING", "revision": 1,
                "context_state": {"_uar_fresh_lease": {"owner_instance_id": "fake", "lease_generation": 1}}})
        await uow.rollback()
    assert await store.load_execution("fresh") is None

@pytest.mark.asyncio
async def test_raw_iteration_update_cannot_reparent(store):
    row = await create(store)
    await store.save_iteration(iteration(), fresh_lease=fence(row))
    await store.save_execution({**values(), "id": "legacy", "state": "RUNNING", "revision": 1})
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_iteration(iteration()["id"], {"execution_id": "legacy"})
        await uow.rollback()
    assert (await store.load_iteration(row.id, iteration_number=1)).execution_id == row.id

@pytest.mark.asyncio
async def test_raw_waiting_resume_cannot_drop_renewable_authority(store):
    row = await create(store)
    v, cp = waiting_values(row)
    await store.commit_waiting_checkpoint(row.id, 1, v, checkpoint_values=cp,
        pending_invocations=[], fresh_lease=fence(row))
    async with store.uow_factory() as uow:
        resumed = await uow.agents.compare_and_set_waiting_execution(row.id, 2,
            cp["checkpoint_id"], "CONNECTION", {"state": "RUNNING", "wait_reason": None})
        assert resumed is None
        await uow.rollback()
    saved = await store.load_execution(row.id)
    assert saved.state == "WAITING" and saved.revision == 2 and saved.owner_instance_id is None

@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["retry", "fork", "aggregate"])
async def test_raw_activation_cannot_use_leased_task_execution(store, kind):
    from datetime import timedelta
    from se.tests.integration.test_uar01b_fresh_lease import now
    v = {**values(), "state": "RUNNING", "revision": 1, "task_id": "task", "branch_id": "branch"}
    if kind == "retry":
        v["retry_of_execution_id"] = "source"
    else:
        v.update(base_execution_id="source", base_checkpoint_id="cp")
    await store.save_execution(v)
    row = await store.acquire_execution_lease("fresh", owner_instance_id="worker", now_utc=now(),
        lease_expires_at=now()+timedelta(seconds=60))
    async with store.uow_factory() as uow:
        kw = dict(task_id="task", branch_id="branch", started_at=now())
        if kind == "retry":
            kw["source_execution_id"] = "source"
        else:
            kw.update(base_execution_id="source", base_checkpoint_id="cp")
        result = await getattr(uow.agents, "compare_and_set_"+kind+"_activation")(row.id, **kw)
        assert result is None
        await uow.rollback()
    saved = await store.load_execution(row.id)
    assert saved.revision == 1 and saved.owner_instance_id == "worker"

@pytest.mark.asyncio
async def test_raw_tool_projection_parent_and_fence(store):
    row = await create(store)
    await store.save_iteration(iteration(), fresh_lease=fence(row))
    await store.save_execution({**values(), "id": "legacy", "state": "RUNNING", "revision": 1})
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.save_tool_call({**tool_values("legacy"), "iteration_id": iteration()["id"]})
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.save_tool_result({**result_values("legacy"), "iteration_id": iteration()["id"]})
        await uow.rollback()
    call = await store.save_tool_call(tool_values(), fresh_lease=fence(row))
    result = await store.save_tool_result(result_values(), fresh_lease=fence(row))
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_tool_call(call.id, {"status": "COMPLETED"})
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_tool_result(row.id, call.tool_call_id, {"output": "bad"})
        await uow.rollback()
    assert (await store.load_tool_result(row.id, call.tool_call_id)).output == result.output

@pytest.mark.asyncio
async def test_fresh_waiting_exact_replay_preserves_winner(store):
    from se.src.runtimes.agent.persistence import ExecutionConflictError
    row = await create(store)
    v, cp = waiting_values(row)
    f = fence(row)
    first = await store.commit_waiting_checkpoint(row.id, 1, v, checkpoint_values=cp,
        pending_invocations=[], fresh_lease=f)
    replay = await store.commit_waiting_checkpoint(row.id, 1, v, checkpoint_values=cp,
        pending_invocations=[], fresh_lease=f)
    assert replay.revision == first.revision == 2
    assert replay.current_checkpoint_id == first.current_checkpoint_id
    with pytest.raises(LeaseAuthorityConflictError):
        await store.commit_waiting_checkpoint(row.id, 1, v, checkpoint_values=cp,
            pending_invocations=[], fresh_lease={**f, "owner_instance_id": "wrong"})
    with pytest.raises(ExecutionConflictError):
        await store.commit_waiting_checkpoint(row.id, 1, v,
            checkpoint_values={**cp, "transcript_snapshot": [{"role": "user", "content": "changed"}]},
            pending_invocations=[], fresh_lease=f)
    with pytest.raises(ExecutionConflictError):
        await store.commit_waiting_checkpoint(row.id, 1, {**v, "wait_reason": "RECOVERY"},
            checkpoint_values=cp, pending_invocations=[], fresh_lease=f)
    assert (await store.load_execution(row.id)).revision == 2
