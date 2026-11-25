"""Physical Agent disable must stop new admission, not historical Task readback."""
import pytest
from sqlalchemy import text
from fastapi import HTTPException
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401
from se.tests.integration.test_r5_e_task_cancellation_cas import _setup
from se.tests.transport.test_ps_p003_http_agent_sqlite import personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.src.transport.gateway.api.v1 import agent_router
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.domain.schemas.identity import Identity
from se.src.application.personal_agents import hydrate_owner_agents


@pytest.mark.asyncio
async def test_physical_disable_preserves_definition_and_blocks_new_tasks(tmp_path, monkeypatch):
    engine, sessions, service, store = await _setup(tmp_path)
    c, coord = personal(store.uow_factory)
    coord.durable_store = store
    coord.task_budget_service = service
    coord.personal_agent_admission = True
    owner = ident("qa-owner-A")
    body = agent()
    try:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO users(id,email,password_hash,status) VALUES ('qa-owner-A','a@qa.invalid','disabled','active'),('qa-owner-B','b@qa.invalid','disabled','active')"))
        await register_agent_capability(body, owner, c)
        session = await coord.create_session_async(owner, [body.name])
        old = await coord.create_task_async(session.session_id, body.name, {}, owner)
        handler = getattr(agent_router, "put_personal_agent_admission", None)
        assert callable(handler), "PHYSICAL_AGENT_DISABLE_MISSING"
        from se.src.domain.schemas.agent import AgentAdmissionUpdate

        async def set_enabled(enabled, revision, identity=owner):
            return await handler(body.name, AgentAdmissionUpdate(enabled=enabled,
                expected_revision=revision), c, identity)

        for principal in (ident("qa-owner-B"), Identity(user_id=owner.user_id,auth_type="api_key")):
            with pytest.raises(HTTPException) as denied:
                await set_enabled(False, 1, principal)
            assert denied.value.status_code == 404
        disabled = await set_enabled(False, 1)
        assert disabled["admission_enabled"] is False
        assert disabled["admission_revision"] == 2 and disabled["revision"] == 1
        with pytest.raises(HTTPException) as stale:
            await set_enabled(True, 1)
        assert stale.value.status_code == 409
        with pytest.raises(PermissionError):
            await coord.create_task_async(session.session_id, body.name, {}, owner)
        with pytest.raises(PermissionError):
            await coord.create_session_async(owner, [body.name])
        assert len(coord._tasks) == 1 and len(coord._sessions) == 1
        await register_agent_capability(body, owner, c)
        configuration = await agent_router.get_personal_agent_configuration(body.name,c,owner)
        assert configuration == disabled
        cold, cold_coord = personal(store.uow_factory)
        cold_coord.durable_store = store
        cold_coord.task_budget_service = service
        cold_coord.personal_agent_admission = True
        await hydrate_owner_agents(cold)
        assert cold.agent_registry.get(body.name) == body
        assert (await cold_coord.get_task_readback(old.task_id, owner)).assigned_agent_id == body.name
        with pytest.raises(PermissionError):
            await cold_coord.create_session_async(owner,[body.name])
        assert not cold_coord._sessions
        # A Task already admitted before disable can finish with its pinned version.
        async def execute(task, **kwargs):
            assert task.assigned_agent_id == body.name
            return {"ok":True}
        await coord.execute_task(old.task_id,owner,execute)
        assert (await store.load_task(old.task_id)).status == "COMPLETED"
        assert (await set_enabled(True,2))["admission_revision"] == 3
        original = service.create_task_with_budget
        async def disable_before_writer(*args, **kwargs):
            await set_enabled(False,3)
            return await original(*args,**kwargs)
        with monkeypatch.context() as m:
            m.setattr(service,"create_task_with_budget",disable_before_writer)
            with pytest.raises(PermissionError):
                await coord.create_task_async(session.session_id,body.name,{},owner)
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM agent_tasks"))).scalar_one() == 1
            assert (await conn.execute(text("SELECT count(*) FROM agent_task_budgets"))).scalar_one() == 1
            assert (await conn.execute(text("SELECT count(*) FROM agent_sessions"))).scalar_one() == 1
        assert len(coord._tasks) == 1
        await set_enabled(True,4)
        new = await coord.create_task_async(session.session_id,body.name,{},owner)
        assert new.assigned_agent_id == body.name
        from se.src.domain.schemas.multi_agent import AgentJoinRequest, AgentSelectionRef
        from se.src.transport.gateway.api.v1.multi_agent_router import add_agent_to_session
        from se.tests.transport.test_ps_agent_selection_red import put
        selection = await put(c, owner, body.name, 0)
        empty = await coord.create_session_async(owner, [])
        await set_enabled(False,5)
        with pytest.raises(HTTPException) as join_denied:
            await add_agent_to_session(empty.session_id, AgentJoinRequest(agent_id=body.name), coord, owner)
        assert join_denied.value.status_code == 403
        assert empty.agent_ids == []
        with pytest.raises(PermissionError):
            await coord.create_task_async(session.session_id,body.name,{},owner,
                selection=AgentSelectionRef(selection_id="daily",expected_revision=selection["revision"]))
        await set_enabled(True,6)
        for _ in range(2):
            await add_agent_to_session(empty.session_id, AgentJoinRequest(agent_id=body.name), coord, owner)
        assert empty.agent_ids == [body.name]
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM agent_session_members WHERE session_id=:sid"),
                {"sid":empty.session_id})).scalar_one() == 1
        joined = await coord.create_task_async(empty.session_id,body.name,{},owner)
        assert (await store.load_task(joined.task_id)).assigned_agent_id == body.name
    finally:
        await coord.shutdown()
        await engine.dispose()
