"""B5 CR-02 negative gate: SQLite cannot certify bound grant-epoch recovery."""
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select
from se.src.domain.schemas.renewable_task_lease import RenewableTaskLease
from se.src.domain.schemas.task_budget import renewable_resume_reservation_fingerprint
from se.src.infrastructure.storage.models.sql.agent import AgentResumeClaimRecord
from se.src.runtimes.agent.recovery_activation import AgentRecoveryActivationService
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.tests.integration.test_b5_marked_lease_takeover import (
    graph, marked_expired_resume, takeover_args,
)
from se.tests.integration.test_r12_f2_recovery_activation import _plan_and_claim


@pytest.mark.asyncio
async def test_b5_bound_grant_without_pg_epoch_reproof_stays_hold(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph)
    async with store.uow_factory() as uow:
        row = await uow.agents.get_execution(context.execution_id)
        marker = {**row.context_state["_uar_fresh_lease"],
                  "grant_epoch": 17, "grant_organization_id": "synthetic-hold"}
        row.context_state = {**row.context_state, "_uar_fresh_lease": marker}
        source_revision = row.revision - 1
        claim = (await uow.session.execute(
            select(AgentResumeClaimRecord).where(
                AgentResumeClaimRecord.execution_id == context.execution_id,
                AgentResumeClaimRecord.state == "CONSUMED",
                AgentResumeClaimRecord.consumed_execution_revision == row.revision,
            )
        )).scalar_one()
        quota = await uow.agents.get_task_budget_reservation(
            context.task_id, "RESUME_EXECUTION",
            f"{context.execution_id}:{source_revision}",
            expected_incarnation_generation=marker["task_budget_incarnation_generation"],
        )
        assert quota is not None
        quota.payload_fingerprint = renewable_resume_reservation_fingerprint(
            context.execution_id, source_revision, RenewableTaskLease(**marker),
            claim.claim_id,
        )
        await uow.commit()
    await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, before, expiry),
    )
    now = datetime.now(timezone.utc)
    planner, plan, claim = await _plan_and_claim(
        store.uow_factory, store, execution_id=context.execution_id,
        now_utc=now, request_id="b5-bound-grant-hold",
    )
    before_activate = await store.load_execution(context.execution_id)
    budget_before = await service.get_budget(context.task_id)
    with pytest.raises(ResumeClaimRejected) as blocked:
        await AgentRecoveryActivationService(planner, store).activate(
            plan, claim_id=claim.claim_id, resume_request_id=claim.resume_request_id,
            expected_claim_revision=claim.revision,
            activation_owner_instance_id="should-not-run",
            activation_now_utc=now,
            activation_lease_expires_at=now + timedelta(minutes=2),
        )
    assert blocked.value.code == "RECOVERY_GRANT_REPROOF_REQUIRED"
    after = await store.load_execution(context.execution_id)
    assert after.state == "WAITING" and after.owner_instance_id is None
    assert after.lease_generation == before_activate.lease_generation
    assert after.context_state == before_activate.context_state
    assert (await service.get_budget(context.task_id)).model_dump() == budget_before.model_dump()
