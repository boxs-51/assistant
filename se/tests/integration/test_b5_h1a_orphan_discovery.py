"""RED-first: H1-A startup sweep reuses R12-E for valid B5 marked Task, not FAILED."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from se.src.runtimes.agent.recovery_control_plane import H1ARecoveryControlPlane
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.runtimes.agent.stale_lease_scanner import (
    StaleLeaseScanCoordinator, StaleLeaseScanPolicy,
)
from se.tests.integration.test_b5_marked_lease_takeover import (
    graph, marked_expired_resume,
)


def startup_plane(store, budget):
    return H1ARecoveryControlPlane(
        StaleLeaseScanCoordinator(store, policy=StaleLeaseScanPolicy(
            page_size=3, max_pages=2, max_rows=6, max_duration_seconds=7.0,
        )),
        store, budget, sweep_interval_seconds=60.0,
    )


@pytest.mark.asyncio
async def test_b5_h1a_startup_sweep_promotes_expired_marked_task_to_r12e_waiting(graph):
    service, store, context, original, expiry = await marked_expired_resume(graph, terminal=False)
    budget = await service.get_budget(context.task_id)
    plane = startup_plane(store, service)
    try:
        report = await plane.start()
        recovered = await store.load_execution(context.execution_id)
        checkpoint = await store.load_current_checkpoint(context.execution_id)
        assert report.waiting == 1 and report.failed == 0 and report.deferred == 0
        assert recovered.state == "WAITING" and recovered.wait_reason == "RECOVERY"
        assert recovered.revision == original.revision + 1
        assert recovered.lease_generation == original.lease_generation + 1
        assert checkpoint.metadata["r12_recovery_receipt"]["marked_source_lease"] == original.context_state["_uar_fresh_lease"]
        assert (await service.get_budget(context.task_id)).active_executions == budget.active_executions - 1
        again = await plane.sweep_once()
        assert again.observed == 0
    finally:
        await plane.quiesce()


@pytest.mark.asyncio
async def test_b5_h1a_two_startup_sweeps_only_one_r12e_receipt(graph):
    service, store, context, before, expiry = await marked_expired_resume(graph, terminal=False)
    budget = await service.get_budget(context.task_id)
    planes = (startup_plane(store, service), startup_plane(store, service))
    try:
        reports = await asyncio.gather(
            planes[0].sweep_once(), planes[1].sweep_once(),
        )
        after = await store.load_execution(context.execution_id)
        checkpoint = await store.load_current_checkpoint(context.execution_id)
        assert after.state == "WAITING" and after.wait_reason == "RECOVERY"
        assert after.revision == before.revision + 1
        assert checkpoint.metadata["r12_recovery_receipt"]["source_revision"] == before.revision
        assert sum(report.waiting for report in reports) == 1
        assert all(report.failed == 0 for report in reports)
        assert (await service.get_budget(context.task_id)).active_executions == budget.active_executions - 1
    finally:
        for plane in planes:
            await plane.quiesce()


@pytest.mark.asyncio
async def test_b5_h1a_failed_r12e_cas_leaves_renewed_task_running(graph, monkeypatch):
    service, store, context, original, expiry = await marked_expired_resume(graph, terminal=False)
    budget = await service.get_budget(context.task_id)
    async def lost_cas(self, *args, **kwargs):
        return None
    monkeypatch.setattr(
        AgentRepository, "compare_and_set_recovery_waiting_execution", lost_cas,
    )
    plane = startup_plane(store, service)
    try:
        report = await plane.sweep_once()
        after = await store.load_execution(context.execution_id)
        assert (report.waiting, report.failed, report.deferred) == (0, 0, 1)
        assert after.state == "RUNNING" and after.revision == original.revision
        assert after.context_state == original.context_state
        assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()
    finally:
        await plane.quiesce()
