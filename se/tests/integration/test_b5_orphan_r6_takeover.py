"""B5 RED-first: expired Task R12-E receipt must fence orphaned R6 invocation+attempt."""
from datetime import datetime, timezone
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from types import SimpleNamespace

from se.src.infrastructure.storage.models.sql.capability.invocation import (
    CapabilityInvocationRecord, CapabilityInvocationAttemptRecord,
)
from se.src.runtimes.agent.persistence import ExecutionConflictError
from se.src.infrastructure.storage.repositories.agent import LeaseAuthorityConflictError
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.capability.contracts.invocation import CapabilityInvocationState
from se.tests.integration.test_b5_marked_lease_takeover import (
    graph, marked_expired_resume, takeover_args,
)
from se.tests.integration.test_r7_f_resume_claim_atomicity import INVOCATION, TOOL_CALL


async def orphaned_r12e_task(graph):
    service, store, context, before, expiry = await marked_expired_resume(
        graph, terminal=False,
    )
    sessions, _, _ = graph
    async with sessions.begin() as session:
        row = (await session.execute(
            select(CapabilityInvocationRecord).where(
                CapabilityInvocationRecord.invocation_id == INVOCATION,
            )
        )).scalar_one()
        assert row.state == "WAITING" and row.remote_outcome_state == "NOT_DISPATCHED"
        row.state = "RUNNING"
        row.wait_reason = None
        row.remote_outcome_state = "IN_FLIGHT"
        row.revision += 1
        row.attempt = 2
        row.connection_id = "conn-r7f-k2"
        row.implementation_id = "conn-r7f-k2:tool.r7f"
        session.add(CapabilityInvocationAttemptRecord(
            attempt_id=f"{INVOCATION}:prior:1", invocation_id=INVOCATION,
            attempt_number=1, implementation_id="conn-r7f-k1:tool.r7f",
            driver_kind="REMOTE_CLIENT", connection_id="conn-r7f-k1",
            state="FAILED", metadata_json={},
        ))
        session.add(CapabilityInvocationAttemptRecord(
            attempt_id=f"{INVOCATION}:crashed:2", invocation_id=INVOCATION,
            attempt_number=2, implementation_id="conn-r7f-k2:tool.r7f",
            driver_kind="REMOTE_CLIENT", connection_id="conn-r7f-k2",
            state="RUNNING", metadata_json={},
        ))
    revision = await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, before, expiry),
    )
    checkpoint = await store.load_current_checkpoint(context.execution_id)
    assert checkpoint.metadata["r12_recovery_receipt"]["marked_source_lease"]
    return service, store, context, revision


@pytest.mark.asyncio
async def test_b5_orphan_stage_exact_r12e_receipt_fences_running_r6_attempt(graph):
    service, store, context, revision = await orphaned_r12e_task(graph)
    async with store.uow_factory() as uow:
        invocation = await uow.capability_invocations.get_record(INVOCATION)
        source_revision = invocation.revision
        assert invocation.state == "RUNNING" and invocation.remote_outcome_state == "IN_FLIGHT"
    result = await store.arm_marked_recovery_r6_orphan(
        execution_id=context.execution_id, invocation_id=INVOCATION,
        expected_invocation_revision=source_revision,
        expected_attempt_id=f"{INVOCATION}:crashed:2",
    )
    assert result is True
    async with store.uow_factory() as uow:
        invocation = await uow.capability_invocations.get_record(INVOCATION)
        attempt = (await uow.session.execute(select(CapabilityInvocationAttemptRecord).where(
            CapabilityInvocationAttemptRecord.attempt_id == f"{INVOCATION}:crashed:2",
        ))).scalar_one()
        assert invocation.state == "WAITING"
        assert invocation.remote_outcome_state == "OUTCOME_UNKNOWN"
        assert invocation.revision == source_revision + 1
        assert attempt.state == "FAILED"
        assert attempt.metadata_json["r12_orphan_recovery_fingerprint"]


