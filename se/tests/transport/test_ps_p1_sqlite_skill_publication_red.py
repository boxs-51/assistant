"""P1-02 SQLite authority: real isolated SQL, no configured provider or real Owner."""
import asyncio
import importlib
from types import SimpleNamespace
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from alembic.migration import MigrationContext
from alembic.operations import Operations
from se.src.infrastructure.storage.repositories.capability_publications import (
    PublicationConflict, PublicationPermissionDenied, PublicationStaleRevision)
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityKind, CapabilityExecutionMode

def skill(name="qa-review", instruction="synthetic instruction"):
    return CapabilityDefinition(id=name,name=name,description="qa",
        kind=CapabilityKind.SKILL,execution_mode=CapabilityExecutionMode.CONTEXT_ONLY,
        source="HTTP_CALLER",metadata={"instruction":instruction,"server_managed":False,
        "provenance":"HTTP_CALLER"})

async def setup(path):
    engine=create_async_engine("sqlite+aiosqlite:///"+path.as_posix())
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE users(id VARCHAR(255) PRIMARY KEY,status VARCHAR(50))"))
        await conn.execute(text("INSERT INTO users VALUES ('A','active'),('B','active'),('C','inactive')"))
        def migrate(sync):
            m=importlib.import_module("se.src.infrastructure.storage.migrations.sql.versions.33b_personal_skill_publications")
            with Operations.context(MigrationContext.configure(sync)):m.upgrade()
        await conn.run_sync(migrate)
    await engine.dispose()

async def open_authority(path):
    from se.src.infrastructure.storage.repositories import capability_publications as base
    factory=getattr(base,"open_personal_sqlite_publication_authority",None)
    assert callable(factory),"P1_SQLITE_AUTHORITY_MISSING"
    return await factory("sqlite+aiosqlite:///"+path.as_posix())

@pytest.mark.asyncio
async def test_owner_publish_replay_restart_revoke(tmp_path):
    path=tmp_path/"qa.sqlite"
    # Feature existence assertion before fixture migration.
    from se.src.infrastructure.storage.repositories import capability_publications as base
    assert callable(getattr(base,"open_personal_sqlite_publication_authority",None)),"P1_SQLITE_AUTHORITY_MISSING"
    await setup(path)
    engine,repo=await open_authority(path)
    try:
        assert (await repo.publish_user_context(skill(),publisher_id="A")).revision==1
        assert (await repo.publish_user_context(skill(),publisher_id="A")).revision==1
        assert [d.capability_id for d in await repo.list_visible_definitions(SimpleNamespace(user_id="A"))]==["qa-review"]
        assert await repo.list_visible_definitions(SimpleNamespace(user_id="B"))==[]
        with pytest.raises(PublicationConflict):
            await repo.publish_user_context(skill(),publisher_id="B")
        with pytest.raises(PublicationStaleRevision):
            await repo.publish_user_context(skill(instruction="changed"),publisher_id="A")
    finally:
        await engine.dispose()
    engine,repo=await open_authority(path)
    try:
        assert (await repo.get_visible_definition("qa-review",SimpleNamespace(user_id="A"))).metadata["instruction"]=="synthetic instruction"
        with pytest.raises(PublicationPermissionDenied):
            await repo.revoke_user_context("qa-review",publisher_id="B")
        assert (await repo.revoke_user_context("qa-review",publisher_id="A")).revision==2
        assert await repo.list_visible_definitions(SimpleNamespace(user_id="A"))==[]
        with pytest.raises(PublicationConflict):
            await repo.publish_user_context(skill(),publisher_id="A")
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_inactive_and_unknown_user_denied(tmp_path):
    path=tmp_path/"qa.sqlite"
    await setup(path)
    engine,repo=await open_authority(path)
    try:
        for owner in ["C","unknown",""]:
            with pytest.raises(PublicationPermissionDenied):
                await repo.publish_user_context(skill(),publisher_id=owner)
            with pytest.raises(PublicationPermissionDenied):
                await repo.list_visible_definitions(SimpleNamespace(user_id=owner))
        await repo.publish_user_context(skill(),publisher_id="A")
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE users SET status='inactive' WHERE id='A'"))
        with pytest.raises(PublicationPermissionDenied):
            await repo.get_visible_definition("qa-review",SimpleNamespace(user_id="A"))
    finally:
        await engine.dispose()


def tool(name):
    return CapabilityDefinition(id=name,name=name,description="qa",
        kind=CapabilityKind.TOOL,execution_mode=CapabilityExecutionMode.ONE_SHOT,
        source="HTTP_CALLER")

@pytest.mark.asyncio
async def test_namespace_collision_and_batch_atomicity(tmp_path):
    path=tmp_path/"qa.sqlite"
    await setup(path)
    engine,repo=await open_authority(path)
    try:
        await repo.reserve_system_namespace(skill("system-id"))
        await repo.reserve_user_namespace(tool("tool-id"),publisher_id="A")
        for name in ["system-id","tool-id"]:
            with pytest.raises(PublicationConflict):
                await repo.publish_user_context(skill(name),publisher_id="A")
        await repo.publish_user_context(skill("zz-existing"),publisher_id="A")
        with pytest.raises(PublicationConflict):
            await repo.reserve_user_namespaces([tool("aa-new"),tool("zz-existing")],publisher_id="B")
        assert (await repo.publish_user_context(skill("aa-new"),publisher_id="B")).publisher_id=="B"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_writers_cannot_steal_namespace(tmp_path):
    path=tmp_path/"qa.sqlite"
    await setup(path)
    first,a=await open_authority(path)
    second,b=await open_authority(path)
    try:
        results=await asyncio.gather(a.publish_user_context(skill(),publisher_id="A"),
            b.publish_user_context(skill(),publisher_id="B"),return_exceptions=True)
        assert sum(isinstance(r,PublicationConflict) for r in results)==1
        assert sum(not isinstance(r,BaseException) for r in results)==1
        async with first.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM capability_publications"))).scalar_one()==1
    finally:
        await first.dispose()
        await second.dispose()


