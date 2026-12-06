"""Result-bearing raw writers cannot bypass a runtime-bound grant."""
import pytest
from sqlalchemy import update
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_live_grant import graph, admitted

@pytest.mark.asyncio
@pytest.mark.parametrize("writer",["checkpoint","raw_checkpoint","finish","raw_finish"])
async def test_raw_publication_requires_current_grant(graph,writer):
    svc,store,ctx,rt,lease=await admitted(graph)
    fence=lease.projection_fence(ctx.execution_id)
    await store.require_owned_task_handoff(ctx,1,fence)
    async with graph[0]() as db:
        await db.execute(update(User).where(User.id==ctx.identity.user_id).values(status="inactive"))
        await db.commit()
    before=await svc.get_budget(ctx.task_id)
    values={"inference_response":{"message":{"role":"assistant","content":"forged"}}}
    terminal={"state":"COMPLETED","result":{"output":"forged"}}
    with pytest.raises(LeaseAuthorityConflictError):
        if writer=="checkpoint":
            await store.update_checkpoint(ctx.execution_id,values,fresh_lease=fence)
        elif writer=="finish":
            await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
                source_revision=1,transition_values=terminal,delegated=False,renewable_lease=lease)
        else:
            async with store.uow_factory() as uow:
                if writer=="raw_checkpoint":
                    await uow.agents.update_execution(ctx.execution_id,values,fresh_lease=fence)
                else:
                    await uow.agents.finish_renewable_task_execution(ctx.execution_id,1,terminal,
                        lease=lease,fingerprint="forged")
                await uow.commit()
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="RUNNING" and not row.result and not row.inference_response
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()

@pytest.mark.asyncio
async def test_publication_proof_is_single_use_and_transaction_local(graph):
    svc,store,ctx,rt,lease=await admitted(graph)
    fence=lease.projection_fence(ctx.execution_id)
    await store.require_owned_task_handoff(ctx,1,fence)
    guard=rt._task_publication_guard(ctx,fence)
    values={"inference_response":{"message":{"role":"assistant","content":"synthetic"}}}
    async with store.uow_factory() as uow:
        row=await uow.agents.lock_task_projection_lease(ctx.execution_id,fence)
        await guard(uow,row,"checkpoint",values)
        await uow.agents.update_execution(ctx.execution_id,values,fresh_lease=fence)
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_execution(ctx.execution_id,{"transcript":[]},fresh_lease=fence)
        await uow.rollback()
        row=await uow.agents.lock_task_projection_lease(ctx.execution_id,fence)
        await guard(uow,row,"checkpoint",values)
        await uow.rollback()
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_execution(ctx.execution_id,values,fresh_lease=fence)
        await uow.rollback()
    assert not (await store.load_execution(ctx.execution_id)).inference_response

@pytest.mark.asyncio
async def test_noop_publication_callback_is_not_authority(graph):
    svc,store,ctx,rt,lease=await admitted(graph)
    fence=lease.projection_fence(ctx.execution_id)
    await store.require_owned_task_handoff(ctx,1,fence)
    async def noop(*args):
        return None
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(ctx.execution_id,{"transcript":[]},
            fresh_lease=fence,publication_guard=noop)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
            source_revision=1,transition_values={"state":"COMPLETED"},delegated=False,
            renewable_lease=lease,publication_guard=noop)
    assert (await store.load_execution(ctx.execution_id)).state=="RUNNING"

@pytest.mark.asyncio
async def test_compensation_cannot_publish_result(graph):
    svc,store,ctx,rt,lease=await admitted(graph)
    fence=lease.projection_fence(ctx.execution_id)
    await store.require_owned_task_handoff(ctx,1,fence,compensation_only=True)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(ctx.execution_id,{"transcript":[]},fresh_lease=fence)
    with pytest.raises(LeaseAuthorityConflictError):
        await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
            source_revision=1,transition_values={"state":"FAILED","result":{"output":"forged"}},
            delegated=False,renewable_lease=lease)
    await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
        source_revision=1,transition_values={"state":"CANCELLED"},delegated=False,renewable_lease=lease)
    assert (await store.load_execution(ctx.execution_id)).state=="CANCELLED"