@pytest.mark.asyncio
async def test_b5_orphan_duplicate_recoverer_replays_without_revision_or_budget_drift(graph):
    service, store, context, _ = await orphaned_r12e_task(graph)
    budget = await service.get_budget(context.task_id)
    kwargs = dict(
        execution_id=context.execution_id, invocation_id=INVOCATION,
        expected_invocation_revision=6,
        expected_attempt_id=f"{INVOCATION}:crashed:2",
    )
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        kwargs["expected_invocation_revision"] = row.revision
    assert await store.arm_marked_recovery_r6_orphan(**kwargs) is True
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        first_revision = row.revision
        attempt = (await uow.session.execute(select(CapabilityInvocationAttemptRecord).where(
            CapabilityInvocationAttemptRecord.attempt_id == kwargs["expected_attempt_id"],
        ))).scalar_one()
        fingerprint = dict(attempt.metadata_json)
    assert await store.arm_marked_recovery_r6_orphan(**kwargs) is True
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        assert row.revision == first_revision
        attempt = (await uow.session.execute(select(CapabilityInvocationAttemptRecord).where(
            CapabilityInvocationAttemptRecord.attempt_id == kwargs["expected_attempt_id"],
        ))).scalar_one()
        assert attempt.metadata_json == fingerprint
    assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()


@pytest.mark.asyncio
async def test_b5_orphan_stale_invocation_generation_aba_is_rejected(graph):
    service, store, context, _ = await orphaned_r12e_task(graph)
    budget = await service.get_budget(context.task_id)
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        old_revision = row.revision
        row.revision = old_revision + 2
        await uow.commit()
    with pytest.raises(LeaseAuthorityConflictError):
        await store.arm_marked_recovery_r6_orphan(
            execution_id=context.execution_id, invocation_id=INVOCATION,
            expected_invocation_revision=old_revision,
            expected_attempt_id=f"{INVOCATION}:crashed:2",
        )
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        assert row.state == "RUNNING" and row.revision == old_revision + 2
    assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()


@pytest.mark.asyncio
async def test_b5_orphan_attempt_cas_loss_rolls_back_invocation_and_budget(graph, monkeypatch):
    service, store, context, _ = await orphaned_r12e_task(graph)
    budget = await service.get_budget(context.task_id)
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        original_revision = row.revision
    original_execute = AsyncSession.execute
    async def attempt_cas_loss(self, statement, *args, **kwargs):
        if (getattr(statement, "is_update", False)
                and getattr(getattr(statement, "table", None), "name", None)
                == "capability_invocation_attempts"):
            return SimpleNamespace(rowcount=0)
        return await original_execute(self, statement, *args, **kwargs)
    monkeypatch.setattr(AsyncSession, "execute", attempt_cas_loss)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.arm_marked_recovery_r6_orphan(
            execution_id=context.execution_id, invocation_id=INVOCATION,
            expected_invocation_revision=original_revision,
            expected_attempt_id=f"{INVOCATION}:crashed:2",
        )
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        assert row.revision == original_revision
        assert row.state == "RUNNING" and row.remote_outcome_state == "IN_FLIGHT"
        attempt = (await uow.session.execute(select(CapabilityInvocationAttemptRecord).where(
            CapabilityInvocationAttemptRecord.attempt_id == f"{INVOCATION}:crashed:2",
        ))).scalar_one()
        assert attempt.state == "RUNNING"
        assert not attempt.metadata_json.get("r12_orphan_recovery_fingerprint")
    assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()


@pytest.mark.asyncio
async def test_b5_orphan_stale_gateway_cannot_rewrite_fenced_attempt(graph):
    service, store, context, _ = await orphaned_r12e_task(graph)
    sql = SqlCapabilityInvocationStore(store.uow_factory)
    attempt = (await sql.list_attempts(INVOCATION))[-1]
    assert attempt.state is CapabilityInvocationState.RUNNING
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        source_revision = row.revision
    await store.arm_marked_recovery_r6_orphan(
        execution_id=context.execution_id, invocation_id=INVOCATION,
        expected_invocation_revision=source_revision,
        expected_attempt_id=attempt.attempt_id,
    )
    attempt.state = CapabilityInvocationState.COMPLETED
    attempt.completed_at = datetime.now(timezone.utc)
    with pytest.raises(RuntimeError):
        await sql.update_attempt(attempt)
    async with store.uow_factory() as uow:
        persisted = (await uow.session.execute(
            select(CapabilityInvocationAttemptRecord).where(
                CapabilityInvocationAttemptRecord.attempt_id == attempt.attempt_id,
            )
        )).scalar_one()
        assert persisted.state == "FAILED"
        assert persisted.metadata_json["r12_orphan_recovery_fingerprint"]
