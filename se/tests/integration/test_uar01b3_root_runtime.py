"""Owned root Task runtime admission, isolated SQL."""
import asyncio
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import insert
from se.src.infrastructure.storage.core import unit_of_work
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.agent_execution import AgentExecutionLimits
from se.src.runtimes.agent.contracts import AgentExecutionContext, AgentLoopState
from se.src.runtimes.agent.persistence import ExecutionConflictError
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.tests.integration.test_uar01b3_lineage_activation import graph
from se.tests.integration.test_r8_b_atomic_root_admission import _create_running_task
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
from se.tests.integration.test_uar01b2_runtime_lease import assert_drained

async def root_context(graph):
    sessions,svc,store=graph
    async with sessions() as db:
        conn=await db.connection()
        await conn.run_sync(lambda c: User.__table__.create(c, checkfirst=True))
        await conn.run_sync(lambda c: AgentSessionRecord.__table__.create(c, checkfirst=True))
        await db.execute(insert(User),dict(id="user-r8-b",email="root@qa.invalid",password_hash="disabled",status="active"))
        await db.execute(insert(AgentSessionRecord),dict(id="session-task-root",owner_user_id="user-r8-b"))
        await db.commit()
    await _create_running_task(svc,"task-root")
    ctx=AgentExecutionContext.create(execution_id="root-runtime",agent_id="agent-root",
        session_id="session-task-root",correlation_id="corr-root",task_id="task-root",
        identity=Identity(user_id="user-r8-b",auth_type="jwt"),
        agent=AgentDefinition(name="agent-root",goal="test",instruction="root"),
        limits=AgentExecutionLimits(timeout_seconds=30),input={"prompt":"root"})
    return svc,store,ctx

@pytest.mark.asyncio
async def test_owned_root_runtime_completion(graph):
    svc,store,ctx=await root_context(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    result=await rt.run_owned_root_task(sup,ctx)
    assert result.state is AgentLoopState.COMPLETED
    row=await store.load_execution(ctx.execution_id)
    assert row.revision==2 and row.state=="COMPLETED" and row.owner_instance_id is None
    assert ctx.branch_id==row.branch_id and row.context_state["_uar_fresh_lease"]["lease_generation"]==1
    b=await svc.get_budget(ctx.task_id)
    assert b.used_executions==b.active_branches==1 and b.active_executions==0
    assert b.used_inference_calls==1
    assert_drained(sup,ctx.execution_id)

@pytest.mark.asyncio
async def test_root_runtime_cancel_after_admission_commit(graph):
    svc,store,ctx=await root_context(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    committed,release=asyncio.Event(),asyncio.Event()
    original=svc.start_root_task_scoped_execution
    async def admit(*args,**kwargs):
        result=await original(*args,**kwargs)
        committed.set()
        await release.wait()
        return result
    svc.start_root_task_scoped_execution=admit
    rt._execute_loop=AsyncMock()
    caller=asyncio.create_task(rt.run_owned_root_task(sup,ctx))
    try:
        await asyncio.wait_for(committed.wait(),10)
        caller.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await caller
        row=await store.load_execution(ctx.execution_id)
        assert row.state=="CANCELLED" and row.revision==2 and row.owner_instance_id is None
        assert (await svc.get_budget(ctx.task_id)).active_executions==0
        rt._execute_loop.assert_not_awaited()
        assert_drained(sup,ctx.execution_id)
    finally:
        release.set()
        await sup.shutdown()
        await asyncio.gather(caller,return_exceptions=True)

@pytest.mark.asyncio
async def test_root_runtime_rejects_foreign_and_unowned_entry(graph):
    svc,store,ctx=await root_context(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    before=await svc.get_budget(ctx.task_id)
    ctx.identity=Identity(user_id="foreign",auth_type="jwt")
    with pytest.raises(PermissionError):
        await rt.run_owned_root_task(sup,ctx)
    assert await store.load_execution(ctx.execution_id) is None
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    ctx.identity=Identity(user_id="user-r8-b",auth_type="jwt")
    with pytest.raises(ExecutionConflictError):
        await rt.execute(ctx)
    assert await store.load_execution(ctx.execution_id) is None
    assert_drained(sup,ctx.execution_id)

@pytest.mark.asyncio
async def test_root_runtime_rollback_and_retry(graph,monkeypatch):
    from se.src.infrastructure.storage.repositories.agent import AgentRepository
    svc,store,ctx=await root_context(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    before=await svc.get_budget(ctx.task_id)
    async def fail(*args,**kwargs):
        raise RuntimeError("synthetic branch insert failure")
    with monkeypatch.context() as m:
        m.setattr(AgentRepository,"save_task_branch_context",fail)
        with pytest.raises(RuntimeError,match="synthetic branch insert failure"):
            await rt.run_owned_root_task(sup,ctx)
    assert await store.load_execution(ctx.execution_id) is None
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    assert ctx.branch_id is None and not sup._reservations
    ctx.cancellation_event=asyncio.Event()
    assert (await rt.run_owned_root_task(sup,ctx)).state is AgentLoopState.COMPLETED

@pytest.mark.asyncio
async def test_root_runtime_duplicate_cannot_release_winner(graph):
    from dataclasses import replace
    from se.src.runtimes.agent.contracts import AgentExecutionResult
    from se.src.runtimes.agent.task_budget import TaskBudgetConflictError
    from se.src.runtimes.agent.supervisor import AgentExecutionOwnershipError
    svc,store,ctx=await root_context(graph)
    rt,other_rt=runtime(svc,store),runtime(svc,store)
    sup,other=AgentExecutionSupervisor(),AgentExecutionSupervisor()
    entered,release=asyncio.Event(),asyncio.Event()
    duplicate=replace(ctx,cancellation_event=asyncio.Event())
    async def loop(context,**kwargs):
        entered.set()
        await release.wait()
        return AgentExecutionResult(execution_id=ctx.execution_id,agent_id=ctx.agent_id,state=AgentLoopState.COMPLETED)
    rt._execute_loop=loop
    other_rt._execute_loop=AsyncMock()
    caller=asyncio.create_task(rt.run_owned_root_task(sup,ctx))
    try:
        await asyncio.wait_for(entered.wait(),10)
        before=await svc.get_budget(ctx.task_id)
        with pytest.raises(AgentExecutionOwnershipError):
            await other_rt.run_owned_root_task(sup,duplicate)
        with pytest.raises((TaskBudgetConflictError,ExecutionConflictError)):
            await other_rt.run_owned_root_task(other,duplicate)
        assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
        other_rt._execute_loop.assert_not_awaited()
        assert not ctx.cancellation_event.is_set()
        release.set()
        assert (await caller).state is AgentLoopState.COMPLETED
        assert_drained(sup,ctx.execution_id)
        assert_drained(other,ctx.execution_id)
    finally:
        release.set()
        await sup.shutdown()
        await other.shutdown()
        await asyncio.gather(caller,return_exceptions=True)
