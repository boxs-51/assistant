"""Current owner and personal Agent grant revalidation, isolated SQL."""
import pytest
from sqlalchemy import update
from unittest.mock import AsyncMock
from se.src.domain.schemas.renewable_task_lease import runner_principal_fingerprint
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_root_runtime import graph,root_context
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime

async def admitted(graph):
    svc,store,ctx=await root_context(graph)
    rt=runtime(svc,store)
    values=rt._new_execution_values(ctx)
    values.update(state="RUNNING",revision=1,started_at=ctx.clock.now_utc())
    admission=await svc.start_root_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
        execution_values=values,owner_user_id=ctx.identity.user_id,lease_owner_instance_id="worker-a",
        lease_seconds=120,principal_fingerprint=runner_principal_fingerprint(ctx.agent,ctx.identity))
    ctx.branch_id=admission.branch_id
    return svc,store,ctx,rt,admission.lease


@pytest.mark.asyncio
async def test_renewable_task_checks_current_grant_at_provider_attempt(graph):
    from se.src.runtimes.agent.contracts import AgentLoopState

    _, store, context, runtime, lease = await admitted(graph)
    grant_check = AsyncMock(wraps=store.require_live_task_runner_grant)
    store.require_live_task_runner_grant = grant_check
    inference = runtime._inference
    complete = inference.complete

    async def complete_with_provider_guard(request):
        assert request.context_pre_attempt_guard is not None
        checks_before_attempt = grant_check.await_count
        await request.context_pre_attempt_guard()
        assert grant_check.await_count == checks_before_attempt + 1
        grant_check.assert_awaited_with(context, lease.projection_fence(context.execution_id), catalog=None)
        return await complete(request)

    inference.complete = complete_with_provider_guard
    result = await runtime.execute(context, durable_revision=1, renewable_lease=lease)

    assert result.state is AgentLoopState.COMPLETED
    assert inference.calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary",["owner","session","after_claim","before_inference"])
async def test_live_owner_session_revocation(graph,boundary):
    svc,store,ctx,rt,lease=await admitted(graph)
    sessions,_,_=graph
    async def revoke():
        async with sessions() as db:
            if boundary=="session":
                await db.execute(update(AgentSessionRecord).where(AgentSessionRecord.id==ctx.session_id).values(status="CANCELLED"))
            else:
                await db.execute(update(User).where(User.id==ctx.identity.user_id).values(status="inactive"))
            await db.commit()
    if boundary=="after_claim":
        original=store.require_owned_task_handoff
        async def claim(*args,**kwargs):
            result=await original(*args,**kwargs)
            await revoke()
            return result
        store.require_owned_task_handoff=claim
    elif boundary=="before_inference":
        original=svc.reserve_inference
        async def reserve(*args,**kwargs):
            result=await original(*args,**kwargs)
            await revoke()
            return result
        svc.reserve_inference=reserve
    else:
        await revoke()
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.execute(ctx,durable_revision=1,renewable_lease=lease)
    assert rt._inference.calls==0
    if boundary in ("owner","session"):
        assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state

@pytest.mark.asyncio
@pytest.mark.parametrize("mode",["revoked","member_removed","admission_disabled","scoped"])
async def test_catalog_bound_current_personal_agent_grant(graph,mode):
    from sqlalchemy import insert, delete
    from se.src.application.personal_agents import canonical_agent_values,owner_agent_definition
    from se.src.infrastructure.storage.models.sql.agent.definition import PersonalAgentDefinitionRecord
    from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionMemberRecord
    from se.src.runtimes.capability.catalog import CapabilityCatalog
    from se.src.runtimes.agent.contracts import AgentLoopState
    svc,store,ctx,rt,lease=await admitted(graph)
    sessions,_,_=graph
    async with sessions() as db:
        conn=await db.connection()
        await conn.run_sync(PersonalAgentDefinitionRecord.__table__.create)
        await conn.run_sync(AgentSessionMemberRecord.__table__.create)
        await db.execute(insert(PersonalAgentDefinitionRecord),
            canonical_agent_values(ctx.agent,ctx.identity.user_id))
        await db.execute(insert(AgentSessionMemberRecord),dict(session_id=ctx.session_id,agent_id=ctx.agent_id))
        if mode=="revoked":
            await db.execute(update(PersonalAgentDefinitionRecord).where(
                PersonalAgentDefinitionRecord.agent_id==ctx.agent_id).values(state="REVOKED"))
        elif mode=="member_removed":
            await db.execute(delete(AgentSessionMemberRecord).where(
                AgentSessionMemberRecord.session_id==ctx.session_id))
        elif mode=="admission_disabled":
            await db.execute(update(PersonalAgentDefinitionRecord).where(
                PersonalAgentDefinitionRecord.agent_id==ctx.agent_id).values(admission_enabled=False))
        await db.commit()
    catalog=CapabilityCatalog()
    definition=owner_agent_definition(ctx.agent,ctx.identity.user_id)
    if mode=="scoped":
        definition=definition.model_copy(update={"required_scopes":["test.scope"]})
    catalog.register_definition(definition)
    rt.personal_agent_catalog=catalog
    if mode=="admission_disabled":
        assert (await rt.execute(ctx,durable_revision=1,renewable_lease=lease)).state is AgentLoopState.COMPLETED
        assert rt._inference.calls==1
    else:
        with pytest.raises(LeaseAuthorityConflictError):
            await rt.execute(ctx,durable_revision=1,renewable_lease=lease)
        assert rt._inference.calls==0
        assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
