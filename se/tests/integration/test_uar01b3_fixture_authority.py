"""SQL-only test authority must be explicitly enabled, not inferred from API keys."""
import pytest
from se.src.runtimes.agent.persistence import DurableAgentStore, LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate, runtime

@pytest.mark.asyncio
async def test_default_store_rejects_sql_only_descendant_runner(graph):
    svc,store,ctx,act=await activate(graph)
    default=DurableAgentStore(store.uow_factory)
    rt=runtime(svc,default)
    with pytest.raises(LeaseAuthorityConflictError):
        await rt.execute(ctx,durable_revision=2,renewable_lease=act.renewable_lease)
    assert rt._inference.calls==0
    assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state

@pytest.mark.asyncio
async def test_explicit_fixture_opt_in_still_requires_normal_claim(graph):
    svc,store,ctx,act=await activate(graph)
    fence=act.renewable_lease.projection_fence(ctx.execution_id)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_live_task_runner_grant(ctx,fence)
    await store.require_owned_task_handoff(ctx,2,fence)
    await store.require_live_task_runner_grant(ctx,fence)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_live_task_runner_grant(ctx,fence,catalog=object())

@pytest.mark.asyncio
async def test_fixture_opt_in_does_not_bypass_root_owner(graph):
    from sqlalchemy import update
    from se.src.infrastructure.storage.models.sql.user_data.user import User
    from se.tests.integration.test_uar01b3_live_grant import admitted
    svc,store,ctx,rt,lease=await admitted(graph)
    async with graph[0]() as db:
        await db.execute(update(User).where(User.id==ctx.identity.user_id).values(status="inactive"))
        await db.commit()
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(ctx,1,lease.projection_fence(ctx.execution_id))
