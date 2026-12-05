"""B3A: fresh projection and ordinary writer isolation; file-backed SQLite."""
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from se.src.infrastructure.storage.models.sql.agent.execution import AgentExecutionRecord
from se.src.infrastructure.storage.models.sql.agent.iteration import AgentIterationRecord
from se.src.infrastructure.storage.models.sql.agent.tool_call import AgentToolCallRecord
from se.src.infrastructure.storage.models.sql.agent.tool_result import AgentToolResultRecord
from se.src.infrastructure.storage.models.sql.agent.checkpoint import AgentExecutionCheckpointRecord, AgentCheckpointPendingInvocationRecord
from se.src.infrastructure.storage.models.sql.agent.transcript_representation import (
    AgentTranscriptChunkRecord, AgentTranscriptPayloadNodeRecord, AgentTranscriptRepresentationRecord,
)
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationRecord
from se.src.infrastructure.storage.repositories.capability_invocations import CapabilityInvocationRepository
from se.src.runtimes.agent.persistence import DurableAgentStore, LeaseAuthorityConflictError, ExecutionConflictError
from se.tests.integration.test_r12_c_execution_lease_authority import _Uow
from se.tests.integration.test_uar01b_fresh_lease import create, fence, values, now
from se.tests.integration.test_uar01b2_runtime_lease import runtime, _context
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor

@pytest_asyncio.fixture
async def store(tmp_path, request):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "b3.sqlite").as_posix())
    async with engine.begin() as conn:
        models = [AgentExecutionRecord, AgentIterationRecord]
        if "tool_projection" in request.node.name:
            models.extend([AgentToolCallRecord, AgentToolResultRecord, CapabilityInvocationRecord])
        if "waiting_" in request.node.name:
            models.extend([AgentExecutionCheckpointRecord, AgentCheckpointPendingInvocationRecord,
                           AgentTranscriptChunkRecord, AgentTranscriptPayloadNodeRecord,
                           AgentTranscriptRepresentationRecord])
        if "resume_claim" in request.node.name:
            from se.src.infrastructure.storage.models.sql.agent.resume_claim import AgentResumeClaimRecord
            models.append(AgentResumeClaimRecord)
        if "task_budget" in request.node.name:
            from se.src.infrastructure.storage.models.sql.agent.task import AgentTaskRecord
            from se.src.infrastructure.storage.models.sql.agent.task_branch import AgentTaskBranchRecord, AgentTaskBranchContextRecord
            from se.src.infrastructure.storage.models.sql.agent.task_budget import (
                TaskBudgetRecord, TaskBudgetReservationRecord, TaskBudgetIncarnationAllocatorRecord,
            )
            models.extend([AgentTaskRecord, AgentTaskBranchRecord, AgentTaskBranchContextRecord,
                           TaskBudgetIncarnationAllocatorRecord, TaskBudgetRecord, TaskBudgetReservationRecord])
        for model in models:
            await conn.run_sync(model.__table__.create)
    try:
        class Uow(_Uow):
            async def __aenter__(self):
                await super().__aenter__()
                self.capability_invocations = CapabilityInvocationRepository(self.session)
                return self

        yield DurableAgentStore(lambda: Uow(async_sessionmaker(engine, expire_on_commit=False)))
    finally:
        await engine.dispose()

def iteration(eid="fresh"):
    return {"id": eid + ":iteration:1", "execution_id": eid, "iteration": 1, "state": "THINKING"}

