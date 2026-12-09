"""PS-F03 RED-first: Owner-scoped AgentTask readback after coordinator recreation.

No Test Host/production DB; every provider/DB operation is fixture-local.
"""
from types import SimpleNamespace
from datetime import datetime, timezone

import pytest

from se.src.agent.registry import AgentRegistry
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.multi_agent import AgentTaskStatus
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator
from se.src.transport.gateway.api.v1.multi_agent_router import get_agent_task
from fastapi import HTTPException


def owner(user_id="personal-owner"):
    return Identity(user_id=user_id, auth_type="jwt")


def durable_record(*, user_id="personal-owner", status="COMPLETED", task_id="task-psf03"):
    now=datetime.now(tz=timezone.utc)
    return SimpleNamespace(
        id=task_id, session_id="agent-session-psf03", created_by=user_id,
        assigned_agent_id="personal-agent",
        revision=2, task_mode="FINITE",
        status=status, wait_reasons=[], input={"prompt":"Hello"},
        output={"state":"COMPLETED","output":"provider-finished"},
        error=None, created_at=now, updated_at=now,
        parent_task_id=None, connection_id=None, client_id=None,
        task_horizon_at=None, review_horizon_at=None,
    )


class StoredTasks:
    def __init__(self, *records):
        self.records={item.id:item for item in records}
        self.calls=[]
    async def load_owned_task(self, task_id, owner_user_id):
        self.calls.append((task_id, owner_user_id))
        task = self.records.get(task_id)
        return task if task is not None and task.created_by == owner_user_id else None


@pytest.mark.asyncio
async def test_f03_owner_can_read_completed_task_from_durable_after_new_coordinator():
    store=StoredTasks(durable_record())
    # Cold coordinator has no _sessions or _tasks, exactly as after OS restart.
    coordinator=MultiAgentCoordinator(AgentRegistry(), durable_store=store)
    payload=await get_agent_task("task-psf03",coordinator=coordinator,identity=owner())
    assert payload.task_id=="task-psf03"
    assert payload.status is AgentTaskStatus.COMPLETED
    assert payload.output["output"]=="provider-finished"
    assert store.calls==[("task-psf03", "personal-owner")]
    assert coordinator._sessions=={} and coordinator._tasks=={}


@pytest.mark.asyncio
async def test_f03_new_owner_cannot_read_foreign_durable_task():
    store=StoredTasks(durable_record())
    coordinator=MultiAgentCoordinator(AgentRegistry(), durable_store=store)
    with pytest.raises(HTTPException) as err:
        await get_agent_task("task-psf03",coordinator=coordinator,identity=owner("other-user"))
    assert err.value.status_code == 403
    assert err.value.detail == "Agent task access denied."
    assert store.calls == [("task-psf03", "other-user")]


@pytest.mark.asyncio
async def test_f03_missing_durable_task_returns_the_same_owner_denial():
    coordinator=MultiAgentCoordinator(AgentRegistry(), durable_store=StoredTasks())
    with pytest.raises(HTTPException) as err:
        await get_agent_task("missing-task",coordinator=coordinator,identity=owner())
    assert err.value.status_code == 403
    assert err.value.detail == "Agent task access denied."


@pytest.mark.asyncio
async def test_f03_durable_readback_wins_over_stale_local_task_cache():
    store=StoredTasks(durable_record())
    coordinator=MultiAgentCoordinator(AgentRegistry(), durable_store=store)
    task=coordinator._task_from_record(durable_record(status="RUNNING"))
    coordinator._tasks[task.task_id]=task
    payload=await get_agent_task(task.task_id,coordinator=coordinator,identity=owner())
    assert payload.status is AgentTaskStatus.COMPLETED
    assert payload.output["output"]=="provider-finished"


@pytest.mark.asyncio
async def test_f03_no_durable_store_preserves_legacy_in_memory_behavior():
    from se.src.domain.schemas.agent import AgentDefinition
    registry=AgentRegistry()
    registry.register(AgentDefinition(name="personal-agent",goal="Complete",instruction="Answer"))
    coordinator=MultiAgentCoordinator(registry)
    session=coordinator.create_session(owner(),["personal-agent"])
    task=coordinator.create_task(session.session_id,"personal-agent",{"prompt":"Hello"},owner())
    result=await get_agent_task(task.task_id,coordinator=coordinator,identity=owner())
    assert result.status is AgentTaskStatus.ASSIGNED
