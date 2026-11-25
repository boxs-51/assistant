"""Cold coordinator must use durable Task and Session authority."""
import asyncio
import pytest
from sqlalchemy import text
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401
from se.tests.integration.test_r5_e_task_cancellation_cas import _setup
from se.tests.transport.test_ps_p003_http_agent_sqlite import personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.transport.gateway.api.v1.agent_router import put_personal_agent_admission
from se.src.domain.schemas.agent import AgentAdmissionUpdate
from se.src.application.personal_agents import hydrate_owner_agents


@pytest.mark.asyncio
async def test_cold_admitted_task_and_session(tmp_path):
    engine, sessions, service, store = await _setup(tmp_path)
    owner = ident("qa-owner-A")
    body = agent()
    calls = []
    release = asyncio.Event()
    entered = asyncio.Event()

    async def executor(task, **kwargs):
        calls.append((task.task_id, task.assigned_agent_id, task.input.copy()))
        entered.set()
        await release.wait()
        return {"ok":True}

    def coordinator():
        c, coord = personal(store.uow_factory)
        coord.durable_store = store
        coord.task_budget_service = service
        coord.personal_agent_admission = True
        coord.personal_agent_catalog = c.capability_runtime.catalog
        coord.executor = executor
        return c, coord

    c, warm = coordinator()
    cold = other = None
    try:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO users(id,email,password_hash,status) VALUES ('qa-owner-A','a@qa.invalid','disabled','active'),('qa-owner-B','b@qa.invalid','disabled','active')"))
        await register_agent_capability(body, owner, c)
        session = await warm.create_session_async(owner,[body.name])
        task = await warm.create_task_async(session.session_id, body.name, {"prompt":"durable"}, owner)
        pending = await warm.create_task_async(session.session_id, body.name, {"prompt":"pending"}, owner)
        revoked = await warm.create_task_async(session.session_id, body.name, {}, owner)
        await put_personal_agent_admission(body.name, AgentAdmissionUpdate(enabled=False,expected_revision=1), c, owner)
        await warm.shutdown()
        cc, cold = coordinator()
        oc, other = coordinator()
        await hydrate_owner_agents(cc)
        await hydrate_owner_agents(oc)
        assert not cold._tasks and not cold._sessions
        with pytest.raises(PermissionError):
            await cold.start_task(task.task_id, ident("qa-owner-B"), executor)
        assert not cold._tasks and not cold._sessions
        await cold.start_task(task.task_id,owner,executor)
        await asyncio.wait_for(entered.wait(),5)
        runner = cold._running_tasks[task.task_id]
        with pytest.raises(ValueError,match="already running"):
            await other.execute_task(task.task_id,owner,executor)
        assert calls == [(task.task_id,body.name,{"prompt":"durable"})]
        release.set()
        await asyncio.wait_for(runner,5)
        assert (await store.load_task(task.task_id)).status == "COMPLETED"
        with pytest.raises(ValueError):
            await other.start_task(task.task_id,owner,executor)
        await other.execute_task(pending.task_id,owner,executor)
        assert (await store.load_task(pending.task_id)).status == "COMPLETED"
        # Disable is not security revocation: a stale loaded definition must not
        # grant execution after the persisted physical row is REVOKED.
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE personal_agent_definitions SET state='REVOKED'"))
        with pytest.raises(PermissionError):
            await other.execute_task(revoked.task_id,owner,executor)
        assert (await store.load_task(revoked.task_id)).status == "ASSIGNED"
        assert len(calls)==2
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE personal_agent_definitions SET state='ACTIVE'"))
        await put_personal_agent_admission(body.name, AgentAdmissionUpdate(enabled=True,expected_revision=2), cc, owner)
        new = await cold.create_task_async(session.session_id,body.name,{},owner)
        assert (await store.load_task(new.task_id)).assigned_agent_id == body.name
        assert (await cold.cancel_task_and_wait(new.task_id,owner)).status.value == "CANCELLED"
    finally:
        release.set()
        for coord in (warm,cold,other):
            if coord is not None:
                await coord.shutdown()
        await engine.dispose()
