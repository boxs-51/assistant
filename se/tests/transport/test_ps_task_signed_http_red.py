"""PS-01.01 signed JWT HTTP readback; isolated SQL and fixture-only effects."""
import json

import httpx
import pytest
from sqlalchemy import insert, update
from se.tests.e2e.test_sbx3_direct_capability_real_jwt_auth import (
    real_jwt_gateway, _MEMBER_ID, _ADMIN_ID,
)
from se.src.agent.registry import AgentRegistry
from se.src.application.policy.tool_risk import ToolRiskWarningService
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.task_budget import TaskBudgetPolicy
from se.src.domain.schemas.tool_risk import ToolRiskSettings
from se.src.infrastructure.storage.models.sql.agent import AgentExecutionRecord, AgentSessionRecord, AgentTaskRecord
from se.src.infrastructure.storage.models.sql.chat_data.session import Session
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.runtimes.agent.task_budget import TaskBudgetService
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityEffect
from se.src.runtimes.capability.drivers.python_driver import PythonCapabilityDriver
from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.transport.gateway.api.v1.multi_agent_router import router
from se.tests.integration.test_r5_e_task_cancellation_cas import _limits


@pytest.mark.asyncio
async def test_signed_task_detail_matches_history_authority(real_jwt_gateway):
    g = real_jwt_gateway
    g.app.state.container.multi_agent_coordinator = MultiAgentCoordinator(
        AgentRegistry(), durable_store=DurableAgentStore(g.uow_factory))
    g.app.include_router(router)
    async with g.uow_factory() as uow:
        await uow.session.execute(insert(AgentSessionRecord), [
            dict(id="qa-own", owner_user_id=_MEMBER_ID),
            dict(id="qa-other", owner_user_id=_ADMIN_ID),
        ])
        await uow.session.execute(insert(AgentTaskRecord), [
            dict(id=tid, session_id=sid, created_by=owner, assigned_agent_id="qa",
                 status="COMPLETED", output={"text": "synthetic-only"})
            for tid, sid, owner in [
                ("valid", "qa-own", _MEMBER_ID),
                ("foreign", "qa-other", _ADMIN_ID),
                ("mismatch", "qa-other", _MEMBER_ID),
                ("orphan", "qa-missing", _MEMBER_ID),
            ]
        ])
        await uow.commit()
    path = "/v1/multi-agent/tasks"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=g.app),
                                 base_url="http://testserver") as client:
        headers = g.headers("member")
        assert (await client.get(path+"/valid")).status_code == 401
        history = await client.get(path, headers=headers)
        assert history.status_code == 200
        assert [r["task_id"] for r in history.json()] == ["valid"]
        valid = await client.get(path+"/valid", headers=headers)
        assert valid.status_code == 200 and valid.json()["output"] == {"text": "synthetic-only"}
        statuses = {}
        for tid in ("foreign", "mismatch", "orphan"):
            statuses[tid] = (await client.get(path+"/"+tid, headers=headers)).status_code
        async with g.uow_factory() as uow:
            await uow.session.execute(update(User).where(User.id == _MEMBER_ID).values(status="inactive"))
            await uow.commit()
        statuses["inactive"] = (await client.get(path+"/valid", headers=headers)).status_code
    assert all(status in (401, 403, 404) for status in statuses.values()), statuses


