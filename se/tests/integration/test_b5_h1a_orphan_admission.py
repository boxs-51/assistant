"""B5 RED-first: existing H1-A lifespan worker admits WAITING marked R6 orphan."""
import asyncio
import pytest
from sqlalchemy import select

from se.src.infrastructure.storage.models.sql.capability.invocation import (
    CapabilityInvocationAttemptRecord,
)
from se.tests.integration.test_b5_marked_lease_takeover import graph
from se.tests.integration.test_b5_h1a_orphan_discovery import startup_plane
from se.tests.integration.test_b5_orphan_r6_takeover import orphaned_r12e_task
from se.src.runtimes.agent.recovery_planning import (
    AgentRecoveryPlanningService, RecoveryPlanDeferred,
)
from se.tests.integration.test_r12_f2_recovery_activation import _Capabilities
from se.tests.integration.test_r7_f_resume_claim_atomicity import (
    INVOCATION, TOOL_CALL,
)


@pytest.mark.asyncio
async def test_b5_h1a_startup_auto_arms_existing_waiting_orphan_without_client(graph):
    service, store, context, revision = await orphaned_r12e_task(graph)
    budget = await service.get_budget(context.task_id)
    plane = startup_plane(store, service)
    try:
        await plane.start()
        async with store.uow_factory() as uow:
            row = await uow.capability_invocations.get_record(INVOCATION)
            assert row.state == "WAITING"
            assert row.remote_outcome_state == "OUTCOME_UNKNOWN"
            attempt = (await uow.session.execute(
                select(CapabilityInvocationAttemptRecord).where(
                    CapabilityInvocationAttemptRecord.attempt_id
                    == f"{INVOCATION}:crashed:2",
                )
            )).scalar_one()
            assert attempt.state == "FAILED"
            assert attempt.metadata_json["r12_orphan_recovery_fingerprint"]
        assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
        assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()
        assert (await store.load_execution(context.execution_id)).revision == revision
    finally:
        await plane.quiesce()


@pytest.mark.asyncio
async def test_b5_h1a_duplicate_startup_orphan_admission_no_second_fence(graph):
    service, store, context, recovery_revision = await orphaned_r12e_task(graph)
    budget = await service.get_budget(context.task_id)
    planes = (startup_plane(store, service), startup_plane(store, service))
    try:
        async with store.uow_factory() as uow:
            before = await uow.capability_invocations.get_record(INVOCATION)
            expected_revision = before.revision
        reports = await asyncio.gather(
            *(plane.admit_waiting_orphans_once() for plane in planes),
        )
        after_budget = await service.get_budget(context.task_id)
        assert after_budget.model_dump() == budget.model_dump()
        async with store.uow_factory() as uow:
            updated = await uow.capability_invocations.get_record(INVOCATION)
            assert updated.state == "WAITING" and updated.remote_outcome_state == "OUTCOME_UNKNOWN"
            assert updated.revision == expected_revision + 1
        assert all(report.armed + report.deferred + report.noops == report.observed for report in reports)
        assert sum(report.armed for report in reports) >= 1
        assert (await store.load_execution(context.execution_id)).revision == recovery_revision
        assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
    finally:
        for plane in planes:
            await plane.quiesce()


@pytest.mark.asyncio
async def test_b5_h1a_stale_orphan_observation_aba_fails_closed(graph, monkeypatch):
    service, store, context, recovery_revision = await orphaned_r12e_task(graph)
    budget = await service.get_budget(context.task_id)
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        source_revision = row.revision
    original = store.arm_marked_recovery_r6_orphan
    async def change_revision_after_scan(**kwargs):
        async with store.uow_factory() as uow:
            row = await uow.capability_invocations.get_record(INVOCATION)
            row.revision += 2
            await uow.commit()
        return await original(**kwargs)
    monkeypatch.setattr(store, "arm_marked_recovery_r6_orphan", change_revision_after_scan)
    plane = startup_plane(store, service)
    try:
        report = await plane.admit_waiting_orphans_once()
        assert (report.observed, report.armed, report.deferred) == (1, 0, 1)
        async with store.uow_factory() as uow:
            row = await uow.capability_invocations.get_record(INVOCATION)
            assert row.state == "RUNNING"
            assert row.revision == source_revision + 2
            attempt = (await uow.session.execute(select(CapabilityInvocationAttemptRecord).where(
                CapabilityInvocationAttemptRecord.attempt_id == f"{INVOCATION}:crashed:2",
            ))).scalar_one()
            assert attempt.state == "RUNNING"
        assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
        assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()
    finally:
        await plane.quiesce()


