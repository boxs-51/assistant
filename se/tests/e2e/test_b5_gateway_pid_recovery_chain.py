"""R12-E/F1/F2/F3 across physical Gateway PID loss on the SAME Task/R6 invocation."""
import asyncio
import threading

import psutil
import pytest

from cl.src.core.client_invocation_ledger import ClientInvocationLedger, ClientInvocationLedgerState
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationAttemptRecord
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
from se.src.runtimes.capability.contracts.invocation import CapabilityInvocationState, RemoteOutcomeState
from se.src.runtimes.agent.recovery_planning import AgentRecoveryPlanningService, RecoveryPlanDeferred
from se.tests.e2e.test_b5_gateway_pid_crash import gateway_child, finish_child
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _BlockingResultRealtime, _client_registry,
    _close_generation, _connect_client, _free_tcp_port, _ledger_record,
)
from se.tests.integration.test_b5_marked_lease_takeover import (
    graph, marked_expired_resume, takeover_args,
)
from se.tests.integration.test_r12_f2_recovery_activation import _Capabilities
from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture
from se.tests.integration.test_r7_f_resume_claim_atomicity import (
    CAPABILITY, CLIENT, INVOCATION, K2, TOOL_CALL,
)


@pytest.mark.asyncio
async def test_b5_gateway_pid_crash_r12e_receipt_f1_blocks_unreconciled_r6(graph, tmp_path):
    service, store, context, original, _ = await marked_expired_resume(
        graph, terminal=False, expire=False,
    )
    assert original.state == "RUNNING"
    budget_before = await service.get_budget(context.task_id)
    sessions, _, _ = graph
    database = sessions.kw["bind"].url.database
    async with sessions.begin() as session:
        session.add(CapabilityInvocationAttemptRecord(
            attempt_id=f"{INVOCATION}:old", invocation_id=INVOCATION,
            attempt_number=1, implementation_id=f"conn-r7f-k1:{CAPABILITY}",
            driver_kind="REMOTE_CLIENT", connection_id="conn-r7f-k1",
            state="FAILED", metadata_json={},
        ))
    calls = []
    def tool(value, **kwargs):
        calls.append(value)
        return "B5 PID crash durable effect"
    registry = _client_registry(tool, idempotency=CapabilityIdempotency.IDEMPOTENT)
    registry.tools[CAPABILITY] = registry.tools.pop(CAPABILITY_ID)
    registry.tools[CAPABILITY]["metadata"]["name"] = CAPABILITY
    ready, release = threading.Event(), threading.Event()
    gateway = client = None
    gateway_pid = None
    try:
        port = _free_tcp_port()
        signal = tmp_path / "b5-marked-dispatch.signal"
        gateway, gateway_pid = await gateway_child(
            database, port, signal, "b5_dispatch",
            owner_user_id=context.identity.user_id,
        )
        try:
            client = await _connect_client(
                port=port, registry=registry,
                ledger=ClientInvocationLedger(tmp_path / "b5-pid-client.sqlite3"),
                connection_id=K2, client_id=CLIENT,
                principal_id=context.identity.user_id, session_id=context.session_id,
                realtime_cls=_BlockingResultRealtime,
                realtime_kwargs={"result_ready_event": ready, "allow_send_event": release},
            )
        except Exception:
            if gateway_pid is not None and psutil.pid_exists(gateway_pid):
                target = psutil.Process(gateway_pid)
                if "se.tests.e2e._b5_gateway_crash_worker" in " ".join(target.cmdline()):
                    target.kill()
            output, _ = await asyncio.wait_for(gateway.communicate(), timeout=8)
            raise AssertionError("B5 Gateway subprocess bootstrap: " +
                                 output.decode(errors="replace")[-5000:])
        signal.touch()
        assert await asyncio.to_thread(ready.wait, 15)
        ledger = _ledger_record(
            client.ledger, INVOCATION, client_id=CLIENT, principal_id=context.identity.user_id,
        )
        assert ledger is not None and ledger.state is ClientInvocationLedgerState.TERMINAL
        assert calls == ["x"]
        actual = psutil.Process(gateway_pid)
        assert "se.tests.e2e._b5_gateway_crash_worker" in " ".join(actual.cmdline())
        actual.kill()
        await asyncio.to_thread(actual.wait, 9)
        await asyncio.wait_for(gateway.wait(), timeout=10)
        assert gateway.returncode != 0
        release.set()
        await _close_generation(client, shutdown_dispatcher=True)
        client = None
        wire = SqlCapabilityInvocationStore(store.uow_factory)
        crashed_invocation = await wire.get(INVOCATION)
        assert crashed_invocation.state is CapabilityInvocationState.RUNNING
        assert crashed_invocation.remote_outcome_state is RemoteOutcomeState.IN_FLIGHT
        assert crashed_invocation.execution_id == context.execution_id
        assert crashed_invocation.tool_call_id == TOOL_CALL
        assert crashed_invocation.capability_id == CAPABILITY
        assert (await store.load_execution(context.execution_id)).state == "RUNNING"

        expiry = await _expire_renewable_fixture(store, context.execution_id)
        stale = await store.load_execution(context.execution_id)
        revision = await service.recover_task_scoped_execution(
            context.task_id, **takeover_args(context, stale, expiry),
        )
        recovered = await store.load_execution(context.execution_id)
        assert revision == stale.revision + 1
        assert recovered.state == "WAITING" and recovered.wait_reason == "RECOVERY"
        assert recovered.context_state["_uar_recovery_source"]["source_lease"]
        assert (await service.get_budget(context.task_id)).active_executions == (
            budget_before.active_executions - 1
        )

        # Source-of-truth RED: this is one Task and one R6 invocation.
        # F1 must fail closed until the orphan R6 state/terminal projection
        # can be re-proven atomically from a canonical R12-E takeover receipt.
        checkpoint = await store.load_current_checkpoint(context.execution_id)
        assert checkpoint.metadata["r12_recovery_fingerprint"]
        receipt = checkpoint.metadata["r12_recovery_receipt"]
        assert receipt["observed_lease_generation"] == stale.lease_generation
        assert recovered.context_state["_uar_recovery_source"]["source_lease"]
        budget_after_takeover = await service.get_budget(context.task_id)
        assert budget_after_takeover.used_tool_calls == budget_before.used_tool_calls
        planner = AgentRecoveryPlanningService(store.uow_factory, _Capabilities())
        with pytest.raises(RecoveryPlanDeferred) as blocked:
            await planner.build_recovery_plan(context.execution_id)
        assert blocked.value.code == "RECOVERY_RECONCILIATION_REQUIRED"
        assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
        assert (await wire.get(INVOCATION)).state is CapabilityInvocationState.RUNNING
        assert (await store.load_execution(context.execution_id)).revision == recovered.revision
        assert (await service.get_budget(context.task_id)).model_dump() == budget_after_takeover.model_dump()
        assert calls == ["x"]
        print("B5_UNIFIED_GATEWAY_CRASH_F1_HOLD", gateway_pid, blocked.value.code, flush=True)
    finally:
        release.set()
        await _close_generation(client, shutdown_dispatcher=True)
        await finish_child(gateway, gateway_pid)
