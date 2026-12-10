"""Leased R7 ResumeClaim over real localhost TCP/WebSocket."""
from contextlib import AsyncExitStack
from unittest.mock import AsyncMock
import pytest
from cl.src.core.client_invocation_ledger import ClientInvocationLedger
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationAttemptRecord
from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _build_gateway_app, _client_registry, _close_generation,
    _connect_client, _server_runtime, _start_uvicorn, _stop_uvicorn,
)
from se.tests.integration.test_r7_f_resume_claim_atomicity import CAPABILITY, CLIENT, INVOCATION, K2, TOOL_CALL
from se.tests.integration.test_uar01b3_descendant_waiting import graph
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
from se.tests.integration.test_uar01b4_resume_committed_tools import prepare_tool_resume, save_resume_receipt


@pytest.mark.asyncio
async def test_leased_resume_real_tcp_dispatch_exactly_once_before_ack(graph, tmp_path):
    service, store, context, spec = await prepare_tool_resume(graph, terminal=False)
    await save_resume_receipt(graph, context)
    sessions, _, _ = graph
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
    registry.tools[CAPABILITY] = tool
    before = await service.get_budget(context.task_id)
    async with AsyncExitStack() as cleanup:
        app, catalog, connections = _build_gateway_app(websocket_user_id=context.identity.user_id)
        server, server_task, port = await _start_uvicorn(app)
        cleanup.push_async_callback(_stop_uvicorn, server, server_task)
        client = await _connect_client(
            port=port, registry=registry,
            ledger=ClientInvocationLedger(tmp_path / "r7-client-ledger.sqlite3"),
            connection_id=K2, client_id=CLIENT, principal_id=context.identity.user_id,
            session_id=context.session_id,
        )
        cleanup.push_async_callback(_close_generation, client, shutdown_dispatcher=True)
        capability, wire = _server_runtime(
            catalog, connections, store=SqlCapabilityInvocationStore(store.uow_factory),
        )
        policy = _AllowPolicy()
        agent = runtime(service, store)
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
        result = await agent.run_owned_task_resume(supervisor, context, spec, on_ready=ack)
        assert result.state is AgentLoopState.COMPLETED
        ack.assert_awaited_once()
        agent._execute_loop.assert_awaited_once()
        assert calls == ["x"]
        saved = await wire.get(INVOCATION)
        assert saved.state.value == "COMPLETED"
        assert saved.remote_outcome_state.value == "TERMINAL_COMMITTED"
        assert (await service.get_budget(context.task_id)).used_tool_calls == before.used_tool_calls
