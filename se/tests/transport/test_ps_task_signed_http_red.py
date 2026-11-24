"""PS-01.01 signed JWT HTTP readback; isolated SQL, no executor effects."""
import httpx
import pytest
from sqlalchemy import insert, update
from se.tests.e2e.test_sbx3_direct_capability_real_jwt_auth import (
    real_jwt_gateway, _MEMBER_ID, _ADMIN_ID,
)
from se.src.agent.registry import AgentRegistry
from se.src.infrastructure.storage.models.sql.agent import AgentSessionRecord, AgentTaskRecord
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.transport.gateway.api.v1.multi_agent_router import router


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
