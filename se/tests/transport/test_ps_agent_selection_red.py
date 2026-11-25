"""Owner-local immutable Agent version selection (SQL + public route handlers)."""
import asyncio
import importlib

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from alembic.migration import MigrationContext
from alembic.operations import Operations
from se.tests.transport.test_ps_p003_http_agent_sqlite import sql, personal, count
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.src.transport.gateway.api.v1 import agent_router
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.domain.schemas.identity import Identity


async def put(c, identity, target, revision, enabled=True):
    handler = getattr(agent_router, "put_personal_agent_selection", None)
    assert callable(handler), "AGENT_SELECTION_WRITE_MISSING"
    from se.src.domain.schemas.agent import AgentSelectionUpdate
    return await handler("daily", AgentSelectionUpdate(
        agent_id=target, expected_revision=revision, enabled=enabled), c, identity)


async def get(c, identity):
    handler = getattr(agent_router, "get_personal_agent_selection", None)
    assert callable(handler), "AGENT_SELECTION_READ_MISSING"
    return await handler("daily", c, identity)


@pytest.mark.asyncio
async def test_owner_selection_switch_disable_and_restart(sql):
    engine, factory = sql
    c, coordinator = personal(factory)
    owner = ident("qa-owner-A")
    v1 = agent()
    v2 = v1.model_copy(update={"name": v1.name+"-v2", "instruction": "v2"})
    await register_agent_capability(v1, owner, c)
    await register_agent_capability(v2, owner, c)
    session = coordinator.create_session(owner, [v1.name])
    historical = coordinator.create_task(session.session_id, v1.name, {}, owner)
    assert callable(getattr(agent_router, "put_personal_agent_selection", None)), "AGENT_SELECTION_WRITE_MISSING"
    await migrate(engine)
    first = await put(c, owner, v1.name, 0)
    assert (first["agent_id"], first["revision"], first["enabled"]) == (v1.name, 1, True)
    second = await put(c, owner, v2.name, 1)
    assert (second["agent_id"], second["revision"]) == (v2.name, 2)
    with pytest.raises(HTTPException) as stale:
        await put(c, owner, v1.name, 1)
    assert stale.value.status_code == 409
    disabled = await put(c, owner, v2.name, 2, False)
    assert disabled["enabled"] is False and disabled["revision"] == 3
    cold, _ = personal(factory)
    from se.src.application.personal_agents import hydrate_owner_agents
    await hydrate_owner_agents(cold)
    assert await get(cold, owner) == disabled
    assert historical.assigned_agent_id == v1.name
    assert cold.agent_registry.get(v1.name) == v1
    assert cold.agent_registry.get(v2.name) == v2
    assert await count(engine) == 2
    assert (await put(cold, owner, v1.name, 3))["revision"] == 4


async def migrate(engine):
    migration = importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions.33c_personal_agent_selections")
    def upgrade(conn):
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
    async with engine.begin() as conn:
        await conn.run_sync(upgrade)


@pytest.mark.asyncio
async def test_selection_owner_scope_and_concurrent_cas(sql):
    engine, factory = sql
    c, _ = personal(factory)
    a, b = ident("qa-owner-A"), ident("qa-owner-B")
    v1 = agent()
    v2 = v1.model_copy(update={"name": v1.name+"-v2"})
    foreign = v1.model_copy(update={"name": v1.name+"-foreign"})
    for body, owner in [(v1,a),(v2,a),(foreign,b)]:
        await register_agent_capability(body, owner, c)
    assert callable(getattr(agent_router, "put_personal_agent_selection", None)), "AGENT_SELECTION_WRITE_MISSING"
    await migrate(engine)
    await put(c, a, v1.name, 0)
    for target, identity, revision in [(foreign.name,a,1),(v1.name,b,0),("missing",a,1),
            (v1.name,Identity(user_id=a.user_id,auth_type="api_key"),1)]:
        with pytest.raises(HTTPException) as denied:
            await put(c, identity, target, revision)
        assert denied.value.status_code in (403,404)
    with pytest.raises(HTTPException) as denied:
        await get(c,b)
    assert denied.value.status_code == 404
    assert (await put(c,b,foreign.name,0))["revision"] == 1
    async def change(target):
        # Separate container/lock models distinct callers, SQL decides the winner.
        other, _ = personal(factory)
        try:
            return await put(other,a,target,1)
        except HTTPException as exc:
            return exc.status_code
    results = await asyncio.gather(change(v1.name),change(v2.name))
    assert sum(isinstance(r,dict) for r in results) == 1 and 409 in results
    winner = await get(c,a)
    assert winner["revision"] == 2
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE users SET status='inactive' WHERE id='qa-owner-A'"))
    with pytest.raises(HTTPException) as denied:
        await put(c,a,v1.name,2)
    assert denied.value.status_code in (403,404)
    with pytest.raises(HTTPException) as denied:
        await get(c,a)
    assert denied.value.status_code == 404


@pytest.mark.asyncio
async def test_selection_integrity_commit_rollback_and_downgrade_guard(sql):
    engine, factory = sql
    c, _ = personal(factory)
    owner = ident("qa-owner-A")
    v1 = agent()
    v2 = v1.model_copy(update={"name": v1.name + "-v2"})
    await register_agent_capability(v1, owner, c)
    await register_agent_capability(v2, owner, c)
    await migrate(engine)
    first = await put(c, owner, v1.name, 0)
    def failed_factory():
        uow = factory()
        async def fail():
            raise OSError("synthetic commit failure")
        uow.commit = fail
        return uow
    failed, _ = personal(failed_factory)
    with pytest.raises(HTTPException) as denied:
        await put(failed, owner, v2.name, 1)
    assert denied.value.status_code == 503
    assert await get(c, owner) == first

    async with engine.begin() as conn:
        await conn.execute(text("UPDATE personal_agent_definitions SET canonical_digest='bad' WHERE agent_id=:id"), {"id":v2.name})
    with pytest.raises(HTTPException) as denied:
        await put(c, owner, v2.name, 1)
    assert denied.value.status_code == 503
    assert await get(c, owner) == first

    migration = importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions.33c_personal_agent_selections")
    def downgrade(conn):
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
    async with engine.begin() as conn:
        with pytest.raises(RuntimeError, match="Refusing to discard"):
            await conn.run_sync(downgrade)
    assert await get(c, owner) == first
    assert await count(engine) == 2
