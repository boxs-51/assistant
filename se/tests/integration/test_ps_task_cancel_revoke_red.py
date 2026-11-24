"""PS-01.01 cancellation must revalidate Owner inside the durable writer."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import insert, update
from se.tests.integration.test_r5_e_task_cancellation_cas import _setup, _task_values
from se.src.agent.registry import AgentRegistry
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.models.sql.agent import AgentSessionRecord
from se.src.infrastructure.storage.models.sql.user_data.user import User
# Import the real UoW to register its complete SQL model graph before create_all.
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator


@pytest.mark.asyncio
@pytest.mark.parametrize("revoke", [False, True])
async def test_cancel_revalidates_owner_after_preflight(tmp_path, monkeypatch, revoke):
    engine, sessions, service, store = await _setup(tmp_path)
    owner = "user-r5-e"
    task_id = "ps-cancel-race"
    values = _task_values(task_id)
    try:
        async with sessions() as db:
            await db.execute(insert(User), dict(id=owner, email="race@qa.invalid",
                                                password_hash="disabled", status="active"))
            await db.execute(insert(AgentSessionRecord),
                             dict(id=values["session_id"], owner_user_id=owner))
            await db.commit()
        await service.create_task_with_budget(values)
        before = await store.load_task(task_id)
        before_budget = await service.get_budget(task_id)
        original = store.load_owned_task

        async def load_then_revoke(tid, uid):
            record = await original(tid, uid)
            assert record is not None
            if revoke:
                async with sessions() as db:
                    await db.execute(update(User).where(User.id == owner).values(status="inactive"))
                    await db.commit()
            return record

        monkeypatch.setattr(store, "load_owned_task", load_then_revoke)
        supervisor = SimpleNamespace(cancel_task=AsyncMock())
        c = MultiAgentCoordinator(AgentRegistry(), durable_store=store,
                                  task_budget_service=service, execution_supervisor=supervisor)
        identity = Identity(user_id=owner, auth_type="jwt")
        if revoke:
            try:
                with pytest.raises(PermissionError):
                    await c.cancel_task_and_wait(task_id, identity)
            finally:
                after = await store.load_task(task_id)
                budget = await service.get_budget(task_id)
                assert (after.status, after.revision) == (before.status, before.revision)
                assert (budget.state, budget.revision) == (before_budget.state, before_budget.revision)
                supervisor.cancel_task.assert_not_awaited()
        else:
            result = await c.cancel_task_and_wait(task_id, identity)
            assert result.status.value == "CANCELLED"
            supervisor.cancel_task.assert_awaited_once_with(task_id)
    finally:
        await engine.dispose()
