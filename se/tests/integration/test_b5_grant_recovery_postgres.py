"""PG01 recovery of a real grant-bound delegated fork after lease expiry."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import insert

from se.src.application.personal_agents import canonical_agent_values, owner_agent_definition
from se.src.infrastructure.storage.models.sql.agent.definition import PersonalAgentDefinitionRecord
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord, AgentSessionMemberRecord
from se.src.infrastructure.storage.models.sql.user_data.permission import role_permission_association
from se.src.runtimes.agent.recovery_activation import AgentRecoveryActivationService
from se.src.runtimes.agent.recovery_execution import AgentRecoveryExecutionService, RecoveryExecutionError
from se.src.runtimes.agent.persistence import DurableAgentStore, LeaseAuthorityConflictError
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.capability.contracts.reconciliation import (
    RemoteReconciliationResult, RemoteReconciliationStatus, RemoteTerminalType,
)
from se.tests.integration.test_b5_orphan_r6_takeover import record_interrupted_attempt
from se.tests.integration.test_r7_f_resume_claim_atomicity import INVOCATION, TOOL_CALL
from se.tests.integration.test_b5_marked_lease_takeover import expire_tool_resume, takeover_args
from se.tests.integration.test_r12_f2_recovery_activation import _Capabilities, _plan_and_claim
from se.tests.integration.test_uar01b3_lineage_activation import prepare
from se.tests.integration.test_uar01b3_postgres_grant import (
    _blocked, _pid, _revoke, _seed, pg_grant_graph,  # noqa: F401
)
from se.tests.integration.test_uar01b3_renewable_task_budget import service_for
from se.tests.integration.test_uar01b4_resume_committed_tools import prepare_tool_resume


@pytest_asyncio.fixture
async def bound_task(pg_grant_graph, request):
    sessions, _, store = pg_grant_graph
    service = service_for(store)
    graph = sessions, service, store
    owner = "user-r8-d"
    await _seed(sessions, owner=owner)
    table = PersonalAgentDefinitionRecord.__table__
    async with sessions.begin() as db:
        await (await db.connection()).run_sync(table.create)
        db.add(AgentSessionRecord(id="session-task-lineage", owner_user_id=owner, status="ACTIVE"))
    try:
        task, eid, boot, identity = await prepare(graph, "fork", True)
        identity = identity.model_copy(update={
            "auth_type": "jwt", "organization_id": "pg-org", "permissions": ["agent:qa"], "scopes": set(),
        })
        agent = boot.context.agent
        boot = await store.prepare_fork_execution_context(eid, identity=identity, agent=agent)
        async with sessions.begin() as db:
            await db.execute(insert(PersonalAgentDefinitionRecord), canonical_agent_values(agent, owner))
            db.add(AgentSessionMemberRecord(session_id=boot.context.session_id, agent_id=agent.name))
        catalog = CapabilityCatalog()
        definition = owner_agent_definition(agent, owner)
        catalog.register_definition(definition.model_copy(update={"metadata": {
            **definition.metadata, "required_permissions": ["agent:qa"],
        }}))
        activation = await store.activate_fork_execution(
            boot, identity=identity, require_active_owner=True, lease_owner_instance_id="worker-a",
            lease_seconds=120, catalog=catalog,
        )
        assert activation.renewable_lease.grant_epoch == 2
        admitted = service, store, activation.renewable_lease, await store.load_execution(eid), identity
        scenario = getattr(request, "param", None)
        orphan = scenario == "orphan"
        _, _, context, spec = await prepare_tool_resume(
            graph, terminal=scenario not in ("orphan", "continuation", "leased_resume"),
            admitted=admitted, agent=agent,
        )
        if scenario == "leased_resume":
            yield graph, context, spec, catalog
            return
        _, _, _, before, expiry = await expire_tool_resume(graph, context, spec, catalog=catalog)
        assert before.context_state["_uar_fresh_lease"]["grant_epoch"] == 2
        if orphan:
            await record_interrupted_attempt(sessions)
        await service.recover_task_scoped_execution(task, **takeover_args(context, before, expiry))
        # Simulate a fresh recovery process with its own store and the server catalog.
        store = DurableAgentStore(store.uow_factory, recovery_catalog=catalog)
        graph = sessions, service, store
        if orphan or scenario == "continuation":
            yield graph, context
            return
        now = datetime.now(timezone.utc)
        planner, plan, claim = await _plan_and_claim(
            store.uow_factory, store, execution_id=eid, now_utc=now, request_id="b5-grant-recovery",
        )
        activator = AgentRecoveryActivationService(planner, store)

        async def activate():
            return await activator.activate(
                plan, claim_id=claim.claim_id, resume_request_id=claim.resume_request_id,
                expected_claim_revision=claim.revision, activation_owner_instance_id="worker-b",
                activation_now_utc=now, activation_lease_expires_at=now + timedelta(minutes=2),
            )

        yield graph, context, plan, activate
    finally:
        async with sessions.begin() as db:
            await (await db.connection()).run_sync(table.drop)


async def change_grant(sessions, *, regrant):
    async with sessions.begin() as db:
        await _revoke(db)
    if regrant:
        async with sessions.begin() as db:
            await db.execute(insert(role_permission_association), {
                "role_id": "pg-role", "permission_id": "pg-permission",
            })


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["missing_catalog", "revoke", "regrant"])
async def test_f2_denies_unproven_epoch_without_capacity_change(bound_task, change):
    (sessions, service, store), context, plan, activate = bound_task
    budget = await service.get_budget(plan.task_id)
    if change == "missing_catalog":
        store.recovery_catalog = None
    else:
        await change_grant(sessions, regrant=change == "regrant")
    with pytest.raises(ResumeClaimRejected) as denied:
        await activate()
    assert denied.value.code == "RECOVERY_GRANT_REPROOF_REQUIRED"
    row = await store.load_execution(context.execution_id)
    assert row.state == "WAITING" and row.owner_instance_id is None
    assert row.revision == plan.expected_execution_revision
    assert (await service.get_budget(plan.task_id)).model_dump() == budget.model_dump()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["none", "revoke", "regrant"])
async def test_bound_recovery_rechecks_replay_and_f3(bound_task, change):
    (sessions, service, store), context, plan, activate = bound_task
    released = await service.get_budget(plan.task_id)
    activation = await activate()
    row = await store.load_execution(plan.execution_id)
    marker = row.context_state["_uar_fresh_lease"]
    assert marker["grant_epoch"] == 2 and marker["grant_organization_id"] == "pg-org"
    budget = await service.get_budget(plan.task_id)
    # The parent remains live. Only the delegated fork is readmitted.
    assert budget.active_executions == released.active_executions + 1
    assert budget.active_parallel_agents == released.active_parallel_agents + 1
    assert budget.used_executions == released.used_executions
    prepared = await store.prepare_recovery_plan_context(
        plan, activation, identity=context.identity, agent=context.agent,
    )
    tools = AsyncMock()
    f3 = AgentRecoveryExecutionService(store, _Capabilities(), tools)
    if change == "none":
        assert (await activate()).already_consumed
        results = await f3.execute_active_tool_batch(prepared, plan=plan, activation=activation)
        assert [r.output for r in results] == ["first saved result", "second saved result"]
    else:
        await change_grant(sessions, regrant=change == "regrant")
        with pytest.raises(ResumeClaimRejected) as denied:
            await activate()
        assert denied.value.code == "RECOVERY_GRANT_REPROOF_REQUIRED"
        with pytest.raises(RecoveryExecutionError) as lost:
            await f3.execute_active_tool_batch(prepared, plan=plan, activation=activation)
        assert lost.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
    tools.continue_invocations.assert_not_awaited()
    assert (await service.get_budget(plan.task_id)).model_dump() == budget.model_dump()


@pytest.mark.asyncio
async def test_recovered_context_requires_original_organization(bound_task):
    (_, service, store), context, plan, activate = bound_task
    activation = await activate()
    budget = await service.get_budget(plan.task_id)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.prepare_recovery_plan_context(
            plan, activation, agent=context.agent,
            identity=context.identity.model_copy(update={"organization_id": "pg-other"}),
        )
    assert (await service.get_budget(plan.task_id)).model_dump() == budget.model_dump()


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["activation", "revocation"])
async def test_grant_lock_serializes_f2_and_revocation(bound_task, monkeypatch, first):
    (sessions, service, store), _, plan, activate = bound_task
    before = await service.get_budget(plan.task_id)
    entered = asyncio.get_running_loop().create_future()
    release = asyncio.Event()
    original = store._lock_recovery_grant

    async def observe(uow, *args, **kwargs):
        pid = await _pid(uow.session)
        if first == "revocation":
            entered.set_result(pid)
        await original(uow, *args, **kwargs)
        if first == "activation":
            entered.set_result(pid)
            await asyncio.wait_for(release.wait(), 10)

    monkeypatch.setattr(store, "_lock_recovery_grant", observe)
    async with sessions() as writer:
        writer_pid = await _pid(writer)
        if first == "revocation":
            await _revoke(writer)
        activation = asyncio.create_task(activate())
        pending = [activation]
        try:
            reader_pid = await asyncio.wait_for(entered, 10)
            if first == "activation":
                revoke = asyncio.create_task(_revoke(writer))
                pending.append(revoke)
                await _blocked(sessions, writer_pid, reader_pid)
                release.set()
                assert not (await activation).already_consumed
                await revoke
                await writer.commit()
            else:
                await _blocked(sessions, reader_pid, writer_pid)
                await writer.commit()
                with pytest.raises(ResumeClaimRejected) as denied:
                    await activation
                assert denied.value.code == "RECOVERY_GRANT_REPROOF_REQUIRED"
        finally:
            release.set()
            for task in pending:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    monkeypatch.setattr(store, "_lock_recovery_grant", original)
    after = await service.get_budget(plan.task_id)
    assert after.active_executions == before.active_executions + int(first == "activation")
    assert after.used_executions == before.used_executions
    with pytest.raises(ResumeClaimRejected) as stale:
        await activate()
    assert stale.value.code == "RECOVERY_GRANT_REPROOF_REQUIRED"


@pytest.mark.asyncio
@pytest.mark.parametrize("bound_task", ["orphan"], indirect=True)
@pytest.mark.parametrize("change", ["current", "before_arm", "before_probe", "during_probe", "during_probe_regrant"])
async def test_bound_orphan_rechecks_grant_at_each_sql_boundary(bound_task, change):
    (sessions, service, store), context = bound_task
    before = await service.get_budget(context.task_id)
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        revision, fingerprint = row.revision, row.request_fingerprint
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.cas_marked_recovery_r6_orphan(
                context.execution_id, INVOCATION, expected_invocation_revision=revision,
                expected_attempt_id=f"{INVOCATION}:crashed:2",
            )
        await uow.rollback()
    params = dict(execution_id=context.execution_id, invocation_id=INVOCATION,
                  expected_invocation_revision=revision, expected_attempt_id=f"{INVOCATION}:crashed:2")
    if change == "before_arm":
        await change_grant(sessions, regrant=True)
        with pytest.raises(LeaseAuthorityConflictError):
            await store.arm_marked_recovery_r6_orphan(**params)
        async with store.uow_factory() as uow:
            row = await uow.capability_invocations.get_record(INVOCATION)
            assert row.revision == revision and row.state == "RUNNING"
        assert (await service.get_budget(context.task_id)).model_dump() == before.model_dump()
        return
    assert await store.arm_marked_recovery_r6_orphan(**params)
    if change == "before_probe":
        await change_grant(sessions, regrant=False)

    async def probe(*args, **kwargs):
        if change.startswith("during_probe"):
            await change_grant(sessions, regrant=change.endswith("regrant"))
        return RemoteReconciliationResult(
            invocation_id=INVOCATION, status=RemoteReconciliationStatus.TERMINAL,
            capability_id="tool.r7f", capability_version="1.0", request_fingerprint=fingerprint,
            terminal_type=RemoteTerminalType.RESULT, terminal_payload={"output": "verified client terminal"},
        )

    runtime = CapabilityRuntime(catalog=store.recovery_catalog)
    runtime.probe_remote_invocation = AsyncMock(side_effect=probe)
    params.update(expected_invocation_revision=revision+1, capability_runtime=runtime,
                  target_connection_id="conn-r7f-k2")
    if change == "current":
        assert await store.reconcile_marked_orphan_terminal(**params)
        result = await store.load_tool_result(context.execution_id, TOOL_CALL)
        assert result.commit_state == "COMMITTED" and result.output == "verified client terminal"
    else:
        with pytest.raises(LeaseAuthorityConflictError):
            await store.reconcile_marked_orphan_terminal(**params)
        assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
        async with store.uow_factory() as uow:
            row = await uow.capability_invocations.get_record(INVOCATION)
            assert row.state == "WAITING" and row.revision == revision+1
            assert row.remote_outcome_state == "OUTCOME_UNKNOWN"
    assert runtime.probe_remote_invocation.await_count == int(change != "before_probe")
    assert (await service.get_budget(context.task_id)).model_dump() == before.model_dump()
