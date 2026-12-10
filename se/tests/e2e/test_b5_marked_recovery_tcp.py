"""B5 R12-E/F1/F2/F3 leased recovery: physical localhost TCP Tool dispatch."""
from contextlib import AsyncExitStack
from datetime import datetime, timedelta, timezone

import pytest

from cl.src.core.client_invocation_ledger import ClientInvocationLedger
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationAttemptRecord
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
from se.src.runtimes.agent.contracts.resume import ResumeClaimIntent, ResumeTriggerType
from se.src.runtimes.agent.recovery_activation import AgentRecoveryActivationService
from se.src.runtimes.agent.recovery_execution import AgentRecoveryExecutionService
from se.src.runtimes.agent.recovery_planning import AgentRecoveryPlanningService
from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _build_gateway_app, _client_registry, _close_generation,
    _connect_client, _server_runtime, _start_uvicorn, _stop_uvicorn,
)
from se.tests.integration.test_b5_marked_lease_takeover import (
    graph, marked_expired_resume, takeover_args,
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
    sessions, _, _ = graph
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
        recovered = await AgentRecoveryExecutionService(
            store, capability, coordinator,
        ).execute_active_tool_batch(
            prepared, plan=plan, activation=activated,
        )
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