@pytest.mark.asyncio
async def test_personal_task_warning_is_readable_before_read_driver_and_after_cold_readback(real_jwt_gateway):
    gateway = real_jwt_gateway
    session_id = "warning-session"
    execution_id = "warning-execution"
    task_id = "warning-task"
    local_arg = "notes/synthetic-report.md"
    capability_id = "qa.read"
    prompt = "Read the fixture.\n@warn " + json.dumps({
        "capability_id": capability_id, "match_arguments": {"path": local_arg},
    })
    path = f"/v1/multi-agent/tasks/{task_id}"
    store = DurableAgentStore(gateway.uow_factory)
    invocation_store = SqlCapabilityInvocationStore(gateway.uow_factory)

    def coordinator():
        value = MultiAgentCoordinator(AgentRegistry(), durable_store=store)
        value.personal_agent_admission = True
        return value

    gateway.app.state.container.multi_agent_coordinator = coordinator()
    gateway.app.include_router(router)
    async with gateway.uow_factory() as uow:
        await uow.session.execute(insert(Session).values(
            id=session_id, user_id=_MEMBER_ID, organization_id="direct-jwt-org",
        ))
        await uow.session.execute(insert(AgentSessionRecord).values(
            id=session_id, owner_user_id=_MEMBER_ID,
        ))
        await uow.session.execute(insert(AgentTaskRecord), [
            dict(id=task_id, session_id=session_id, created_by=_MEMBER_ID,
                 assigned_agent_id="qa", status="RUNNING", input={"prompt": prompt}),
            dict(id="unrelated-task", session_id=session_id, created_by=_MEMBER_ID,
                 assigned_agent_id="qa", status="RUNNING", input={"metadata": {"prompt": prompt}}),
        ])
        await uow.session.execute(insert(AgentExecutionRecord), [
            dict(id=execution_id, task_id=task_id, session_id=session_id, agent_id="qa",
                 correlation_id="warning-correlation", state="RUNNING"),
            dict(id="other-execution", task_id="unrelated-task", session_id=session_id, agent_id="qa",
                 correlation_id="other-correlation", state="RUNNING"),
        ])
        await uow.commit()

    runtime = CapabilityRuntime(invocation_lifecycle=CapabilityInvocationLifecycle(invocation_store))
    runtime.tool_risk_warnings = ToolRiskWarningService(
        ToolRiskSettings.model_validate({
            "default_project_rules": [{"capability_id": capability_id}],
            "session_rules": {session_id: [{"capability_id": capability_id,
                                            "match_arguments": {"path": local_arg}}]},
        }),
        gateway.uow_factory,
        event_bus=None,
    )
    snapshots = []
    headers = gateway.headers("member")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                 base_url="http://testserver", headers=headers) as client:
        async def read_driver(**_):
            snapshots.append(await client.get(path))
            return {"result": "fixture"}

        runtime.register_capability(PythonCapabilityDriver(
            CapabilityDefinition(id=capability_id, name="Read fixture",
                                 description="Synthetic read", effects={CapabilityEffect.READ}),
            read_driver,
        ))
        assert "tool_risk_warnings" not in (await client.get(path)).json()
        result = await runtime.execute_capability(
            capability_id, {"path": local_arg}, Identity(user_id=_MEMBER_ID, auth_type="jwt"),
            session_id=session_id, execution_id=execution_id,
            caller_agent_execution_id=execution_id,
        )
        assert result.success, result.error
        observed, = snapshots
        assert observed.status_code == 200 and observed.json()["status"] == "RUNNING"
        warning, = observed.json().get("tool_risk_warnings", [])
        assert warning == {
            "object": "tool_risk_warning", "capability_id": capability_id,
            "invocation_id": result.invocation_id, "attempt": 1,
            "sources": ["project", "session", "prompt"],
        }
        assert local_arg not in json.dumps(warning)
        async with gateway.uow_factory() as uow:
            await uow.session.execute(update(AgentTaskRecord).where(
                AgentTaskRecord.id == task_id,
            ).values(status="COMPLETED"))
            await uow.commit()
        gateway.app.state.container.multi_agent_coordinator = coordinator()
        reopened = await client.get(path)
        assert reopened.status_code == 200 and reopened.json()["status"] == "COMPLETED"
        assert reopened.json()["tool_risk_warnings"] == [warning]
        unrelated = await client.get("/v1/multi-agent/tasks/unrelated-task")
        assert unrelated.status_code == 200 and "tool_risk_warnings" not in unrelated.json()
        other = await runtime.execute_capability(
            capability_id, {"path": local_arg}, Identity(user_id=_MEMBER_ID, auth_type="jwt"),
            session_id=session_id, execution_id="other-execution",
            caller_agent_execution_id="other-execution", metadata={"prompt": prompt},
        )
        assert other.success
        unrelated = await client.get("/v1/multi-agent/tasks/unrelated-task")
        other_warning, = unrelated.json()["tool_risk_warnings"]
        assert other_warning["invocation_id"] == other.invocation_id
        assert other_warning["sources"] == ["project", "session"]
        assert (await client.get(path)).json()["tool_risk_warnings"] == [warning]
        foreign = await client.get(path, headers=gateway.headers("admin"))
        assert foreign.status_code in (403, 404) and "tool_risk_warnings" not in foreign.json()