@pytest.mark.asyncio
async def test_b5_h1a_startup_atomically_takes_over_marked_task_then_arms_r6(graph):
    service, store, context, before_revision = await orphaned_r12e_task(
        graph, takeover=False,
    )
    budget_before = await service.get_budget(context.task_id)
    plane = startup_plane(store, service)
    try:
        report = await plane.start()
        after = await store.load_execution(context.execution_id)
        assert (report.waiting, report.failed, report.deferred) == (1, 0, 0)
        assert after.state == "WAITING" and after.wait_reason == "RECOVERY"
        assert after.revision == before_revision + 1
        assert plane.last_orphan_report is not None
        assert (plane.last_orphan_report.observed,
                plane.last_orphan_report.armed,
                plane.last_orphan_report.deferred) == (1, 1, 0)
        checkpoint = await store.load_current_checkpoint(context.execution_id)
        assert checkpoint.metadata["r12_recovery_receipt"]["marked_source_lease"]
        async with store.uow_factory() as uow:
            r6 = await uow.capability_invocations.get_record(INVOCATION)
            assert r6.state == "WAITING"
            assert r6.remote_outcome_state == "OUTCOME_UNKNOWN"
        assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
        with pytest.raises(RecoveryPlanDeferred) as blocked:
            await AgentRecoveryPlanningService(
                store.uow_factory, _Capabilities(),
            ).build_recovery_plan(context.execution_id)
        assert blocked.value.code == "RECOVERY_RECONCILIATION_REQUIRED"
        budget_after = await service.get_budget(context.task_id)
        assert budget_after.active_executions == budget_before.active_executions - 1
        assert budget_after.used_tool_calls == budget_before.used_tool_calls
    finally:
        await plane.quiesce()


@pytest.mark.asyncio
async def test_b5_client_ready_scan_finds_only_origin_client_orphan(graph):
    from se.tests.integration.test_r7_f_resume_claim_atomicity import CLIENT
    service, store, context, _ = await orphaned_r12e_task(graph)
    async with store.uow_factory() as uow:
        inv = await uow.capability_invocations.get_record(INVOCATION)
        attempts = (await uow.session.execute(
            select(CapabilityInvocationAttemptRecord).where(
                CapabilityInvocationAttemptRecord.invocation_id == INVOCATION,
            ).order_by(CapabilityInvocationAttemptRecord.attempt_number)
        )).scalars().all()
        source_revision = inv.revision
    await store.arm_marked_recovery_r6_orphan(
        execution_id=context.execution_id, invocation_id=INVOCATION,
        expected_invocation_revision=source_revision,
        expected_attempt_id=attempts[-1].attempt_id,
    )
    found = await store.list_client_ready_marked_r6_orphan_observations(
        owner_user_id=context.identity.user_id, client_id=CLIENT,
    )
    assert len(found) == 1, found
    assert found[0]["receipt_marked"] is True
    assert found[0]["invocation_id"] == INVOCATION
    assert found[0]["expected_invocation_revision"] == source_revision + 1
    assert await store.list_client_ready_marked_r6_orphan_observations(
        owner_user_id=context.identity.user_id, client_id="other-client",
    ) == []
    assert await store.list_client_ready_marked_r6_orphan_observations(
        owner_user_id="other-owner", client_id=CLIENT,
    ) == []
