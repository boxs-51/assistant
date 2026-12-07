"""B3 PG grant and lock parity; isolated, explicitly opted-in DB only."""
import asyncio
import importlib
from types import SimpleNamespace
import pytest
import pytest_asyncio
from sqlalchemy import delete, insert, select, text, update
from se.src.application.policy.chat_grant_epoch import ChatGrantEpochAuthority
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.user_data.member import Member, member_role_association
from se.src.infrastructure.storage.models.sql.user_data.organization import Organization
from se.src.infrastructure.storage.models.sql.user_data.permission import Permission, Role, role_permission_association
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.tests.integration.test_r14_pg01_postgres_races import _postgres_store
from se.tests.integration.test_uar01b3_renewable_task_budget import service_for
from se.tests.integration.test_uar01b3_post_commit_revocation import test_post_commit_result_boundary as _post_commit

AUTH_TABLES = ("users", "organizations", "members", "roles", "permissions", "member_roles", "role_permissions")
MIGRATION = "se.src.infrastructure.storage.migrations.sql.versions.32d_s2_auth_grant_epoch"

@pytest_asyncio.fixture
async def pg_grant_graph():
    # Existing fixture attests loopback, restricted role, empty DB, exclusive advisory lock.
    async with _postgres_store() as (sessions, factory, store):
        tables = [Base.metadata.tables[n] for n in AUTH_TABLES]
        assert all(fk.column.table.name in AUTH_TABLES for t in tables for fk in t.foreign_keys)
        migration = importlib.import_module(MIGRATION)
        async with sessions() as db:
            assert db.get_bind().dialect.name == "postgresql"
            conn = await db.connection()
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
            for stmt in (*migration._FUNCTIONS, *migration._TRIGGER_STATEMENTS):
                await db.execute(text(stmt))
            await db.commit()
        try:
            yield sessions, factory, store
        finally:
            async with sessions() as db:
                conn = await db.connection()
                await conn.run_sync(lambda c: Base.metadata.drop_all(c, tables=tables))
                for name in ("member_role", "role_permission", "role_definition", "permission_definition"):
                    await db.execute(text("DROP FUNCTION public.s2_cr02_" + name + "_epoch()"))
                await db.commit()

@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["owner", "session", "none"])
async def test_pg_post_commit_result_grant(pg_grant_graph, revocation):
    sessions, _, store = pg_grant_graph
    await _post_commit((sessions, service_for(store), store), revocation)

async def _seed(sessions, *, owner="pg-owner", existing_user=False, organization="pg-org"):
    async with sessions() as db:
        if not existing_user:
            await db.execute(insert(User), dict(id=owner, email="pg@qa.invalid", password_hash="disabled"))
        await db.execute(insert(Organization), dict(id=organization, owner_id=owner, name="QA"))
        await db.execute(insert(Member), dict(user_id=owner, organization_id=organization))
        await db.execute(insert(Role), dict(id="pg-role", name="QA role", organization_id=organization))
        await db.execute(insert(Permission), dict(id="pg-permission", name="agent:qa"))
        await db.execute(insert(member_role_association), dict(member_user_id=owner,
            member_organization_id=organization, role_id="pg-role"))
        await db.execute(insert(role_permission_association), dict(role_id="pg-role", permission_id="pg-permission"))
        await db.commit()

def _authority(agent_id="qa-agent"):
    definition = SimpleNamespace(capability_id=agent_id, require_auth=True,
        required_scopes=[], metadata={"required_permissions": ["agent:qa"]})
    return ChatGrantEpochAuthority(catalog=SimpleNamespace(
        contains_definition=lambda name: name == agent_id,
        get_definition=lambda name: definition))

async def _lock(authority, uow):
    return await authority.lock_current(uow=uow, user_id="pg-owner",
        organization_id="pg-org", agent_id="qa-agent")

async def _pid(session):
    return (await session.execute(text("SELECT pg_backend_pid()"))).scalar_one()

async def _blocked(sessions, waiter, blocker):
    # Observe real lock wait, not a sleep-based assumption about scheduling.
    async with sessions() as observer:
        for _ in range(100):
            blockers = (await observer.execute(text("SELECT pg_blocking_pids(:pid)"),
                {"pid": waiter})).scalar_one()
            if blocker in blockers:
                return
            await asyncio.sleep(.025)
    pytest.fail("Expected PostgreSQL blocking edge not observed")