@pytest.mark.asyncio
async def test_personal_terminal_task_errors_use_public_messages(real_jwt_gateway):
    gateway = real_jwt_gateway
    private_detail = "synthetic database diagnostic with test arguments"
    generic_message = "Durable Agent execution failed."
    registry = AgentRegistry()
    registry.register(AgentDefinition(name="qa-failure", goal="QA", instruction="Use a fixture"))
    store = DurableAgentStore(gateway.uow_factory)
    budget_service = TaskBudgetService(
        gateway.uow_factory, default_limits=_limits(), default_policy=TaskBudgetPolicy(),
    )
    seen = []

    async def executor(task, *, execution_id, correlation_id, parent_execution_id):
        case = task.input["case"]
        seen.append(case)
        if case == "internal":
            raise RuntimeError(private_detail)
        if case == "provider":
            return {"state": "FAILED", "error_code": "PROVIDER_UNAVAILABLE",
                    "error_message": private_detail, "failure_domain": "PROVIDER", "retryable": True}
        return {"state": "COMPLETED", "output": private_detail}

    def coordinator():
        value = MultiAgentCoordinator(registry, durable_store=store,
                                     task_budget_service=budget_service, executor=executor)
        value.personal_agent_admission = True
        return value

    gateway.app.state.container.multi_agent_coordinator = coordinator()
    gateway.app.include_router(router)
    base = "/v1/multi-agent"
    headers = gateway.headers("member")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                 base_url="http://testserver", headers=headers) as client:
        session_response = await client.post(base + "/sessions", json={"agent_ids": ["qa-failure"]})
        assert session_response.status_code == 201
        session_id = session_response.json()["session_id"]
        for case, message in (
            ("internal", generic_message), ("provider", "Provider temporarily unavailable."),
            ("success", None),
        ):
            created = await client.post(base + "/tasks", json={
                "session_id": session_id, "assigned_agent_id": "qa-failure", "input": {"case": case},
            })
            assert created.status_code == 201, created.text
            task_id = created.json()["task_id"]
            execution = await client.post(f"{base}/tasks/{task_id}/execute")
            assert execution.status_code == 200, execution.text
            assert seen[-1:] == [case]
            saved = await store.load_task(task_id)
            assert saved.error == message
            assert execution.json()["error"] == message
            assert saved.status == ("COMPLETED" if case == "success" else "FAILED")
            assert (await budget_service.get_budget(task_id)).state.value == "CLOSED"
            if case == "provider":
                assert saved.output["error_code"] == "PROVIDER_UNAVAILABLE"
                assert saved.output["retryable"] is True
                assert saved.output["error_message"] == message
                assert private_detail not in execution.text
            if case == "success":
                assert saved.output["output"] == private_detail

        historical = {"state": "FAILED", "error_code": "IntegrityError",
                      "error_message": private_detail, "error": private_detail}
        async with gateway.uow_factory() as uow:
            await uow.session.execute(insert(AgentTaskRecord).values(
                id="historical-task", session_id=session_id, created_by=_MEMBER_ID,
                assigned_agent_id="qa-failure", status="FAILED", output=historical, error=private_detail,
            ))
            await uow.session.execute(insert(AgentExecutionRecord).values(
                id="historical-execution", task_id="historical-task", session_id=session_id,
                agent_id="qa-failure", correlation_id="historical-correlation", state="FAILED",
                result=historical, error=private_detail,
            ))
            await uow.commit()
        gateway.app.state.container.multi_agent_coordinator = coordinator()
        for suffix, field in (("/tasks/historical-task", "output"),
                              ("/executions/historical-execution", "result")):
            observed = await client.get(base + suffix)
            assert observed.status_code == 200, observed.text
            body = observed.json()
            assert body["error"] == body[field]["error_message"] == generic_message
            assert body[field]["error"] == generic_message
            assert body[field]["error_code"] == "DURABLE_EXECUTION_FAILED"
            assert private_detail not in observed.text
        assert (await store.load_task("historical-task")).error == private_detail


