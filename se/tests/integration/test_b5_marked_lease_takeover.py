"""B5 RED-first: R12-E must atomically take over one expired marked Task lease."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update
from se.src.infrastructure.storage.models.sql.agent import AgentIterationRecord
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.task_budget import TaskBudgetConflictError

from se.src.runtimes.agent.recovery_planning import AgentRecoveryPlanningService, RecoveryPlanRejected
from se.tests.integration.test_r12_f2_recovery_activation import _Capabilities, _plan_and_claim
from se.src.runtimes.agent.recovery_activation import AgentRecoveryActivationService
from se.src.runtimes.agent.recovery_execution import AgentRecoveryExecutionService, RecoveryExecutionError
from unittest.mock import AsyncMock
from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture
from se.tests.integration.test_uar01b3_descendant_waiting import graph
from se.tests.integration.test_uar01b4_resume_committed_tools import prepare_tool_resume, save_resume_receipt


async def marked_expired_resume(graph, *, terminal=True, expire=True):
    service, store, context, spec = await prepare_tool_resume(graph, terminal=terminal)
    sessions, _, _ = graph
    # PG01 creates this table up front. The SQLite lineage fixture omits it.
    async with sessions.kw["bind"].begin() as conn:
        await conn.run_sync(AgentSessionRecord.__table__.create, checkfirst=True)
    async with sessions.begin() as session:
        session.add(AgentSessionRecord(
            id=context.session_id, owner_user_id=context.identity.user_id,
            status="ACTIVE",
        ))
    return await expire_tool_resume(graph, context, spec, expire=expire)


async def expire_tool_resume(graph, context, spec, *, expire=True, catalog=None):
    sessions, service, store = graph
    await save_resume_receipt(graph, context)
    async with sessions.begin() as session:
        await session.execute(update(AgentIterationRecord).where(
            AgentIterationRecord.execution_id == context.execution_id,
            AgentIterationRecord.iteration == 1,
        ).values(inference_request_id=f"{context.execution_id}:inference:1"))
    consumed = await store.consume_resume_claim(spec, context=context, catalog=catalog)
    assert consumed.renewable_lease is not None
    row = await store.load_execution(context.execution_id)
    assert row.state == "RUNNING"
    assert "_uar_fresh_lease" in row.context_state
    expiry = (
        await _expire_renewable_fixture(store, context.execution_id)
        if expire else None
    )
    row = await store.load_execution(context.execution_id)
    return service, store, context, row, expiry


@pytest.mark.asyncio
async def test_b5_expired_marked_task_takeover_emits_proven_recovery_receipt(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    budget_before = await service.get_budget(context.task_id)
    revision = await service.recover_task_scoped_execution(
        context.task_id,
        execution_id=context.execution_id,
        observed_owner_instance_id=before.owner_instance_id,
        observed_lease_generation=before.lease_generation,
        observed_lease_expires_at=expiry,
        takeover_now_utc=datetime.now(timezone.utc),
        observed_revision=before.revision,
    )
    recovered = await store.load_execution(context.execution_id)
    checkpoint = await store.load_current_checkpoint(context.execution_id)
    budget_after = await service.get_budget(context.task_id)
    assert revision == before.revision + 1
    assert recovered.state == "WAITING" and recovered.wait_reason == "RECOVERY"
    assert recovered.owner_instance_id is None and recovered.lease_expires_at is None
    assert recovered.lease_generation == before.lease_generation + 1
    assert checkpoint.metadata["r12_recovery_fingerprint"]
    assert checkpoint.metadata["r12_recovery_receipt"]["observed_lease_generation"] == before.lease_generation
    assert budget_after.active_executions == budget_before.active_executions - 1
    assert budget_after.used_executions == budget_before.used_executions


def takeover_args(context, before, expiry):
    return dict(
        execution_id=context.execution_id,
        observed_owner_instance_id=before.owner_instance_id,
        observed_lease_generation=before.lease_generation,
        observed_lease_expires_at=expiry,
        takeover_now_utc=datetime.now(timezone.utc),
        observed_revision=before.revision,
    )


@pytest.mark.asyncio
async def test_b5_marked_takeover_replay_preserves_single_release(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    args = takeover_args(context, before, expiry)
    first = await service.recover_task_scoped_execution(context.task_id, **args)
    saved = await service.get_budget(context.task_id)
    replayed = await service.recover_task_scoped_execution(context.task_id, **args)
    assert first == replayed == before.revision + 1
    assert (await service.get_budget(context.task_id)).model_dump() == saved.model_dump()
    row = await store.load_execution(context.execution_id)
    assert row.context_state["_uar_recovery_source"]["source_lease"] == before.context_state["_uar_fresh_lease"]


@pytest.mark.asyncio
async def test_b5_marked_takeover_lost_final_cas_rolls_back_all(graph, monkeypatch):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    budget = await service.get_budget(context.task_id)
    async def lost_cas(self, *args, **kwargs):
        return None
    monkeypatch.setattr(AgentRepository, "compare_and_set_recovery_waiting_execution", lost_cas)
    with pytest.raises(TaskBudgetConflictError):
        await service.recover_task_scoped_execution(
            context.task_id, **takeover_args(context, before, expiry),
        )
    after = await store.load_execution(context.execution_id)
    assert after.state == "RUNNING" and after.revision == before.revision
    assert after.lease_generation == before.lease_generation
    assert after.context_state == before.context_state
    assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_execution_checkpoint(
            f"{context.execution_id}:checkpoint:{before.revision + 1}",
        ) is None
        assert await uow.agents.get_task_budget_reservation(
            context.task_id, "RELEASE_EXECUTION",
            f"{context.execution_id}:{before.revision + 1}",
        ) is None


@pytest.mark.asyncio
async def test_b5_marked_takeover_rejects_stale_generation_aba(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    budget = await service.get_budget(context.task_id)
    async with store.uow_factory() as uow:
        row = await uow.agents.get_execution(context.execution_id)
        next_generation = before.lease_generation + 2
        row.lease_generation = next_generation
        row.context_state = {
            **row.context_state,
            "_uar_fresh_lease": {
                **row.context_state["_uar_fresh_lease"],
                "lease_generation": next_generation,
            },
        }
        await uow.commit()
    with pytest.raises((LeaseAuthorityConflictError, TaskBudgetConflictError)):
        await service.recover_task_scoped_execution(
            context.task_id, **takeover_args(context, before, expiry),
        )
    after = await store.load_execution(context.execution_id)
    assert after.state == "RUNNING" and after.lease_generation == next_generation
    assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()


@pytest.mark.asyncio
async def test_b5_f1_rebuilds_marked_source_recovery_plan_after_takeover(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, before, expiry),
    )
    plan = await AgentRecoveryPlanningService(
        store.uow_factory, _Capabilities(),
    ).build_recovery_plan(context.execution_id)
    current = await store.load_execution(context.execution_id)
    assert plan.expected_execution_revision == current.revision
    assert plan.recovery_fingerprint == current.context_state["_uar_recovery_source"]["recovery_fingerprint"]
    assert plan.target_trigger.value == "SERVER_RECOVERY"


async def activate_marked_recovery(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, before, expiry),
    )
    now = datetime.now(timezone.utc)
    planner, plan, claim = await _plan_and_claim(
        store.uow_factory, store, execution_id=context.execution_id,
        now_utc=now, request_id=f"b5-recovery:{context.execution_id}",
    )
    activated = await AgentRecoveryActivationService(planner, store).activate(
        plan, claim_id=claim.claim_id, resume_request_id=claim.resume_request_id,
        expected_claim_revision=claim.revision,
        activation_owner_instance_id="b5-recovery-owner",
        activation_now_utc=now,
        activation_lease_expires_at=now + timedelta(minutes=2),
    )
    return service, store, context, before, plan, claim, activated


@pytest.mark.asyncio
async def test_b5_f2_recovery_reissues_marked_renewable_runner_not_legacy(graph):
    service, store, context, before, plan, claim, activated = await activate_marked_recovery(graph)
    row = await store.load_execution(context.execution_id)
    assert row.state == "RUNNING"
    assert row.owner_instance_id == activated.activation_owner_instance_id
    assert row.lease_generation == before.lease_generation + 2
    marker = row.context_state["_uar_fresh_lease"]
    assert marker["owner_instance_id"] == activated.activation_owner_instance_id
    assert marker["lease_generation"] == activated.lease_generation
    assert marker["task_id"] == context.task_id
    assert marker["branch_id"] == context.branch_id
    assert marker["task_budget_incarnation_generation"] == plan.task_budget_incarnation_generation
    assert row.context_state["_uar_recovery_source"]["recovery_fingerprint"] == plan.recovery_fingerprint


@pytest.mark.asyncio
async def test_b5_f1_rejects_tampered_marked_source_lease(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, before, expiry),
    )
    async with store.uow_factory() as uow:
        row = await uow.agents.get_execution(context.execution_id)
        origin = row.context_state["_uar_recovery_source"]
        row.context_state = {
            **row.context_state, "_uar_recovery_source": {
                **origin, "source_lease": {
                    **origin["source_lease"],
                    "lease_generation": before.lease_generation + 5,
                },
            },
        }
        await uow.commit()
    with pytest.raises(RecoveryPlanRejected) as rejected:
        await AgentRecoveryPlanningService(
            store.uow_factory, _Capabilities(),
        ).build_recovery_plan(context.execution_id)
    assert rejected.value.code == "RECOVERY_SOURCE_PROVENANCE_CONFLICT"


@pytest.mark.asyncio
async def test_b5_f2_marker_mint_failure_rolls_back_claim_capacity(graph, monkeypatch):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, before, expiry),
    )
    frozen = await store.load_execution(context.execution_id)
    budget_before = await service.get_budget(context.task_id)
    now = datetime.now(timezone.utc)
    planner, plan, claim = await _plan_and_claim(
        store.uow_factory, store, execution_id=context.execution_id,
        now_utc=now, request_id=f"b5-rollback:{context.execution_id}",
    )
    async def deny_mint(self, *args, **kwargs):
        raise LeaseAuthorityConflictError("B5_INJECTED_MINT_LOSS", "rollback")
    monkeypatch.setattr(AgentRepository, "bind_recovered_marked_task_runner", deny_mint)
    with pytest.raises(LeaseAuthorityConflictError, match="B5_INJECTED_MINT_LOSS"):
        await AgentRecoveryActivationService(planner, store).activate(
            plan, claim_id=claim.claim_id, resume_request_id=claim.resume_request_id,
            expected_claim_revision=claim.revision,
            activation_owner_instance_id="b5-rollback-owner",
            activation_now_utc=now,
            activation_lease_expires_at=now + timedelta(minutes=2),
        )
    after = await store.load_execution(context.execution_id)
    assert after.state == "WAITING" and after.revision == frozen.revision
    assert after.lease_generation == frozen.lease_generation
    assert after.context_state == frozen.context_state
    assert (await service.get_budget(context.task_id)).model_dump() == budget_before.model_dump()
    async with store.uow_factory() as uow:
        stored = await uow.agents.get_resume_claim(claim.claim_id)
        assert stored.state == "CREATED"
        assert await uow.agents.get_task_budget_reservation(
            context.task_id, "RESUME_EXECUTION", f"{context.execution_id}:{frozen.revision}",
        ) is None


@pytest.mark.asyncio
async def test_b5_f2_replay_keeps_same_runner_generation_and_task_budget(graph):
    service, store, context, before, plan, claim, activated = await activate_marked_recovery(graph)
    row_before = await store.load_execution(context.execution_id)
    budget_before = await service.get_budget(context.task_id)
    planner = AgentRecoveryPlanningService(store.uow_factory, _Capabilities())
    again = await AgentRecoveryActivationService(planner, store).activate(
        plan, claim_id=claim.claim_id, resume_request_id=claim.resume_request_id,
        expected_claim_revision=claim.revision,
        activation_owner_instance_id=activated.activation_owner_instance_id,
        activation_now_utc=activated.lease_expires_at - timedelta(minutes=2),
        activation_lease_expires_at=activated.lease_expires_at,
    )
    assert again.already_consumed is True
    row_after = await store.load_execution(context.execution_id)
    assert row_after.lease_generation == row_before.lease_generation
    assert row_after.context_state == row_before.context_state
    assert (await service.get_budget(context.task_id)).model_dump() == budget_before.model_dump()


@pytest.mark.asyncio
async def test_b5_f3_reuses_committed_r6_results_without_new_driver_send(graph):
    service, store, context, before, plan, claim, activated = await activate_marked_recovery(graph)
    prepared = await store.prepare_recovery_plan_context(
        plan, activated, identity=context.identity, agent=context.agent,
    )
    tools = AsyncMock()
    f3 = AgentRecoveryExecutionService(store, _Capabilities(), tools)
    budget = await service.get_budget(context.task_id)
    result = await f3.execute_active_tool_batch(
        prepared, plan=plan, activation=activated,
    )
    assert [item.tool_call_id for item in result] == list(plan.ordered_tool_call_ids)
    assert [item.output for item in result] == ["first saved result", "second saved result"]
    tools.continue_invocations.assert_not_awaited()
    assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()
    row = await store.load_execution(context.execution_id)
    assert row.state == "RUNNING" and "_uar_fresh_lease" in row.context_state


@pytest.mark.asyncio
async def test_b5_f3_rejects_marked_runner_epoch_aba_before_committed_reuse(graph):
    service, store, context, before, plan, claim, activated = await activate_marked_recovery(graph)
    prepared = await store.prepare_recovery_plan_context(
        plan, activated, identity=context.identity, agent=context.agent,
    )
    async with store.uow_factory() as uow:
        row = await uow.agents.get_execution(context.execution_id)
        marker = dict(row.context_state["_uar_fresh_lease"])
        row.context_state = {
            **row.context_state,
            "_uar_fresh_lease": {**marker, "lease_generation": marker["lease_generation"] + 2},
        }
        await uow.commit()
    tools = AsyncMock()
    with pytest.raises(RecoveryExecutionError) as denied:
        await AgentRecoveryExecutionService(store, _Capabilities(), tools).execute_active_tool_batch(
            prepared, plan=plan, activation=activated,
        )
    assert denied.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
    tools.continue_invocations.assert_not_awaited()


@pytest.mark.asyncio
async def test_b5_e_duplicate_recoverers_one_release_no_quota_drift(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    args = takeover_args(context, before, expiry)
    budget_before = await service.get_budget(context.task_id)
    attempts = await asyncio.gather(
        service.recover_task_scoped_execution(context.task_id, **args),
        service.recover_task_scoped_execution(context.task_id, **args),
        return_exceptions=True,
    )
    winners = [item for item in attempts if isinstance(item, int)]
    assert winners and all(x == before.revision + 1 for x in winners)
    assert all(isinstance(x, (int, TaskBudgetConflictError, LeaseAuthorityConflictError))
               for x in attempts)
    after = await store.load_execution(context.execution_id)
    budget_after = await service.get_budget(context.task_id)
    assert after.state == "WAITING" and after.wait_reason == "RECOVERY"
    assert after.revision == before.revision + 1
    assert budget_after.active_executions == budget_before.active_executions - 1
    assert budget_after.used_executions == budget_before.used_executions
    async with store.uow_factory() as uow:
        receipt = await uow.agents.get_task_budget_reservation(
            context.task_id, "RELEASE_EXECUTION",
            f"{context.execution_id}:{after.revision}",
        )
        assert receipt is not None


@pytest.mark.asyncio
async def test_b5_f3_rejects_mutated_receipt_payload_despite_matching_sql_lease(graph):
    service, store, context, before, plan, claim, activated = await activate_marked_recovery(graph)
    prepared = await store.prepare_recovery_plan_context(
        plan, activated, identity=context.identity, agent=context.agent,
    )
    async with store.uow_factory() as uow:
        checkpoint = await uow.agents.get_execution_checkpoint(plan.checkpoint_id)
        metadata = dict(checkpoint.metadata_json or {})
        checkpoint.metadata_json = {
            **metadata,
            "r12_recovery_receipt": {
                **metadata["r12_recovery_receipt"],
                "injected_after_activation": "changed",
            },
        }
        await uow.commit()
    tools = AsyncMock()
    with pytest.raises(RecoveryExecutionError) as denied:
        await AgentRecoveryExecutionService(store, _Capabilities(), tools).execute_active_tool_batch(
            prepared, plan=plan, activation=activated,
        )
    assert denied.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
    tools.continue_invocations.assert_not_awaited()