async def _epoch(sessions):
    async with sessions() as db:
        return (await db.execute(select(Member.auth_grant_epoch).where(
            Member.user_id == "pg-owner", Member.organization_id == "pg-org"))).scalar_one()

async def _revoke(db):
    await db.execute(delete(role_permission_association).where(
        role_permission_association.c.role_id == "pg-role",
        role_permission_association.c.permission_id == "pg-permission"))

@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["grant", "revoke"])
async def test_pg_epoch_lock_serializes_revocation(pg_grant_graph, first):
    sessions, factory, _ = pg_grant_graph
    await _seed(sessions)
    authority = _authority()
    before = await _epoch(sessions)
    assert before == 2
    async with factory() as reader, sessions() as writer:
        rpid, wpid = await _pid(reader.session), await _pid(writer)
        if first == "grant":
            witness = await _lock(authority, reader)
            assert witness.epoch == before
            pending = asyncio.create_task(_revoke(writer))
            try:
                await _blocked(sessions, wpid, rpid)
                assert not pending.done()
                await reader.commit()
                await asyncio.wait_for(pending, 5)
                await writer.commit()
            finally:
                if not pending.done():
                    pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
        else:
            await _revoke(writer)
            pending = asyncio.create_task(_lock(authority, reader))
            try:
                await _blocked(sessions, rpid, wpid)
                assert not pending.done()
                await writer.commit()
                with pytest.raises(PermissionError):
                    await asyncio.wait_for(pending, 5)
            finally:
                if not pending.done():
                    pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
    assert await _epoch(sessions) == before + 1
    async with factory() as reader:
        with pytest.raises(PermissionError):
            await _lock(authority, reader)

@pytest.mark.asyncio
async def test_pg_user_lock_precedes_membership(pg_grant_graph):
    sessions, factory, _ = pg_grant_graph
    await _seed(sessions)
    authority = _authority()
    async with sessions() as writer, factory() as reader:
        wpid, rpid = await _pid(writer), await _pid(reader.session)
        await writer.execute(update(User).where(User.id == "pg-owner").values(status="inactive"))
        pending = asyncio.create_task(_lock(authority, reader))
        try:
            await _blocked(sessions, rpid, wpid)
            async with sessions() as observer:
                member = (await observer.execute(select(Member).where(
                    Member.user_id == "pg-owner", Member.organization_id == "pg-org")
                    .with_for_update(nowait=True))).scalar_one()
                assert member.auth_grant_epoch == 2
                await observer.rollback()
            await writer.commit()
            with pytest.raises(PermissionError):
                await asyncio.wait_for(pending, 5)
        finally:
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


@pytest.mark.asyncio
async def test_pg_task_chat_owner_lock_upgrade(pg_grant_graph):
    """Real Task fence -> grant -> owned Task/Session versus Chat grant."""
    from se.tests.integration.test_uar01b3_root_runtime import root_context
    sessions, factory, store = pg_grant_graph
    _, _, ctx = await root_context((sessions, service_for(store), store))
    owner = ctx.identity.user_id
    await _seed(sessions, owner=owner, existing_user=True)
    authority = _authority()
    async def grant(uow):
        return await authority.lock_current(uow=uow, user_id=owner,
            organization_id="pg-org", agent_id="qa-agent")
    async with factory() as task, factory() as chat:
        tpid, cpid = await _pid(task.session), await _pid(chat.session)
        await task.session.execute(text("SET LOCAL lock_timeout = '5s'"))
        await chat.session.execute(text("SET LOCAL lock_timeout = '5s'"))
        await task.agents.lock_task_gc_serialization_fence(ctx.task_id)
        assert (await grant(task)).epoch == 2
        async def chat_read():
            witness = await grant(chat)
            await chat.commit()
            return witness
        pending = asyncio.create_task(chat_read())
        try:
            await _blocked(sessions, cpid, tpid)
            assert not pending.done()
            assert await task.agents.get_owned_task_for_update(ctx.task_id, owner)
            assert await task.agents.get_owned_session(ctx.session_id, owner, for_update=True)
            await task.commit()
            assert (await asyncio.wait_for(pending, 8)).epoch == 2
        finally:
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


CHAT_TABLES = ("projects", "sessions", "messages", "chat_request_idempotency",
               "chat_turn_receipts", "chat_turn_outputs", "chat_turn_outbox")


