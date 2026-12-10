"""R12-E/F1/F2/F3 across physical Gateway PID loss on the SAME Task/R6 invocation."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
import threading

import psutil
import pytest

from cl.src.core.client_invocation_ledger import ClientInvocationLedger, ClientInvocationLedgerState
from se.src.domain.schemas.renewable_task_lease import RenewableTaskLease
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationAttemptRecord
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
from se.src.runtimes.capability.contracts.invocation import CapabilityInvocationState, RemoteOutcomeState
from se.src.runtimes.agent.recovery_planning import AgentRecoveryPlanningService, RecoveryPlanDeferred
from se.src.runtimes.agent.recovery_activation import AgentRecoveryActivationService
from se.src.runtimes.agent.recovery_execution import AgentRecoveryExecutionService
from se.src.runtimes.agent.contracts.resume import ResumeClaimIntent, ResumeTriggerType
from se.tests.e2e.test_b5_gateway_pid_crash import gateway_child, finish_child
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _BlockingResultRealtime, _client_registry,
    _close_generation, _connect_client, _free_tcp_port, _ledger_record,
)
from se.tests.integration.test_b5_marked_lease_takeover import (
    graph, marked_expired_resume, takeover_args,
)
from se.tests.integration.test_b5_h1a_orphan_discovery import startup_plane
from se.tests.integration.test_r12_f2_recovery_activation import _Capabilities, _plan_and_claim
from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture
from se.tests.integration.test_r7_f_resume_claim_atomicity import (
    CAPABILITY, CLIENT, INVOCATION, K2, TOOL_CALL,
)


async def live_marked_gateway_fixture(graph):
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
    return service, store, context, budget_before, database


async def crashed_marked_gateway_before_receipt(graph, tmp_path):
    service, store, context, budget_before, database = await live_marked_gateway_fixture(graph)
    ledger_path = tmp_path / "b5-pid-client.sqlite3"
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
                ledger=ClientInvocationLedger(ledger_path),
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

        return (service, store, context, budget_before, wire,
                crashed_invocation, recovered, calls, registry, ledger_path, gateway_pid)
    finally:
        release.set()
        await _close_generation(client, shutdown_dispatcher=True)
        await finish_child(gateway, gateway_pid)


@pytest.mark.asyncio
async def test_b5_gateway_pid_crash_r12e_receipt_f1_blocks_unreconciled_r6(graph, tmp_path):
    (service, store, context, budget_before, wire, crashed_invocation,
     recovered, calls, registry, ledger_path, gateway_pid) = (
        await crashed_marked_gateway_before_receipt(graph, tmp_path)
    )
    # Source-of-truth RED: this is one Task and one R6 invocation.
    # F1 must fail closed until the orphan R6 state/terminal projection
    # can be re-proven atomically from a canonical R12-E takeover receipt.
    checkpoint = await store.load_current_checkpoint(context.execution_id)
    assert checkpoint.metadata["r12_recovery_fingerprint"]
    receipt = checkpoint.metadata["r12_recovery_receipt"]
    assert receipt["observed_lease_generation"] == recovered.lease_generation - 1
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


@pytest.mark.asyncio
async def test_b5_real_gateway_pid_crash_after_terminal_full_r12e_f1_f2_f3(graph, tmp_path):
    service, store, context, budget_before, database = await live_marked_gateway_fixture(graph)
    calls = []
    def tool(value, **kwargs):
        calls.append(value)
        return "B5 terminal committed before Gateway process death"
    registry = _client_registry(tool, idempotency=CapabilityIdempotency.IDEMPOTENT)
    registry.tools[CAPABILITY] = registry.tools.pop(CAPABILITY_ID)
    registry.tools[CAPABILITY]["metadata"]["name"] = CAPABILITY
    gateway = client = None
    gateway_pid = None
    try:
        port = _free_tcp_port()
        signal = tmp_path / "post-terminal-gateway.signal"
        gateway, gateway_pid = await gateway_child(
            database, port, signal, "b5_dispatch_hold",
            owner_user_id=context.identity.user_id,
        )
        client = await _connect_client(
            port=port, registry=registry,
            ledger=ClientInvocationLedger(tmp_path / "b5-terminal-client-ledger.sqlite3"),
            connection_id=K2, client_id=CLIENT,
            principal_id=context.identity.user_id, session_id=context.session_id,
        )
        signal.touch()
        wire = SqlCapabilityInvocationStore(store.uow_factory)
        current = None
        deadline = asyncio.get_running_loop().time() + 15
        while asyncio.get_running_loop().time() < deadline:
            current = await wire.get(INVOCATION)
            if (current is not None
                and current.state is CapabilityInvocationState.COMPLETED
                and current.remote_outcome_state is RemoteOutcomeState.TERMINAL_COMMITTED):
                break
            await asyncio.sleep(0.05)
        assert current is not None and current.state is CapabilityInvocationState.COMPLETED
        assert current.remote_outcome_state is RemoteOutcomeState.TERMINAL_COMMITTED
        assert current.output == "B5 terminal committed before Gateway process death"
        assert calls == ["x"]
        assert gateway.returncode is None

        # This Result is projected while the ORIGINAL renewable Task runner
        # still holds fresh authority, before any lease expiration.
        active = await store.load_execution(context.execution_id)
        assert active.state == "RUNNING"
        lease = RenewableTaskLease(**active.context_state["_uar_fresh_lease"])
        async with store.uow_factory() as uow:
            call = await uow.agents.get_tool_call(context.execution_id, TOOL_CALL)
            assert call is not None and call.invocation_id == INVOCATION
            identity = dict(
                execution_id=call.execution_id, iteration_id=call.iteration_id,
                invocation_id=call.invocation_id, tool_call_id=call.tool_call_id,
                capability_id=call.capability_id,
            )
        await store.save_tool_result({
            **identity, "success": True,
            "output": "B5 terminal committed before Gateway process death",
            "commit_state": "COMMITTED", "extra_metadata": {},
        }, fresh_lease=lease.projection_fence(context.execution_id))
        projected = await store.load_tool_result(context.execution_id, TOOL_CALL)
        assert projected is not None and projected.commit_state == "COMMITTED"

        target = psutil.Process(gateway_pid)
        assert "se.tests.e2e._b5_gateway_crash_worker" in " ".join(target.cmdline())
        target.kill()
        await asyncio.to_thread(target.wait, 8)
        await asyncio.wait_for(gateway.wait(), timeout=10)
        assert gateway.returncode != 0
        await _close_generation(client, shutdown_dispatcher=True)
        client = None
        assert (await wire.get(INVOCATION)).state is CapabilityInvocationState.COMPLETED
        expiry = await _expire_renewable_fixture(store, context.execution_id)
        stale = await store.load_execution(context.execution_id)
        revision = await service.recover_task_scoped_execution(
            context.task_id, **takeover_args(context, stale, expiry),
        )
        waiting = await store.load_execution(context.execution_id)
        assert revision == stale.revision + 1
        assert waiting.state == "WAITING" and waiting.wait_reason == "RECOVERY"
        assert waiting.context_state["_uar_recovery_source"]["source_lease"]
        assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
        planner = AgentRecoveryPlanningService(store.uow_factory, _Capabilities())
        plan = await planner.build_recovery_plan(context.execution_id)
        assert plan.expected_execution_revision == waiting.revision
        assert plan.ordered_tool_call_ids == ("already-committed", TOOL_CALL)
        # Both ToolResults are already canonically COMMITTED. F1 freezes
        # them into the safe point, with no pending dispatch actions.
        assert plan.invocation_actions == ()
        now = datetime.now(timezone.utc)
        claim = await store.get_or_create_resume_claim(ResumeClaimIntent(
            resume_request_id="b5-post-terminal-gateway-kill",
            execution_id=plan.execution_id,
            checkpoint_id=plan.checkpoint_id,
            expected_execution_revision=plan.expected_execution_revision,
            plan_fingerprint=plan.plan_fingerprint,
            user_id=plan.resolved_recovery_principal,
            client_id=plan.target_client_id,
            connection_id=plan.target_connection_id,
            wait_reason="RECOVERY",
            trigger_type=ResumeTriggerType.SERVER_RECOVERY,
            claim_expires_at=now + timedelta(minutes=5),
        ))
        activated = await AgentRecoveryActivationService(planner, store).activate(
            plan, claim_id=claim.claim_id, resume_request_id=claim.resume_request_id,
            expected_claim_revision=claim.revision,
            activation_owner_instance_id="b5-post-terminal-killed-gateway",
            activation_now_utc=now,
            activation_lease_expires_at=now + timedelta(minutes=2),
        )
        prepared = await store.prepare_recovery_plan_context(
            plan, activated, identity=context.identity, agent=context.agent,
        )
        no_second_tool = AsyncMock()
        output = await AgentRecoveryExecutionService(
            store, _Capabilities(), no_second_tool,
        ).execute_active_tool_batch(
            prepared, plan=plan, activation=activated,
        )
        assert [x.tool_call_id for x in output] == [
            "already-committed", TOOL_CALL,
        ]
        assert [x.output for x in output] == [
            "first saved result",
            "B5 terminal committed before Gateway process death",
        ]
        no_second_tool.continue_invocations.assert_not_awaited()
        assert calls == ["x"]
        assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
        live = await store.load_execution(context.execution_id)
        assert live.state == "RUNNING" and live.owner_instance_id == activated.activation_owner_instance_id
        assert live.lease_generation == stale.lease_generation + 2
        print("B5_GATEWAY_POST_TERMINAL_FULL_CHAIN_PASS", gateway_pid, live.lease_generation, flush=True)
    finally:
        await _close_generation(client, shutdown_dispatcher=True)
        await finish_child(gateway, gateway_pid)


@pytest.mark.asyncio
async def test_b5_gateway_pid_preterminal_orphan_receipt_reconciles_and_runs_f1_f2_f3(
    graph, tmp_path,
):
    (service, store, context, budget_before, wire, crashed_invocation,
     recovered, calls, registry, ledger_path, killed_pid) = (
        await crashed_marked_gateway_before_receipt(graph, tmp_path)
    )
    attempts = await wire.list_attempts(INVOCATION)
    assert attempts[-1].state is CapabilityInvocationState.RUNNING
    source_rev = crashed_invocation.revision
    assert await store.arm_marked_recovery_r6_orphan(
        execution_id=context.execution_id,
        invocation_id=INVOCATION,
        expected_invocation_revision=source_rev,
        expected_attempt_id=attempts[-1].attempt_id,
    )
    parked = await wire.get(INVOCATION)
    assert parked.state is CapabilityInvocationState.WAITING
    assert parked.remote_outcome_state is RemoteOutcomeState.OUTCOME_UNKNOWN
    with pytest.raises(RecoveryPlanDeferred) as blocked:
        await AgentRecoveryPlanningService(
            store.uow_factory, _Capabilities(),
        ).build_recovery_plan(context.execution_id)
    assert blocked.value.code == "RECOVERY_RECONCILIATION_REQUIRED"
    second = second_client = None
    second_pid = None
    try:
        port = _free_tcp_port()
        trigger = tmp_path / "orphan-reconcile-new-gateway.signal"
        second, second_pid = await gateway_child(
            graph[0].kw["bind"].url.database,
            port, trigger, "b5_orphan_reconcile",
            owner_user_id=context.identity.user_id,
        )
        assert second_pid != killed_pid
        second_client = await _connect_client(
            port=port, registry=registry, ledger=ClientInvocationLedger(ledger_path),
            connection_id=K2, client_id=CLIENT,
            principal_id=context.identity.user_id, session_id=context.session_id,
        )
        trigger.touch()
        text_output, _ = await asyncio.wait_for(second.communicate(), timeout=18)
        assert second.returncode == 0, text_output.decode(errors="replace")[-4500:]
        assert "B5_ORPHAN_CLIENT_VERIFIED_TERMINAL_COMMITTED" in text_output.decode(errors="replace")
    finally:
        await _close_generation(second_client, shutdown_dispatcher=True)
        await finish_child(second, second_pid)

    terminal = await wire.get(INVOCATION)
    assert terminal.state is CapabilityInvocationState.COMPLETED
    assert terminal.remote_outcome_state is RemoteOutcomeState.TERMINAL_COMMITTED
    assert terminal.output == "B5 PID crash durable effect"
    result = await store.load_tool_result(context.execution_id, TOOL_CALL)
    assert result is not None and result.commit_state == "COMMITTED"
    assert result.output == "B5 PID crash durable effect"
    now = datetime.now(timezone.utc)
    planner, plan, claim = await _plan_and_claim(
        store.uow_factory, store, execution_id=context.execution_id,
        now_utc=now, request_id="b5-gateway-orphan-full-chain",
    )
    assert len(plan.invocation_actions) == 1
    assert plan.invocation_actions[0].action.value == "REUSE_COMMITTED"
    activated = await AgentRecoveryActivationService(planner, store).activate(
        plan, claim_id=claim.claim_id, resume_request_id=claim.resume_request_id,
        expected_claim_revision=claim.revision,
        activation_owner_instance_id="b5-orphan-new-runner",
        activation_now_utc=now,
        activation_lease_expires_at=now + timedelta(minutes=2),
    )
    prepared = await store.prepare_recovery_plan_context(
        plan, activated, identity=context.identity, agent=context.agent,
    )
    tools = AsyncMock()
    replayed = await AgentRecoveryExecutionService(
        store, _Capabilities(), tools,
    ).execute_active_tool_batch(
        prepared, plan=plan, activation=activated,
    )
    assert [x.tool_call_id for x in replayed] == [
        "already-committed", TOOL_CALL,
    ]
    assert [x.output for x in replayed] == [
        "first saved result", "B5 PID crash durable effect",
    ]
    tools.continue_invocations.assert_not_awaited()
    assert calls == ["x"]
    assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
    print("B5_ORPHAN_PRETERMINAL_FULL_CHAIN_PASS", killed_pid, second_pid, flush=True)


@pytest.mark.asyncio
async def test_b5_gateway_pid_client_register_auto_reconciles_orphan(graph, tmp_path):
    (service, store, context, budget_before, wire, crashed_invocation,
     recovered, calls, registry, ledger_path, killed_pid) = (
        await crashed_marked_gateway_before_receipt(graph, tmp_path)
    )
    # The already-running H1-A startup path discovers and arms this orphan
    # without the test calling an internal R6 CAS helper.
    plane = startup_plane(store, service)
    try:
        await plane.start()
        assert plane.last_orphan_report is not None
        assert plane.last_orphan_report.armed == 1
        assert plane.last_orphan_report.deferred == 0
    finally:
        await plane.quiesce()
    assert (await wire.get(INVOCATION)).remote_outcome_state is RemoteOutcomeState.OUTCOME_UNKNOWN
    second = client = None
    second_pid = None
    try:
        port = _free_tcp_port()
        trigger = tmp_path / "client-ready-orphan.signal"
        second, second_pid = await gateway_child(
            graph[0].kw["bind"].url.database,
            port, trigger, "b5_orphan_auto",
            owner_user_id=context.identity.user_id,
        )
        client = await _connect_client(
            port=port, registry=registry, ledger=ClientInvocationLedger(ledger_path),
            connection_id=K2, client_id=CLIENT,
            principal_id=context.identity.user_id, session_id=context.session_id,
        )
        trigger.touch()
        try:
            output, _ = await asyncio.wait_for(second.communicate(), timeout=26)
        except asyncio.TimeoutError:
            await finish_child(second, second_pid)
            output, _ = await asyncio.wait_for(second.communicate(), timeout=8)
            raise AssertionError("Auto client ready Gateway diagnostics: " +
                                 output.decode(errors="replace")[-6000:])
        assert second.returncode == 0, output.decode(errors="replace")[-15500:]
        assert "B5_CLIENT_REGISTER_AUTO_TERMINAL_COMMITTED" in output.decode(errors="replace")
    finally:
        await _close_generation(client, shutdown_dispatcher=True)
        await finish_child(second, second_pid)
    invocation = await wire.get(INVOCATION)
    assert invocation.state is CapabilityInvocationState.COMPLETED
    assert invocation.remote_outcome_state is RemoteOutcomeState.TERMINAL_COMMITTED
    result = await store.load_tool_result(context.execution_id, TOOL_CALL)
    assert result is not None and result.commit_state == "COMMITTED"
    assert result.output == "B5 PID crash durable effect"
    plan = await AgentRecoveryPlanningService(
        store.uow_factory, _Capabilities(),
    ).build_recovery_plan(context.execution_id)
    assert len(plan.invocation_actions) == 1
    assert plan.invocation_actions[0].action.value == "REUSE_COMMITTED"
    assert calls == ["x"]
    assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
    now = datetime.now(timezone.utc)
    planner, prepared_plan, claim = await _plan_and_claim(
        store.uow_factory, store, execution_id=context.execution_id,
        now_utc=now, request_id="b5-client-ready-auto-resume",
    )
    activated = await AgentRecoveryActivationService(planner, store).activate(
        prepared_plan, claim_id=claim.claim_id,
        resume_request_id=claim.resume_request_id,
        expected_claim_revision=claim.revision,
        activation_owner_instance_id="b5-client-ready-auto-runner",
        activation_now_utc=now,
        activation_lease_expires_at=now + timedelta(minutes=2),
    )
    prepared = await store.prepare_recovery_plan_context(
        prepared_plan, activated, identity=context.identity, agent=context.agent,
    )
    drivers = AsyncMock()
    replay = await AgentRecoveryExecutionService(
        store, _Capabilities(), drivers,
    ).execute_active_tool_batch(
        prepared, plan=prepared_plan, activation=activated,
    )
    assert [item.tool_call_id for item in replay] == [
        "already-committed", TOOL_CALL,
    ]
    assert [item.output for item in replay] == [
        "first saved result", "B5 PID crash durable effect",
    ]
    drivers.continue_invocations.assert_not_awaited()
    assert calls == ["x"]
    assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
    print("B5_AUTO_STARTUP_CLIENT_READY_FULL_CHAIN", killed_pid, second_pid, flush=True)


@pytest.mark.asyncio
async def test_b5_client_ready_missing_terminal_fails_closed_without_tool_reexecution(
    graph, tmp_path,
):
    (service, store, context, budget_before, wire, crashed_invocation,
     recovered, calls, registry, ledger_path, killed_pid) = (
        await crashed_marked_gateway_before_receipt(graph, tmp_path)
    )
    # Registration after H1-A auto admission is allowed, but an installation
    # whose replacement ledger lacks terminal proof cannot authorize a result.
    plane = startup_plane(store, service)
    try:
        await plane.start()
        assert plane.last_orphan_report.armed == 1
    finally:
        await plane.quiesce()
    client = process = None
    pid = None
    received = threading.Event()
    try:
        port = _free_tcp_port()
        trigger = tmp_path / "b5-notfound.signal"
        process, pid = await gateway_child(
            graph[0].kw["bind"].url.database,
            port, trigger, "b5_orphan_auto_notfound",
            owner_user_id=context.identity.user_id,
        )
        client = await _connect_client(
            port=port, registry=registry,
            ledger=ClientInvocationLedger(tmp_path / "empty-new-ledger.sqlite3"),
            connection_id=K2, client_id=CLIENT,
            principal_id=context.identity.user_id, session_id=context.session_id,
            message_observer=lambda envelope: (
                received.set() if envelope.get("type") == "capability.reconcile" else None
            ),
        )
        trigger.touch()
        assert await asyncio.to_thread(received.wait, 10), "Missing R6 read-only reconciliation probe"
        output, _ = await asyncio.wait_for(process.communicate(), timeout=18)
        assert process.returncode == 0, output.decode(errors="replace")[-2500:]
        assert "B5_CLIENT_LEDGER_NOT_FOUND_F1_HOLD" in output.decode(errors="replace")
    finally:
        await _close_generation(client, shutdown_dispatcher=True)
        await finish_child(process, pid)
    after = await wire.get(INVOCATION)
    assert after.state is CapabilityInvocationState.WAITING
    assert after.remote_outcome_state is RemoteOutcomeState.OUTCOME_UNKNOWN
    assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
    with pytest.raises(RecoveryPlanDeferred) as held:
        await AgentRecoveryPlanningService(
            store.uow_factory, _Capabilities(),
        ).build_recovery_plan(context.execution_id)
    assert held.value.code == "RECOVERY_RECONCILIATION_REQUIRED"
    assert calls == ["x"]
    assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
