"""Owned delegation across an actual Desktop WebSocket and durable client ledger."""
import asyncio
from contextlib import AsyncExitStack

import pytest
from cl.src.core.client_invocation_ledger import ClientInvocationLedger
from se.src.domain.schemas.agent import AgentDefinition
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
from se.src.runtimes.agent.contracts import AgentLoopState, PolicyDecision
from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceToolCall, InferenceToolDefinition
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
from se.src.runtimes.capability.contracts.definition import (
    CapabilityDefinition, CapabilityExecutionMode, CapabilityIdempotency, CapabilityKind,
)
from se.src.runtimes.capability.drivers.agent_driver import AgentCapabilityDriver
from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy, _ContextBuilder, _CountingInference
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, CLIENT_ID, _CloseBeforeErrorRealtime, _CloseBeforeResultRealtime, _build_gateway_app, _client_registry, _close_generation,
    _connect_client, _server_runtime, _start_uvicorn, _stop_uvicorn,
)
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, runtime
from se.tests.integration.test_uar01b3_root_runtime import root_context


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [
    "changed-charge", "changed-parent-charge", "mixed-first", "mixed-last", "early-ack", "early-ack-paged", "connected", "hitl-approve", "hitl-deny", "lost-result", "nested", "empty-ledger", "foreign-client", "foreign-session",
    "unstaged", "stale-session", "stale-parent", "inactive-owner", "changed-result", "other-invocation",
])
async def test_child_remote_effect(graph, tmp_path, mode, monkeypatch):
    service, store, parent = await root_context(graph)
    supervisor = AgentExecutionSupervisor()
    owner = parent.identity.user_id
    steps, calls, ids = [], [], {}
    targets = {"agent-root": "agent-child", "agent-child": CAPABILITY_ID}

    mixed = mode.startswith("mixed-")
    if mixed or mode == "nested" or mode.startswith("hitl-"):
        targets.update({"agent-child": "agent-grandchild", "agent-grandchild": CAPABILITY_ID})
    leaf = list(targets)[-1]
    parent.metadata["client_id"] = CLIENT_ID

    class Policy(_AllowPolicy):
        def check_tool_call(self, context, request):
            return PolicyDecision.ALLOW

        def is_visible(self, **scope):
            return True

        def authorize(self, **scope):
            return PolicyDecision.ALLOW

    class Builder(_ContextBuilder):
        async def build(self, context, request):
            snapshot = await super().build(context, request)
            names = [targets[context.agent_id]]
            if mixed and context.agent_id == "agent-child":
                names.append(CAPABILITY_ID)
            return snapshot.model_copy(update={
                "tools": tuple(InferenceToolDefinition(name=n, description="fixture") for n in names),
                "messages": (tuple(InferenceMessage.model_validate(item) for item in request.prior_messages)
                             if request.prior_messages else snapshot.messages),
            })

    class Inference(_CountingInference):
        async def complete(self, request):
            await request.context_pre_attempt_guard()
            saved = await store.load_execution(request.execution_id)
            agent_id = saved.agent_id
            first = agent_id not in steps
            steps.append(agent_id)
            ids[agent_id] = saved.id
            response = await super().complete(request)
            if first:
                args = {"value": "x"} if agent_id == leaf else {"prompt": "fixture"}
                call = InferenceToolCall(id="call-" + agent_id, name=targets[agent_id], arguments=args)
                batch = (call,)
                if mixed and agent_id == "agent-child":
                    tool = InferenceToolCall(id="remote-sibling", name=CAPABILITY_ID, arguments={"value": "y"})
                    batch = (tool, call) if mode == "mixed-first" else (call, tool)
                return response.model_copy(update={"message": response.message.model_copy(update={"tool_calls": batch})})
            return response

    class LoseBoth(_CloseBeforeResultRealtime):
        # The Desktop has committed each result before send_result is called.
        # Drop the first frame and only disconnect after both ledger writes.
        first = True

        def send_result(self, invocation_id, result, **correlation):
            if self.first:
                self.first = False
                return
            return super().send_result(invocation_id, result, **correlation)

    def read(value, **kwargs):
        calls.append(value)
        return "saved response"

    async with AsyncExitStack() as cleanup:
        app, catalog, connections = _build_gateway_app(websocket_user_id=owner)
        server, server_task, port = await _start_uvicorn(app)
        cleanup.push_async_callback(_stop_uvicorn, server, server_task)
        ledger = tmp_path / "child-client.sqlite"
        registry = _client_registry(read, idempotency=CapabilityIdempotency.NON_IDEMPOTENT)
        if mode.startswith("hitl-"):
            registry.tools[CAPABILITY_ID]["metadata"]["base_risk"] = "HIGH"
        client = await _connect_client(
            port=port, registry=registry, ledger=ClientInvocationLedger(ledger),
            principal_id=owner, connection_id="child-k1", session_id=parent.session_id,
            **({"realtime_cls": _CloseBeforeErrorRealtime if mode == "hitl-deny" else LoseBoth if mixed else _CloseBeforeResultRealtime}
               if mode != "connected" else {}),
        )
        cleanup.push_async_callback(_close_generation, client, shutdown_dispatcher=True)
        cleanup.push_async_callback(supervisor.shutdown)
        parent.connection_id = client.connection_id
        capability, wire = _server_runtime(catalog, connections, store=SqlCapabilityInvocationStore(store.uow_factory))
        rt = runtime(service, store, Inference())
        rt._fresh_lease_interval_seconds = 2
        policy = Policy()
        rt._execution_policy = policy
        rt._context_builder = Builder()
        rt._tool_execution = AgentToolExecutionCoordinator(CapabilityToolExecutionAdapter(capability, policy, policy))
        app.state.container.agent_durable_store = store
        app.state.container.capability_runtime = capability
        for name in list(targets)[1:]:
            definition = CapabilityDefinition(
                id=name, name=name, description="Agent fixture", kind=CapabilityKind.AGENT,
                execution_mode=CapabilityExecutionMode.LONG_RUNNING,
            )
            capability.register_capability(AgentCapabilityDriver(
                definition, AgentDefinition(name=name, goal="fixture", instruction="answer"),
                rt, execution_supervisor=supervisor,
            ))
        approvals = []
        if mode.startswith("hitl-"):
            from se.tests.integration.test_uar01b4_child_delegation import nested_risk_service
            capability.tool_risk_warnings = await nested_risk_service(graph, parent, remote=CAPABILITY_ID)
            loop = asyncio.get_running_loop()

            async def before_approval():
                async with store.uow_factory() as uow:
                    notices = await uow.agents.list_owned_task_risk_warnings(parent.task_id, owner)
                    assert not await uow.agents.list_owned_task_risk_warnings(parent.task_id, "foreign")
                warning, = [item for item in notices if item.capability_id == CAPABILITY_ID]
                assert warning.sources == ["project", "session", "prompt"] and warning.attempt == 1
                assert "arguments" not in warning.model_dump() and calls == []
                approvals.append(warning.invocation_id)

            def decide(request):
                asyncio.run_coroutine_threadsafe(before_approval(), loop).result(timeout=8)
                return mode == "hitl-approve"

            client.dispatcher.local_executor.hitl.set_approval_callback(decide)

        if mode.startswith("early-ack"):
            from se.src.transport.gateway.api.v1 import events_router
            registered = events_router._reconcile_client_ready_r6_orphans
            scans = asyncio.Queue()
            early_frames = []
            commit = service.finish_task_scoped_execution
            if mode == "early-ack-paged":
                # Simulate a backlog around the one real child. The first ACK
                # reaches its row before the root has released its lease.
                list_pending = store.list_client_ready_marked_r6_orphan_observations
                synthetic = [dict(execution_id=f"zz-{i:02}", invocation_id=f"old-{i}",
                                  expected_invocation_revision=1, expected_attempt_id="missing",
                                  receipt_marked=True) for i in range(16)]
                misses = []

                async def with_backlog(**kwargs):
                    rows = await list_pending(**kwargs)
                    if kwargs.get("task_id") is not None:
                        assert kwargs["task_id"] == parent.task_id
                        return rows
                    cursor = kwargs.get("after_execution_id") or ""
                    return (rows + [item for item in synthetic if item["execution_id"] > cursor])[:kwargs["limit"]]

                async def missing(**kwargs):
                    misses.append(kwargs["invocation_id"])
                    return False

                monkeypatch.setattr(store, "list_client_ready_marked_r6_orphan_observations", with_backlog)
                monkeypatch.setattr(store, "reconcile_marked_orphan_terminal", missing)

            async def observed_registration(*args, **kwargs):
                await registered(*args, **kwargs)
                if kwargs["connection_id"] == "early":
                    scans.put_nowait(True)

            async def commit_after_registration(*args, **kwargs):
                if kwargs["execution_id"] == parent.execution_id and kwargs["transition_values"]["state"] == "WAITING":
                    await _close_generation(client, shutdown_dispatcher=True)
                    early = await _connect_client(
                        port=port, registry=registry, connection_id="early", principal_id=owner,
                        session_id=parent.session_id, ledger=ClientInvocationLedger(ledger),
                        message_observer=lambda envelope: early_frames.append(envelope["type"]),
                    )
                    cleanup.push_async_callback(_close_generation, early, shutdown_dispatcher=True)
                    await asyncio.wait_for(scans.get(), timeout=5)
                    assert not early_frames.count("capability.reconcile")
                    if mode == "early-ack-paged":
                        assert len(misses) == 15
                return await commit(*args, **kwargs)

            monkeypatch.setattr(events_router, "_reconcile_client_ready_r6_orphans", observed_registration)
            monkeypatch.setattr(service, "finish_task_scoped_execution", commit_after_registration)

        result = await rt.run_owned_root_task(supervisor, parent)
        if mixed:
            assert sorted(calls) == ["x", "y"], (result.state, steps, result.error_code, result.last_tool_results)
        expected_calls = calls.copy() if mixed else [] if mode == "hitl-deny" else ["x"]
        assert calls == expected_calls, (result.state, steps, result.error_code, result.last_tool_results)
        child = await store.load_execution(ids[leaf])
        if mode == "connected":
            assert steps == ["agent-root", "agent-child", "agent-child", "agent-root"]
            assert result.state is AgentLoopState.COMPLETED and child.state == "COMPLETED"
        else:
            assert child.state == "WAITING", (child.state, child.error)
            assert steps == list(targets), (result.state, steps, result.last_tool_results)
            assert result.state is AgentLoopState.WAITING and result.wait_reason.value == "AGENT"
            assert child.wait_reason == "CONNECTION"
            if mode.startswith("early-ack"):
                await asyncio.wait_for(scans.get(), timeout=5)
                cp = await store.load_current_checkpoint(child.id)
                early_slot, = await store.load_checkpoint_pending_invocations(cp.checkpoint_id)
                early_result = await wire.get(early_slot.invocation_id)
                assert early_result.remote_outcome_state.value == "TERMINAL_COMMITTED"
                assert early_result.output == "saved response" and early_result.attempt == 1
                assert early_frames.count("capability.reconcile") == 1 and calls == ["x"]
                if mode == "early-ack-paged":
                    assert len(misses) == 15
                assert (await store.load_execution(parent.execution_id)).state == "WAITING"
                return
            for name in targets:
                row = await store.load_execution(ids[name])
                checkpoint = await store.load_current_checkpoint(row.id)
                assert row.state == "WAITING" and row.owner_instance_id is None
                assert checkpoint.wait_reason == ("CONNECTION" if name == leaf else "AGENT")
                slots = await store.load_checkpoint_pending_invocations(checkpoint.checkpoint_id)
                if mixed and name == "agent-child":
                    sibling, = [s for s in slots if s.tool_call_id == "remote-sibling"]
                    direct = await wire.get(sibling.invocation_id)
                    assert direct.wait_reason.value == "CONNECTION"
                    slots = [s for s in slots if s.tool_call_id != "remote-sibling"]
                slot, = slots
                assert slot.tool_call_id == "call-" + name
                projection = await store.load_tool_result(row.id, slot.tool_call_id)
                assert projection.commit_state == "PROVISIONAL"
                pending = await wire.get(slot.invocation_id)
                assert pending.state.value == "WAITING"
                assert pending.wait_reason.value == ("CONNECTION" if name == leaf else "DEPENDENCY")
            assert pending.remote_outcome_state.value == "OUTCOME_UNKNOWN"
            assert pending.origin_client_id == CLIENT_ID
            if mode.startswith("hitl-"):
                assert approvals == [slot.invocation_id]
            await _close_generation(client, shutdown_dispatcher=True)
            from se.src.transport.gateway.api.v1 import events_router
            from sqlalchemy import update
            from se.src.infrastructure.storage.models.sql.agent import AgentExecutionRecord, AgentSessionRecord

            finished = asyncio.Event()
            on_registered = events_router._reconcile_client_ready_r6_orphans

            async def observed(*args, **kwargs):
                try:
                    await on_registered(*args, **kwargs)
                finally:
                    finished.set()

            monkeypatch.setattr(events_router, "_reconcile_client_ready_r6_orphans", observed)
            probe = capability.probe_remote_invocation
            responses = []

            async def after_probe(*args, **kwargs):
                terminal = await probe(*args, **kwargs)
                responses.append(terminal.status.value)
                if mode == "unstaged":
                    from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
                    async with store.uow_factory() as uow:
                        with pytest.raises(LeaseAuthorityConflictError, match="transaction probe"):
                            await uow.agents.cas_waiting_child_terminal(
                                child.id, slot.invocation_id, prior_chain=[], terminal=terminal,
                            )
                    responses.append("rejected-raw")
                if mode in ("changed-charge", "changed-parent-charge"):
                    from se.src.infrastructure.storage.models.sql.agent.task_budget import TaskBudgetReservationRecord as Charge
                    call = slot.tool_call_id if mode == "changed-charge" else "call-agent-root"
                    async with graph[0].begin() as session:
                        updated = await session.execute(update(Charge).where(
                            Charge.task_id == parent.task_id, Charge.kind == "TOOL_CALL",
                            Charge.reservation_key == call,
                        ).values(payload_fingerprint="f" * 64))
                        assert updated.rowcount == 1
                if mode == "inactive-owner":
                    from se.src.infrastructure.storage.models.sql.user_data.user import User
                    async with graph[0].begin() as session:
                        await session.execute(update(User).where(User.id == owner).values(status="inactive"))
                if mode == "stale-session":
                    async with graph[0].begin() as session:
                        await session.execute(update(AgentSessionRecord).where(
                            AgentSessionRecord.id == parent.session_id).values(status="CLOSED"))
                if mode == "stale-parent":
                    async with graph[0].begin() as session:
                        await session.execute(update(AgentExecutionRecord).where(
                            AgentExecutionRecord.id == parent.execution_id).values(revision=3))
                if mode == "changed-result":
                    return terminal.model_copy(update={"request_fingerprint": "changed"})
                if mode == "other-invocation":
                    return terminal.model_copy(update={"invocation_id": "unrelated"})
                return terminal

            monkeypatch.setattr(capability, "probe_remote_invocation", after_probe)
            frames = []
            next_client = await _connect_client(
                port=port, registry=registry, connection_id="child-k2", principal_id=owner,
                client_id="other-desktop" if mode == "foreign-client" else CLIENT_ID,
                session_id="another-session" if mode == "foreign-session" else parent.session_id,
                ledger=ClientInvocationLedger(tmp_path / "empty.sqlite" if mode == "empty-ledger" else ledger),
                message_observer=lambda envelope: frames.append(envelope["type"]),
            )
            cleanup.push_async_callback(_close_generation, next_client, shutdown_dispatcher=True)
            await asyncio.wait_for(finished.wait(), timeout=10)
            saved = await wire.get(slot.invocation_id)
            if mixed:
                assert responses == ["TERMINAL", "TERMINAL"]
                reconciled = await wire.get(sibling.invocation_id)
                assert reconciled.output == "saved response" and reconciled.attempt == 1
                assert reconciled.remote_outcome_state.value == "TERMINAL_COMMITTED"
                assert reconciled.revision == direct.revision + 1
                intermediate = await store.load_execution(ids["agent-child"])
                assert intermediate.wait_reason == "AGENT"
                assert (await store.load_tool_result(intermediate.id, "remote-sibling")).commit_state == "PROVISIONAL"
            elif mode.startswith("foreign-"):
                assert not responses
            elif mode == "unstaged":
                assert responses == ["TERMINAL", "rejected-raw"]
            elif mode == "empty-ledger":
                assert responses == ["NOT_FOUND"]
            else:
                assert responses == ["TERMINAL"]
            assert calls == expected_calls and saved.attempt == 1
            assert steps == list(targets)
            assert frames.count("capability.reconcile") == int(mixed) + int(not mode.startswith("foreign-"))
            if mixed or mode in ("lost-result", "nested", "unstaged") or mode.startswith("hitl-"):
                if mode == "hitl-deny":
                    assert saved.state.value == "FAILED" and saved.output is None
                    assert (saved.error.get("error_code") or saved.error.get("code")) == "HITL_DENIED"
                else:
                    assert saved.state.value == "COMPLETED" and saved.output == "saved response"
                assert saved.remote_outcome_state.value == "TERMINAL_COMMITTED"
                assert saved.revision == pending.revision + 1
                await _close_generation(next_client, shutdown_dispatcher=True)
                finished.clear()
                again = await _connect_client(
                    port=port, registry=registry, connection_id="child-k3", principal_id=owner,
                    session_id=parent.session_id, ledger=ClientInvocationLedger(ledger),
                    message_observer=lambda envelope: frames.append(envelope["type"]),
                )
                cleanup.push_async_callback(_close_generation, again, shutdown_dispatcher=True)
                await asyncio.wait_for(finished.wait(), timeout=10)
                assert frames.count("capability.reconcile") == 1 + int(mixed)
                assert (await wire.get(slot.invocation_id)).revision == saved.revision
                assert calls == expected_calls
            else:
                assert saved.state.value == "WAITING" and saved.revision == pending.revision
            assert (await store.load_execution(child.id)).revision == child.revision
            # A reconciled R6 fact is not a runner grant or an Agent projection.
            assert (await store.load_tool_result(child.id, slot.tool_call_id)).commit_state == "PROVISIONAL"
            if mode.startswith("hitl-"):
                assert approvals == [slot.invocation_id]
                async with store.uow_factory() as uow:
                    notices = await uow.agents.list_owned_task_risk_warnings(parent.task_id, owner)
                    assert [n.invocation_id for n in notices if n.capability_id == CAPABILITY_ID] == approvals
        budget = await service.get_budget(parent.task_id)
        assert budget.used_executions == len(targets)
        assert budget.used_tool_calls == len(targets) + int(mixed)
        assert budget.active_executions == budget.active_parallel_agents == 0