@pytest_asyncio.fixture
async def pg_chat_grant_graph(pg_grant_graph):
    sessions, _, _ = pg_grant_graph
    tables = [Base.metadata.tables[name] for name in CHAT_TABLES]
    allowed = set(CHAT_TABLES) | set(AUTH_TABLES)
    assert all(t.schema is None and all(fk.column.table.name in allowed
               for fk in t.foreign_keys) for t in tables)
    async with sessions() as db:
        assert db.get_bind().dialect.name == "postgresql"
        conn = await db.connection()
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
        await db.commit()
    try:
        yield sessions
    finally:
        async with sessions() as db:
            conn = await db.connection()
            await conn.run_sync(lambda c: Base.metadata.drop_all(c, tables=tables))
            await db.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["completed", "waiting", "failed"])
@pytest.mark.parametrize("revoke", [True, False], ids=["revoked", "current"])
async def test_pg_tcp_replay_grant_boundary(pg_chat_grant_graph, outcome, revoke):
    from se.tests.transport.test_uar01b3_delivery_revocation import (
        OWNER, ORG, assert_replay_sse_boundary,
    )
    sessions = pg_chat_grant_graph
    await _seed(sessions, owner=OWNER, organization=ORG)
    authority = _authority("agent-coordinator")
    async def revoke_grant():
        async with sessions() as db:
            await _revoke(db)
            await db.commit()
        async with sessions() as db:
            epoch = (await db.execute(select(Member.auth_grant_epoch).where(
                Member.user_id == OWNER, Member.organization_id == ORG))).scalar_one()
            assert epoch == 3
    await assert_replay_sse_boundary(sessions, authority, revoke_grant if revoke else None, outcome)


