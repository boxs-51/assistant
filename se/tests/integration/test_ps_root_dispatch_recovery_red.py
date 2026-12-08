"""Root dispatch authority and cold cancellation of a pre-execution Task."""
import pytest
from sqlalchemy import text
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork  # noqa: F401
from se.tests.integration.test_r5_e_task_cancellation_cas import _setup
from se.tests.transport.test_ps_p003_http_agent_sqlite import personal
from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import agent, ident
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability
from se.src.transport.gateway.api.v1.agent_router import put_personal_agent_admission
from se.src.domain.schemas.agent import AgentAdmissionUpdate
from se.src.domain.schemas.agent_execution import AgentExecutionLimits
from se.src.runtimes.agent.contracts.context import AgentExecutionContext
from se.src.runtimes.agent.runtime import AgentRuntime
from se.src.runtimes.agent.task_budget import (
    PERSONAL_SQLITE_ROOT_OWNER_KEY,
    TaskBudgetClosedError,
)


@pytest.mark.asyncio
async def test_root_dispatch_rechecks_authority_and_cold_cancel(tmp_path):
    engine, sessions, service, store = await _setup(tmp_path)
    c, coord = personal(store.uow_factory)
    coord.durable_store = store
    coord.task_budget_service = service
    coord.personal_agent_admission = True
    coord.personal_agent_catalog = c.capability_runtime.catalog
    owner = ident("qa-owner-A")
    body = agent()
    runtime = AgentRuntime(context_builder=None, inference=None, tool_execution=None,
        execution_policy=None,durable_store=store,task_budget_service=service)
    runtime.personal_agent_catalog = c.capability_runtime.catalog
    try:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO users(id,email,password_hash,status) VALUES ('qa-owner-A','a@qa.invalid','disabled','active')"))
        await register_agent_capability(body,owner,c)
        session = await coord.create_session_async(owner,[body.name])
        task = await coord.create_task_async(session.session_id,body.name,{"prompt":"qa"},owner)
        await coord._admit_task(task.task_id,owner)
        def context():
            return AgentExecutionContext.create(execution_id="root-qa",agent_id=body.name,
                session_id=session.session_id,correlation_id="corr-qa",identity=owner,
                limits=AgentExecutionLimits(),task_id=task.task_id,agent=body,input=task.input)
        async def set_status(status):
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE users SET status=:status WHERE id='qa-owner-A'"),{"status":status})
        before = await service.get_budget(task.task_id)
        await set_status("inactive")
        with pytest.raises(PermissionError):
            await runtime._begin_durable_execution(context())
        await set_status("active")
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE personal_agent_definitions SET state='REVOKED'"))
        with pytest.raises(PermissionError):
            await runtime._begin_durable_execution(context())
        assert await store.load_execution("root-qa") is None
        assert await service.get_budget(task.task_id) == before
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE personal_agent_definitions SET state='ACTIVE'"))
        await put_personal_agent_admission(body.name,AgentAdmissionUpdate(enabled=False,expected_revision=1),c,owner)
        ctx = context()
        assert await runtime._begin_durable_execution(ctx) == 1
        assert (await store.load_execution("root-qa")).agent_id == body.name
        assert (await service.get_budget(task.task_id)).used_executions == 1
        await put_personal_agent_admission(body.name,AgentAdmissionUpdate(enabled=True,expected_revision=2),c,owner)
        orphan = await coord.create_task_async(session.session_id,body.name,{},owner)
        await coord._admit_task(orphan.task_id,owner)
        _, cold = personal(store.uow_factory)
        cold.durable_store = store
        cold.task_budget_service = service
        assert (await cold.cancel_task_and_wait(orphan.task_id,owner)).status.value == "CANCELLED"
        late = AgentExecutionContext.create(execution_id="late-qa",agent_id=body.name,
            session_id=session.session_id,correlation_id="late",identity=owner,
            limits=AgentExecutionLimits(),task_id=orphan.task_id,agent=body)
        with pytest.raises(TaskBudgetClosedError):
            await runtime._begin_durable_execution(late)
        assert await store.load_execution("late-qa") is None
        budget = await service.get_budget(orphan.task_id)
        assert budget.state.value == "CLOSED" and budget.used_executions == 0
    finally:
        await coord.shutdown()
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("provenance", ["interrupted", "current", "other-profile", "legacy"])
async def test_personal_owner_cancel_releases_only_its_interrupted_root(tmp_path, provenance):
    engine, _, service, store = await _setup(tmp_path)
    container, coordinator = personal(store.uow_factory)
    coordinator.durable_store = store
    coordinator.task_budget_service = service
    coordinator.personal_agent_admission = True
    coordinator.personal_agent_catalog = container.capability_runtime.catalog
    owner = ident("qa-owner-A")
    body = agent()
    runtime = AgentRuntime(
        context_builder=None, inference=None, tool_execution=None,
        execution_policy=None, durable_store=store, task_budget_service=service,
    )
    runtime.personal_agent_catalog = container.capability_runtime.catalog
    old_process = ("a" * 32, "b" * 32)
    runtime.personal_sqlite_process = None if provenance == "legacy" else old_process
    try:
        async with engine.begin() as connection:
            await connection.execute(text(
                "INSERT INTO users(id,email,password_hash,status) "
                "VALUES ('qa-owner-A','a@qa.invalid','disabled','active')"
            ))
        await register_agent_capability(body, owner, container)
        session = await coordinator.create_session_async(owner, [body.name])
        task = await coordinator.create_task_async(session.session_id, body.name, {}, owner)
        await coordinator._admit_task(task.task_id, owner)
        context = AgentExecutionContext.create(
            execution_id="root-qa", agent_id=body.name, session_id=session.session_id,
            correlation_id="corr-qa", identity=owner, limits=AgentExecutionLimits(),
            task_id=task.task_id, agent=body, input=task.input,
        )
        context.metadata[PERSONAL_SQLITE_ROOT_OWNER_KEY] = list(old_process)
        assert await runtime._begin_durable_execution(context) == 1
        await runtime._persist_execution_checkpoint(context, [])
        execution = await store.load_execution(context.execution_id)
        if provenance == "legacy":
            assert PERSONAL_SQLITE_ROOT_OWNER_KEY not in execution.context_state
        else:
            assert execution.context_state[PERSONAL_SQLITE_ROOT_OWNER_KEY] == list(old_process)

        service.personal_sqlite_process = {
            "current": old_process,
            "other-profile": ("c" * 32, "d" * 32),
        }.get(provenance, (old_process[0], "d" * 32))
        with pytest.raises(PermissionError):
            await service.cancel_task(task.task_id, owner_user_id="other-user")
        assert (await store.load_task(task.task_id)).status == "RUNNING"

        for _ in range(2):
            cancelled = await service.cancel_task(task.task_id, owner_user_id=owner.user_id)
            execution = await store.load_execution(context.execution_id)
            budget = await service.get_budget(task.task_id)
            assert cancelled.status == "CANCELLED"
            assert budget.state.value == "CLOSED"
            assert budget.used_executions == 1
            if provenance == "interrupted":
                assert (execution.state, execution.revision) == ("CANCELLED", 2)
                assert execution.error == "PERSONAL_ROOT_INTERRUPTED"
                assert budget.active_executions == 0
            else:
                assert (execution.state, execution.revision) == ("RUNNING", 1)
                assert budget.active_executions == 1
    finally:
        await coordinator.shutdown()
        await engine.dispose()
