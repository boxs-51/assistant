"""Task delegation must share the branch without losing renewable authority."""
import asyncio
from datetime import datetime, timezone

import pytest

from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.agent_execution import AgentExecutionLimits
from se.src.domain.schemas.renewable_task_lease import runner_principal_fingerprint
from se.src.runtimes.agent.contracts import AgentExecutionContext, AgentLoopState
from se.src.runtimes.agent.persistence import ExecutionConflictError, LeaseAuthorityConflictError
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.src.runtimes.agent.task_budget import TaskBudgetConflictError
from se.src.runtimes.capability.contracts.invocation import CapabilityInvocation
from se.src.runtimes.capability.fingerprint import capability_request_fingerprint
from se.tests.integration.test_uar01b3_owned_runtime_handoff import activate, graph, runtime
from se.tests.integration.test_uar01b3_root_runtime import root_context


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["reserve", "start"])
@pytest.mark.parametrize("claimed", [False, True])
async def test_legacy_child_cannot_charge_or_start_from_a_renewable_parent(graph, path, claimed):
    service, store, parent, activation = await activate(graph, delegated=False)
    if claimed:
        await store.require_owned_task_handoff(
            parent, activation.activated_execution_revision,
            activation.renewable_lease.projection_fence(parent.execution_id),
        )
    values = dict(
        id="child", task_id=parent.task_id, session_id=parent.session_id,
        parent_execution_id=parent.execution_id, branch_id=parent.branch_id,
        agent_id="agent-child", correlation_id=parent.correlation_id, state="RUNNING",
        revision=1, started_at=datetime.now(timezone.utc), request={"prompt": "fixture"},
    )
    before = await service.get_budget(parent.task_id)
    admit = service.reserve_new_execution if path == "reserve" else service.start_task_scoped_execution
    with pytest.raises(TaskBudgetConflictError, match="renewable parent"):
        await admit(parent.task_id, execution_id="child", execution_values=values, delegation_depth=1)
    assert (await service.get_budget(parent.task_id)) == before
    assert await store.load_execution("child") is None
    async with store.uow_factory() as uow:
        assert await uow.agents.get_task_budget_reservation(
            parent.task_id, "NEW_EXECUTION", "child",
            expected_incarnation_generation=activation.renewable_lease.task_budget_incarnation_generation,
        ) is None


async def pending_child(graph, *, charged=True):
    service, store, parent = await root_context(graph)
    rt = runtime(service, store)
    values = rt._new_execution_values(parent)
    values.update(state="RUNNING", revision=1, started_at=parent.clock.now_utc())
    admission = await service.start_root_task_scoped_execution(
        parent.task_id, execution_id=parent.execution_id, execution_values=values,
        owner_user_id=parent.identity.user_id, lease_owner_instance_id="worker-a", lease_seconds=120,
        principal_fingerprint=runner_principal_fingerprint(parent.agent, parent.identity),
    )
    parent.branch_id = admission.branch_id
    fence = admission.lease.projection_fence(parent.execution_id)
    await store.require_owned_task_handoff(parent, 1, fence)
    iteration_id = f"{parent.execution_id}:iteration:1"
    args = {"prompt": "read fixture"}
    call = dict(execution_id=parent.execution_id, tool_call_id="delegate",
                capability_id="agent-child", arguments=args)
    await store.save_iteration(dict(id=iteration_id, execution_id=parent.execution_id,
        iteration=1, state="WAITING_TOOL", tool_call_ids=["delegate"]), fresh_lease=fence)
    await store.save_tool_call(dict(**call, iteration_id=iteration_id, status="PENDING",
                                    invocation_id="inv-child"), fresh_lease=fence)
    if charged:
        await service.reserve_tool_call_batch(parent.task_id, [call],
            task_projection_fence=fence, iteration_id=iteration_id)
    inv = CapabilityInvocation(**call, invocation_id="inv-child", kind="AGENT",
        execution_mode="LONG_RUNNING", session_id=parent.session_id, state="RUNNING",
        owner_user_id=parent.identity.user_id, attempt=1, capability_version="1",
        request_fingerprint=capability_request_fingerprint(
            capability_id="agent-child", capability_version="1", arguments=args, target=None))
    child = AgentExecutionContext.create(
        execution_id="child-one", agent_id="agent-child", session_id=parent.session_id,
        task_id=parent.task_id, branch_id=parent.branch_id, parent_execution_id=parent.execution_id,
        correlation_id=parent.correlation_id, identity=parent.identity, causation_id=inv.invocation_id,
        agent=AgentDefinition(name="agent-child", goal="fixture", instruction="one answer"),
        limits=AgentExecutionLimits(timeout_seconds=12), input=dict(args))
    return rt, child, dict(parent=parent, iteration_id=iteration_id, parent_fence=fence, invocation=inv)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["current", "unpaid", "expired", "replaced_call", "input", "parent", "duplicate"])