@pytest.mark.asyncio
@pytest.mark.parametrize("op", ["checkpoint", "update", "cas", "iteration"])
async def test_ordinary_writer_cannot_mutate_fresh(store, op):
    await create(store)
    with pytest.raises(LeaseAuthorityConflictError):
        if op == "checkpoint":
            await store.update_checkpoint("fresh", {"context_state": {"_uar_fresh_lease": None}})
        elif op == "update":
            await store.update_execution("fresh", {"context_state": None})
        elif op == "cas":
            await store.compare_and_set_execution("fresh", 1, {"state": "FAILED"})
        else:
            await store.save_iteration(iteration())
    row = await store.load_execution("fresh")
    assert row.state == "RUNNING" and row.revision == 1
    assert row.context_state["_uar_fresh_lease"]["owner_instance_id"] == "worker-a"
    assert await store.load_iteration("fresh", iteration_number=1) is None

@pytest.mark.asyncio
async def test_ordinary_save_cannot_forge_provenance(store):
    with pytest.raises(LeaseAuthorityConflictError):
        await store.save_execution({**values(), "state": "RUNNING", "revision": 1,
            "context_state": {"_uar_fresh_lease": {"owner_instance_id": "worker-a", "lease_generation": 1}}})
    assert await store.load_execution("fresh") is None

@pytest.mark.asyncio
async def test_iteration_requires_actual_parent_and_current_fence(store):
    row = await create(store)
    f = fence(row)
    await store.save_iteration(iteration(), fresh_lease=f)
    await store.update_iteration(iteration()["id"], {**iteration(), "state": "COMPLETED"}, fresh_lease=f)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_iteration(iteration()["id"], {"state": "FAILED"})
    await store.save_execution({**values(), "id": "legacy", "state": "RUNNING", "revision": 1})
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_iteration(iteration()["id"], {**iteration("legacy"), "state": "FAILED"})
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_iteration(iteration()["id"], {**iteration(), "state": "FAILED"},
            fresh_lease={**f, "owner_instance_id": "wrong"})
    record = await store.load_iteration("fresh", iteration_number=1)
    assert record.state == "COMPLETED" and record.execution_id == "fresh"

@pytest.mark.asyncio
async def test_runtime_propagates_iteration_fence(store):
    ctx = _context("b3-runtime")
    rt = runtime(store)
    calls = []
    save, update = store.save_iteration, store.update_iteration
    async def wrap_save(*args, **kwargs):
        calls.append(kwargs.get("fresh_lease"))
        return await save(*args, **kwargs)
    async def wrap_update(*args, **kwargs):
        calls.append(kwargs.get("fresh_lease"))
        return await update(*args, **kwargs)
    store.save_iteration, store.update_iteration = wrap_save, wrap_update
    result = await AgentExecutionSupervisor().run(ctx, lambda: rt.execute(ctx))
    assert result.state.value == "COMPLETED"
    assert calls and all(x == {"owner_instance_id": "worker-a", "lease_generation": 1} for x in calls)

@pytest.mark.asyncio
async def test_legacy_writer_compatibility(store):
    await store.save_execution({**values(), "state": "RUNNING", "revision": 1})
    await store.save_iteration(iteration())
    await store.update_iteration(iteration()["id"], {"state": "COMPLETED"})
    await store.update_checkpoint("fresh", {"transcript": []})
    row = await store.compare_and_set_execution("fresh", 1, {"state": "COMPLETED"})
    assert row.state == "COMPLETED" and row.revision == 2

def tool_values(eid="fresh"):
    return {"id": eid + ":tc", "execution_id": eid, "iteration_id": iteration(eid)["id"],
            "tool_call_id": "tc", "invocation_id": eid + ":inv", "capability_id": "synthetic.tool",
            "arguments": {"a": 1}, "status": "PENDING"}

def result_values(eid="fresh"):
    v = tool_values(eid)
    v.pop("arguments")
    v.pop("status")
    v.update(id=eid + ":result", success=False, error_code="SYNTHETIC_DENIAL",
             extra_metadata={"r7_commit_authority": "AGENT_PRE_DISPATCH"})
    return v

