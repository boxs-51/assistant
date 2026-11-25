"""Isolated SQLite + canonical AgentRepository/UoW owner admission checks."""
import asyncio
import importlib
from contextlib import asynccontextmanager

import pytest
import pytest_asyncio
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from fastapi import HTTPException

from se.src.application.personal_agents import hydrate_owner_agents
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.agent.definition import PersonalAgentDefinitionRecord
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.transport.gateway.api.v1.agent_router import get_agent
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import harness, agent, ident


@pytest_asyncio.fixture
async def sql(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "agents.sqlite").as_posix())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    migration = importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions.33a_personal_agent_definitions")
    def setup(conn):
        User.__table__.create(conn)
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            admission = importlib.import_module(
                "se.src.infrastructure.storage.migrations.sql.versions.33d_personal_agent_admission")
            admission.upgrade()
        conn.execute(User.__table__.insert(), [
            {"id": "qa-owner-A", "email": "a@qa.invalid", "password_hash": "disabled"},
            {"id": "qa-owner-B", "email": "b@qa.invalid", "password_hash": "disabled"},
        ])
    async with engine.begin() as conn:
        await conn.run_sync(setup)

    class Driver:
        @asynccontextmanager
        async def get_session(self):
            async with sessions() as session:
                yield session

    def factory():
        return SqlAlchemyUnitOfWork(Driver())
    try:
        yield engine, factory
    finally:
        await engine.dispose()


def personal(factory):
    container, coordinator = harness()
    container.personal_agent_durability = True
    container.personal_agent_lock = asyncio.Lock()
    container.uow_factory = factory
    return container, coordinator


async def count(engine):
    async with engine.connect() as conn:
        return (await conn.execute(text("SELECT count(*) FROM personal_agent_definitions"))).scalar_one()


@pytest.mark.asyncio
async def test_commit_replay_and_cold_hydrate_preserve_owner(sql):
    engine, factory = sql
    first, _ = personal(factory)
    a = agent()
    owner = ident("qa-owner-A")
    assert (await register_agent_capability(a, owner, first)).capability_id == a.name
    assert (await register_agent_capability(a, owner, first)).capability_id == a.name
    assert await count(engine) == 1
    cold, coord = personal(factory)
    await hydrate_owner_agents(cold)
    assert await get_agent(a.name, cold, owner) == a
    assert coord.create_session(owner, [a.name]).agent_ids == [a.name]
    with pytest.raises(HTTPException) as denied:
        await get_agent(a.name, cold, ident("qa-owner-B"))
    assert denied.value.status_code == 404
    for body, principal in [(a, ident("qa-owner-B")), (a.model_copy(update={"goal": "changed"}), owner)]:
        with pytest.raises(HTTPException) as conflict:
            await register_agent_capability(body, principal, cold)
        assert conflict.value.status_code == 409
    assert await count(engine) == 1


@pytest.mark.asyncio
async def test_commit_failure_rolls_back_and_never_publishes(sql):
    engine, factory = sql
    c, _ = personal(factory)
    real_factory = c.uow_factory
    def failed():
        uow = real_factory()
        async def fail():
            raise OSError("synthetic commit failure")
        uow.commit = fail
        return uow
    c.uow_factory = failed
    with pytest.raises(HTTPException) as denied:
        await register_agent_capability(agent(), ident("qa-owner-A"), c)
    assert denied.value.status_code == 503
    assert await count(engine) == 0
    assert not c.capability_runtime.catalog.contains_definition(agent().name)
    assert c.agent_registry.get_loaded(agent().name) is None


@pytest.mark.asyncio
async def test_attach_failure_has_no_ghost_and_retry_reattaches(sql, monkeypatch):
    engine, factory = sql
    c, _ = personal(factory)
    registry = c.capability_runtime.driver_registry
    def fail(*_a, **_kw):
        raise RuntimeError("synthetic bind failure")
    with monkeypatch.context() as patch:
        patch.setattr(registry, "bind", fail)
        with pytest.raises(HTTPException) as denied:
            await register_agent_capability(agent(), ident("qa-owner-A"), c)
        assert denied.value.status_code == 503
    assert await count(engine) == 1
    name = agent().name
    assert not c.capability_runtime.catalog.contains_definition(name)
    assert c.capability_runtime.registry.get(name) is None
    assert registry.get("server:agent:" + name) is None
    assert c.agent_registry.get_loaded(name) is None
    assert (await register_agent_capability(agent(), ident("qa-owner-A"), c)).capability_id == name
    assert await count(engine) == 1


