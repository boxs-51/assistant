"""PS-F04: true Client WebSocket → AgentRuntime Tool/HITL → real SQLite.

Uses the existing R14-C real TCP/WebSocket fixtures, not synthetic dispatcher
calls or a fake ToolExecutionPort. All SQL/files and ports are QA-isolated.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cl.src.core.capability_dispatcher import CapabilityDispatcher
from cl.src.core.capability_runtime import CapabilityRuntime as ClientCapabilities
from cl.src.core.gateway_client import GatewayLLMClient
from cl.src.core.realtime_client import GatewayRealtimeClient
from cl.src.hitl.hitl_manager import HITLManager
from se.src.agent.registry import AgentRegistry
from se.src.application.policy.authorization import AuthorizationService
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.agent_execution import AgentExecutionLimits
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.agent import (
    AgentExecutionRecord, AgentToolCallRecord, AgentToolResultRecord,
)
from se.src.runtimes.agent.adapters.context import ContextBuilderAdapter
from se.src.runtimes.agent.adapters.policy import RegistryAgentToolPolicy
from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
from se.src.runtimes.agent.assembly import DefaultAgentContextAssembler
from se.src.runtimes.agent.capabilities import RegistryAgentCapabilityResolver
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator
from se.src.runtimes.agent.contracts.context import AgentExecutionContext
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.runtimes.agent.runtime import AgentRuntime
from se.src.runtimes.agent.system_prompt import DefaultAgentSystemPromptProvider
from se.src.runtimes.capability.policy import CapabilityRoutingPolicy
from se.src.runtimes.capability.registry import CapabilityRegistry
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.transport.gateway.api.v1 import multi_agent_router
from se.src.transport.gateway.authentication.dependency import get_current_identity

from se.tests.e2e.test_phase6_10_true_websocket_agent_client_loop import (
    CONNECTION_ID, CLIENT_ID, SESSION_ID, CAPABILITY_ID, OWNER_ID,
    AllowExecutionPolicy, DeterministicInference, E2EContextRuntime,
    _build_gateway_app, _build_r14_c_high_risk_client_registry,
    _start_uvicorn, _stop_uvicorn, _wait_until_async,
)
from se.tests.integration.test_r3_nested_agent_durable_lineage import _SqliteUow


class ClientEngine:
    workspace_dir = "."
    approval_timeout_seconds = 2
    def __init__(self, gateway, hitl):
        self.gateway_client = gateway
        self.hitl = hitl
        self.registry = SimpleNamespace(tools={}, skills={})


class ClientRuntime:
    ready = True
    connection_id = CONNECTION_ID


class BridgeHitl:
    def set_approval_callback(self, callback):
        self.callback = callback


def _assert_sql_rows(db, *, task_id: str, approved: bool):
    # Opens SQLite independently AFTER the Agent task becomes durable-terminal.
    import sqlite3
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        task = con.execute(
            "SELECT status,output FROM agent_tasks WHERE id=?", (task_id,)
        ).fetchone()
        assert task and task[0] == "COMPLETED", task
        data = json.loads(task[1]) if isinstance(task[1], str) else task[1]
        assert data["state"] == "COMPLETED"
        results = list(con.execute(
            "SELECT tool_call_id,success,error_code,output FROM agent_tool_results"
            " WHERE execution_id = ?", (data["execution_id"],)
        ))
        assert len(results) == 1, results
        calls = list(con.execute(
            "SELECT tool_call_id, capability_id FROM agent_tool_calls"
            " WHERE execution_id = ?", (data["execution_id"],)
        ))
        assert calls == [("call-e2e-1", CAPABILITY_ID)], calls
        assert results[0][0] == "call-e2e-1"
        assert bool(results[0][1]) is approved
        if approved:
            assert results[0][2] is None
        else:
            assert results[0][2] == "HITL_DENIED"
        return data, results
    finally:
        con.close()


async def _real_tool_task_scenario(tmp_path: Path, *, approved: bool):
    # Real SQL UoW and Agent Task; fake only Provider inference/Owner principal.
    db = tmp_path / ("approved.sqlite" if approved else "denied.sqlite")
    engine = create_async_engine(f"sqlite+aiosqlite:///{db.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    # Durable Task readback now requires a current SQL Owner, not just
    # the synthetic authenticated principal used by this transport fixture.
    from se.src.infrastructure.storage.models.sql.user_data.user import User
    async with sessions() as db_session:
        db_session.add(User(id=OWNER_ID,email="psf04-owner@qa.invalid",
                            password_hash="disabled",status="active"))
        await db_session.commit()
    store = DurableAgentStore(lambda: _SqliteUow(sessions))

    app, catalog, connection_runtime, identity = _build_gateway_app()
    agent = AgentDefinition(
        name="psf04-personal-agent", goal="Run desktop echo",
        instruction="Call desktop.echo once, then finish.",
        tools=[CAPABILITY_ID],
    )
    agents = AgentRegistry()
    agents.register(agent)
    coordinator = MultiAgentCoordinator(agents, durable_store=store)

    gateway_registry = CapabilityRegistry()
    auth = AuthorizationService()
    gateway_capabilities = CapabilityRuntime(
        registry=gateway_registry, authorization=auth, catalog=catalog,
        routing_policy=CapabilityRoutingPolicy(
            connection_availability=connection_runtime.registry,
        ),
        connection_registry=connection_runtime.registry,
        realtime=connection_runtime.realtime,
    )
    tool_policy = RegistryAgentToolPolicy(
        agents, gateway_registry, auth, capability_catalog=catalog,
    )
    builder = ContextBuilderAdapter(
        E2EContextRuntime(), gateway_capabilities, tool_policy,
        context_assembler=DefaultAgentContextAssembler(
            DefaultAgentSystemPromptProvider(),
            RegistryAgentCapabilityResolver(
                agent_registry=agents, capability_registry=gateway_registry,
                capability_catalog=catalog, tool_policy=tool_policy,
            ),
        ),
    )
    inference = DeterministicInference()
    runtime = AgentRuntime(
        context_builder=builder, inference=inference,
        tool_execution=CapabilityToolExecutionAdapter(
            gateway_capabilities, tool_policy, AllowExecutionPolicy(),
        ),
        execution_policy=AllowExecutionPolicy(), durable_store=store,
    )

    async def execute(task, *, identity, execution_id, correlation_id,
                      parent_execution_id=None):
        context = AgentExecutionContext.create(
            execution_id=execution_id, agent_id=task.assigned_agent_id,
            session_id=task.session_id, correlation_id=correlation_id,
            identity=identity, task_id=task.task_id,
            parent_execution_id=parent_execution_id,
            connection_id=task.connection_id, agent=agent,
            limits=AgentExecutionLimits(
                max_iterations=3, timeout_seconds=30, inference_timeout_seconds=6,
                tool_timeout_seconds=12,
            ),
            input=dict(task.input),
        )
        result = await runtime.execute(context)
        return result.model_dump(mode="json")

    coordinator.executor = execute
    app.state.container.multi_agent_coordinator = coordinator
    app.include_router(multi_agent_router.router)
    app.dependency_overrides[get_current_identity] = lambda: identity

    gateway_server = gateway_task = client_realtime = dispatcher = None
    try:
        gateway_server, gateway_task, port = await _start_uvicorn(app)
        tool_registry, effects = _build_r14_c_high_risk_client_registry()
        hitl = HITLManager()
        approvals = []
        def approve(payload):
            approvals.append(dict(payload))
            return approved
        hitl.set_approval_callback(approve)
        dispatcher = CapabilityDispatcher(tool_registry, None, hitl=hitl)
        client_capabilities = None
        client_realtime = GatewayRealtimeClient(
            f"http://127.0.0.1:{port}",
            {"Authorization":"Bearer qa-token-not-for-production"},
            connection_id=CONNECTION_ID, session_id=SESSION_ID,
            client_id=CLIENT_ID, heartbeat_interval=60.0,
            on_message=lambda envelope: client_capabilities.handle_message(envelope),
        )
        dispatcher.realtime = client_realtime
        client_capabilities = ClientCapabilities(
            tool_registry, client_realtime, client_id=CLIENT_ID,
            owner_id=OWNER_ID, dispatcher=dispatcher,
        )
        registration = await asyncio.to_thread(
            client_realtime.connect, wait_timeout=5,
        )
        assert registration["type"] == "connection.registered"
        register_tool = await asyncio.to_thread(
            client_capabilities.register, timeout=5,
        )
        assert register_tool["type"] == "capability.registered"
        await _wait_until_async(
            lambda: bool(catalog.list_implementations(CAPABILITY_ID, routable_only=True)),
            timeout=5,
        )

        # Existing desktop bridge and real HTTP Gateway routes.
        from cl.src.ui.personal_chat_bridge import PersonalChatBridge
        gateway = GatewayLLMClient(f"http://127.0.0.1:{port}")
        gateway.set_access_token("qa-token-not-for-production")
        bridge = PersonalChatBridge(ClientEngine(gateway, BridgeHitl()), BridgeHitl(), ClientRuntime())
        bridge._eval_js = lambda *_a,**_k: True
        result = await asyncio.to_thread(
            bridge.run_agent, {
                "agent_id": agent.name,
                "prompt": "Please run the desktop echo tool",
            },
        )
        assert result["success"], result
        task_id = result["data"]["task"]["task_id"]
        task = None
        for _ in range(70):
            current = await asyncio.to_thread(bridge.get_agent_task_status, task_id)
            assert current["success"], current
            task = current["data"]
            if task["status"] in {"COMPLETED","FAILED","CANCELLED"}:break
            await asyncio.sleep(.15)
        assert task is not None
        assert task["status"] == "COMPLETED", task
        assert task["output"]["state"] == "COMPLETED"
        assert inference.calls == 2
        assert len(approvals) == 1 and approvals[0]["risk_level"] == "HIGH"
        assert len(effects) == (1 if approved else 0)
        last = task["output"]["last_tool_results"]
        assert len(last) == 1, last
        assert last[0]["success"] is approved
        if approved:
            assert last[0]["error_code"] is None
            assert last[0]["output"]["echo"] == "hello-from-agent"
        else:
            assert last[0]["error_code"] == "HITL_DENIED"
        evidence = {"task_id":task_id,"status":task["status"],"approved":approved,
                    "effects":len(effects),"approvals":len(approvals),
                    "tool_results":last, "output":task["output"]["output"]}
        return db, evidence
    finally:
        if client_realtime is not None:
            await asyncio.to_thread(client_realtime.close)
        if dispatcher is not None:dispatcher.shutdown()
        if gateway_server is not None:
            await _stop_uvicorn(gateway_server, gateway_task)
        await engine.dispose()


@pytest.mark.parametrize("approved",[True,False],ids=["approve","deny"])
def test_psf04_client_gateway_agent_tool_hitl_persistence(tmp_path,approved):
    db,evidence=asyncio.run(_real_tool_task_scenario(tmp_path,approved=approved))
    durable,tool_rows=_assert_sql_rows(db,task_id=evidence["task_id"],approved=approved)
    assert durable["last_tool_results"] == evidence["tool_results"]
    assert durable["output"] == evidence["output"]


def test_psf04_missing_high_risk_hitl_callback_fails_closed():
    import threading
    from cl.src.core.local_capability_executor import (
        LocalCapabilityExecutor, LocalExecutionDenied,
    )
    tools_called = []
    registry = SimpleNamespace(tools={
        CAPABILITY_ID: {
            "func": lambda value: tools_called.append(value),
            "metadata": {
                "name": CAPABILITY_ID, "base_risk": "HIGH",
                "parameters": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                    "required": ["value"],
                },
            },
        },
    })
    executor = LocalCapabilityExecutor(registry, HITLManager())
    with pytest.raises(LocalExecutionDenied):
        executor.execute(
            CAPABILITY_ID, {"value": "do-not-run"},
            {"invocation_id": "inv-negative", "execution_id": "exec-negative",
             "connection_id": CONNECTION_ID, "session_id": SESSION_ID},
            threading.Event(),
        )
    assert tools_called == []
