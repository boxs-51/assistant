"""B5 R12-E/F1/F2/F3 leased recovery: physical localhost TCP Tool dispatch."""
import asyncio
from contextlib import AsyncExitStack
from datetime import datetime, timedelta, timezone

import pytest

from cl.src.core.client_invocation_ledger import ClientInvocationLedger
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationAttemptRecord
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
from se.src.runtimes.agent.contracts.resume import ResumeClaimIntent, ResumeTriggerType
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.recovery_activation import AgentRecoveryActivationService
from se.src.runtimes.agent.recovery_execution import AgentRecoveryExecutionService, RecoveryExecutionError
from se.src.runtimes.agent.recovery_planning import AgentRecoveryPlanningService
from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
from se.src.runtimes.capability.contracts.reconciliation import RemoteReconciliationStatus
from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _build_gateway_app, _client_registry, _close_generation,
    _connect_client, _server_runtime, _start_uvicorn, _stop_uvicorn,
)
from se.tests.integration.test_b5_marked_lease_takeover import (
    graph, marked_expired_resume, takeover_args,
)
from se.tests.integration.test_b5_grant_recovery_postgres import (
    bound_task, change_grant, pg_grant_graph,  # noqa: F401
)
from se.tests.integration.test_r7_f_resume_claim_atomicity import (
    CAPABILITY, CLIENT, INVOCATION, K2, TOOL_CALL,
)


@pytest.mark.asyncio
async def test_b5_f3_marked_recovery_real_tcp_continuation_commits_without_double_charge(
    graph, tmp_path,
):
    service, store, context, before, expiry = await marked_expired_resume(
        graph, terminal=False,
    )
    budget_before = await service.get_budget(context.task_id)
    await service.recover_task_scoped_execution(
        context.task_id, **takeover_args(context, before, expiry),
    )
    await _continue_over_tcp(graph, context, budget_before, tmp_path)


@pytest.mark.asyncio
@pytest.mark.parametrize("bound_task", ["continuation"], indirect=True)
@pytest.mark.parametrize("change", ["current", "revoke", "regrant", "hitl", "hitl-revoke", "hitl-regrant"])
async def test_b5_pg_delegated_continuation_rechecks_grant_at_send(bound_task, tmp_path, change):
    graph, context = bound_task
    _, service, _ = graph
    budget_before = await service.get_budget(context.task_id)
    await _continue_over_tcp(graph, context, budget_before, tmp_path, change=change)


