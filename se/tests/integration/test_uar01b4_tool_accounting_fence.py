"""Renewable Task ToolCall accounting on an isolated database, with no tool effects."""
from datetime import datetime, timedelta

import pytest

from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401 - register SQL relationships
from se.src.infrastructure.storage.repositories import agent as agent_repository
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_owned_runtime_handoff import activate, graph


async def prepare_tool_batch(graph):
    service, store, context, activation = await activate(graph)
    fence = activation.renewable_lease.projection_fence(context.execution_id)
    iteration_id = f"{context.execution_id}:iteration:1"
    batch = [
        {"execution_id": context.execution_id, "tool_call_id": tool_id,
         "capability_id": "synthetic.read", "arguments": {"resource": resource}}
        for tool_id, resource in (("read-one", "fixture A"), ("read-two", "fixture B"))
    ]
    await store.save_iteration({
        "id": iteration_id, "execution_id": context.execution_id, "iteration": 1,
        "state": "WAITING_TOOL", "tool_call_ids": [call["tool_call_id"] for call in batch],
    }, fresh_lease=fence)
    for call in batch:
        await store.save_tool_call({**call, "iteration_id": iteration_id, "status": "PENDING",
                                    "invocation_id": f"fixture:{call['tool_call_id']}"}, fresh_lease=fence)
    return service, store, context, batch, {"task_projection_fence": fence, "iteration_id": iteration_id}


@pytest.mark.asyncio
async def test_active_task_accounts_saved_iteration_batch_once(graph):
    service, store, context, batch, authority = await prepare_tool_batch(graph)
    before = await service.get_budget(context.task_id)
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, batch, **authority)
    await store.require_owned_task_handoff(context, 2, authority["task_projection_fence"])
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, batch)
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, batch[:1], **authority)
    changed = [batch[0], {**batch[1], "arguments": {"resource": "new fixture selection"}}]
    with pytest.raises(LeaseAuthorityConflictError):
        await service.reserve_tool_call_batch(context.task_id, changed, **authority)
    assert (await service.get_budget(context.task_id)).model_dump() == before.model_dump()

    first = await service.reserve_tool_call_batch(context.task_id, batch, **authority)
    assert first.used_tool_calls == before.used_tool_calls + len(batch)
    assert (await service.reserve_tool_call_batch(context.task_id, batch, **authority)).model_dump() == first.model_dump()
    async with store.uow_factory() as uow:
        for call in batch:
            assert await uow.agents.get_task_budget_reservation(context.task_id, "TOOL_CALL", call["tool_call_id"])


@pytest.mark.asyncio
async def test_expiry_before_tool_charge_commit_rolls_back_whole_batch(graph, monkeypatch):
    service, store, context, batch, authority = await prepare_tool_batch(graph)
    await store.require_owned_task_handoff(context, 2, authority["task_projection_fence"])
    source = await store.load_execution(context.execution_id)
    before = await service.get_budget(context.task_id)
    written = []
    original = agent_repository.AgentRepository.save_task_budget_reservation

    class ExpiredClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return source.lease_expires_at + timedelta(seconds=1)

    async def save_then_expire(repo, values):
        result = await original(repo, values)
        if values["kind"] == "TOOL_CALL":
            written.append(values["reservation_key"])
            if len(written) == len(batch):
                fixture.setattr(agent_repository, "datetime", ExpiredClock)
        return result

    with monkeypatch.context() as fixture:
        fixture.setattr(agent_repository.AgentRepository, "save_task_budget_reservation", save_then_expire)
        with pytest.raises(LeaseAuthorityConflictError):
            await service.reserve_tool_call_batch(context.task_id, batch, **authority)
    assert written == [call["tool_call_id"] for call in batch]
    assert (await service.get_budget(context.task_id)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        for call in batch:
            assert await uow.agents.get_task_budget_reservation(context.task_id, "TOOL_CALL", call["tool_call_id"]) is None