@pytest.mark.asyncio
async def test_schema_head_drift_fails_closed(tmp_path):
    from se.src.infrastructure.storage.repositories.capability_publications import PublicationAuthorityUnavailable
    path=tmp_path/"qa.sqlite"
    await setup(path)
    engine,repo=await open_authority(path)
    try:
        await repo.publish_user_context(skill(),publisher_id="A")
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE alembic_version_skill_publications SET version_num='wrong'"))
        with pytest.raises(PublicationAuthorityUnavailable):
            await repo.list_visible_definitions(SimpleNamespace(user_id="A"))
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_runtime_direct_projection_resolves_only_current_owner(tmp_path):
    from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import harness, ident
    from se.src.runtimes.chat.direct import DirectChatRuntime
    from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceResponse
    path=tmp_path/"qa.sqlite"
    await setup(path)
    engine,repo=await open_authority(path)
    try:
        container,_=harness()
        runtime=container.capability_runtime
        runtime.publication_authority=repo
        captured=[]
        class Inference:
            async def complete(self,request):
                captured.append(request)
                return InferenceResponse(request_id=request.request_id,execution_id=request.execution_id,
                    iteration=request.iteration,message=InferenceMessage(role="assistant",content="ok"),
                    finish_reason="stop",provider="mock",model="mock-chat")
        direct=DirectChatRuntime(inference=Inference(),capability_runtime=runtime)
        marker="QA_OWNER_CONTEXT_MARKER"
        await runtime.publish_caller_context_skill(skill(instruction=marker),identity=ident("A"))
        async def call(owner):
            await direct.execute(messages=[InferenceMessage(role="user",content="qa")],
                identity=ident(owner),session_id="qa-session",model="mock-chat")
            return captured[-1]
        assert marker in (await call("A")).messages[0].content
        assert marker not in (await call("B")).messages[0].content
        assert (await call("A")).tools==()
        await runtime.revoke_caller_context_skill("qa-review",identity=ident("A"))
        assert marker not in (await call("A")).messages[0].content
        assert not runtime.catalog.contains_definition("qa-review")
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_missing_database_and_unmigrated_database_fail_closed(tmp_path):
    from se.src.infrastructure.storage.repositories.capability_publications import PublicationAuthorityUnavailable
    missing=tmp_path/"missing.sqlite"
    with pytest.raises(PublicationAuthorityUnavailable):
        await open_authority(missing)
    assert not missing.exists()
    existing=tmp_path/"unmigrated.sqlite"
    engine=create_async_engine("sqlite+aiosqlite:///"+existing.as_posix())
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE users(id TEXT PRIMARY KEY,status TEXT)"))
        with pytest.raises(PublicationAuthorityUnavailable):
            await open_authority(existing)
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))).scalars().all()==["users"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_system_publication_remains_postgres_only(tmp_path):
    path=tmp_path/"qa.sqlite"
    await setup(path)
    engine,repo=await open_authority(path)
    try:
        await repo.reserve_system_namespace(skill("system-id"))
        with pytest.raises(PublicationPermissionDenied):
            await repo.publish_system_direct_context(skill("system-id"),expected_revision=1)
        assert await repo.list_visible_definitions(SimpleNamespace(user_id="A"))==[]
    finally:
        await engine.dispose()


from se.tests.transport.test_ps_p003_http_agent_sqlite import sql

@pytest.mark.asyncio
async def test_hydrate_old_owner_agent_reserves_existing_namespace(sql):
    from se.tests.transport.test_ps_p003_http_agent_sqlite import personal
    from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
    from se.src.application.personal_agents import hydrate_owner_agents
    from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
    from se.src.transport.gateway.api.v1.agent_router import get_agent
    engine,factory=sql
    first,_=personal(factory)
    definition=agent()
    owner=ident("qa-owner-A")
    await register_agent_capability(definition,owner,first)
    def migrate(sync):
        m=importlib.import_module("se.src.infrastructure.storage.migrations.sql.versions.33b_personal_skill_publications")
        with Operations.context(MigrationContext.configure(sync)):m.upgrade()
    async with engine.begin() as conn:
        await conn.run_sync(migrate)
    other,repo=await open_authority(__import__("pathlib").Path(engine.url.database))
    try:
        cold,_=personal(factory)
        cold.capability_runtime.publication_authority=repo
        await hydrate_owner_agents(cold)
        assert await get_agent(definition.name,cold,owner)==definition
        with pytest.raises(PublicationConflict):
            await repo.publish_user_context(skill(definition.name),publisher_id="qa-owner-A")
    finally:
        await other.dispose()