async def _continue_over_tcp(graph, context, budget_before, tmp_path, *, change=None):
    sessions, service, store = graph
    async with sessions.begin() as session:
        session.add(CapabilityInvocationAttemptRecord(
            attempt_id=f"{INVOCATION}:prior", invocation_id=INVOCATION,
            attempt_number=1, implementation_id=f"conn-r7f-k1:{CAPABILITY}",
            driver_kind="REMOTE_CLIENT", connection_id="conn-r7f-k1",
            state="FAILED", metadata_json={},
        ))
    calls = []
    def read(value, **kwargs):
        calls.append(value)
        return "B5 recovered TCP result"
    registry = _client_registry(read, idempotency=CapabilityIdempotency.IDEMPOTENT)
    tool = registry.tools.pop(CAPABILITY_ID)
    tool["metadata"]["name"] = CAPABILITY
    hitl = change is not None and change.startswith("hitl")
    if hitl:
        tool["metadata"]["base_risk"] = "HIGH"
    registry.tools[CAPABILITY] = tool
    async with AsyncExitStack() as cleanup:
        app, catalog, connections = _build_gateway_app(
            websocket_user_id=context.identity.user_id,
        )
        server, task, port = await _start_uvicorn(app)
        cleanup.push_async_callback(_stop_uvicorn, server, task)
        client = await _connect_client(
            port=port, registry=registry,
            ledger=ClientInvocationLedger(tmp_path / "b5-client-ledger.sqlite3"),
            connection_id=K2, client_id=CLIENT,
            principal_id=context.identity.user_id,
            session_id=context.session_id,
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

        if hitl:
            client.dispatcher.local_executor.hitl.set_approval_callback(approve)
        capability, wire = _server_runtime(
            catalog, connections,
            store=SqlCapabilityInvocationStore(store.uow_factory),
        )
        planner = AgentRecoveryPlanningService(store.uow_factory, capability)
        plan = await planner.build_recovery_plan(
            context.execution_id, target_connection_id=K2,
        )
        assert len(plan.invocation_actions) == 1
        assert plan.invocation_actions[0].tool_call_id == TOOL_CALL
        now = datetime.now(timezone.utc)
        claim = await store.get_or_create_resume_claim(ResumeClaimIntent(
            resume_request_id=f"b5-tcp:{context.execution_id}",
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
        activated = await AgentRecoveryActivationService(
            planner, store,
        ).activate(
            plan, claim_id=claim.claim_id,
            resume_request_id=claim.resume_request_id,
            expected_claim_revision=claim.revision,
            activation_owner_instance_id="b5-tcp-recoverer",
            activation_now_utc=now,
            activation_lease_expires_at=now + timedelta(minutes=2),
        )
        prepared = await store.prepare_recovery_plan_context(
            plan, activated, identity=context.identity, agent=context.agent,
        )
        policy = _AllowPolicy()
        coordinator = AgentToolExecutionCoordinator(
            CapabilityToolExecutionAdapter(capability, policy, policy),
        )
        executor = AgentRecoveryExecutionService(store, capability, coordinator)
        if change is not None:
            original_guard = executor._require_canonical_dispatch_authority
            guard_calls = []

            async def observe_send(*args, **kwargs):
                # Keep the actual lease check, live connection lookup and physical
                # driver. Only the time of the competing SQL commit is controlled.
                guard_calls.append(True)
                if change in ("revoke", "regrant"):
                    await change_grant(sessions, regrant=change == "regrant")
                await original_guard(*args, **kwargs)

            executor._require_canonical_dispatch_authority = observe_send
            if change not in ("current", "hitl"):
                try:
                    with pytest.raises(RecoveryExecutionError) as denied:
                        await executor.execute_active_tool_batch(prepared, plan=plan, activation=activated)
                finally:
                    assert approvals == (["approved"] if hitl else [])
                    assert calls == []
                assert denied.value.code == "RECOVERY_ACTIVE_LEASE_FENCE_LOST"
                assert guard_calls == ([True, True] if hitl else [True])
                assert await connections.realtime.multiplexer.pending_count() == 0
                assert await store.load_tool_result(context.execution_id, TOOL_CALL) is None
                assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls
                return
        recovered = await executor.execute_active_tool_batch(
            prepared, plan=plan, activation=activated,
        )
        if change is not None:
            assert guard_calls == [True, True]
            assert approvals == (["approved"] if hitl else [])
        assert [item.tool_call_id for item in recovered] == [
            "already-committed", TOOL_CALL,
        ]
        assert [item.output for item in recovered] == [
            "first saved result", "B5 recovered TCP result",
        ]
        assert calls == ["x"]
        invocation = await wire.get(INVOCATION)
        assert invocation.state.value == "COMPLETED"
        assert invocation.remote_outcome_state.value == "TERMINAL_COMMITTED"
        result = await store.load_tool_result(context.execution_id, TOOL_CALL)
        assert result is not None and result.commit_state == "COMMITTED"
        assert result.output == "B5 recovered TCP result"
        assert (await service.get_budget(context.task_id)).used_tool_calls == budget_before.used_tool_calls


@pytest.mark.asyncio
@pytest.mark.parametrize("bound_task", ["orphan"], indirect=True)
@pytest.mark.parametrize("change", ["current", "missing", "before_probe", "revoke", "regrant"])
async def test_b5_pg_orphan_uses_client_ledger_without_resending(
    bound_task, tmp_path, change, monkeypatch,
):
    (sessions, service, store), context = bound_task
    budget = await service.get_budget(context.task_id)
    async with store.uow_factory() as uow:
        row = await uow.capability_invocations.get_record(INVOCATION)
        revision, fingerprint = row.revision, row.request_fingerprint
    params = dict(execution_id=context.execution_id, invocation_id=INVOCATION,
        expected_invocation_revision=revision, expected_attempt_id=f"{INVOCATION}:crashed:2")
    assert await store.arm_marked_recovery_r6_orphan(**params)

    ledger_path = tmp_path / "prior-client.sqlite3"
    identity = dict(client_id=CLIENT, principal_id=context.identity.user_id, invocation_id=INVOCATION)
    if change != "missing":
        ledger = ClientInvocationLedger(ledger_path)
        ledger.prepare(**identity, capability_id=CAPABILITY, capability_version="1.0",
            request_fingerprint=fingerprint, idempotency=CapabilityIdempotency.IDEMPOTENT.value)
        ledger.mark_running(**identity)
        ledger.commit_terminal(**identity, terminal_type="result",
            terminal_payload={"output": "B5 prior client result"})

    calls, frames, responses = [], [], []

    def unexpected_send(value, **kwargs):
        calls.append(value)
        return "unexpected duplicate"

    registry = _client_registry(unexpected_send, idempotency=CapabilityIdempotency.IDEMPOTENT)
    registry.tools[CAPABILITY] = registry.tools.pop(CAPABILITY_ID)
    registry.tools[CAPABILITY]["metadata"]["name"] = CAPABILITY
    async with AsyncExitStack() as cleanup:
        app, catalog, connections = _build_gateway_app(websocket_user_id=context.identity.user_id)
        server, task, port = await _start_uvicorn(app)
        cleanup.push_async_callback(_stop_uvicorn, server, task)
        client = await _connect_client(
            port=port, registry=registry, ledger=ClientInvocationLedger(ledger_path),
            connection_id=K2, client_id=CLIENT, principal_id=context.identity.user_id,
            session_id=context.session_id, message_observer=lambda frame: frames.append(frame.get("type")),
        )
        cleanup.push_async_callback(_close_generation, client, shutdown_dispatcher=True)
        capability, wire = _server_runtime(
            catalog, connections, store=SqlCapabilityInvocationStore(store.uow_factory),
        )
        probe = capability.probe_remote_invocation

        async def observe_response(*args, **kwargs):
            result = await probe(*args, **kwargs)
            responses.append(result.status)
            if change in ("revoke", "regrant"):
                await change_grant(sessions, regrant=change == "regrant")
            return result

        monkeypatch.setattr(capability, "probe_remote_invocation", observe_response)
        params.update(expected_invocation_revision=revision + 1, capability_runtime=capability,
            target_connection_id=K2)
        if change == "before_probe":
            await change_grant(sessions, regrant=False)
        if change in ("before_probe", "revoke", "regrant"):
            with pytest.raises(LeaseAuthorityConflictError):
                await store.reconcile_marked_orphan_terminal(**params)
        else:
            committed = await store.reconcile_marked_orphan_terminal(**params)
            assert committed is (change == "current")
        invocation = await wire.get(INVOCATION)

    assert calls == []
    assert frames.count("capability.reconcile") == int(change != "before_probe")
    if change == "before_probe":
        assert responses == []
    elif change == "missing":
        assert responses == [RemoteReconciliationStatus.NOT_FOUND]
    else:
        assert responses == [RemoteReconciliationStatus.TERMINAL]
    result = await store.load_tool_result(context.execution_id, TOOL_CALL)
    if change == "current":
        assert result.commit_state == "COMMITTED" and result.output == "B5 prior client result"
        assert invocation.remote_outcome_state.value == "TERMINAL_COMMITTED"
    else:
        assert result is None
        assert invocation.remote_outcome_state.value == "OUTCOME_UNKNOWN"
    assert (await service.get_budget(context.task_id)).model_dump() == budget.model_dump()