async def test_owned_child_handoff(graph, mode):
    _, service, store = graph
    rt, child, proof = await pending_child(graph, charged=mode != "unpaid")
    parent = proof["parent"]
    supervisor = AgentExecutionSupervisor()
    before = await service.get_budget(parent.task_id)
    if mode == "expired":
        from se.tests.integration.test_r12_h1a_stale_running_evacuation import _expire_renewable_fixture
        await _expire_renewable_fixture(store, parent.execution_id)
    elif mode == "replaced_call":
        proof["invocation"].tool_call_id = "other"
    elif mode == "input":
        child.input["prompt"] = "other"
    elif mode == "parent":
        child.parent_execution_id = "other"
    if mode in {"current", "duplicate"}:
        from dataclasses import replace
        second = replace(child, execution_id="child-two")
        result = await rt.run_owned_child_task(supervisor, child, **proof)
        assert result.state is AgentLoopState.COMPLETED
        record = await store.load_execution(child.execution_id)
        assert record.state == "COMPLETED" and record.revision == 2 and record.owner_instance_id is None
        assert record.context_state["_uar_fresh_lease"]["activation_kind"] == "CHILD"
        assert record.parent_execution_id == parent.execution_id
        if mode == "duplicate":
            with pytest.raises((ExecutionConflictError, TaskBudgetConflictError, LeaseAuthorityConflictError)):
                await rt.run_owned_child_task(supervisor, second, **proof)
            assert await store.load_execution("child-two") is None
        after = await service.get_budget(parent.task_id)
        assert after.used_executions == before.used_executions + 1
        assert after.used_inference_calls == before.used_inference_calls + 1
        assert after.used_tool_calls == before.used_tool_calls == 1
        assert after.active_executions == before.active_executions == 1
        assert after.active_parallel_agents == before.active_parallel_agents == 0
    else:
        with pytest.raises((ExecutionConflictError, TaskBudgetConflictError, LeaseAuthorityConflictError)):
            await rt.run_owned_child_task(supervisor, child, **proof)
        assert await service.get_budget(parent.task_id) == before
        assert await store.load_execution(child.execution_id) is None
    async with store.uow_factory() as uow:
        branch = await uow.agents.get_task_branch(parent.branch_id)
        assert branch.current_execution_id == parent.execution_id
        assert (await uow.agents.get_execution(parent.execution_id)).state == "RUNNING"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["handoff", "provider", "publish", "parent_cancel", "receipt_failure"])
