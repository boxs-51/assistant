"""UAR-01B2: AgentRuntime/Supervisor, isolated SQL, no real provider/tool."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401 - register SQL relationships
from se.src.infrastructure.storage.models.sql.agent.execution import AgentExecutionRecord
from se.src.infrastructure.storage.models.sql.agent.iteration import AgentIterationRecord
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.runtimes.agent.persistence import DurableAgentStore, LeaseAuthorityConflictError, ExecutionConflictError
from se.src.runtimes.agent.runtime import AgentRuntime
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor, AgentExecutionOwnershipError
from se.tests.architecture.test_r2_1_stabilization_v2 import (
    _AllowPolicy, _ContextBuilder, _CountingInference, _context,
)
from se.tests.integration.test_uar01b_fresh_lease import fence, now
from se.tests.integration.test_r12_c_execution_lease_authority import _Uow


@pytest_asyncio.fixture
async def store(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "runtime.sqlite").as_posix())
    async with engine.begin() as conn:
        await conn.run_sync(AgentExecutionRecord.__table__.create)
        await conn.run_sync(AgentIterationRecord.__table__.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield DurableAgentStore(lambda: _Uow(sessions))
    finally:
        await engine.dispose()


def runtime(store, *, owner="worker-a", inference=None):
    return AgentRuntime(
        context_builder=_ContextBuilder(), inference=inference or _CountingInference(),
        tool_execution=None, execution_policy=_AllowPolicy(), durable_store=store,
        fresh_lease_owner_instance_id=owner, fresh_lease_seconds=30,
        fresh_lease_interval_seconds=0.01)


def assert_drained(supervisor, eid):
    assert supervisor.active_execution_ids() == ()
    assert not any(t.get_name() in {
        f"agent-lease-runner:{eid}", f"agent-lease-heartbeat:{eid}",
        f"agent-begin:{eid}", f"agent-execution:{eid}", f"agent-lease-terminal:{eid}"
    } for t in asyncio.all_tasks())


@pytest.mark.asyncio
async def test_real_loop_renews_and_commits_terminal(store):
    supervisor = AgentExecutionSupervisor()
    ctx = _context("b2-complete")
    ctx.request_id = "turn-b2-complete"
    renewed = asyncio.Event()
    original = store.renew_fresh_execution_lease

    async def renew(*args, **kwargs):
        record = await original(*args, **kwargs)
        renewed.set()
        return record

    store.renew_fresh_execution_lease = renew

    class Inference(_CountingInference):
        async def complete(self, request):
            row = await store.load_execution(ctx.execution_id)
            assert row.state == "RUNNING" and row.revision == 1
            assert row.owner_instance_id == "worker-a" and row.lease_generation == 1
            assert row.context_state["request_id"] == ctx.request_id
            assert row.session_id == ctx.session_id and row.agent_id == ctx.agent_id
            await asyncio.wait_for(renewed.wait(), 3)
            assert request.context_pre_attempt_guard is not None
            assert "context_pre_attempt_guard" not in request.model_dump()
            await request.context_pre_attempt_guard()
            return await super().complete(request)

    inf = Inference()
    rt = runtime(store, inference=inf)
    result = await supervisor.run(ctx, lambda: rt.execute(ctx))
    row = await store.load_execution(ctx.execution_id)
    assert result.state is AgentLoopState.COMPLETED and inf.calls == 1
    assert row.state == "COMPLETED" and row.revision == 2
    assert row.owner_instance_id is None and row.lease_expires_at is None
    assert row.lease_generation == 1 and row.task_id is None
    assert not ctx.cancellation_event.is_set()
    assert_drained(supervisor, ctx.execution_id)


@pytest.mark.asyncio
async def test_taskless_provider_stops_when_current_lease_cannot_be_proved(store, monkeypatch):
    supervisor = AgentExecutionSupervisor()
    context = _context("b2-provider-lease-unavailable")
    lease_check = AsyncMock(return_value=False)

    class Inference(_CountingInference):
        async def complete(self, request):
            with monkeypatch.context() as patch:
                patch.setattr(store, "has_active_fresh_execution_lease", lease_check)
                await request.context_pre_attempt_guard()
            return await super().complete(request)

    inference = Inference()
    agent_runtime = runtime(store, inference=inference)
    with pytest.raises(LeaseAuthorityConflictError) as rejected:
        await supervisor.run(context, lambda: agent_runtime.execute(context))

    assert rejected.value.code == "FRESH_LEASE_PROVIDER_FENCE_LOST"
    lease_check.assert_awaited_once_with(
        context.execution_id, owner_instance_id="worker-a", lease_generation=1,
    )
    assert inference.calls == 0
    assert context.cancellation_event.is_set()
    row = await store.load_execution(context.execution_id)
    assert (row.state, row.revision) == ("RUNNING", 1)
    assert_drained(supervisor, context.execution_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["cancel", "shutdown", "caller_cancel", "lost", "failure"])
async def test_supervised_runner_lifecycle(store, mode):
    supervisor = AgentExecutionSupervisor()
    ctx = _context("b2-" + mode)
    rt = runtime(store)
    entered, stopped, proceed = asyncio.Event(), asyncio.Event(), asyncio.Event()
    renewal_started = asyncio.Event()
    original = store.renew_fresh_execution_lease

    async def renew(*args, **kwargs):
        renewal_started.set()
        await proceed.wait()
        return await original(*args, **kwargs)

    store.renew_fresh_execution_lease = renew

    async def loop(context, **kwargs):
        entered.set()
        try:
            await proceed.wait()
            if mode == "failure":
                raise RuntimeError("synthetic runner failure")
            await asyncio.Event().wait()
        finally:
            stopped.set()
            proceed.set()

    rt._execute_loop = loop
    task = asyncio.create_task(supervisor.run(ctx, lambda: rt.execute(ctx)))
    entry = asyncio.create_task(entered.wait())
    try:
        await asyncio.wait({task, entry}, timeout=3, return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            task.result()
        assert entry.done(), "The supervised Agent loop did not start."
        await asyncio.wait_for(renewal_started.wait(), 3)
        row = await store.load_execution(ctx.execution_id)
        assert row.owner_instance_id == "worker-a"
        if mode == "lost":
            await store.release_execution_lease(row.id, **fence(row))
            await store.acquire_execution_lease(row.id, owner_instance_id="worker-b",
                now_utc=now(), lease_expires_at=now() + timedelta(seconds=30))
            proceed.set()
            with pytest.raises(LeaseAuthorityConflictError):
                await asyncio.wait_for(task, 5)
        elif mode == "failure":
            proceed.set()
            with pytest.raises(RuntimeError, match="synthetic runner failure"):
                await asyncio.wait_for(task, 5)
        else:
            if mode == "cancel":
                await supervisor.cancel_execution(ctx.execution_id)
            elif mode == "shutdown":
                await supervisor.shutdown()
            else:
                task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert stopped.is_set()
        loaded = await store.load_execution(ctx.execution_id)
        if mode == "lost":
            assert ctx.cancellation_event.is_set()
            assert loaded.state == "RUNNING" and loaded.revision == 1
            assert loaded.owner_instance_id == "worker-b" and loaded.lease_generation == 2
        else:
            assert loaded.state == ("FAILED" if mode == "failure" else "CANCELLED")
            assert loaded.revision == 2 and loaded.owner_instance_id is None
            assert loaded.lease_expires_at is None and loaded.lease_generation == 1
        assert_drained(supervisor, ctx.execution_id)
    finally:
        entry.cancel()
        await supervisor.shutdown()
        await asyncio.gather(task, entry, return_exceptions=True)

@pytest.mark.asyncio
async def test_duplicate_owner_does_not_start_second_loop(store):
    ctx = _context("b2-duplicate")
    first, second = AgentExecutionSupervisor(), AgentExecutionSupervisor()
    rt, other = runtime(store), runtime(store, owner="worker-b")
    entered, proceed = asyncio.Event(), asyncio.Event()

    async def loop(context, **kwargs):
        entered.set()
        await proceed.wait()
        return AgentExecutionResult(execution_id=context.execution_id,
            agent_id=context.agent_id, state=AgentLoopState.COMPLETED)

    rt._execute_loop = loop
    other._execute_loop = AsyncMock()
    task = asyncio.create_task(first.run(ctx, lambda: rt.execute(ctx)))
    try:
        await asyncio.wait_for(entered.wait(), 3)
        duplicate = _context(ctx.execution_id)
        with pytest.raises(AgentExecutionOwnershipError):
            await first.run(duplicate, lambda: other.execute(duplicate))
        with pytest.raises((LeaseAuthorityConflictError, ExecutionConflictError)):
            await second.run(duplicate, lambda: other.execute(duplicate))
        other._execute_loop.assert_not_awaited()
        row = await store.load_execution(ctx.execution_id)
        assert row.state == "RUNNING" and row.owner_instance_id == "worker-a"
        proceed.set()
        assert (await task).state is AgentLoopState.COMPLETED
        assert_drained(first, ctx.execution_id)
        assert_drained(second, ctx.execution_id)
    finally:
        await first.shutdown()
        await second.shutdown()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_cancel_during_durable_begin_terminalizes_only_acquired_lease(store):
    ctx = _context("b2-begin-cancel")
    supervisor = AgentExecutionSupervisor()
    rt = runtime(store)
    rt._execute_loop = AsyncMock()
    committed, unblock = asyncio.Event(), asyncio.Event()
    original = store.create_leased_taskless_execution

    async def create(*args, **kwargs):
        row = await original(*args, **kwargs)
        committed.set()
        await unblock.wait()
        return row

    store.create_leased_taskless_execution = create
    task = asyncio.create_task(supervisor.run(ctx, lambda: rt.execute(ctx)))
    try:
        await asyncio.wait_for(committed.wait(), 3)
        cancellation = asyncio.create_task(supervisor.cancel_execution(ctx.execution_id))
        await asyncio.wait_for(ctx.cancellation_event.wait(), 3)
        unblock.set()
        await cancellation
        with pytest.raises(asyncio.CancelledError):
            await task
        row = await store.load_execution(ctx.execution_id)
        assert row.state == "CANCELLED" and row.revision == 2
        assert row.owner_instance_id is None and row.lease_expires_at is None
        rt._execute_loop.assert_not_awaited()
        assert_drained(supervisor, ctx.execution_id)
    finally:
        unblock.set()
        await supervisor.shutdown()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_default_legacy_and_preclaimed_not_silently_converted(store):
    ctx = _context("b2-legacy")
    inference = _CountingInference()
    inference.complete = AsyncMock(wraps=inference.complete)
    rt = AgentRuntime(context_builder=_ContextBuilder(), inference=inference,
        tool_execution=None, execution_policy=_AllowPolicy(), durable_store=store)
    result = await rt.execute(ctx)
    row = await store.load_execution(ctx.execution_id)
    assert result.state is AgentLoopState.COMPLETED
    assert row.lease_generation == 0 and row.owner_instance_id is None
    inference.complete.assert_awaited_once()
    assert inference.complete.await_args.args[0].context_pre_attempt_guard is None
    experimental = runtime(store)
    experimental._execute_loop = AsyncMock()
    with pytest.raises(ExecutionConflictError):
        await experimental.execute(_context("b2-preclaimed"), durable_revision=1)
    experimental._execute_loop.assert_not_awaited()
    assert await store.load_execution("b2-preclaimed") is None

@pytest.mark.asyncio
async def test_cancel_during_terminal_commit_drains_original_winner(store):
    ctx = _context("b2-terminal-cancel")
    supervisor = AgentExecutionSupervisor()
    rt = runtime(store)
    rt._execute_loop = AsyncMock(return_value=AgentExecutionResult(
        execution_id=ctx.execution_id, agent_id=ctx.agent_id,
        state=AgentLoopState.COMPLETED))
    committed, unblock, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
    original = store.compare_and_set_execution

    async def finish(*args, **kwargs):
        assert kwargs.get("fresh_lease") == {"owner_instance_id": "worker-a", "lease_generation": 1}
        row = await original(*args, **kwargs)
        committed.set()
        await unblock.wait()
        finished.set()
        return row

    store.compare_and_set_execution = finish
    task = asyncio.create_task(supervisor.run(ctx, lambda: rt.execute(ctx)))
    try:
        await asyncio.wait_for(committed.wait(), 3)
        cancellation = asyncio.create_task(supervisor.cancel_execution(ctx.execution_id))
        await asyncio.wait_for(ctx.cancellation_event.wait(), 3)
        await asyncio.sleep(0)
        assert not cancellation.done()
        unblock.set()
        await cancellation
        with pytest.raises(asyncio.CancelledError):
            await task
        row = await store.load_execution(ctx.execution_id)
        assert row.state == "COMPLETED" and row.revision == 2
        assert row.owner_instance_id is None and row.lease_expires_at is None
        assert finished.is_set()
        assert_drained(supervisor, ctx.execution_id)
    finally:
        unblock.set()
        await supervisor.shutdown()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_checkpoint_is_fenced_in_real_loop(store):
    ctx = _context("b2-checkpoint")
    rt = runtime(store)
    original = store.update_checkpoint
    observed = []

    async def checkpoint(*args, **kwargs):
        observed.append(kwargs.get("fresh_lease"))
        return await original(*args, **kwargs)

    store.update_checkpoint = checkpoint
    result = await AgentExecutionSupervisor().run(ctx, lambda: rt.execute(ctx))
    assert result.state is AgentLoopState.COMPLETED
    assert observed and all(item == {"owner_instance_id": "worker-a", "lease_generation": 1}
                            for item in observed)


@pytest.mark.asyncio
async def test_legacy_lease_exception_retains_original_failure_behavior(store):
    ctx = _context("b2-legacy-failure")
    rt = AgentRuntime(context_builder=_ContextBuilder(), inference=_CountingInference(),
        tool_execution=None, execution_policy=_AllowPolicy(), durable_store=store)
    rt._execute_loop = AsyncMock(side_effect=LeaseAuthorityConflictError("LEASE_TEST", "test"))
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.execute(ctx)
    row = await store.load_execution(ctx.execution_id)
    assert row.state == "FAILED" and row.revision == 2

@pytest.mark.asyncio
async def test_real_loop_lost_lease_does_not_publish_checkpoint_or_terminal(store):
    ctx = _context("b2-lost-checkpoint")

    class Inference(_CountingInference):
        async def complete(self, request):
            row = await store.load_execution(ctx.execution_id)
            await store.release_execution_lease(row.id, **fence(row))
            await store.acquire_execution_lease(row.id, owner_instance_id="worker-b",
                now_utc=now(), lease_expires_at=now() + timedelta(seconds=30))
            return await super().complete(request)

    rt = runtime(store, inference=Inference())
    rt._fresh_lease_interval_seconds = 10
    supervisor = AgentExecutionSupervisor()
    with pytest.raises(LeaseAuthorityConflictError):
        await supervisor.run(ctx, lambda: rt.execute(ctx))
    row = await store.load_execution(ctx.execution_id)
    assert row.state == "RUNNING" and row.revision == 1
    assert row.owner_instance_id == "worker-b" and row.lease_generation == 2
    assert row.transcript is None and row.inference_response is None
    assert ctx.cancellation_event.is_set()
    assert_drained(supervisor, ctx.execution_id)


@pytest.mark.asyncio
async def test_fresh_development_path_does_not_dispatch_tools_before_b4(store):
    from se.src.runtimes.agent.contracts.inference import InferenceToolCall

    class Inference(_CountingInference):
        async def complete(self, request):
            response = await super().complete(request)
            message = response.message.model_copy(update={"tool_calls": (
                InferenceToolCall(id="tc", name="synthetic.tool", arguments={}),)})
            return response.model_copy(update={"message": message})

    ctx = _context("b2-tool-hold")
    rt = runtime(store, inference=Inference())
    rt._persist_tool_call = AsyncMock()
    supervisor = AgentExecutionSupervisor()
    result = await supervisor.run(ctx, lambda: rt.execute(ctx))
    assert result.state is AgentLoopState.FAILED
    assert "FRESH_LEASE_TOOL_DISPATCH_UNSUPPORTED" in result.error_message
    rt._persist_tool_call.assert_not_awaited()
    row = await store.load_execution(ctx.execution_id)
    assert row.state == "FAILED" and row.owner_instance_id is None
    assert_drained(supervisor, ctx.execution_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("expire_before_dispatch", [False, True])
async def test_fresh_taskless_read_uses_its_durable_tool_call_and_current_lease(tmp_path, expire_before_dispatch):
    from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
    from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
    from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceToolCall, InferenceToolDefinition
    from se.src.runtimes.agent.contracts.policy import PolicyDecision
    from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
    from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityEffect
    from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver
    from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
    from se.src.runtimes.capability.runtime import CapabilityRuntime
    from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture, _setup

    engine, factory, store, _ = await _setup(tmp_path, "fresh-read.sqlite")
    wire = SqlCapabilityInvocationStore(factory)
    capability = CapabilityRuntime(invocation_lifecycle=CapabilityInvocationLifecycle(wire))
    context = _context("fresh-read")
    dispatched = []
    proposed = []

    class Policies(_AllowPolicy):
        def check_tool_call(self, context, request):
            return PolicyDecision.ALLOW

        def is_visible(self, **_scope):
            return True

        def authorize(self, **_scope):
            return PolicyDecision.ALLOW

    class ContextBuilder(_ContextBuilder):
        async def build(self, context, request):
            snapshot = await super().build(context, request)
            return snapshot.model_copy(update={
                "tools": (InferenceToolDefinition(name="synthetic.read", description="Fixture"),),
                "messages": (tuple(InferenceMessage.model_validate(item) for item in request.prior_messages)
                             if request.prior_messages else snapshot.messages),
            })

    class Inference(_CountingInference):
        async def complete(self, request):
            await request.context_pre_attempt_guard()
            response = await super().complete(request)
            if self.calls == 1:
                message = response.message.model_copy(update={"tool_calls": (
                    InferenceToolCall(id="tc", name="synthetic.read", arguments={"name": "sample"}),
                )})
                return response.model_copy(update={"message": message})
            assert any(item.role == "tool" and "fixture result" in str(item.content) for item in request.messages)
            return response

    class Risk:
        async def before_dispatch(self, invocation, *args, **kwargs):
            proposed.append(invocation.invocation_id)
            if expire_before_dispatch:
                await _expire_renewable_fixture(store, context.execution_id)

    capability.tool_risk_warnings = Risk()
    capability.register_capability(PythonCapabilityDriver(
        CapabilityDefinition(id="synthetic.read", name="Read fixture", description="Fixture",
                             effects={CapabilityEffect.READ}),
        lambda **_: dispatched.append("read") or "fixture result",
    ))
    policy = Policies()
    executor = AgentToolExecutionCoordinator(CapabilityToolExecutionAdapter(capability, policy, policy))
    inference = Inference()
    agent = AgentRuntime(context_builder=ContextBuilder(), inference=inference, tool_execution=executor,
                         execution_policy=policy, durable_store=store, fresh_lease_owner_instance_id="reader",
                         fresh_lease_seconds=30, fresh_lease_interval_seconds=10)
    supervisor = AgentExecutionSupervisor()

    try:
        if expire_before_dispatch:
            with pytest.raises(LeaseAuthorityConflictError):
                await supervisor.run(context, lambda: agent.execute(context))
            assert dispatched == [] and inference.calls == 1
        else:
            result = await supervisor.run(context, lambda: agent.execute(context))
            assert result.state is AgentLoopState.COMPLETED
            assert dispatched == ["read"] and inference.calls == 2
            projected = await store.load_committed_tool_result(context.execution_id, "tc")
            assert projected.output == "fixture result" and projected.commit_state == "COMMITTED"
        assert len(proposed) == 1
        invocation = await wire.get(proposed[0])
        assert invocation.state.value == ("FAILED" if expire_before_dispatch else "COMPLETED")
        if expire_before_dispatch:
            assert invocation.error["code"] == "CAPABILITY_DISPATCH_AUTHORITY_LOST"
            assert await store.load_tool_result(context.execution_id, "tc") is None
        async with factory() as uow:
            call = await uow.agents.get_tool_call(context.execution_id, "tc")
            assert call.invocation_id == invocation.invocation_id
        assert_drained(supervisor, context.execution_id)
    finally:
        await supervisor.shutdown()
        await engine.dispose()
