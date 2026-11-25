"""PS-01.02 durable Start/Execute admission."""
import asyncio
import pytest
from sqlalchemy import insert, update
from se.tests.integration.test_r5_e_task_cancellation_cas import _setup
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.agent.registry import AgentRegistry
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator


@pytest.mark.asyncio
async def test_durable_start_execute_owner_admission(tmp_path, monkeypatch):
    engine, sessions, service, store = await _setup(tmp_path)
    owner = "ps-admission-owner"
    identity = Identity(user_id=owner, auth_type="jwt")
    registry = AgentRegistry()
    registry.register(AgentDefinition(name="worker", goal="test", instruction="test"))
    c = MultiAgentCoordinator(registry, durable_store=store, task_budget_service=service)
    calls = []
    outcomes = {}

    async def set_status(status):
        async with sessions() as db:
            await db.execute(update(User).where(User.id == owner).values(status=status))
            await db.commit()

    async def executor(task, **kwargs):
        calls.append(task.task_id)
        return {"ok": True}

    try:
        async with sessions() as db:
            await db.execute(insert(User), dict(id=owner, email="admission@qa.invalid",
                                                password_hash="disabled", status="active"))
            await db.commit()
        session = await c.create_session_async(identity, ["worker"])
        for method, scenario in [
            ("execute_task", "valid"), ("start_task", "valid"),
            ("execute_task", "inactive"), ("start_task", "inactive"),
            ("execute_task", "revoked_in_writer"), ("start_task", "revoked_in_writer"),
            ("execute_task", "api_key"), ("start_task", "api_key"),
        ]:
            await set_status("active")
            task = await c.create_task_async(session.session_id, "worker", {}, identity)
            tid = task.task_id
            before = await store.load_task(tid)
            before_budget = await service.get_budget(tid)
            auth = identity if scenario != "api_key" else identity.model_copy(update={"auth_type": "api_key"})
            if scenario == "inactive":
                await set_status("inactive")
            original = service.transition_task

            async def revoke_then_transition(*args, **kwargs):
                if kwargs.get("target_state") == "RUNNING":
                    await set_status("inactive")
                return await original(*args, **kwargs)

            denied = False
            with monkeypatch.context() as m:
                if scenario == "revoked_in_writer":
                    m.setattr(service, "transition_task", revoke_then_transition)
                try:
                    await getattr(c, method)(tid, auth, executor)
                except PermissionError:
                    denied = True
                runner = c._running_tasks.get(tid)
                if runner:
                    await asyncio.wait_for(asyncio.gather(runner, return_exceptions=True), 5)
            after = await store.load_task(tid)
            budget = await service.get_budget(tid)
            if scenario == "valid":
                assert not denied and calls.count(tid) == 1
                assert after.status == "COMPLETED"
            else:
                outcomes[(method, scenario)] = (
                    denied, calls.count(tid),
                    (after.status, after.revision) == (before.status, before.revision),
                    (budget.state, budget.revision) == (before_budget.state, before_budget.revision),
                    not any(e.task_id == tid for e in c._executions.values()),
                )
        assert all(v == (True, 0, True, True, True) for v in outcomes.values()), outcomes
    finally:
        await c.shutdown()
        await engine.dispose()


@pytest.mark.asyncio
async def test_owner_start_rejects_second_execute_while_running(tmp_path):
    engine, sessions, service, store = await _setup(tmp_path)
    identity = Identity(user_id="ps-duplicate-owner", auth_type="jwt")
    registry = AgentRegistry()
    registry.register(AgentDefinition(name="worker", goal="test", instruction="test"))
    c = MultiAgentCoordinator(registry, durable_store=store, task_budget_service=service)
    entered, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def first(task, **kwargs):
        calls.append("first")
        entered.set()
        await release.wait()
        return {"ok": True}

    async def second(task, **kwargs):
        calls.append("second")
        return {"unexpected": True}

    try:
        async with sessions() as db:
            await db.execute(insert(User), dict(id=identity.user_id, email="duplicate@qa.invalid",
                                                password_hash="disabled", status="active"))
            await db.commit()
        session = await c.create_session_async(identity, ["worker"])
        task = await c.create_task_async(session.session_id, "worker", {}, identity)
        await c.start_task(task.task_id, identity, first)
        await asyncio.wait_for(entered.wait(), 5)
        runner = c._running_tasks[task.task_id]
        before = await store.load_task(task.task_id)
        with pytest.raises(ValueError, match="already running"):
            await c.execute_task(task.task_id, identity, second)
        after = await store.load_task(task.task_id)
        assert (after.status, after.revision) == (before.status, before.revision)
        assert calls == ["first"]
        release.set()
        await asyncio.wait_for(runner, 5)
        assert (await store.load_task(task.task_id)).status == "COMPLETED"
    finally:
        release.set()
        await c.shutdown()
        await engine.dispose()
