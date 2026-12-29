"""Leased R7 ResumeClaim over real localhost TCP/WebSocket."""
import asyncio
from contextlib import AsyncExitStack
from datetime import timedelta, timezone
from unittest.mock import AsyncMock
import pytest
from cl.src.core.client_invocation_ledger import ClientInvocationLedger, ClientInvocationLedgerState
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.agent.recovery_planning import AgentRecoveryPlanningService, RecoveryPlanRejected
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationAttemptRecord
from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.src.runtimes.agent.resume_claim import ResumeActivationError
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
from se.src.runtimes.capability.contracts.error import CapabilityContinuationDispatchGuardError
from se.src.runtimes.capability.contracts.reconciliation import RemoteReconciliationStatus
from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _CloseBeforeResultRealtime, _ledger_record, _build_gateway_app, _client_registry, _close_generation,
    _connect_client, _server_runtime, _start_uvicorn, _stop_uvicorn,
)
from se.tests.integration.test_r7_f_resume_claim_atomicity import CAPABILITY, CLIENT, INVOCATION, K2, TOOL_CALL
from se.tests.integration.test_uar01b3_descendant_waiting import graph
from se.tests.integration.test_b5_grant_recovery_postgres import (
    bound_task, change_grant, pg_grant_graph,  # noqa: F401
)
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
from se.tests.integration.test_uar01b4_resume_committed_tools import prepare_tool_resume, save_resume_receipt


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [
    "direct", "client-restart", "post-effect-disconnect", "hard-crash-takeover",
])
async def test_leased_resume_real_tcp_dispatch_exactly_once_before_ack(
    graph, tmp_path, mode,
):
    service, store, context, spec = await prepare_tool_resume(graph, terminal=False)
    await _exercise_leased_resume(graph, tmp_path, mode, context, spec)


@pytest.mark.asyncio
@pytest.mark.parametrize("bound_task", ["leased_resume"], indirect=True)
@pytest.mark.parametrize("change", ["current", "revoke", "regrant", "hitl", "hitl-revoke", "hitl-regrant"])
async def test_leased_resume_pg_grant_at_physical_send(bound_task, tmp_path, change, monkeypatch):
    graph, context, spec, catalog = bound_task
    sessions, _, store = graph
    original = store.require_fresh_tool_dispatch
    attempts = []

    async def before_dispatch(*args, **kwargs):
        attempts.append(True)
        if change in ("revoke", "regrant"):
            await change_grant(sessions, regrant=change == "regrant")
        return await original(*args, **kwargs)

    monkeypatch.setattr(store, "require_fresh_tool_dispatch", before_dispatch)
    await _exercise_leased_resume(graph, tmp_path, "client-restart", context, spec,
        agent_catalog=catalog, denied=change not in ("current", "hitl"), change=change)
    assert attempts == ([True] if change in ("revoke", "regrant") else [True, True])


