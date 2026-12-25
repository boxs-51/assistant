from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from se.src.runtimes.agent.runtime import AgentRuntime


class _DurableStore:
    def __init__(self) -> None:
        self.record = SimpleNamespace(
            id="result-1",
            commit_state="COMMITTED",
            execution_id="exec-1",
            invocation_id="inv-1",
            tool_call_id="call-1",
            capability_id="desktop.screenshot",
            success=True,
            output={"ok": True},
            error_code=None,
            error_message=None,
            retryable=False,
            extra_metadata={},
        )

    async def load_committed_tool_result(
        self,
        execution_id: str,
        tool_call_id: str,
    ):
        if (
            execution_id != self.record.execution_id
            or tool_call_id != self.record.tool_call_id
        ):
            return None
        return self.record


class _BlockingCanonicalizer:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.cancelled = asyncio.Event()

    async def canonicalize_committed_result(
        self,
        *,
        source_result_id: str,
    ):
        self.calls.append(source_result_id)
        self.started.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        return ()


class _FailingCanonicalizer:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def canonicalize_committed_result(
        self,
        *,
        source_result_id: str,
    ):
        self.calls.append(source_result_id)
        raise RuntimeError("simulated CAS publication failure")


def _runtime(canonicalizer):
    return AgentRuntime(
        context_builder=object(),
        inference=object(),
        tool_execution=object(),
        execution_policy=object(),
        durable_store=_DurableStore(),
        f7t_canonicalizer=canonicalizer,
    )


def _request():
    return SimpleNamespace(
        execution_id="exec-1",
        iteration=3,
        invocation_id="inv-1",
        tool_call_id="call-1",
        capability_id="desktop.screenshot",
    )


def _context():
    return SimpleNamespace(
        execution_id="exec-1",
        iteration=3,
    )


@pytest.mark.asyncio
async def test_both_committed_read_seams_schedule_same_durable_source_without_gating():
    canonicalizer = _BlockingCanonicalizer()
    runtime = _runtime(canonicalizer)

    first = await runtime._load_committed_tool_result(_request())
    assert first is not None
    assert first.success is True
    assert canonicalizer.release.is_set() is False

    second = await runtime._load_committed_tool_result_by_id(
        _context(),
        "call-1",
    )
    assert second.success is True
    assert canonicalizer.release.is_set() is False

    await asyncio.sleep(0)
    assert canonicalizer.calls == ["result-1", "result-1"]
    assert len(runtime._f7t_publication_tasks) == 2

    canonicalizer.release.set()
    await asyncio.sleep(0)
    await runtime.quiesce_f7t_publication()
    assert runtime._f7t_publication_tasks == set()


@pytest.mark.asyncio
async def test_publication_failure_is_observed_without_changing_committed_result():
    canonicalizer = _FailingCanonicalizer()
    runtime = _runtime(canonicalizer)

    result = await runtime._load_committed_tool_result(_request())
    assert result is not None
    assert result.success is True
    assert result.output == {"ok": True}

    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert canonicalizer.calls == ["result-1"]
    assert runtime._f7t_publication_tasks == set()