@pytest.mark.asyncio
@pytest.mark.parametrize("locked", [False, True])
async def test_pg_r12_reader_rejects_renewable_task_lease(pg_grant_graph, locked):
    from se.src.application.messages.recovery import require_active_r12_recovery_lease
    from se.src.application.messages.errors import MessageTurnConflictError
    from se.tests.integration.test_uar01b3_live_grant import admitted
    sessions, factory, store = pg_grant_graph
    _, _, ctx, _, lease = await admitted((sessions, service_for(store), store))
    async with factory() as task, factory() as chat:
        if locked:
            await task.agents.lock_task_projection_lease(ctx.execution_id,
                lease.projection_fence(ctx.execution_id))
        await chat.session.execute(text("SET LOCAL lock_timeout = '500ms'"))
        with pytest.raises(MessageTurnConflictError):
            await require_active_r12_recovery_lease(chat, execution_id=ctx.execution_id,
                session_id=ctx.session_id, agent_id=ctx.agent_id,
                owner_instance_id=lease.owner_instance_id, lease_generation=lease.lease_generation)
        await chat.rollback()
        await task.rollback()
    row = await store.load_execution(ctx.execution_id)
    assert row.state == "RUNNING" and row.revision == 1
    assert row.context_state["_uar_fresh_lease"] == lease.marker()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["completed", "waiting", "failed", "duplicate"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("change", ["current", "revoke", "regrant"])
async def test_pg_tcp_live_queue_grant_boundary(pg_chat_grant_graph, monkeypatch, outcome, stream, change):
    from se.tests.transport.test_uar01b3_delivery_revocation import (
        OWNER, ORG, assert_live_delivery_boundary,
    )
    from se.tests.architecture.test_f4_message_asset_integration import _Uow
    sessions = pg_chat_grant_graph
    await _seed(sessions, owner=OWNER, organization=ORG)
    authority = _authority("agent-coordinator")
    async def revoke_grant():
        async with sessions() as db:
            await _revoke(db)
            await db.commit()
        if change == "regrant":
            async with sessions() as db:
                await db.execute(insert(role_permission_association),
                    dict(role_id="pg-role", permission_id="pg-permission"))
                await db.commit()
            async with _Uow(sessions) as uow:
                witness = await authority.lock_current(uow=uow, user_id=OWNER,
                    organization_id=ORG, agent_id="agent-coordinator")
                assert witness.epoch == 4
        async with sessions() as db:
            epoch = (await db.execute(select(Member.auth_grant_epoch).where(
                Member.user_id == OWNER, Member.organization_id == ORG))).scalar_one()
            assert epoch == (4 if change == "regrant" else 3)
    await assert_live_delivery_boundary(monkeypatch, sessions, authority, stream,
        change != "current", "tcp", outcome,
        revoke_grant=revoke_grant if change != "current" else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["current", "regrant", "after_claim", "after_inference", "lease_lost", "post_commit"])
async def test_pg_root_admission_grant_epoch_aba(pg_grant_graph, change):
    from se.src.application.personal_agents import canonical_agent_values, owner_agent_definition
    from se.src.infrastructure.storage.models.sql.agent.definition import PersonalAgentDefinitionRecord
    from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionMemberRecord
    from se.src.runtimes.agent.contracts import AgentLoopState
    from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
    from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
    from se.src.runtimes.capability.catalog import CapabilityCatalog
    from se.tests.integration.test_uar01b3_root_runtime import root_context
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
    sessions, _, store = pg_grant_graph
    svc, _, ctx = await root_context((sessions, service_for(store), store))
    owner = ctx.identity.user_id
    await _seed(sessions, owner=owner, existing_user=True)
    ctx.identity = ctx.identity.model_copy(update={"organization_id":"pg-org", "permissions":["agent:qa"]})
    table = PersonalAgentDefinitionRecord.__table__
    assert {fk.column.table.name for fk in table.foreign_keys} == {"users"}
    async with sessions() as db:
        conn = await db.connection()
        await conn.run_sync(table.create)
        await db.execute(insert(PersonalAgentDefinitionRecord), canonical_agent_values(ctx.agent, owner))
        await db.execute(insert(AgentSessionMemberRecord), dict(session_id=ctx.session_id, agent_id=ctx.agent_id))
        await db.commit()
    rt = runtime(svc, store)
    definition = owner_agent_definition(ctx.agent, owner)
    catalog = CapabilityCatalog()
    catalog.register_definition(definition.model_copy(update={"metadata":{
        **definition.metadata, "required_permissions":["agent:qa"]}}))
    rt.personal_agent_catalog = catalog
    async def regrant():
        async with sessions() as db:
            await _revoke(db)
            await db.commit()
        async with sessions() as db:
            await db.execute(insert(role_permission_association),
                dict(role_id="pg-role", permission_id="pg-permission"))
            await db.commit()
        async with store.uow_factory() as uow:
            witness = await ChatGrantEpochAuthority(catalog=catalog).lock_current(
                uow=uow, user_id=owner, organization_id="pg-org", agent_id=ctx.agent_id)
            assert witness.epoch == 4

    if change != "current":
        target, name = {
            "regrant": (svc, "start_root_task_scoped_execution"),
            "after_claim": (store, "require_owned_task_handoff"),
            "after_inference": (rt._inference, "complete"),
            "lease_lost": (store, "require_owned_task_handoff"),
            "post_commit": (svc, "finish_task_scoped_execution"),
        }[change]
        original = getattr(target, name)
        changed = False
        async def boundary(*args, **kwargs):
            nonlocal changed
            result = await original(*args, **kwargs)
            if not changed:
                changed = True
                await regrant()
                if change == "lease_lost":
                    from datetime import datetime, timedelta, timezone
                    async with store.uow_factory() as uow:
                        row = await uow.agents.get_execution(ctx.execution_id)
                        row.lease_expires_at = datetime.now(timezone.utc)-timedelta(seconds=1)
                        await uow.commit()
            return result
        setattr(target, name, boundary)
    sup = AgentExecutionSupervisor()
    try:
        if change != "current":
            with pytest.raises(LeaseAuthorityConflictError):
                await rt.run_owned_root_task(sup, ctx)
            assert rt._inference.calls == int(change in {"post_commit", "after_inference"})
            row = await store.load_execution(ctx.execution_id)
            if change == "lease_lost":
                # A stale lease must never release another authority\'s capacity.
                assert row.state == "RUNNING" and row.owner_instance_id is not None
                assert row.result is None
            else:
                assert row.state == ("COMPLETED" if change == "post_commit" else "CANCELLED")
                assert row.owner_instance_id is None
        else:
            assert (await rt.run_owned_root_task(sup, ctx)).state is AgentLoopState.COMPLETED
            assert rt._inference.calls == 1
        budget = await svc.get_budget(ctx.task_id)
        assert budget.active_executions == int(change == "lease_lost")
        if change in {"after_claim", "after_inference"}:
            assert row.result is None and "_uar_runner_claim" not in row.context_state
        if change == "after_inference":
            assert budget.used_inference_calls == 1
        marker = (await store.load_execution(ctx.execution_id)).context_state["_uar_fresh_lease"]
        assert marker["grant_epoch"] == 2 and marker["grant_organization_id"] == "pg-org"
    finally:
        await sup.shutdown()
        async with sessions() as db:
            conn = await db.connection()
            await conn.run_sync(table.drop)
            await db.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary,outcome", [
    ("http_before_send","completed"), ("http_before_send","waiting"),
    ("http_before_send","failed"), ("after_frame","completed"),
    ("after_frame","failed"),
])
@pytest.mark.parametrize("revoke", [True, False], ids=["revoked", "current"])
async def test_pg_tcp_replay_remaining_boundaries(pg_chat_grant_graph, monkeypatch, boundary, outcome, revoke):
    from se.tests.transport.test_uar01b3_delivery_revocation import (
        OWNER, ORG, assert_replay_sse_boundary,
    )
    sessions = pg_chat_grant_graph
    await _seed(sessions, owner=OWNER, organization=ORG)
    authority = _authority("agent-coordinator")
    async def revoke_grant():
        async with sessions() as db:
            await _revoke(db)
            await db.commit()
        async with sessions() as db:
            epoch = (await db.execute(select(Member.auth_grant_epoch).where(
                Member.user_id == OWNER, Member.organization_id == ORG))).scalar_one()
            assert epoch == 3
    await assert_replay_sse_boundary(sessions, authority, revoke_grant if revoke else None,
        outcome, boundary=boundary, monkeypatch=monkeypatch)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,delegated", [("retry",False),("fork",True),("aggregate",False)])
