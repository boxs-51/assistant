"""Rollback of staged descendant checkpoint and release transaction."""
import pytest
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_descendant_waiting import graph, active_descendant, checkpoint_for, wait

@pytest.mark.asyncio
async def test_delegated_waiting_release_receipt_failure_rolls_back(graph, monkeypatch):
    svc, store, lease, row, _ = await active_descendant(graph, "fork", True)
    v, cp = checkpoint_for(row)
    before = await svc.get_budget(row.task_id)
    original = AgentRepository.save_task_budget_reservation
    async def fail(self, values):
        if values["kind"] == "RELEASE_EXECUTION":
            raise RuntimeError("synthetic release receipt failure")
        return await original(self, values)
    monkeypatch.setattr(AgentRepository, "save_task_budget_reservation", fail)
    with pytest.raises(RuntimeError, match="synthetic release receipt failure"):
        await wait(svc, lease, row, v, cp)
    saved = await store.load_execution(row.id)
    assert saved.state == "RUNNING" and saved.revision == row.revision
    assert saved.owner_instance_id == lease.owner_instance_id
    assert saved.context_state == row.context_state
    assert await store.has_active_fresh_execution_lease(row.id, **lease.fence())
    assert (await svc.get_budget(row.task_id)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        assert await uow.agents.get_execution_checkpoint(cp["checkpoint_id"]) is None
        assert await uow.agents.get_task_budget_reservation(row.task_id, "RELEASE_EXECUTION", f"{row.id}:3") is None
        await uow.commit()
    monkeypatch.setattr(AgentRepository, "save_task_budget_reservation", original)
    assert await wait(svc, lease, row, v, cp) == 3