@pytest.mark.asyncio
async def test_quiesce_cancels_owned_publication_and_rejects_new_scheduling():
    canonicalizer = _BlockingCanonicalizer()
    runtime = _runtime(canonicalizer)

    result = await runtime._load_committed_tool_result(_request())
    assert result is not None
    await canonicalizer.started.wait()
    assert canonicalizer.calls == ["result-1"]

    await runtime.quiesce_f7t_publication()

    assert canonicalizer.cancelled.is_set()
    assert runtime._f7t_publication_tasks == set()

    repeated = await runtime._load_committed_tool_result(_request())
    assert repeated is not None
    await asyncio.sleep(0)
    assert canonicalizer.calls == ["result-1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("batch_kind", ["mixed", "committed"])
@pytest.mark.parametrize("checkpoint_outcome", ["success", "rollback", "seed_changed", "plan_changed"])
async def test_leased_resume_observes_saved_and_continued_durable_sources(batch_kind, checkpoint_outcome):
    from dataclasses import replace
    from se.src.domain.schemas.agent import AgentDefinition
    from se.src.domain.schemas.renewable_task_lease import RenewableTaskLease
    from se.src.runtimes.agent.contracts.resume import (
        ResumeInvocationActionKind, resume_plan_fingerprint,
    )
    from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
    from se.tests.architecture.test_r7_f4_claimed_resume_actions import (
        _ContinuationExecutor, _Store, _action, _consumed,
        _context as resume_context, _plan,
    )

    plan = _plan()
    if batch_kind == "committed":
        plan = replace(plan, invocation_actions=tuple(
            _action(ordinal, ResumeInvocationActionKind.REUSE_COMMITTED)
            for ordinal in range(len(plan.ordered_tool_call_ids))
        ))
        plan = replace(plan, plan_fingerprint=resume_plan_fingerprint(plan))
    context = resume_context(plan)
    context.agent = AgentDefinition(name=plan.agent_id, goal="resume", instruction="test")
    context.restore_active_budget(plan.remaining_active_budget_seconds)
    context.tool_calls_used = 3
    store = _Store(plan)
    saved = store.results[plan.ordered_tool_call_ids[0]]
    saved.id = "durable-saved"
    saved_records = [saved, None, None]
    if batch_kind == "committed":
        for action in plan.invocation_actions[1:]:
            row = SimpleNamespace(**vars(saved))
            row.id = f"durable-{action.tool_call_id}"
            row.invocation_id = action.invocation_id
            row.tool_call_id = action.tool_call_id
            row.capability_id = action.capability_id
            row.output = {"ordinal": action.ordinal}
            saved_records[action.ordinal] = row
            store.results[action.tool_call_id] = row
    store.load_leased_resume_tool_results = AsyncMock(return_value=tuple(saved_records))
    saved_ids = [row.id for row in saved_records if row is not None]
    store.require_leased_resume_dispatch_receipts = AsyncMock()
    executor = _ContinuationExecutor()

    async def continue_batch(context, actions, **kwargs):
        results = []
        for action in actions:
            result = await executor.continue_invocation(context, action)
            store.results[action.tool_call_id] = SimpleNamespace(
                **result.model_dump(exclude={"metadata"}),
                extra_metadata=result.metadata,
                id=f"durable-{action.tool_call_id}",
                commit_state="COMMITTED",
            )
            results.append(result)
        return tuple(results)

    async def load_committed(execution_id, tool_call_id, **kwargs):
        assert execution_id == context.execution_id
        return store.results.get(tool_call_id)

    store.load_committed_tool_result = AsyncMock(side_effect=load_committed)
    canonicalizer = _BlockingCanonicalizer()
    runtime = _runtime(canonicalizer)
    runtime._durable_store = store
    runtime._tool_execution = SimpleNamespace(
        continue_invocations=AsyncMock(side_effect=continue_batch),
    )
    lease = RenewableTaskLease("fixture-owner", 1, "fixture-task", "fixture-branch", 1)
    consumed = replace(_consumed(plan), renewable_lease=lease)
    fresh_lease = lease.projection_fence(context.execution_id)
    runtime._owned_resume_operations[asyncio.current_task()] = (
        context, plan, consumed, fresh_lease, "prepare",
    )
    runtime._activate_claimed_resume_context = AsyncMock()

    async def checkpoint(context, transcript, **kwargs):
        assert kwargs["fresh_lease"] == fresh_lease
        assert [item.tool_call_id for item in transcript if item.role == "tool"] == list(plan.ordered_tool_call_ids)
        await asyncio.sleep(0)
        assert not set(saved_ids).intersection(canonicalizer.calls)
        if checkpoint_outcome == "rollback":
            raise RuntimeError("synthetic checkpoint rollback")
        if checkpoint_outcome == "seed_changed":
            context.metadata["changed"] = True
        if checkpoint_outcome == "plan_changed":
            # Fault injection against the frozen plan; exercise the final recheck.
            object.__setattr__(plan, "correlation_id", "changed-plan")

    runtime._persist_execution_checkpoint = AsyncMock(side_effect=checkpoint)

    try:
        if checkpoint_outcome == "success":
            results = await runtime._prepare_claimed_resume_activation(
                context, plan=plan, consumed=consumed, fresh_lease=fresh_lease,
            )
            assert [result.tool_call_id for result in results] == list(plan.ordered_tool_call_ids)
        else:
            error = RuntimeError if checkpoint_outcome == "rollback" else LeaseAuthorityConflictError
            message = {
                "rollback": "synthetic checkpoint rollback",
                "seed_changed": "Runtime seed changed",
                "plan_changed": "Resume plan changed",
            }[checkpoint_outcome]
            with pytest.raises(error, match=message):
                await runtime._prepare_claimed_resume_activation(
                    context, plan=plan, consumed=consumed, fresh_lease=fresh_lease,
                )
        runtime._persist_execution_checkpoint.assert_awaited_once()
        load_options = {"allow_dispatch": True} if batch_kind == "mixed" else {}
        store.load_leased_resume_tool_results.assert_awaited_once_with(
            context, plan, fresh_lease, catalog=runtime.personal_agent_catalog,
            **load_options,
        )
        expected_continued = list(plan.ordered_tool_call_ids[1:]) if batch_kind == "mixed" else []
        assert [action.tool_call_id for action in executor.continued] == expected_continued
        assert executor.ordinary_execute_calls == 0
        assert context.tool_calls_used == 3
        assert not canonicalizer.release.is_set()
        await asyncio.sleep(0)
        expected = [f"durable-{call_id}" for call_id in expected_continued]
        if checkpoint_outcome == "success":
            expected.extend(saved_ids)
        assert sorted(canonicalizer.calls) == sorted(expected)
    finally:
        runtime._owned_resume_operations.pop(asyncio.current_task(), None)
        await runtime.quiesce_f7t_publication()
