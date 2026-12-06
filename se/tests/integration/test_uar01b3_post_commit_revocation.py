"""Post-commit result boundary, real SQLite and EventBus adapter; no live transport."""
import pytest
from sqlalchemy import update
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.agent.session import AgentSessionRecord
from se.src.runtimes.agent.contracts import AgentLoopState, AgentEventName
from se.src.runtimes.agent.events import EventBusAgentEventPublisher
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.tests.integration.test_uar01b3_live_grant import graph, admitted
from se.tests.architecture.test_r3_a1_a3_representation import _RecordingBus


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["owner", "session", "none"])
async def test_post_commit_result_boundary(graph, revocation):
    svc, store, ctx, rt, lease = await admitted(graph)
    sessions, _, _ = graph
    bus = _RecordingBus()
    rt._event_publisher = EventBusAgentEventPublisher(bus)
    rt._fresh_lease_interval_seconds = 60
    committed = []
    original = svc.finish_task_scoped_execution

    async def finish(*args, **kwargs):
        revision = await original(*args, **kwargs)
        if kwargs["transition_values"]["state"] == "COMPLETED":
            row = await store.load_execution(ctx.execution_id)
            assert row.state == "COMPLETED" and row.revision == 2
            assert row.owner_instance_id is None
            committed.append(revision)
            if revocation != "none":
                async with sessions() as db:
                    if revocation == "owner":
                        await db.execute(update(User).where(
                            User.id == ctx.identity.user_id).values(status="inactive"))
                    else:
                        await db.execute(update(AgentSessionRecord).where(
                            AgentSessionRecord.id == ctx.session_id).values(status="CANCELLED"))
                    await db.commit()
        return revision

    svc.finish_task_scoped_execution = finish
    if revocation == "none":
        result = await rt.execute(ctx, durable_revision=1, renewable_lease=lease)
        assert result.state is AgentLoopState.COMPLETED
    else:
        with pytest.raises(LeaseAuthorityConflictError):
            await rt.execute(ctx, durable_revision=1, renewable_lease=lease)
    row = await store.load_execution(ctx.execution_id)
    assert committed == [2]
    assert row.state == "COMPLETED" and row.revision == 2 and row.result
    assert row.owner_instance_id is None and row.lease_expires_at is None
    assert "_uar_runner_claim" not in row.context_state
    budget = await svc.get_budget(ctx.task_id)
    assert budget.active_executions == 0 and budget.used_inference_calls == 1
    events = [e for e in bus.events if e.event_name == AgentEventName.EXECUTION_COMPLETED]
    assert len(events) == int(revocation == "none")
    if events:
        assert events[0].session_id == ctx.session_id
        assert events[0].turn_id == ctx.correlation_id
        assert events[0].payload["correlation"]["execution_id"] == ctx.execution_id
