"""Current Owner scope must be checked again at public branch activation."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from se.src.domain.schemas.identity import Identity
from se.src.main import (execute_forked_agent_task_control_plane,
    execute_retried_agent_task_control_plane, execute_aggregated_agent_task_control_plane)
from se.src.runtimes.agent.persistence import DurableAgentStore


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["fork", "retry", "aggregate"])
@pytest.mark.parametrize("race_winner", [False, True])
async def test_revoked_owner_cannot_activate_or_replay_winner(kind, race_winner, monkeypatch):
    calls = []

    class Repository:
        async def lock_task_gc_serialization_fence(self, task_id):
            assert task_id == "task"
            calls.append("fence")

        async def get_owned_task_for_update(self, task_id, owner):
            assert (task_id, owner) == ("task", "owner")
            calls.append("scope")
            return None

        async def get_task_for_update(self, task_id):
            pytest.fail("Activation reached unscoped Task before Owner gate")

    @asynccontextmanager
    async def uow():
        yield SimpleNamespace(agents=Repository())

    store = DurableAgentStore(uow)
    context = SimpleNamespace(execution_id="execution", task_id="task", branch_id="branch",
        retry_of_execution_id="source" if kind == "retry" else None,
        base_execution_id="source", branch_runtime_seed_fingerprint="seed",
        connection_id=None, active_budget_running=False)
    bootstrap = SimpleNamespace(context=context, execution_id="execution", task_id="task",
        branch_id="branch", target_branch_id="branch", expected_execution_revision=1,
        plan_fingerprint="seed", runtime_seed_fingerprint="seed")
    admission = SimpleNamespace(execution_id="execution", branch_id="branch",
        target_branch_id="branch", source_branch_ids=("root", "branch"))
    current = SimpleNamespace(id="execution", agent_id="agent", state="RUNNING", revision=1)
    latest = SimpleNamespace(id="execution", agent_id="agent", state="RUNNING",
                             revision=2 if race_winner else 1)
    monkeypatch.setattr(store, "load_execution", AsyncMock(side_effect=[current, latest]))
    monkeypatch.setattr(store, "prepare_" + kind + "_execution_context", AsyncMock(return_value=bootstrap))
    if kind != "aggregate":
        monkeypatch.setattr(store, "load_" + kind + "_replay", AsyncMock(return_value=SimpleNamespace(admission=admission)))
    supervisor = SimpleNamespace(reserve=AsyncMock(return_value="token"),
        release_reserved=AsyncMock(), start_reserved=AsyncMock())
    container = SimpleNamespace(agent_durable_store=store,
        task_budget_service=SimpleNamespace(aggregate_branches=AsyncMock(return_value=admission)),
        agent_execution_supervisor=supervisor, agent_runtime=SimpleNamespace(execute=AsyncMock()),
        agent_registry=SimpleNamespace(get=lambda _: SimpleNamespace(name="agent")),
        fork_planning_service=None)
    req = SimpleNamespace(fork_request_id="request", retry_request_id="request",
        aggregate_request_id="request", source_branch_id="root", branch_id="branch",
        target_branch_id="branch", source_branch_ids=["root", "branch"],
        source_execution_id="source", source_checkpoint_id="checkpoint", overlay_messages=[])
    command = {"fork": execute_forked_agent_task_control_plane,
               "retry": execute_retried_agent_task_control_plane,
               "aggregate": execute_aggregated_agent_task_control_plane}[kind]
    with pytest.raises(PermissionError):
        await command(container, "task", req, Identity(user_id="owner", auth_type="jwt"))
    assert calls == ["fence", "scope"]
    supervisor.reserve.assert_awaited_once_with(context)
    supervisor.release_reserved.assert_awaited_once_with("token")
    supervisor.start_reserved.assert_not_awaited()
    container.agent_runtime.execute.assert_not_awaited()
    assert store.load_execution.await_count == 1
