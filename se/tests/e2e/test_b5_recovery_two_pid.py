"""Actual process-death and new-PID R12 recovery of a marked Task (isolated SQLite)."""
import asyncio
import copyreg
from types import MappingProxyType
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pickle
import sys

import pytest

# Pydantic Agent definitions contain immutable mappingproxy fields.
# The worker sees only a serialized local fixture; authorization is re-proven from SQL.
def _serialize_mapping_proxy(value):
    return dict, (dict(value),)


copyreg.pickle(MappingProxyType, _serialize_mapping_proxy)

from se.src.runtimes.agent.recovery_activation import AgentRecoveryActivationService
from se.src.runtimes.agent.recovery_planning import AgentRecoveryPlanningService
from se.tests.integration.test_b5_marked_lease_takeover import (
    activate_marked_recovery, graph, takeover_args,
)
from se.tests.integration.test_r12_f2_recovery_activation import _Capabilities, _plan_and_claim
from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture


async def run_worker(database, payload, mode):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "se.tests.e2e._b5_recovery_worker",
        str(database), str(payload), mode,
        cwd=str(Path(__file__).resolve().parents[3]),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    output = []
    try:
        for _ in range(100):
            line = await asyncio.wait_for(proc.stdout.readline(), timeout=20)
            if not line:
                raise AssertionError("B5 worker exited before ready: " + repr(output[-80:]))
            value = line.decode(errors="replace").strip()
            output.append(value)
            if "B5_WORKER_READY" in value:
                return proc
        raise AssertionError("B5 worker did not prove F3 readiness: " + repr(output[-80:]))
    except BaseException:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise


@pytest.mark.asyncio
async def test_b5_real_two_pid_worker_death_then_fresh_r12_recovery(graph, tmp_path):
    sessions, _, _ = graph
    database = sessions.kw["bind"].url.database
    service, store, context, before, plan_a, claim_a, activation_a = (
        await activate_marked_recovery(graph)
    )
    budget_before = await service.get_budget(context.task_id)
    payload_a = tmp_path / "first_worker.pickle"
    with payload_a.open("wb") as stream:
        pickle.dump((plan_a, activation_a, context.identity, context.agent), stream)
    first = await run_worker(database, payload_a, "hold")
    original_pid = first.pid
    try:
        assert first.returncode is None
    finally:
        first.kill()
        await asyncio.wait_for(first.wait(), timeout=10)
    assert first.returncode != 0
    crashed = await store.load_execution(context.execution_id)
    assert crashed.state == "RUNNING"
    assert crashed.owner_instance_id == activation_a.activation_owner_instance_id
    expiry = await _expire_renewable_fixture(store, context.execution_id)
    frozen = await store.load_execution(context.execution_id)
    revision = await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, frozen, expiry),
    )
    recovered = await store.load_execution(context.execution_id)
    assert revision == frozen.revision + 1
    assert recovered.state == "WAITING" and recovered.wait_reason == "RECOVERY"
    assert recovered.owner_instance_id is None
    now = datetime.now(timezone.utc)
    planner, plan_b, claim_b = await _plan_and_claim(
        store.uow_factory, store,
        execution_id=context.execution_id,
        now_utc=now,
        request_id=f"b5-second-worker:{context.execution_id}",
    )
    activation_b = await AgentRecoveryActivationService(planner, store).activate(
        plan_b,
        claim_id=claim_b.claim_id,
        resume_request_id=claim_b.resume_request_id,
        expected_claim_revision=claim_b.revision,
        activation_owner_instance_id="b5-fresh-second-pid",
        activation_now_utc=now,
        activation_lease_expires_at=now + timedelta(minutes=2),
    )
    assert activation_b.lease_generation == activation_a.lease_generation + 2
    payload_b = tmp_path / "restarted_worker.pickle"
    with payload_b.open("wb") as stream:
        pickle.dump((plan_b, activation_b, context.identity, context.agent), stream)
    second = await run_worker(database, payload_b, "finish")
    restarted_pid = second.pid
    try:
        await asyncio.wait_for(second.wait(), timeout=12)
        assert second.returncode == 0
    finally:
        if second.returncode is None:
            second.kill()
            await second.wait()
    assert original_pid != restarted_pid
    print(
        "B5_TWO_PID_EVIDENCE",
        "killed_worker_pid=", original_pid,
        "restarted_worker_pid=", restarted_pid,
        "recovery_generation=", activation_b.lease_generation,
        flush=True,
    )
    final = await store.load_execution(context.execution_id)
    assert final.state == "RUNNING"
    assert final.owner_instance_id == activation_b.activation_owner_instance_id
    assert final.context_state["_uar_fresh_lease"]["lease_generation"] == activation_b.lease_generation
    assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
