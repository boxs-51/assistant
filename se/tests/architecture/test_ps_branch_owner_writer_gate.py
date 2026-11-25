"""Check public branch authority before any budget, branch or replay access."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
import pytest
from se.src.domain.schemas.identity import Identity
from se.src.main import (discard_agent_task_branch_control_plane,
                         adopt_agent_task_branch_control_plane,
                         execute_aggregated_agent_task_control_plane)
from se.src.runtimes.agent.task_budget import TaskBudgetService


@pytest.mark.asyncio
@pytest.mark.parametrize("command", [discard_agent_task_branch_control_plane,
    adopt_agent_task_branch_control_plane, execute_aggregated_agent_task_control_plane])
async def test_public_branch_gate_precedes_mutation_or_replay(command):
    calls = []

    class Repository:
        async def lock_task_gc_serialization_fence(self, task_id):
            calls.append("fence")
            return SimpleNamespace(created_by="owner")

        async def get_task_for_update(self, task_id):
            return SimpleNamespace(created_by="owner")

        async def get_owned_task_for_update(self, task_id, owner):
            assert (task_id, owner) == ("task", "owner")
            calls.append("scope")
            return None

        async def get_task_budget_for_update(self, task_id):
            pytest.fail("Reached budget before current Owner authorization")

    @asynccontextmanager
    async def uow():
        yield SimpleNamespace(agents=Repository())

    container = SimpleNamespace(task_budget_service=TaskBudgetService(uow),
        agent_durable_store=None, agent_execution_supervisor=None, agent_runtime=None)
    request = SimpleNamespace(branch_id="branch", aggregate_request_id="req",
        target_branch_id="branch", source_branch_ids=["root", "branch"])
    with pytest.raises(PermissionError):
        await command(container, "task", request, Identity(user_id="owner", auth_type="jwt"))
    assert calls == ["fence", "scope"]