@pytest.mark.asyncio
async def test_tool_projection_fence_and_identity(store):
    row = await create(store)
    f = fence(row)
    await store.save_iteration(iteration(), fresh_lease=f)
    for method, v in ((store.save_tool_call, tool_values()), (store.save_tool_result, result_values())):
        with pytest.raises(LeaseAuthorityConflictError):
            await method(v)
        with pytest.raises(LeaseAuthorityConflictError):
            await method(v, fresh_lease={**f, "lease_generation": 2})
    await store.save_execution({**values(), "id": "legacy", "state": "RUNNING", "revision": 1})
    await store.save_iteration(iteration("legacy"))
    with pytest.raises(ExecutionConflictError):
        await store.save_tool_call({**tool_values(), "iteration_id": iteration("legacy")["id"]}, fresh_lease=f)
    call = await store.save_tool_call(tool_values(), fresh_lease=f)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_tool_call(call.id, {"status": "COMPLETED"})
    with pytest.raises(ExecutionConflictError):
        await store.save_tool_result({**result_values(), "invocation_id": "other"}, fresh_lease=f)
    result = await store.save_tool_result(result_values(), fresh_lease=f)
    assert result.commit_state == "COMMITTED" and result.error_code == "SYNTHETIC_DENIAL"
    await store.update_tool_call(call.id, {"status": "FAILED"}, fresh_lease=f)
    assert (await store.load_tool_result("fresh", "tc")).invocation_id == call.invocation_id

@pytest.mark.asyncio
async def test_null_checkpoint_cannot_erase_fresh_provenance(store):
    row = await create(store)
    with pytest.raises(ValueError):
        await store.update_checkpoint(row.id, {"context_state": None}, fresh_lease=fence(row))
    assert await store.has_active_fresh_execution_lease(row.id, **fence(row))

def waiting_values(row):
    v = {"state": "WAITING", "wait_reason": "CONNECTION", "completed_at": None,
         "remaining_active_budget_seconds": 10.0, "wait_expires_at": None}
    cp = {"checkpoint_id": row.id + ":cp:2", "execution_id": row.id,
          "execution_revision": 2, "session_id": row.session_id, "task_id": None,
          "branch_id": None, "iteration": 0, "wait_reason": "CONNECTION",
          "remaining_active_budget_seconds": 10.0, "wait_expires_at": None,
          "transcript_snapshot": [{"role": "user", "content": "hello"}]}
    return v, cp

@pytest.mark.asyncio
async def test_waiting_atomic_checkpoint_and_release(store):
    row = await create(store)
    v, cp = waiting_values(row)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.commit_waiting_checkpoint(row.id, 1, v, checkpoint_values=cp, pending_invocations=[])
    saved = await store.commit_waiting_checkpoint(row.id, 1, v, checkpoint_values=cp,
        pending_invocations=[], fresh_lease=fence(row))
    assert saved.state == "WAITING" and saved.revision == 2
    assert saved.owner_instance_id is None and saved.lease_expires_at is None
    assert saved.lease_generation == 1 and saved.current_checkpoint_id == cp["checkpoint_id"]
    assert saved.context_state["_uar_fresh_lease"]["owner_instance_id"] == row.owner_instance_id
    checkpoint = await store.load_current_checkpoint(row.id)
    assert checkpoint.checkpoint_id == cp["checkpoint_id"]
    assert checkpoint.transcript_ref is not None
    with pytest.raises(LeaseAuthorityConflictError):
        await store.compare_and_set_execution(row.id, 2, {"state": "RUNNING"})
    assert (await store.load_execution(row.id)).state == "WAITING"