@pytest.mark.asyncio
async def test_personal_expired_task_execution_has_public_reason(real_jwt_gateway):
    from se.src.runtimes.agent.recovery_control_plane import H1ARecoveryControlPlane
    from se.src.runtimes.agent.stale_lease_scanner import StaleLeaseScanCoordinator
    from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture

    gateway = real_jwt_gateway
    store = DurableAgentStore(gateway.uow_factory)
    budget_service = TaskBudgetService(
        gateway.uow_factory, default_limits=_limits(), default_policy=TaskBudgetPolicy(),
    )
    registry = AgentRegistry()
    agent = "qa-expired-execution"
    registry.register(AgentDefinition(name=agent, goal="QA", instruction="Use a fixture"))
    coordinator = MultiAgentCoordinator(registry, durable_store=store, task_budget_service=budget_service)
    coordinator.personal_agent_admission = True
    gateway.app.state.container.multi_agent_coordinator = coordinator
    gateway.app.include_router(router)
    base = "/v1/multi-agent"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                 base_url="http://testserver", headers=gateway.headers("member")) as client:
        session = await client.post(base + "/sessions", json={"agent_ids": [agent]})
        assert session.status_code == 201
        session_id = session.json()["session_id"]
        created = await client.post(base + "/tasks", json={
            "session_id": session_id, "assigned_agent_id": agent, "input": {"prompt": "Synthetic task"},
        })
        assert created.status_code == 201, created.text
        task_id = created.json()["task_id"]
        await budget_service.transition_task(task_id, allowed_source_states=("ASSIGNED",), target_state="RUNNING")
        execution_id = "qa-expired-root"
        await budget_service.start_root_task_scoped_execution(
            task_id, execution_id=execution_id,
            execution_values={"id": execution_id, "task_id": task_id, "session_id": session_id,
                              "agent_id": agent, "correlation_id": "synthetic-correlation",
                              "state": "RUNNING", "revision": 1},
            lease_owner_instance_id="synthetic-stopped-worker", lease_seconds=90,
        )
        await _expire_renewable_fixture(store, execution_id)
        recovery = H1ARecoveryControlPlane(StaleLeaseScanCoordinator(store), store, budget_service)
        assert (await recovery.sweep_once()).failed == 1

        response = await client.get(f"{base}/executions/{execution_id}")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["state"] == "FAILED"
        assert body["error"] == "Agent execution stopped after its lease expired."
        assert body["result"] == {"error_code": "AGENT_EXECUTION_LEASE_EXPIRED",
                                  "error_message": body["error"], "failure_domain": "AGENT",
                                  "retryable": False}
        assert "synthetic-stopped-worker" not in response.text
        assert "R12_STALE_RECOVERY_UNRECOVERABLE" not in response.text
        task = await client.get(f"{base}/tasks/{task_id}")
        assert task.status_code == 200 and task.json()["status"] == "RUNNING"
