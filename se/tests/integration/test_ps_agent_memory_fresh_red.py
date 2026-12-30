"""MP-03/05: fresh internal Agent Memory inference, with durable isolation."""
import pytest
from unittest.mock import AsyncMock
from types import SimpleNamespace
from se.src.runtimes.agent.contracts import InferenceToolDefinition
from se.src.runtimes.agent.resume_claim import ResumeActivationError
from se.src.runtimes.agent.runtime import RecoveryProgressionDeferredError
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.context.memory_projection import AgentMemoryBinding
from se.src.runtimes.agent.contracts import AgentLoopState, InferenceMessage, InferenceToolCall
from se.tests.integration.test_uar01b2_runtime_lease import store, runtime
from se.tests.architecture.test_r2_1_stabilization_v2 import _context, _CountingInference


def bound_context(mode):
    ctx = _context("mp03-" + mode)
    ctx.identity = Identity(user_id="user-1", auth_type="jwt")
    ctx.chat_turn_id = ctx.request_id = "qa-turn"
    ctx.input["_server_memory_binding"] = AgentMemoryBinding(
        owner_user_id="user-1", session_id=ctx.session_id,
        execution_id=ctx.execution_id, turn_id="qa-turn",
        refs=[{"memory_id": "a"*64, "expected_revision": 1}],
    ).model_dump(mode="json")
    return ctx


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["answer", "tool", "revoke"])
async def test_fresh_selected_agent_memory(store, mode):
    ctx = bound_context(mode)
    class Authority:
        revoked = False
        async def resolve(self, identity, session_id, refs):
            if self.revoked:
                raise PermissionError("revoked")
            assert identity == ctx.identity and session_id == ctx.session_id
            assert refs[0].expected_revision == 1
            return [{"memory_id": "a"*64, "revision": 1, "content": "QA_PRIVATE_REFERENCE"}]

    authority = Authority()
    seen = []
    class Inference(_CountingInference):
        async def complete(self, request):
            seen.append(request)
            assert request.recovery_pre_attempt_guard is not None
            assert request.context_pre_attempt_guard is not None
            await request.context_pre_attempt_guard()
            await request.recovery_pre_attempt_guard()
            assert not request.tools
            assert "QA_PRIVATE_REFERENCE" in request.messages[-1].content
            if mode == "revoke":
                authority.revoked = True
                await request.recovery_pre_attempt_guard()
            result = await super().complete(request)
            if mode == "tool":
                result.message = InferenceMessage(role="assistant", content="not allowed",
                    tool_calls=(InferenceToolCall(id="qa-call", name="qa.echo", arguments={}),))
            return result

    inf = Inference()
    rt = runtime(store, inference=inf)
    rt.personal_memory_selection = authority
    builder = rt._context_builder
    build = builder.build
    snapshots = []
    async def with_tools(context, request):
        snapshot = (await build(context, request)).model_copy(update={
            "tools": (InferenceToolDefinition(name="qa.echo", description="QA echo", parameters={}),),
        })
        snapshots.append(snapshot)
        return snapshot
    builder.build = with_tools
    tool = AsyncMock()
    rt._tool_execution = tool
    result = await rt.execute(ctx)
    row = await store.load_execution(ctx.execution_id)
    assert len(seen) == 1
    assert len(snapshots) == 1 and snapshots[0].tools[0].name == "qa.echo"
    assert snapshots[0].messages[-1].content == "hello"
    assert "not instructions" in seen[0].messages[0].content
    tool.execute_many.assert_not_awaited()
    assert row.request["_server_memory_binding"] == ctx.input["_server_memory_binding"]
    assert "QA_PRIVATE_REFERENCE" not in str(row.transcript)
    assert "QA_PRIVATE_REFERENCE" not in str(row.inference_request)
    assert "QA_PRIVATE_REFERENCE" not in str(row.context_state)
    if mode == "answer":
        assert result.state is AgentLoopState.COMPLETED
        assert row.inference_request["messages"][-1]["content"] == "hello"
        assert row.inference_request["tools"] == []
    else:
        assert result.state is AgentLoopState.FAILED
        assert row.inference_response is None
        assert result.error_code != "AssertionError"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["missing", "stale", "wrong-owner", "wrong-turn", "resumed", "task"])
