"""Exact renewable resume reservation provenance, isolated SQL."""
import pytest
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_descendant_resume_claim import graph, seed
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for

@pytest.mark.asyncio
async def test_resume_tampered_staged_receipt_rolls_back(graph, monkeypatch):
    svc, store, old, plan = await seed(graph, "fork", True)
    spec = await spec_for(store, plan)
    before = await svc.get_budget(old.task_id)
    original = AgentRepository.save_task_budget_reservation
    async def corrupt(self, values):
        if values["kind"] == "RESUME_EXECUTION":
            values = {**values, "payload_fingerprint": "0"*64}
        return await original(self, values)
    monkeypatch.setattr(AgentRepository, "save_task_budget_reservation", corrupt)
    with pytest.raises(ResumeClaimRejected):
        await store.consume_resume_claim(spec)
    row = await store.load_execution(plan.execution_id)
    assert row.state == "WAITING" and row.revision == 3
    assert row.context_state["_uar_fresh_lease"] == old.marker()
    assert row.owner_instance_id is None and row.lease_expires_at is None
    assert (await svc.get_budget(old.task_id)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_task_budget_reservation(old.task_id, "RESUME_EXECUTION", f"{row.id}:3") is None
        assert (await uow.agents.get_resume_claim(spec.claim_id)).state == "CREATED"
        await uow.commit()
    monkeypatch.setattr(AgentRepository, "save_task_budget_reservation", original)
    assert (await store.consume_resume_claim(spec)).renewable_lease.lease_generation == 2

@pytest.mark.asyncio
async def test_resume_corrupt_committed_receipt_revokes_write_authority(graph):
    svc, store, old, plan = await seed(graph, "retry", False)
    spec = await spec_for(store, plan)
    lease = (await store.consume_resume_claim(spec)).renewable_lease
    before = await svc.get_budget(old.task_id)
    row = await store.load_execution(plan.execution_id)
    async with store.uow_factory() as uow:
        receipt = await uow.agents.get_task_budget_reservation(old.task_id, "RESUME_EXECUTION", f"{row.id}:3")
        receipt.payload_fingerprint = "0"*64
        await uow.commit()
    assert not await store.has_active_fresh_execution_lease(row.id, **lease.fence())
    with pytest.raises(LeaseAuthorityConflictError):
        await store.renew_fresh_execution_lease(row.id, **lease.fence(), lease_seconds=120)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.finish_task_scoped_execution(old.task_id, execution_id=row.id, source_revision=4,
            transition_values={"state":"COMPLETED"}, delegated=False, renewable_lease=lease)
    assert (await svc.get_budget(old.task_id)).model_dump() == before.model_dump()
    assert (await store.load_execution(row.id)).revision == 4