async def test_parent_authority_lifetime(graph, mode, monkeypatch):
    from se.src.infrastructure.storage.repositories.agent import AgentRepository
    from se.tests.integration.test_r12_h1a_stale_running_evacuation import (
        _control_plane, _expire_renewable_fixture,
    )

    _, service, store = graph
    rt, child, proof = await pending_child(graph)
    parent = proof["parent"]
    supervisor = AgentExecutionSupervisor()
    initial = await service.get_budget(parent.task_id)
    sent = []
    original_complete = rt._inference.complete
    original_handoff = store.require_owned_task_handoff

    async def handoff(*args, **kwargs):
        if mode == "handoff" and not kwargs.get("compensation_only"):
            await _expire_renewable_fixture(store, parent.execution_id)
        return await original_handoff(*args, **kwargs)

    async def complete(request):
        if mode == "provider":
            await _expire_renewable_fixture(store, parent.execution_id)
        if mode == "parent_cancel":
            parent.cancellation_event.set()
        await request.context_pre_attempt_guard()
        sent.append(True)
        result = await original_complete(request)
        if mode == "publish":
            await _expire_renewable_fixture(store, parent.execution_id)
        return result

    monkeypatch.setattr(store, "require_owned_task_handoff", handoff)
    monkeypatch.setattr(rt._inference, "complete", complete)
    if mode == "receipt_failure":
        async def fail_insert(repo, values):
            assert values["kind"] == "NEW_EXECUTION"
            raise RuntimeError("fixture receipt insert failure")

        monkeypatch.setattr(AgentRepository, "save_task_budget_reservation", fail_insert)
        with pytest.raises(RuntimeError, match="fixture receipt insert failure"):
            await rt.run_owned_child_task(supervisor, child, **proof)
        assert (await service.get_budget(parent.task_id)) == initial
        assert await store.load_execution(child.execution_id) is None
        return
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.run_owned_child_task(supervisor, child, **proof)
    assert sent == ([True] if mode == "publish" else [])
    row = await store.load_execution(child.execution_id)
    assert row.state != "COMPLETED"
    # Restart recovery owns any nonterminal row once this runner loses authority.
    if row.state == "RUNNING":
        await _expire_renewable_fixture(store, child.execution_id)
    recovery = _control_plane(store, service)
    await recovery.sweep_once()
    await recovery.sweep_once()
    row = await store.load_execution(child.execution_id)
    assert row.state in {"FAILED", "CANCELLED"} and row.owner_instance_id is None
    after = await service.get_budget(parent.task_id)
    assert after.active_parallel_agents == 0 and after.used_executions == 2
    assert after.active_executions == int(mode == "parent_cancel")
    assert (await recovery.sweep_once()).observed == 0


