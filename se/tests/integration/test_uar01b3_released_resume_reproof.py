"""Released continuation provenance must reprove the latest consumed receipt."""
import pytest
from dataclasses import replace
from se.src.runtimes.agent.contracts.resume import resume_plan_fingerprint
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_descendant_resume_claim import graph, seed
from se.tests.integration.test_uar01b3_renewable_resume_claim import spec_for
from se.tests.integration.test_uar01b3_descendant_waiting import checkpoint_for, wait

@pytest.mark.asyncio
@pytest.mark.parametrize("released_state", ["WAITING","COMPLETED"])
async def test_released_resume_receipt_corruption_denied(graph, released_state):
    svc, store, old, plan = await seed(graph,"fork",True)
    lease = (await store.consume_resume_claim(await spec_for(store,plan))).renewable_lease
    row = await store.load_execution(plan.execution_id)
    finish_args = dict(execution_id=row.id, source_revision=4, delegated=True, renewable_lease=lease)
    next_spec = None
    if released_state == "WAITING":
        v, cp = checkpoint_for(row)
        cp["origin_connection_id"] = row.bound_connection_id
        finish_args.update(transition_values=v, checkpoint_values=cp)
        await svc.finish_task_scoped_execution(row.task_id, **finish_args)
        second = replace(plan, expected_execution_revision=5, checkpoint_id=cp["checkpoint_id"],
                         target_connection_id="third-connection")
        second = replace(second, plan_fingerprint=resume_plan_fingerprint(second))
        next_spec = await spec_for(store,second,"next-resume","worker-c")
    else:
        finish_args.update(transition_values={"state":"COMPLETED"})
        await svc.finish_task_scoped_execution(row.task_id, **finish_args)
    before = await svc.get_budget(row.task_id)
    async with store.uow_factory() as uow:
        saved = await uow.agents.get_execution(row.id)
        assert await uow.agents.require_released_task_source(saved) == lease
        receipt = await uow.agents.get_task_budget_reservation(row.task_id,"RESUME_EXECUTION",f"{row.id}:3")
        original = receipt.payload_fingerprint
        receipt.payload_fingerprint = "0"*64
        await uow.commit()
    with pytest.raises(LeaseAuthorityConflictError):
        async with store.uow_factory() as uow:
            await uow.agents.require_released_task_source(await uow.agents.get_execution(row.id))
    assert (await svc.get_budget(row.task_id)).model_dump() == before.model_dump()

    with pytest.raises(LeaseAuthorityConflictError):
        await svc.finish_task_scoped_execution(row.task_id, **finish_args)
    if next_spec is not None:
        with pytest.raises(ResumeClaimRejected):
            await store.consume_resume_claim(next_spec)
    assert (await svc.get_budget(row.task_id)).model_dump() == before.model_dump()
    async with store.uow_factory() as uow:
        receipt = await uow.agents.get_task_budget_reservation(row.task_id,"RESUME_EXECUTION",f"{row.id}:3")
        receipt.payload_fingerprint = original
        await uow.commit()
    assert await svc.finish_task_scoped_execution(row.task_id, **finish_args) == 5
    if next_spec is not None:
        assert (await store.consume_resume_claim(next_spec)).renewable_lease.lease_generation == 3
