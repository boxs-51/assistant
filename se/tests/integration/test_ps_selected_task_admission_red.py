"""Explicit version selection checked inside durable Task admission."""
from sqlalchemy import text
import pytest
from fastapi import HTTPException
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401
from se.tests.integration.test_r5_e_task_cancellation_cas import _setup
from se.tests.transport.test_ps_p003_http_agent_sqlite import personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.tests.transport.test_ps_agent_selection_red import put
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.transport.gateway.api.v1.multi_agent_router import create_agent_task
from se.src.domain.schemas.multi_agent import AgentTaskCreateRequest
from se.src.domain.schemas.identity import Identity


@pytest.mark.asyncio
async def test_selected_task_admission_pins_version_and_rejects_stale_disabled(tmp_path, monkeypatch):
    engine, sessions, service, store = await _setup(tmp_path)
    c, coord = personal(store.uow_factory)
    coord.durable_store = store
    coord.task_budget_service = service
    owner = ident("qa-owner-A")
    v1 = agent()
    v2 = v1.model_copy(update={"name": v1.name+"-v2", "instruction": "new"})
    try:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO users(id,email,password_hash,status) VALUES ('qa-owner-A','a@qa.invalid','disabled','active')"))
        await register_agent_capability(v1, owner, c)
        await register_agent_capability(v2, owner, c)
        session = await coord.create_session_async(owner, [v1.name, v2.name])

        async def create(target, revision, identity=owner, sid=session.session_id):
            body = AgentTaskCreateRequest.model_validate(dict(session_id=sid,
                assigned_agent_id=target, input={"prompt":"qa"},
                selection={"selection_id":"daily","expected_revision":revision}))
            return await create_agent_task(body, coord, identity, c)

        async def snapshot():
            async with engine.connect() as conn:
                return ((await conn.execute(text("SELECT count(*) FROM agent_tasks"))).scalar_one(),
                    (await conn.execute(text("SELECT count(*) FROM agent_task_budgets"))).scalar_one(),
                    len(coord._tasks))

        await put(c, owner, v1.name, 0)
        first = await create(v1.name, 1)
        assert (await store.load_task(first.task_id)).assigned_agent_id == v1.name
        await put(c, owner, v2.name, 1)
        before = await snapshot()
        with pytest.raises(HTTPException) as stale:
            await create(v1.name, 1)
        assert stale.value.status_code == 409
        assert await snapshot() == before
        with pytest.raises(HTTPException) as mismatch:
            await create(v1.name, 2)
        assert mismatch.value.status_code == 409
        second = await create(v2.name, 2)
        assert (await store.load_task(second.task_id)).assigned_agent_id == v2.name
        before = await snapshot()
        original = service.create_task_with_budget

        async def disable_before_writer(*args, **kwargs):
            await put(c, owner, v2.name, 2, False)
            return await original(*args, **kwargs)

        with monkeypatch.context() as m:
            m.setattr(service, "create_task_with_budget", disable_before_writer)
            with pytest.raises(HTTPException) as race:
                await create(v2.name, 2)
            assert race.value.status_code in (403,409)
        with pytest.raises(HTTPException) as disabled:
            await create(v2.name, 3)
        assert disabled.value.status_code == 403
        assert await snapshot() == before
        assert (await store.load_task(first.task_id)).assigned_agent_id == v1.name
        assert (await coord.get_task_readback(first.task_id, owner)).assigned_agent_id == v1.name
        await put(c, owner, v2.name, 3)
        with pytest.raises(HTTPException) as api_key:
            await create(v2.name, 4, Identity(user_id=owner.user_id,auth_type="api_key"))
        assert api_key.value.status_code == 403
        # A valid process-local Session is insufficient when the durable member is removed.
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM agent_session_members WHERE session_id=:sid AND agent_id=:aid"),
                {"sid":session.session_id,"aid":v2.name})
        with pytest.raises(HTTPException) as missing_member:
            await create(v2.name, 4)
        assert missing_member.value.status_code == 403
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO agent_session_members(session_id,agent_id) VALUES (:sid,:aid)"),
                {"sid":session.session_id,"aid":v2.name})
            await conn.execute(text("UPDATE agent_sessions SET owner_user_id='foreign' WHERE id=:sid"),
                {"sid":session.session_id})
        with pytest.raises(HTTPException) as foreign_session:
            await create(v2.name, 4)
        assert foreign_session.value.status_code == 403
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE agent_sessions SET owner_user_id=:owner WHERE id=:sid"),
                {"sid":session.session_id,"owner":owner.user_id})
            await conn.execute(text("UPDATE users SET status='inactive' WHERE id=:owner"),
                {"owner":owner.user_id})
        with pytest.raises(HTTPException) as inactive:
            await create(v2.name, 4)
        assert inactive.value.status_code == 403
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE users SET status='active' WHERE id=:owner"),
                {"owner":owner.user_id})
        c.agent_registry.register(v2.model_copy(update={"instruction":"different in-memory content"}))
        with pytest.raises(HTTPException) as divergent:
            await create(v2.name, 4)
        assert divergent.value.status_code == 409
        c.agent_registry.register(v2)
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE personal_agent_definitions SET canonical_digest='bad' WHERE agent_id=:id"),
                {"id":v2.name})
        with pytest.raises(HTTPException) as corrupt:
            await create(v2.name, 4)
        assert corrupt.value.status_code == 503
        assert await snapshot() == before
        # Durable readback needs neither a selection nor a populated process-local cache.
        cold, cold_coord = personal(store.uow_factory)
        cold_coord.durable_store = store
        assert (await cold_coord.get_task_readback(first.task_id, owner)).assigned_agent_id == v1.name
        assert (await cold_coord.get_task_readback(second.task_id, owner)).assigned_agent_id == v2.name
    finally:
        await coord.shutdown()
        await engine.dispose()