async def nested_risk_service(graph, parent, *, remote=None):
    """Persist Owner rules on the Task and resolve them through actual chat and Agent repositories."""
    from types import SimpleNamespace
    from sqlalchemy import insert, update
    from se.src.application.policy.tool_risk import ToolRiskWarningService
    from se.src.domain.schemas.tool_risk import ToolRiskSettings
    from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
    from se.src.infrastructure.storage.models.sql.agent import AgentTaskRecord
    from se.src.infrastructure.storage.models.sql.chat_data.project import Project
    from se.src.infrastructure.storage.models.sql.chat_data.session import Session
    from se.src.infrastructure.storage.models.sql.user_data.organization import Organization

    sessions, _, _ = graph
    owner = parent.identity.user_id
    async with sessions.begin() as db:
        conn = await db.connection()
        for table in (Organization.__table__, Project.__table__, Session.__table__):
            await conn.run_sync(lambda sync: table.create(sync, checkfirst=True))
        await db.execute(insert(Organization), dict(id="org", owner_id=owner, name="fixture"))
        await db.execute(insert(Project), dict(id="project", user_id=owner, organization_id="org", name="fixture"))
        await db.execute(insert(Session), dict(id=parent.session_id, user_id=owner, organization_id="org",
                                               project_id="project"))
        directive = '@warn {"capability_id":"agent-grandchild","match_arguments":{"prompt":"fixture"}}'
        if remote:
            import json
            directive = "@warn " + json.dumps({"capability_id": remote, "match_arguments": {"value": "x"}})
        await db.execute(update(AgentTaskRecord).where(AgentTaskRecord.id == parent.task_id).values(
            input={"prompt": "Owner request\n" + directive}))
    rules = [{"capability_id": name} for name in ("agent-child", "agent-grandchild")]
    if remote:
        rules.append({"capability_id": remote})
    settings = ToolRiskSettings.model_validate({
        "project_rules": {"project": rules}, "session_rules": {parent.session_id: rules},
    })
    return ToolRiskWarningService(
        settings, lambda: SqlAlchemyUnitOfWork(SimpleNamespace(get_session=sessions)), event_bus=None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [
    "success", "nested", "cancel_nested", "revoked_before_child",
    "replaced_before_child", "revoked_before_provider",
])
async def test_real_agent_driver_under_owned_root(graph, mode):
    from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
    from se.src.runtimes.agent.contracts import PolicyDecision
    from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceToolCall, InferenceToolDefinition
    from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
    from se.src.runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityKind, CapabilityExecutionMode
    from se.src.runtimes.capability.drivers.agent_driver import AgentCapabilityDriver
    from se.src.runtimes.capability.runtime import CapabilityRuntime
    from se.tests.architecture.test_r2_1_stabilization_v2 import _AllowPolicy, _ContextBuilder, _CountingInference

    service, store, parent = await root_context(graph)
    supervisor = AgentExecutionSupervisor()
    from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
    from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle

    wire = SqlCapabilityInvocationStore(store.uow_factory)
    capability = CapabilityRuntime(invocation_lifecycle=CapabilityInvocationLifecycle(wire))
    steps = []
    execution_ids = {}
    assessed = []
    allowed = True
    chain = {"agent-root": "agent-child"}
    entered, stopped = asyncio.Event(), asyncio.Event()
    if mode in {"nested", "cancel_nested"}:
        chain["agent-child"] = "agent-grandchild"

    class Policies(_AllowPolicy):
        def check_tool_call(self, context, request):
            return PolicyDecision.ALLOW

        def is_visible(self, **scope):
            return True

        def authorize(self, **scope):
            return PolicyDecision.ALLOW if allowed else PolicyDecision.DENY

    class Builder(_ContextBuilder):
        async def build(self, context, request):
            snapshot = await super().build(context, request)
            name = chain.get(context.agent_id)
            return snapshot.model_copy(update={
                "tools": (InferenceToolDefinition(name=name, description="child"),) if name else (),
                "messages": (tuple(InferenceMessage.model_validate(item) for item in request.prior_messages)
                             if request.prior_messages else snapshot.messages),
            })

    class Inference(_CountingInference):
        async def complete(self, request):
            nonlocal allowed
            saved = await store.load_execution(request.execution_id)
            agent_id = saved.agent_id
            if mode == "revoked_before_provider" and agent_id == "agent-child":
                allowed = False
            await request.context_pre_attempt_guard()
            first = agent_id not in steps
            steps.append(agent_id)
            execution_ids[agent_id] = saved.id
            assert saved.state == "RUNNING" and saved.owner_instance_id == "worker-a"
            if agent_id != "agent-root":
                assert saved.context_state["_uar_fresh_lease"]["activation_kind"] == "CHILD"
                assert assessed[-1] == agent_id or not first
            if mode == "cancel_nested" and agent_id == "agent-grandchild":
                entered.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    stopped.set()
            response = await super().complete(request)
            if first and agent_id in chain:
                message = response.message.model_copy(update={"tool_calls": (
                    InferenceToolCall(id="call-" + agent_id, name=chain[agent_id], arguments={"prompt":"fixture"}),
                )})
                return response.model_copy(update={"message": message})
            return response

    class Risk:
        async def before_dispatch(self, invocation, *args, **kwargs):
            assessed.append(invocation.capability_id)

    async def before_child(_identity):
        nonlocal allowed
        if mode == "nested":
            # Read the durable warning before the child even acquires an execution slot.
            target = list(chain.values())[len(assessed)]
            async with store.uow_factory() as uow:
                warnings = await uow.agents.list_owned_task_risk_warnings(parent.task_id, parent.identity.user_id)
                assert not await uow.agents.list_owned_task_risk_warnings(parent.task_id, "another-owner")
            assert len(warnings) == len(assessed) + 1
            warning, = [item for item in warnings if item.capability_id == target]
            assert warning.attempt == 1
            assert warning.sources == ["project", "session"] + (["prompt"] if assessed else [])
            assert "fixture" not in warning.model_dump_json()
            assessed.append(target)
        if mode == "revoked_before_child":
            allowed = False
        if mode == "replaced_before_child":
            driver = capability.registry.unregister("agent-child").driver
            capability.register_capability(driver)

    rt = runtime(service, store, Inference())
    rt._fresh_lease_interval_seconds = 2
    policy = Policies()
    rt._execution_policy = policy
    rt._context_builder = Builder()
    rt._tool_execution = AgentToolExecutionCoordinator(CapabilityToolExecutionAdapter(capability, policy, policy))
    capability.tool_risk_warnings = await nested_risk_service(graph, parent) if mode == "nested" else Risk()
    for name in chain.values():
        definition = CapabilityDefinition(id=name, name=name, description="Agent fixture",
            kind=CapabilityKind.AGENT, execution_mode=CapabilityExecutionMode.LONG_RUNNING)
        capability.register_capability(AgentCapabilityDriver(
            definition, AgentDefinition(name=name, goal="fixture", instruction="answer"),
            rt, execution_supervisor=supervisor, admission_guard=before_child,
        ))
    if mode == "cancel_nested":
        live = asyncio.create_task(rt.run_owned_root_task(supervisor, parent))
        try:
            await asyncio.wait_for(entered.wait(), timeout=15)
            active = await service.get_budget(parent.task_id)
            assert active.active_executions == 3 and active.active_parallel_agents == 2
            await asyncio.wait_for(supervisor.cancel_execution(parent.execution_id), timeout=15)
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(live, timeout=15)
        finally:
            if not live.done():
                live.cancel()
            await asyncio.gather(live, return_exceptions=True)
        assert steps == ["agent-root", "agent-child", "agent-grandchild"]
        assert stopped.is_set()
        for name, eid in execution_ids.items():
            saved = await store.load_execution(eid)
            assert saved.state == "CANCELLED" and saved.owner_instance_id is None, (name, saved.state)
            assert saved.revision == 2
            assert await store.load_tool_result(eid, "call-" + name) is None
        after = await service.get_budget(parent.task_id)
        assert after.active_executions == after.active_parallel_agents == 0
        assert after.used_executions == 3 and after.used_tool_calls == 2
    elif mode in {"success", "nested"}:
        result = await rt.run_owned_root_task(supervisor, parent)
        assert result.state is AgentLoopState.COMPLETED
        assert steps == [*chain, list(chain.values())[-1], *reversed(chain)]
        for name in chain:
            async with store.uow_factory() as uow:
                call = await uow.agents.get_tool_call(execution_ids[name], "call-" + name)
                projection = await uow.agents.get_tool_result(call.execution_id, call.tool_call_id)
                assert projection.commit_state == "COMMITTED"
                assert projection.output["state"] == "COMPLETED"
        after = await service.get_budget(parent.task_id)
        assert after.used_tool_calls == len(chain) and after.used_executions == len(chain) + 1
        assert after.active_parallel_agents == after.active_executions == 0
        assert after.active_branches == 1 and after.used_inference_calls == len(steps)
    else:
        with pytest.raises(LeaseAuthorityConflictError):
            await rt.run_owned_root_task(supervisor, parent)
        assert steps == ["agent-root"]
        after = await service.get_budget(parent.task_id)
        assert after.used_executions == 1 + int(mode == "revoked_before_provider")
        assert await store.load_tool_result(parent.execution_id, "call-agent-root") is None
    assert assessed == list(chain.values())


