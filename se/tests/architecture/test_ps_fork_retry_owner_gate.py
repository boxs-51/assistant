"""Owner-scoped public Fork/Retry must gate receipt reads and consume."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from se.src.domain.schemas.identity import Identity
from se.src.main import execute_forked_agent_task_control_plane, execute_retried_agent_task_control_plane
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.runtimes.agent import task_budget


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["fork", "retry"])
@pytest.mark.parametrize("phase", ["replay", "consume"])
async def test_public_fork_retry_owner_gate(kind, phase, monkeypatch):
    calls = []

    class Repository:
        async def lock_task_gc_serialization_fence(self, task_id):
            assert task_id == "task"
            calls.append("fence")

        async def get_owned_task_for_update(self, task_id, owner):
            assert (task_id, owner) == ("task", "owner")
            calls.append("scope")
            return None

        async def get_task_fork_admission(self, *args):
            pytest.fail("Fork receipt accessed without current Owner scope")

        async def get_task_retry_admission(self, *args):
            pytest.fail("Retry receipt accessed without current Owner scope")

    @asynccontextmanager
    async def uow():
        yield SimpleNamespace(agents=Repository())

    store = DurableAgentStore(uow)
    plan = SimpleNamespace(task_id="task", target_user_id="owner",
                           plan_fingerprint="test", fork_request_id="request",
                           retry_request_id="request")
    if phase == "consume":
        monkeypatch.setattr(store, "load_" + kind + "_replay", AsyncMock(return_value=None))
        monkeypatch.setattr(task_budget, kind + "_plan_fingerprint", lambda _: "test")
    planner = SimpleNamespace(build_fork_plan=AsyncMock(return_value=plan),
                              build_retry_plan=AsyncMock(return_value=plan))
    container = SimpleNamespace(agent_durable_store=store,
        task_budget_service=task_budget.TaskBudgetService(uow),
        fork_planning_service=planner, retry_planning_service=planner,
        agent_execution_supervisor=None, agent_runtime=None)
    req = SimpleNamespace(fork_request_id="request", retry_request_id="request",
        source_branch_id="branch", branch_id="branch", source_execution_id="source",
        source_checkpoint_id="checkpoint", overlay_messages=[])
    command = execute_forked_agent_task_control_plane if kind == "fork" else execute_retried_agent_task_control_plane
    with pytest.raises(PermissionError):
        await command(container, "task", req, Identity(user_id="owner", auth_type="jwt"))
    assert calls == ["fence", "scope"]
