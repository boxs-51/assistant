"""Owned pre-start Task lifecycle cancellation boundaries."""
import asyncio
from unittest.mock import AsyncMock
import pytest
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate, runtime, run
from se.tests.integration.test_uar01b2_runtime_lease import assert_drained

@pytest.mark.asyncio
async def test_cancel_after_runner_claim_commit_before_return(graph):
    svc,store,ctx,act=await activate(graph)
    before=await svc.get_budget(ctx.task_id)
    rt=runtime(svc,store)
    rt._execute_loop=AsyncMock()
    sup=AgentExecutionSupervisor()
    committed,release=asyncio.Event(),asyncio.Event()
    original=store.require_owned_task_handoff
    async def claim(*args,**kwargs):
        await original(*args,**kwargs)
        committed.set()
        await release.wait()
    store.require_owned_task_handoff=claim
    caller=asyncio.create_task(run(sup,rt,ctx,act))
    try:
        await asyncio.wait_for(committed.wait(),10)
        cancel=asyncio.create_task(sup.cancel_execution(ctx.execution_id))
        await asyncio.sleep(0)
        release.set()
        await cancel
        with pytest.raises(asyncio.CancelledError):
            await caller
        rt._execute_loop.assert_not_awaited()
        row=await store.load_execution(ctx.execution_id)
        assert row.state=="CANCELLED" and row.revision==3
        assert row.owner_instance_id is None and "_uar_runner_claim" not in row.context_state
        after=await svc.get_budget(ctx.task_id)
        assert after.active_executions==before.active_executions-1
        assert after.active_parallel_agents==before.active_parallel_agents-1
        assert_drained(sup,ctx.execution_id)
    finally:
        release.set()
        await sup.shutdown()
        await asyncio.gather(caller,return_exceptions=True)

@pytest.mark.asyncio
@pytest.mark.parametrize("mode",["activation_cancel","start_failure","cancel_before_entry"])
async def test_owned_activation_prestart_cleanup(graph,mode):
    from se.tests.integration.test_uar01b3_lineage_activation import prepare
    _,svc,store=graph
    task,eid,boot,identity=await prepare(graph,"fork",True)
    ctx=boot.context
    before=await svc.get_budget(task)
    rt=runtime(svc,store)
    rt._execute_loop=AsyncMock()
    sup=AgentExecutionSupervisor()
    committed,release=asyncio.Event(),asyncio.Event()
    original_start=sup.start_reserved
    async def activate_owned():
        result=await store.activate_fork_execution(boot,identity=identity,
            lease_owner_instance_id="worker-a",lease_seconds=120)
        committed.set()
        if mode=="activation_cancel":
            await release.wait()
        return result
    async def start(*args,**kwargs):
        if mode=="start_failure":
            raise RuntimeError("synthetic start failure")
        owned=await original_start(*args,**kwargs)
        if mode=="cancel_before_entry":
            owned.cancel()
        return owned
    sup.start_reserved=start
    caller=asyncio.create_task(rt.run_owned_task_activation(sup,ctx,activate_owned))
    try:
        if mode=="activation_cancel":
            await asyncio.wait_for(committed.wait(),10)
            caller.cancel()
            await asyncio.sleep(0)
            release.set()
        with pytest.raises(RuntimeError if mode=="start_failure" else asyncio.CancelledError):
            await caller
        rt._execute_loop.assert_not_awaited()
        row=await store.load_execution(eid)
        assert row.state=="CANCELLED" and row.revision==3
        assert row.owner_instance_id is None and "_uar_runner_claim" not in row.context_state
        after=await svc.get_budget(task)
        assert after.active_executions==before.active_executions-1
        assert after.active_parallel_agents==before.active_parallel_agents-1
        assert_drained(sup,eid)
    finally:
        release.set()
        await sup.shutdown()
        await asyncio.gather(caller,return_exceptions=True)

@pytest.mark.asyncio
async def test_owned_activation_duplicate_cannot_compensate_winner(graph):
    from dataclasses import replace
    from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
    from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
    from se.src.runtimes.agent.supervisor import AgentExecutionOwnershipError
    from se.tests.integration.test_uar01b3_lineage_activation import prepare
    _,svc,store=graph
    task,eid,boot,identity=await prepare(graph,"fork",True)
    ctx=boot.context
    rt,other_rt=runtime(svc,store),runtime(svc,store)
    sup,other=AgentExecutionSupervisor(),AgentExecutionSupervisor()
    entered,release=asyncio.Event(),asyncio.Event()
    activation=None
    async def activate_owned():
        nonlocal activation
        assert eid in sup._reserved_by_execution
        activation=await store.activate_fork_execution(boot,identity=identity,
            lease_owner_instance_id="worker-a",lease_seconds=120)
        return activation
    async def loop(context,**kwargs):
        entered.set()
        await release.wait()
        return AgentExecutionResult(execution_id=eid,agent_id=ctx.agent_id,state=AgentLoopState.COMPLETED)
    rt._execute_loop=loop
    other_rt._execute_loop=AsyncMock()
    caller=asyncio.create_task(rt.run_owned_task_activation(sup,ctx,activate_owned))
    try:
        await asyncio.wait_for(entered.wait(),10)
        before=await svc.get_budget(task)
        duplicate=replace(ctx,cancellation_event=asyncio.Event())
        forbidden=AsyncMock()
        with pytest.raises(AgentExecutionOwnershipError):
            await other_rt.run_owned_task_activation(sup,duplicate,forbidden)
        forbidden.assert_not_awaited()
        with pytest.raises(LeaseAuthorityConflictError):
            await other_rt.run_owned_task_activation(other,duplicate,AsyncMock(return_value=activation))
        other_rt._execute_loop.assert_not_awaited()
        assert (await svc.get_budget(task)).model_dump()==before.model_dump()
        assert (await store.load_execution(eid)).state=="RUNNING"
        assert not ctx.cancellation_event.is_set()
        release.set()
        assert (await caller).state is AgentLoopState.COMPLETED
        assert_drained(sup,eid)
        assert_drained(other,eid)
        assert not sup._handles and not sup._reservations and not other._handles and not other._reservations
    finally:
        release.set()
        await sup.shutdown()
        await other.shutdown()
        await asyncio.gather(caller,return_exceptions=True)