@pytest.mark.asyncio
async def test_same_tool_call_two_child_runners_have_one_winner(graph):
    from dataclasses import replace

    _, service, store = graph
    rt, first, proof = await pending_child(graph)
    second = replace(first, execution_id="child-two", cancellation_event=asyncio.Event())
    results = await asyncio.gather(
        rt.run_owned_child_task(AgentExecutionSupervisor(), first, **proof),
        rt.run_owned_child_task(AgentExecutionSupervisor(), second, **proof),
        return_exceptions=True,
    )
    assert sum(isinstance(item, LeaseAuthorityConflictError) for item in results) == 1, results
    assert sum(getattr(item, "state", None) == AgentLoopState.COMPLETED for item in results) == 1
    saved = [await store.load_execution(ctx.execution_id) for ctx in (first, second)]
    assert [row.state for row in saved if row is not None] == ["COMPLETED"]
    after = await service.get_budget(first.task_id)
    assert after.used_executions == 2
    assert after.used_inference_calls == after.used_tool_calls == after.active_executions == 1
    assert after.active_parallel_agents == 0 and after.active_branches == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["available", "disabled", "revoked", "removed", "parent_revoked", "disabled_after"])
async def test_durable_owner_child_admission(graph, mode, monkeypatch):
    from sqlalchemy import insert, update, delete
    from se.src.application.personal_agents import canonical_agent_values, owner_agent_definition
    from se.src.infrastructure.storage.models.sql.agent.definition import PersonalAgentDefinitionRecord as Definition
    from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionMemberRecord as Member
    from se.src.runtimes.capability.catalog import CapabilityCatalog

    sessions, service, store = graph
    rt, child, proof = await pending_child(graph)
    parent = proof["parent"]
    owner = child.identity.user_id
    catalog = CapabilityCatalog()
    async with sessions.begin() as db:
        connection = await db.connection()
        for table in (Definition.__table__, Member.__table__):
            await connection.run_sync(lambda conn: table.create(conn, checkfirst=True))
        for ctx in (parent, child):
            catalog.register_definition(owner_agent_definition(ctx.agent, owner))
            await db.execute(insert(Definition), canonical_agent_values(ctx.agent, owner))
            await db.execute(insert(Member), dict(session_id=ctx.session_id, agent_id=ctx.agent_id))
    rt.personal_agent_catalog = catalog
    disable = update(Definition).where(Definition.agent_id == child.agent_id).values(admission_enabled=False)
    async with sessions.begin() as db:
        if mode == "disabled":
            await db.execute(disable)
        elif mode in {"revoked", "parent_revoked"}:
            target = parent if mode == "parent_revoked" else child
            await db.execute(update(Definition).where(Definition.agent_id == target.agent_id).values(state="REVOKED"))
        elif mode == "removed":
            await db.execute(delete(Member).where(Member.agent_id == child.agent_id))
    if mode == "disabled_after":
        handoff = store.require_owned_task_handoff

        async def disable_after_commit(*args, **kwargs):
            async with sessions.begin() as db:
                await db.execute(disable)
            return await handoff(*args, **kwargs)

        monkeypatch.setattr(store, "require_owned_task_handoff", disable_after_commit)
    before = await service.get_budget(parent.task_id)
    run = rt.run_owned_child_task(AgentExecutionSupervisor(), child, **proof)
    if mode in {"available", "disabled_after"}:
        assert (await run).state == AgentLoopState.COMPLETED
        assert (await service.get_budget(parent.task_id)).used_executions == 2
    else:
        with pytest.raises((LeaseAuthorityConflictError, PermissionError)):
            await run
        assert await store.load_execution(child.execution_id) is None
        assert await service.get_budget(parent.task_id) == before