@pytest.mark.asyncio
async def test_corrupt_persisted_digest_fails_closed(sql):
    engine, factory = sql
    first, _ = personal(factory)
    await register_agent_capability(agent(), ident("qa-owner-A"), first)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE personal_agent_definitions SET canonical_digest='invalid'"))
    cold, _ = personal(factory)
    with pytest.raises(RuntimeError, match="Invalid persisted"):
        await hydrate_owner_agents(cold)
    assert cold.agent_registry.get_loaded(agent().name) is None


@pytest.mark.asyncio
async def test_trusted_collision_on_hydrate_never_overwrites(sql):
    from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityKind
    engine, factory = sql
    first, _ = personal(factory)
    await register_agent_capability(agent(), ident("qa-owner-A"), first)
    cold, _ = personal(factory)
    trusted = CapabilityDefinition(id=agent().name, name=agent().name, description="Trusted",
        kind=CapabilityKind.AGENT, metadata={"server_managed": True})
    catalog = cold.capability_runtime.catalog
    catalog.register_definition(trusted)
    with pytest.raises(ValueError):
        await hydrate_owner_agents(cold)
    assert catalog.get_definition(agent().name) == trusted


@pytest.mark.asyncio
async def test_sql_unique_owner_conflict_without_catalog_cache(sql):
    engine, factory = sql
    first, _ = personal(factory)
    await register_agent_capability(agent(), ident("qa-owner-A"), first)
    cold, _ = personal(factory)
    with pytest.raises(HTTPException) as denied:
        await register_agent_capability(agent(), ident("qa-owner-B"), cold)
    assert denied.value.status_code == 409
    assert cold.agent_registry.get_loaded(agent().name) is None
    assert await count(engine) == 1


@pytest.mark.asyncio
async def test_revoked_definition_never_hydrates_or_reactivates(sql):
    engine, factory = sql
    first, _ = personal(factory)
    await register_agent_capability(agent(), ident("qa-owner-A"), first)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE personal_agent_definitions SET state='REVOKED'"))
    cold, _ = personal(factory)
    await hydrate_owner_agents(cold)
    assert cold.agent_registry.get_loaded(agent().name) is None
    with pytest.raises(HTTPException) as denied:
        await register_agent_capability(agent(), ident("qa-owner-A"), cold)
    assert denied.value.status_code == 409


@pytest.mark.asyncio
async def test_migration_downgrade_refuses_nonempty_owner_definition(sql):
    engine, factory = sql
    first, _ = personal(factory)
    await register_agent_capability(agent(), ident("qa-owner-A"), first)
    migration = importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions.33a_personal_agent_definitions")
    def downgrade(conn):
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
    async with engine.begin() as conn:
        with pytest.raises(RuntimeError, match="Refusing"):
            await conn.run_sync(downgrade)
    assert await count(engine) == 1


@pytest.mark.asyncio
async def test_client_tool_absent_at_boot_does_not_deadlock_personal_server(sql):
    from se.src.runtimes.agent.adapters.policy import RegistryAgentToolPolicy
    from se.src.runtimes.agent.contracts.policy import PolicyDecision
    _, factory = sql
    first, _ = personal(factory)
    owner = ident("qa-owner-A")
    body = agent().model_copy(update={"tools": ["qa.client.tool"]})
    # Synthetic known tool during registration; it is not connected after restart.
    first.tool_registry.get = lambda name: object() if name == "qa.client.tool" else None
    await register_agent_capability(body, owner, first)
    cold, _ = personal(factory)
    await hydrate_owner_agents(cold)
    assert await get_agent(body.name, cold, owner) == body
    policy = RegistryAgentToolPolicy(
        cold.agent_registry, cold.capability_runtime.registry,
        cold.authorization_service, cold.capability_runtime.catalog,
    )
    assert policy.authorize(identity=owner, agent_id=body.name,
                            capability_id="qa.client.tool") == PolicyDecision.DENY