async def _exercise_leased_resume(graph, tmp_path, mode, context, spec, *, agent_catalog=None, denied=False, change=""):
    sessions, service, store = graph
    await save_resume_receipt(graph, context)
    async with sessions.begin() as session:
        session.add(CapabilityInvocationAttemptRecord(
            attempt_id="prior-disconnected-attempt",
            invocation_id=INVOCATION, attempt_number=1,
            implementation_id="conn-r7f-k1:tool.r7f", driver_kind="REMOTE_CLIENT",
            connection_id="conn-r7f-k1", state="FAILED", metadata_json={},
        ))
    calls = []
    def read(value, **kwargs):
        calls.append(value)
        return "tcp committed result"
    registry = _client_registry(read, idempotency=CapabilityIdempotency.IDEMPOTENT)
    tool = registry.tools.pop(CAPABILITY_ID)
    tool["metadata"]["name"] = CAPABILITY
    if change.startswith("hitl"):
        tool["metadata"]["base_risk"] = "HIGH"
    registry.tools[CAPABILITY] = tool
    before = await service.get_budget(context.task_id)
    async with AsyncExitStack() as cleanup:
        app, catalog, connections = _build_gateway_app(websocket_user_id=context.identity.user_id)
        server, server_task, port = await _start_uvicorn(app)
        cleanup.push_async_callback(_stop_uvicorn, server, server_task)
        ledger_path = tmp_path / "r7-client-ledger.sqlite3"
        if mode == "client-restart":
            first_generation = await _connect_client(
                port=port, registry=registry,
                ledger=ClientInvocationLedger(ledger_path),
                connection_id="conn-r7f-k1", client_id=CLIENT,
                principal_id=context.identity.user_id,
                session_id=context.session_id,
            )
            await _close_generation(first_generation, shutdown_dispatcher=True)
        client = await _connect_client(
            port=port, registry=registry,
            ledger=ClientInvocationLedger(ledger_path),
            connection_id=K2, client_id=CLIENT, principal_id=context.identity.user_id,
            session_id=context.session_id,
            **({"realtime_cls": _CloseBeforeResultRealtime}
               if mode in {"post-effect-disconnect", "hard-crash-takeover"} else {}),
        )
        cleanup.push_async_callback(_close_generation, client, shutdown_dispatcher=True)
        approvals = []
        loop = asyncio.get_running_loop()

        def approve(_request):
            if change in ("hitl-revoke", "hitl-regrant"):
                asyncio.run_coroutine_threadsafe(
                    change_grant(sessions, regrant=change == "hitl-regrant"), loop,
                ).result(timeout=10)
            approvals.append("approved")
            return True

        if change.startswith("hitl"):
            client.dispatcher.local_executor.hitl.set_approval_callback(approve)
        capability, wire = _server_runtime(
            catalog, connections, store=SqlCapabilityInvocationStore(store.uow_factory),
        )
        policy = _AllowPolicy()
        agent = runtime(service, store)
        agent.personal_agent_catalog = agent_catalog
        agent._tool_execution = AgentToolExecutionCoordinator(
            CapabilityToolExecutionAdapter(capability, policy, policy),
        )
        agent._execute_loop = AsyncMock(return_value=AgentExecutionResult(
            execution_id=context.execution_id, agent_id=context.agent_id,
            state=AgentLoopState.COMPLETED,
        ))
        supervisor = AgentExecutionSupervisor()
        cleanup.push_async_callback(supervisor.shutdown)
        async def ready(consumed):
            row = await store.load_execution(context.execution_id)
            assert row.revision == consumed.consumed_execution_revision
            assert [x["tool_call_id"] for x in row.transcript if x["role"] == "tool"] == [
                "already-committed", TOOL_CALL,
            ]
            result = await store.load_committed_tool_result(context.execution_id, TOOL_CALL)
            assert result is not None and result.commit_state == "COMMITTED"
            assert result.output == "tcp committed result"
        ack = AsyncMock(side_effect=ready)
        if denied:
            try:
                with pytest.raises(CapabilityContinuationDispatchGuardError) as error:
                    await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
            finally:
                assert approvals == (["approved"] if change.startswith("hitl") else [])
                assert calls == []
            assert error.value.code == "LEASED_RESUME_TOOL_AUTHORITY_LOST"
            ack.assert_not_awaited()
            agent._execute_loop.assert_not_awaited()
            assert await connections.realtime.multiplexer.pending_count() == 0
            assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
            after = await service.get_budget(context.task_id)
            assert after.used_tool_calls == before.used_tool_calls
            assert after.active_executions == before.active_executions
            assert after.active_parallel_agents == before.active_parallel_agents
            return
        if mode == "hard-crash-takeover":
            async def simulated_process_crash(*args, **kwargs):
                raise RuntimeError("SIMULATED_CRASH_DURING_R7_PREACK_RECOVERY")
            agent._recover_claimed_resume = simulated_process_crash
            with pytest.raises(RuntimeError, match="SIMULATED_CRASH"):
                await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
            ack.assert_not_awaited()
            assert calls == ["x"]
            crashed = await store.load_execution(context.execution_id)
            assert crashed.state == "RUNNING"
            assert crashed.owner_instance_id == spec.lease_owner_instance_id
            assert crashed.lease_expires_at is not None
            observed_expiry = crashed.lease_expires_at
            if observed_expiry.tzinfo is None:
                observed_expiry = observed_expiry.replace(tzinfo=timezone.utc)
            budget_before_takeover = await service.get_budget(context.task_id)
            with pytest.raises(
                LeaseAuthorityConflictError, match="FRESH_LEASE_FENCE_REQUIRED",
            ):
                await service.recover_task_scoped_execution(
                    context.task_id,
                    execution_id=context.execution_id,
                    observed_owner_instance_id=crashed.owner_instance_id,
                    observed_lease_generation=crashed.lease_generation,
                    observed_lease_expires_at=observed_expiry,
                    takeover_now_utc=observed_expiry + timedelta(seconds=1),
                    observed_revision=crashed.revision,
                )
            after = await store.load_execution(context.execution_id)
            assert after.state == "RUNNING"
            assert after.revision == crashed.revision
            assert after.lease_generation == crashed.lease_generation
            assert after.owner_instance_id == crashed.owner_instance_id
            assert after.current_checkpoint_id == crashed.current_checkpoint_id
            assert (await service.get_budget(context.task_id)).model_dump() == budget_before_takeover.model_dump()
            async with store.uow_factory() as uow:
                staged = await uow.agents.get_execution_checkpoint(
                    f"{context.execution_id}:checkpoint:{crashed.revision + 1}",
                )
                assert staged is None
                receipt = await uow.agents.get_task_budget_reservation(
                    context.task_id, "RELEASE_EXECUTION",
                    f"{context.execution_id}:{crashed.revision + 1}",
                )
                assert receipt is None
            ack.assert_not_awaited()
            assert calls == ["x"]
            return
        if mode == "post-effect-disconnect":
            with pytest.raises(ResumeActivationError) as rejected:
                await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
            assert rejected.value.code == "RESUME_ACTION_NOT_COMMITTED"
            ack.assert_not_awaited()
            agent._execute_loop.assert_not_awaited()
            assert calls == ["x"]
            assert _ledger_record(client.ledger, INVOCATION, client_id=CLIENT, principal_id=context.identity.user_id).state is ClientInvocationLedgerState.TERMINAL
            row = await store.load_execution(context.execution_id)
            assert row.state == "WAITING"
            assert (await service.get_budget(context.task_id)).used_tool_calls == before.used_tool_calls
            await _close_generation(client, shutdown_dispatcher=True)
            restarted = await _connect_client(
                port=port, registry=registry,
                ledger=ClientInvocationLedger(ledger_path),
                connection_id="conn-r7f-k3", client_id=CLIENT,
                principal_id=context.identity.user_id, session_id=context.session_id,
            )
            cleanup.push_async_callback(_close_generation, restarted, shutdown_dispatcher=True)
            reconciled = await capability.reconcile_remote_invocation(
                INVOCATION, restarted.connection_id, timeout=5.0,
            )
            assert reconciled.status is RemoteReconciliationStatus.TERMINAL
            assert calls == ["x"]
            recovered = await store.load_execution(context.execution_id)
            assert recovered.wait_reason == "RECOVERY"
            with pytest.raises(RecoveryPlanRejected) as blocked:
                await AgentRecoveryPlanningService(
                    store.uow_factory, capability,
                ).build_recovery_plan(
                    context.execution_id, target_connection_id=restarted.connection_id,
                )
            assert blocked.value.code == "RECOVERY_FINGERPRINT_MISSING"
            assert calls == ["x"]
            return
        result = await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
        assert result.state is AgentLoopState.COMPLETED
        assert approvals == (["approved"] if change.startswith("hitl") else [])
        ack.assert_awaited_once()
        agent._execute_loop.assert_awaited_once()
        assert calls == ["x"]
        saved = await wire.get(INVOCATION)
        assert saved.state.value == "COMPLETED"
        assert saved.remote_outcome_state.value == "TERMINAL_COMMITTED"
        assert (await service.get_budget(context.task_id)).used_tool_calls == before.used_tool_calls