@pytest.mark.asyncio
async def test_waiting_expiry_after_staging_rolls_back(store, monkeypatch):
    from datetime import timedelta
    from se.src.runtimes.agent import persistence
    row = await create(store)
    v, cp = waiting_values(row)
    stage = persistence.stage_waiting_checkpoint
    async def expire(*args, **kwargs):
        outcome = await stage(*args, **kwargs)
        monkeypatch.setattr(persistence, "_utc_now", lambda: row.lease_expires_at + timedelta(seconds=1))
        return outcome
    monkeypatch.setattr(persistence, "stage_waiting_checkpoint", expire)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.commit_waiting_checkpoint(row.id, 1, v, checkpoint_values=cp,
            pending_invocations=[], fresh_lease=fence(row))
    saved = await store.load_execution(row.id)
    assert saved.state == "RUNNING" and saved.revision == 1 and saved.current_checkpoint_id is None
    async with store.uow_factory() as uow:
        assert await uow.agents.get_execution_checkpoint(cp["checkpoint_id"]) is None

@pytest.mark.asyncio
async def test_runtime_waiting_transition_uses_fresh_fence(store):
    from se.src.domain.schemas.agent_execution import AgentExecutionWaitReason
    from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
    from unittest.mock import AsyncMock
    ctx = _context("b3-runtime-waiting")
    ctx.restore_active_budget(60)
    ctx.waiting_checkpoint_transcript = [{"role": "user", "content": "hello"}]
    rt = runtime(store)
    rt._execute_loop = AsyncMock(return_value=AgentExecutionResult(
        execution_id=ctx.execution_id, agent_id=ctx.agent_id, state=AgentLoopState.WAITING,
        wait_reason=AgentExecutionWaitReason.CONNECTION))
    result = await AgentExecutionSupervisor().run(ctx, lambda: rt.execute(ctx))
    assert result.state is AgentLoopState.WAITING
    row = await store.load_execution(ctx.execution_id)
    assert row.state == "WAITING" and row.revision == 2
    assert row.current_checkpoint_id == result.checkpoint_id and row.owner_instance_id is None
    assert row.lease_expires_at is None and row.lease_generation == 1


@pytest.mark.asyncio
async def test_task_budget_cannot_forge_or_bypass_execution_lease(store):
    from datetime import timedelta
    from se.src.runtimes.agent.task_budget import TaskBudgetService, TaskBudgetConflictError
    from se.src.domain.schemas.task_budget import TaskBudgetPolicy
    from se.tests.integration.test_r5_c2_c4_atomic_task_budget import _limits, _task_values, _execution_values, _mark_running
    service = TaskBudgetService(store.uow_factory, default_limits=_limits(),
                                default_policy=TaskBudgetPolicy(version="uar-b3-test"))
    task_id = "b3-task"
    await service.create_task_with_budget(_task_values(task_id))
    await _mark_running(service, task_id)
    bad = _execution_values(task_id, "forged")
    bad["context_state"] = {"_uar_fresh_lease": {"owner_instance_id": "forged", "lease_generation": 1}}
    with pytest.raises(TaskBudgetConflictError):
        await service.start_task_scoped_execution(task_id, execution_id="forged", execution_values=bad)
    assert await store.load_execution("forged") is None
    assert (await service.get_budget(task_id)).active_executions == 0
    eid = "task-exec"
    await service.start_task_scoped_execution(task_id, execution_id=eid,
        execution_values=_execution_values(task_id, eid))
    row = await store.acquire_execution_lease(eid, owner_instance_id="recovery-worker",
        now_utc=now(), lease_expires_at=now() + timedelta(seconds=30))
    with pytest.raises(TaskBudgetConflictError):
        await service.finish_task_scoped_execution(task_id, execution_id=eid, source_revision=1,
            transition_values={"state": "COMPLETED"}, delegated=False)
    assert (await service.get_budget(task_id)).active_executions == 1
    assert (await store.load_execution(eid)).state == "RUNNING"
    await store.release_execution_lease(eid, **fence(row))
    assert await service.finish_task_scoped_execution(task_id, execution_id=eid, source_revision=1,
        transition_values={"state": "COMPLETED"}, delegated=False) == 2
    assert (await service.get_budget(task_id)).active_executions == 0

