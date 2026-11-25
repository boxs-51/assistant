"""Public branch commands must revalidate current SQL Owner scope."""
from types import SimpleNamespace
import pytest
from sqlalchemy import update
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.agent import AgentSessionRecord
from se.src.domain.schemas.identity import Identity
from se.src.main import (discard_agent_task_branch_control_plane,
                         adopt_agent_task_branch_control_plane,
                         execute_aggregated_agent_task_control_plane)
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.tests.integration.test_r8_d_atomic_fork_consume import _Uow, _setup
from se.tests.integration.test_r9_de_branch_resolution import _seed_two_completed_branches


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["discard", "adopt", "aggregate"])
async def test_public_branch_writer_rejects_revoked_owner(tmp_path, operation):
    engine, sessions, service, planner = await _setup(tmp_path)
    owner = "user-r8-d"
    store = DurableAgentStore(lambda: _Uow(sessions))
    identity = Identity(user_id=owner, auth_type="jwt")
    container = SimpleNamespace(agent_durable_store=store, task_budget_service=service,
                                agent_execution_supervisor=None, agent_runtime=None,
                                agent_registry=SimpleNamespace(get=lambda _: None))
    try:
        source, fork = await _seed_two_completed_branches(
            sessions, service, planner, task_id="ps-branch-" + operation)
        tid = source["task_id"]
        async with sessions() as db:
            await db.execute(User.__table__.insert(), dict(
                id=owner, email="branch@qa.invalid", password_hash="disabled", status="active"))
            await db.execute(AgentSessionRecord.__table__.insert(), dict(
                id=source["session_id"], owner_user_id=owner))
            await db.commit()
        assert await store.load_owned_task(tid, owner) is not None
        async with sessions() as db:
            await db.execute(update(User).where(User.id == owner).values(status="inactive"))
            await db.commit()
        async def snapshot():
            async with _Uow(sessions) as uow:
                task = await uow.agents.get_task(tid)
                budget = await uow.agents.get_task_budget(tid)
                branches = await uow.agents.list_task_branches(tid)
                receipt = await uow.agents.get_task_aggregate_admission(tid, "ps-aggregate")
                return (task.status, task.revision, task.output, budget.state,
                        budget.revision, tuple(sorted((b.branch_id, b.revision,
                        b.resolution_state, b.current_execution_id) for b in branches)),
                        receipt is None)
        before = await snapshot()
        request = SimpleNamespace(branch_id=fork.branch_id, aggregate_request_id="ps-aggregate",
                                  target_branch_id=fork.branch_id,
                                  source_branch_ids=[source["source_branch_id"], fork.branch_id])
        command = {"discard": discard_agent_task_branch_control_plane,
                   "adopt": adopt_agent_task_branch_control_plane,
                   "aggregate": execute_aggregated_agent_task_control_plane}[operation]
        try:
            with pytest.raises(PermissionError):
                await command(container, tid, request, identity)
        finally:
            assert await snapshot() == before
    finally:
        await engine.dispose()