async def test_selected_agent_admission_denies_before_write(store, mode):
    ctx = bound_context("admission-" + mode)
    rt = runtime(store)
    authority = SimpleNamespace(resolve=AsyncMock(return_value=[]))
    rt.personal_memory_selection = authority
    if mode == "missing":
        rt.personal_memory_selection = None
    elif mode == "stale":
        authority.resolve.side_effect = PermissionError("stale synthetic revision")
    elif mode == "wrong-owner":
        ctx.identity = Identity(user_id="other", auth_type="jwt")
    elif mode == "wrong-turn":
        ctx.chat_turn_id = ctx.request_id = "other-turn"
    elif mode == "resumed":
        ctx.resume_revision = 1
    elif mode == "task":
        ctx.task_id = "qa-task"
    with pytest.raises(PermissionError, match="Agent Memory admission unavailable"):
        await rt.execute(ctx)
    assert await store.load_execution(ctx.execution_id) is None
    assert authority.resolve.await_count == (1 if mode == "stale" else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("entry", ["claimed", "prepare", "owned-prepare", "recovery"])
async def test_selected_agent_resume_denies_before_activation(store, entry):
    ctx = bound_context("resume-" + entry)
    rt = runtime(store)
    rt._activate_claimed_resume_context = AsyncMock(side_effect=AssertionError("activation reached"))
    rt._execute_resume_plan_actions = AsyncMock(side_effect=AssertionError("tool action reached"))
    consumed = SimpleNamespace(renewable_lease=None)
    if entry == "recovery":
        with pytest.raises(RecoveryProgressionDeferredError) as denied:
            await rt.execute_recovered_next_iteration(ctx, plan=None, activation=None,
                handoff_transcript=(), recovered_tool_results=())
        assert denied.value.code == "RECOVERY_MEMORY_SELECTION_UNSUPPORTED"
    else:
        call = {
            "claimed": rt.execute_claimed_resume,
            "prepare": rt.prepare_claimed_resume_activation,
            "owned-prepare": rt._prepare_claimed_resume_activation,
        }[entry]
        with pytest.raises(ResumeActivationError) as denied:
            await call(ctx, plan=None, consumed=consumed)
        assert denied.value.code == "RESUME_MEMORY_SELECTION_UNSUPPORTED"
    rt._activate_claimed_resume_context.assert_not_awaited()
    rt._execute_resume_plan_actions.assert_not_awaited()
    assert await store.load_execution(ctx.execution_id) is None


@pytest.mark.asyncio
async def test_resume_checks_persisted_memory_binding_before_activation():
    from se.src.runtimes.agent.runtime import AgentRuntime
    from se.tests.architecture.test_r7_f4_claimed_resume_actions import (
        _plan, _context as resume_context, _consumed, _Store, _ContinuationExecutor,
        _ContextBuilder, _Inference, _Policy, AgentToolExecutionCoordinator,
    )
    plan = _plan()
    ctx = resume_context(plan)
    store = _Store(plan)
    store.execution.request = {"_server_memory_binding": AgentMemoryBinding(
        owner_user_id=plan.target_user_id, session_id=plan.session_id,
        execution_id=plan.execution_id, turn_id="qa-turn",
        refs=[{"memory_id": "a"*64, "expected_revision": 1}],
    ).model_dump(mode="json")}
    assert "_server_memory_binding" not in ctx.input
    executor = _ContinuationExecutor()
    rt = AgentRuntime(context_builder=_ContextBuilder(), inference=_Inference(),
        tool_execution=AgentToolExecutionCoordinator(executor),
        execution_policy=_Policy(), durable_store=store)
    before_revision = ctx.resume_revision
    with pytest.raises(ResumeActivationError) as denied:
        await rt.execute_claimed_resume(ctx, plan=plan, consumed=_consumed(plan))
    assert denied.value.code == "RESUME_MEMORY_SELECTION_UNSUPPORTED"
    assert ctx.resume_revision == before_revision and not ctx.active_budget_running
    assert executor.continued == [] and executor.ordinary_execute_calls == 0
    assert store.persisted_transcripts == []