@pytest.mark.asyncio
async def test_tool_projection_promotion_requires_current_fence(store):
    row = await create(store)
    f = fence(row)
    await store.save_iteration(iteration(), fresh_lease=f)
    await store.save_tool_call(tool_values(), fresh_lease=f)
    v = result_values()
    v["extra_metadata"] = {}
    provisional = await store.save_tool_result(v, fresh_lease=f)
    assert provisional.commit_state == "PROVISIONAL"
    async with store.uow_factory() as uow:
        uow.session.add(CapabilityInvocationRecord(
            invocation_id=v["invocation_id"], capability_id=v["capability_id"],
            execution_id=row.id, tool_call_id=v["tool_call_id"],
            kind="TOOL", execution_mode="REMOTE", state="COMPLETED",
            remote_outcome_state="TERMINAL_COMMITTED", output={"trusted": True}))
        await uow.commit()
    with pytest.raises(LeaseAuthorityConflictError):
        await store.load_committed_tool_result(row.id, "tc")
    assert (await store.load_tool_result(row.id, "tc")).commit_state == "PROVISIONAL"
    promoted = await store.load_committed_tool_result(row.id, "tc", fresh_lease=f)
    assert promoted.commit_state == "COMMITTED" and promoted.output == {"trusted": True}


@pytest.mark.asyncio
async def test_tool_projection_cannot_cross_execution_parent(store):
    row = await create(store)
    await store.save_iteration(iteration(), fresh_lease=fence(row))
    await store.save_execution({**values(), "id": "legacy", "state": "RUNNING", "revision": 1})
    with pytest.raises(ExecutionConflictError):
        await store.save_tool_call({**tool_values("legacy"), "iteration_id": iteration()["id"]})
    with pytest.raises(ExecutionConflictError):
        await store.save_tool_result({**result_values("legacy"), "iteration_id": iteration()["id"]})

@pytest.mark.asyncio
async def test_fresh_provenance_cannot_use_recovery_projection_writer(store):
    row = await create(store)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(row.id, {"transcript": []},
            recovery_fence={**fence(row), "lease_expires_at": row.lease_expires_at})
    assert (await store.load_execution(row.id)).transcript is None


@pytest.mark.asyncio
@pytest.mark.parametrize("lost", [False, True])
async def test_real_loop_cancel_iteration_is_fenced(store, lost):
    import asyncio
    from datetime import timedelta
    from se.tests.architecture.test_r2_1_stabilization_v2 import _CountingInference
    entered = asyncio.Event()

    class Inference(_CountingInference):
        async def complete(self, request):
            entered.set()
            await asyncio.Event().wait()

    ctx = _context("b3-cancel")
    ctx.restore_active_budget(60)
    supervisor = AgentExecutionSupervisor()
    rt = runtime(store, inference=Inference())
    rt._fresh_lease_interval_seconds = 10
    task = asyncio.create_task(supervisor.run(ctx, lambda: rt.execute(ctx)))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        row = await store.load_execution(ctx.execution_id)
        before = await store.load_iteration(row.id, iteration_number=1)
        if lost:
            await store.release_execution_lease(row.id, **fence(row))
            await store.acquire_execution_lease(row.id, owner_instance_id="worker-b",
                now_utc=now(), lease_expires_at=now() + timedelta(seconds=30))
        await supervisor.cancel_execution(ctx.execution_id)
        with pytest.raises(asyncio.CancelledError):
            await task
        after = await store.load_iteration(row.id, iteration_number=1)
        terminal = await store.load_execution(row.id)
        if lost:
            assert after.state == before.state
            assert terminal.state == "RUNNING" and terminal.owner_instance_id == "worker-b"
        else:
            assert after.state == "CANCELLED"
            assert terminal.state == "CANCELLED" and terminal.owner_instance_id is None
        assert not supervisor.active_execution_ids()
    finally:
        await supervisor.shutdown()
        await asyncio.gather(task, return_exceptions=True)
