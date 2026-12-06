"""Same-name AgentDefinition and identity grant drift must not acquire a runner."""
from dataclasses import replace
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_owned_runtime_handoff import graph, activate

@pytest.mark.asyncio
@pytest.mark.parametrize("kind",["fork","retry","aggregate"])
async def test_runner_agent_identity_snapshot(graph,kind):
    svc,store,ctx,act=await activate(graph,kind,False)
    fence=act.renewable_lease.projection_fence(ctx.execution_id)
    before=await svc.get_budget(ctx.task_id)
    for forged in (replace(ctx,agent=ctx.agent.model_copy(update={"instruction":"forged"})),
                   replace(ctx,identity=ctx.identity.model_copy(update={"roles":["admin"]})),
                   replace(ctx,identity=ctx.identity.model_copy(update={"scopes":{"forged"}}))):
        with pytest.raises(LeaseAuthorityConflictError):
            await store.require_owned_task_handoff(forged,2,fence)
        assert "_uar_runner_claim" not in (await store.load_execution(ctx.execution_id)).context_state
    assert (await svc.get_budget(ctx.task_id)).model_dump()==before.model_dump()
    await store.require_owned_task_handoff(ctx,2,fence)

@pytest.mark.asyncio
async def test_resume_principal_snapshot(graph):
    from se.tests.integration.test_uar01b3_resume_preack import prepare
    svc,store,ctx,spec=await prepare(graph)
    consumed=await store.consume_resume_claim(spec)
    fence=consumed.renewable_lease.projection_fence(ctx.execution_id)
    for forged in (replace(ctx,agent=ctx.agent.model_copy(update={"instruction":"forged"})),
                   replace(ctx,identity=ctx.identity.model_copy(update={"auth_type":"admin_key"}))):
        with pytest.raises(LeaseAuthorityConflictError):
            await store.require_owned_task_handoff(forged,4,fence,resume_plan=spec.plan,consumed=consumed)
    await store.require_owned_task_handoff(ctx,4,fence,resume_plan=spec.plan,consumed=consumed)

@pytest.mark.asyncio
async def test_root_principal_snapshot(graph):
    from se.src.domain.schemas.renewable_task_lease import runner_principal_fingerprint
    from se.tests.integration.test_uar01b3_root_runtime import root_context
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
    svc,store,ctx=await root_context(graph)
    values=runtime(svc,store)._new_execution_values(ctx)
    values.update(state="RUNNING",revision=1,started_at=ctx.clock.now_utc())
    adm=await svc.start_root_task_scoped_execution(ctx.task_id,execution_id=ctx.execution_id,
        execution_values=values,owner_user_id=ctx.identity.user_id,lease_owner_instance_id="worker-a",
        lease_seconds=120,principal_fingerprint=runner_principal_fingerprint(ctx.agent,ctx.identity))
    ctx.branch_id=adm.branch_id
    fence=adm.lease.projection_fence(ctx.execution_id)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.require_owned_task_handoff(replace(ctx,identity=ctx.identity.model_copy(update={"permissions":["admin"]})),1,fence)
    await store.require_owned_task_handoff(ctx,1,fence)