@pytest.mark.parametrize("change", ["current","regrant","resume_current","resume_regrant","resume_other_org","after_claim_regrant"])
async def test_pg_descendant_activation_epoch_aba(pg_grant_graph, kind, delegated, change):
    from se.src.application.personal_agents import canonical_agent_values, owner_agent_definition
    from se.src.infrastructure.storage.models.sql.agent.definition import PersonalAgentDefinitionRecord
    from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord, AgentSessionMemberRecord
    from se.src.runtimes.agent.contracts import AgentLoopState
    from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
    from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
    from se.src.runtimes.capability.catalog import CapabilityCatalog
    from se.tests.integration.test_uar01b3_lineage_activation import prepare
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
    sessions, _, store = pg_grant_graph
    svc = service_for(store)
    owner = "user-r9" if kind == "retry" else "user-r8-d"
    await _seed(sessions, owner=owner)
    async with sessions() as db:
        await db.execute(insert(AgentSessionRecord), dict(id="session-task-lineage", owner_user_id=owner))
        await db.commit()
    task, eid, boot, identity = await prepare((sessions,svc,store),kind,delegated)
    identity = identity.model_copy(update={"auth_type":"jwt","organization_id":"pg-org",
                                          "permissions":["agent:qa"],"scopes":set()})
    boot = await getattr(store,"prepare_"+kind+"_execution_context")(eid,identity=identity,agent=boot.context.agent)
    ctx = boot.context
    table = PersonalAgentDefinitionRecord.__table__
    async with sessions() as db:
        conn = await db.connection()
        await conn.run_sync(table.create)
        await db.execute(insert(PersonalAgentDefinitionRecord),canonical_agent_values(ctx.agent,owner))
        await db.execute(insert(AgentSessionMemberRecord),dict(session_id=ctx.session_id,agent_id=ctx.agent_id))
        await db.commit()
    catalog = CapabilityCatalog()
    definition = owner_agent_definition(ctx.agent,owner)
    catalog.register_definition(definition.model_copy(update={"metadata":{
        **definition.metadata,"required_permissions":["agent:qa"]}}))
    rt = runtime(svc,store)
    rt.personal_agent_catalog = catalog
    sup = AgentExecutionSupervisor()
    before = await svc.get_budget(task)
    async def regrant():
        if change.endswith("regrant"):
            async with sessions() as db:
                await _revoke(db)
                await db.commit()
            async with sessions() as db:
                await db.execute(insert(role_permission_association),
                    dict(role_id="pg-role",permission_id="pg-permission"))
                await db.commit()
            async with store.uow_factory() as uow:
                witness = await ChatGrantEpochAuthority(catalog=catalog).lock_current(
                    uow=uow,user_id=owner,organization_id="pg-org",agent_id=ctx.agent_id)
                assert witness.epoch == 4
    async def activate():
        result = await getattr(store,"activate_"+kind+"_execution")(boot,identity=identity,
            require_active_owner=True,lease_owner_instance_id="worker-a",lease_seconds=120,catalog=catalog)
        assert result.renewable_lease.grant_epoch == 2
        assert result.renewable_lease.grant_organization_id == "pg-org"
        if change == "regrant":
            await regrant()
        return result
    try:
        if change.startswith("resume_"):
            from dataclasses import replace
            from se.tests.integration.test_uar01b3_descendant_waiting import checkpoint_for, wait
            from se.tests.integration.test_uar01b3_descendant_resume_claim import plan_for_waiting
            from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
            from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
            activation = await activate()
            row = await store.load_execution(eid)
            v, cp = checkpoint_for(row)
            await wait(svc,activation.renewable_lease,row,v,cp)
            plan = plan_for_waiting(row,cp,identity)
            if change == "resume_other_org":
                async with sessions() as db:
                    await db.execute(insert(Organization), dict(id="pg-other-org", owner_id=owner, name="QA other"))
                    await db.execute(insert(Member), dict(user_id=owner, organization_id="pg-other-org"))
                    await db.execute(insert(Role), dict(id="pg-other-role", name="QA other role", organization_id="pg-other-org"))
                    await db.execute(insert(member_role_association), dict(member_user_id=owner,
                        member_organization_id="pg-other-org", role_id="pg-other-role"))
                    await db.execute(insert(role_permission_association), dict(role_id="pg-other-role", permission_id="pg-permission"))
                    await db.commit()
                identity = identity.model_copy(update={"organization_id":"pg-other-org"})
                async with store.uow_factory() as uow:
                    witness = await ChatGrantEpochAuthority(catalog=catalog).lock_current(
                        uow=uow,user_id=owner,organization_id="pg-other-org",agent_id=ctx.agent_id)
                    assert witness.epoch == activation.renewable_lease.grant_epoch
            identity = identity.model_copy(update={"request_id":"resume-request"})
            resumed = await store.prepare_resume_plan_context(plan,identity=identity,agent=ctx.agent)
            spec = await spec_for(store,plan,owner="worker-a")
            spec = replace(spec,runner_principal_fingerprint=resumed.prepared_principal_fingerprint)
            released = await svc.get_budget(task)
            await regrant()
            if change in {"resume_regrant","resume_other_org"}:
                with pytest.raises(ResumeClaimRejected):
                    await store.consume_resume_claim(spec,context=resumed,catalog=catalog)
                saved = await store.load_execution(eid)
                assert saved.state == "WAITING" and saved.revision == row.revision+1
                assert (await svc.get_budget(task)).model_dump() == released.model_dump()
                async with store.uow_factory() as uow:
                    assert (await uow.agents.get_resume_claim(spec.claim_id)).state == "CREATED"
            else:
                result = await store.consume_resume_claim(spec,context=resumed,catalog=catalog)
                assert result.renewable_lease.grant_epoch == 2
                assert result.renewable_lease.grant_organization_id == "pg-org"
                assert result.renewable_lease.lease_generation == 2
            return
        if change == "after_claim_regrant":
            original = store.require_owned_task_handoff
            changed = False
            async def claim(*args, **kwargs):
                nonlocal changed
                result = await original(*args, **kwargs)
                if not changed:
                    changed = True
                    await regrant()
                return result
            store.require_owned_task_handoff = claim
        if change.endswith("regrant"):
            with pytest.raises(LeaseAuthorityConflictError):
                await rt.run_owned_task_activation(sup,ctx,activate)
            assert rt._inference.calls == 0
        else:
            assert (await rt.run_owned_task_activation(sup,ctx,activate)).state is AgentLoopState.COMPLETED
            assert rt._inference.calls == 1
        row = await store.load_execution(eid)
        assert row.state == ("CANCELLED" if change.endswith("regrant") else "COMPLETED")
        assert row.owner_instance_id is None
        after = await svc.get_budget(task)
        assert after.active_executions == before.active_executions-1
        assert after.active_parallel_agents == before.active_parallel_agents-int(delegated)
    finally:
        await sup.shutdown()
        async with sessions() as db:
            conn = await db.connection()
            await conn.run_sync(table.drop)
            await db.commit()
