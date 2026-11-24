"""Owner-scoped recent Task metadata and cold readback; isolated SQLite."""
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from se.src.domain.schemas.identity import Identity
from se.src.agent.registry import AgentRegistry
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.infrastructure.storage.models.sql.agent import AgentSessionRecord,AgentTaskRecord
from se.src.infrastructure.storage.models.sql.user_data.user import User

class Uow:
    def __init__(self,sessions):self.sessions=sessions
    async def __aenter__(self):
        self.session=self.sessions()
        self.agents=AgentRepository(self.session)
        return self
    async def __aexit__(self,*args):await self.session.close()
    async def commit(self):await self.session.commit()

@pytest.mark.asyncio
async def test_owner_history_cold_bounded_and_metadata_only(tmp_path):
    from se.src.transport.gateway.api.v1 import multi_agent_router as router
    engine=create_async_engine("sqlite+aiosqlite:///"+(tmp_path/"qa.sqlite").as_posix())
    sessions=async_sessionmaker(engine,expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            for model in [User,AgentSessionRecord,AgentTaskRecord]:
                await conn.run_sync(model.__table__.create)
        async with sessions() as db:
            await db.execute(User.__table__.insert(),[
                {"id":"qa-a","email":"a@qa.invalid","password_hash":"disabled"},
                {"id":"qa-b","email":"b@qa.invalid","password_hash":"disabled"}])
            await db.execute(AgentSessionRecord.__table__.insert(),[
                {"id":"sa","owner_user_id":"qa-a"},{"id":"sb","owner_user_id":"qa-b"}])
            for i in range(54):
                db.add(AgentTaskRecord(id=f"task-{i:03}",session_id="sa",created_by="qa-a",
                    assigned_agent_id="qa-agent",status="COMPLETED",input={"prompt":"private"},output={"text":"done"}))
            for tid,sid,owner in [("foreign","sb","qa-b"),("mismatch","sb","qa-a"),("orphan","missing","qa-a")]:
                db.add(AgentTaskRecord(id=tid,session_id=sid,created_by=owner,assigned_agent_id="qa-agent"))
            await db.commit()
        cold=MultiAgentCoordinator(AgentRegistry(),durable_store=DurableAgentStore(lambda:Uow(sessions)))
        owner=Identity(user_id="qa-a",auth_type="jwt")
        result=await router.list_agent_tasks(coordinator=cold,identity=owner)
        assert len(result)==50
        assert [row["task_id"] for row in result]==[f"task-{i:03}" for i in range(53,3,-1)]
        assert all(set(row)=={"task_id","session_id","assigned_agent_id","status","updated_at"} for row in result)
        detail=await router.get_agent_task(result[0]["task_id"],cold,owner)
        assert detail.output=={"text":"done"}
        assert not cold._tasks and not cold._running_tasks
        from fastapi.encoders import jsonable_encoder
        wire=jsonable_encoder(result)
        assert all(isinstance(row["updated_at"],str) for row in wire)
        assert any(route.path=="/v1/multi-agent/tasks" and "GET" in route.methods
                   for route in router.router.routes)
        foreign=await router.list_agent_tasks(coordinator=cold,identity=Identity(user_id="qa-b",auth_type="jwt"))
        assert [r["task_id"] for r in foreign]==["foreign"]
        for identity in [Identity(user_id="qa-a",auth_type="guest"),Identity(user_id="qa-a",auth_type="api_key")]:
            with pytest.raises(HTTPException) as err:await router.list_agent_tasks(coordinator=cold,identity=identity)
            assert err.value.status_code==403
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_history_without_durable_store_fails_closed():
    from se.src.transport.gateway.api.v1 import multi_agent_router as router
    cold=MultiAgentCoordinator(AgentRegistry())
    with pytest.raises(HTTPException) as err:
        await router.list_agent_tasks(coordinator=cold,identity=Identity(user_id="qa",auth_type="jwt"))
    assert err.value.status_code==503
