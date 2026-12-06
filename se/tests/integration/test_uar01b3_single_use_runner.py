"""One durable runner claim per renewable lease generation."""
import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate, runtime, run
from se.tests.integration.test_uar01b2_runtime_lease import assert_drained

@pytest.mark.asyncio
async def test_independent_runtimes_cannot_consume_same_activation(graph):
    svc,store,ctx,act=await activate(graph)
    first,second=runtime(svc,store),runtime(svc,store)
    sup,other=AgentExecutionSupervisor(),AgentExecutionSupervisor()
    entered,release=asyncio.Event(),asyncio.Event()
    async def loop(context,**kwargs):
        entered.set()
        await release.wait()
        return AgentExecutionResult(execution_id=context.execution_id,agent_id=context.agent_id,state=AgentLoopState.COMPLETED)
    first._execute_loop=loop
    second._execute_loop=AsyncMock(return_value=AgentExecutionResult(
        execution_id=ctx.execution_id,agent_id=ctx.agent_id,state=AgentLoopState.COMPLETED))
    task=asyncio.create_task(run(sup,first,ctx,act))
    try:
        await asyncio.wait_for(entered.wait(),10)
        before=await svc.get_budget(ctx.task_id)
        with pytest.raises(LeaseAuthorityConflictError):
            await run(other,second,replace(ctx,cancellation_event=asyncio.Event()),act)
        second._execute_loop.assert_not_awaited()
        assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
        release.set()
        assert (await task).state is AgentLoopState.COMPLETED
        assert_drained(sup,ctx.execution_id)
        assert_drained(other,ctx.execution_id)
    finally:
        release.set()
        await asyncio.gather(task,return_exceptions=True)
        await sup.shutdown()
        await other.shutdown()

@pytest.mark.asyncio
async def test_claim_is_immutable_and_single_use(graph):
    svc,store,ctx,act=await activate(graph)
    lease=act.renewable_lease
    f=lease.projection_fence(ctx.execution_id)
    before=await svc.get_budget(ctx.task_id)
    await store.require_owned_task_handoff(ctx,2,f)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(ctx,2,f)
    row=await store.load_execution(ctx.execution_id)
    assert row.revision==2 and row.context_state["_uar_runner_claim"]=={"lease_generation":1,"execution_revision":2}
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(row.id,{"context_state":{"_uar_runner_claim":None}},fresh_lease=f)
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.update_execution(row.id,{"context_state":{k:v for k,v in row.context_state.items() if k!="_uar_runner_claim"}},fresh_lease=f)
        await uow.rollback()
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()

@pytest.mark.asyncio
async def test_claim_rollback_stale_and_release(graph):
    svc,store,ctx,act=await activate(graph)
    lease=act.renewable_lease
    fence=lease.projection_fence(ctx.execution_id)
    before=await svc.get_budget(ctx.task_id)
    async with store.uow_factory() as uow:
        row=await uow.agents.lock_task_projection_lease(ctx.execution_id,fence)
        await uow.agents.consume_task_runner_claim(row,fence,2,principal_fingerprint=row.context_state["_uar_runner_seed"]["principal_fingerprint"])
        await uow.rollback()
    assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(ctx,2,replace(lease,lease_generation=2).projection_fence(ctx.execution_id))
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(ctx,1,fence)
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    await store.require_owned_task_handoff(ctx,2,fence)
    await store.update_checkpoint(ctx.execution_id,{"context_state":{"synthetic_progress":1}},fresh_lease=fence)
    row=await store.load_execution(ctx.execution_id)
    assert row.context_state["_uar_runner_claim"]=={"lease_generation":1,"execution_revision":2}
    assert row.context_state["synthetic_progress"]==1
    await svc.finish_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,source_revision=2,
        transition_values={"state":"CANCELLED"},delegated=lease.delegated,renewable_lease=lease)
    row=await store.load_execution(ctx.execution_id)
    assert row.state=="CANCELLED" and row.revision==3 and "_uar_runner_claim" not in row.context_state
    assert row.context_state["synthetic_progress"]==1
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(ctx,2,fence)
    after=await svc.get_budget(ctx.task_id)
    assert after.active_executions==before.active_executions-1
    assert after.active_parallel_agents==before.active_parallel_agents-int(lease.delegated)

@pytest.mark.asyncio
async def test_raw_cas_cannot_inject_reserved_runner_claim(graph):
    from se.tests.integration.test_uar01b3_lineage_activation import prepare
    _,svc,store=graph
    task,eid,boot,identity=await prepare(graph,"fork",True)
    row=await store.load_execution(eid)
    before=await svc.get_budget(task)
    async with store.uow_factory() as uow:
        with pytest.raises(LeaseAuthorityConflictError):
            await uow.agents.compare_and_set_execution(eid,row.revision,
                {"context_state":{**(row.context_state or {}),"_uar_runner_claim":{"lease_generation":1,"execution_revision":2}}})
        await uow.rollback()
    assert (await store.load_execution(eid)).revision==row.revision
    assert (await svc.get_budget(task)).model_dump()==before.model_dump()
