"""P1-08C Phase A: isolated SQLite Task authority."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select
from test_ps_p1_08_task_history_red import (
    Uow, create_async_engine, async_sessionmaker, Identity, AgentRegistry,
    MultiAgentCoordinator, DurableAgentStore, User, AgentSessionRecord,
    AgentTaskRecord,
)
from se.src.infrastructure.storage.models.sql.agent import AgentTaskBranchRecord
from se.src.transport.gateway.api.v1 import multi_agent_router as router

@pytest_asyncio.fixture
async def authority(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "authority.sqlite").as_posix())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            for model in (User, AgentSessionRecord, AgentTaskRecord, AgentTaskBranchRecord):
                await conn.run_sync(model.__table__.create)
        async with sessions() as db:
            for uid, state in (("qa-a", "active"), ("qa-b", "active"), ("qa-off", "inactive")):
                await db.execute(User.__table__.insert(), dict(id=uid, email=uid+"@qa.invalid", password_hash="disabled", status=state))
            for sid, owner in (("sa", "qa-a"), ("sb", "qa-b"), ("so", "qa-off")):
                await db.execute(AgentSessionRecord.__table__.insert(), dict(id=sid, owner_user_id=owner))
            for tid, sid, owner in (("valid","sa","qa-a"),("foreign","sb","qa-b"),("orphan","missing","qa-a"),("mismatch","sb","qa-a"),("inactive","so","qa-off")):
                db.add(AgentTaskRecord(id=tid, session_id=sid, created_by=owner,
                    assigned_agent_id="qa-agent", status="ASSIGNED",
                    input={"prompt":"synthetic"}, output={"text":"synthetic"}))
            await db.flush()
            db.add(AgentTaskBranchRecord(branch_id="branch-mismatch",task_id="mismatch",created_by="qa-a",resolution_state="OPEN"))
            await db.commit()
        store = DurableAgentStore(lambda: Uow(sessions))
        c = MultiAgentCoordinator(AgentRegistry(), durable_store=store)
        yield SimpleNamespace(coordinator=c,sessions=sessions,owner=Identity(user_id="qa-a",auth_type="jwt"))
    finally:
        await engine.dispose()

async def denied(call):
    with pytest.raises(HTTPException) as err:
        await call
    assert err.value.status_code in (403, 404), err.value.detail

@pytest.mark.asyncio
async def test_A01_valid_owner(authority):
    task = await router.get_agent_task("valid", authority.coordinator, authority.owner)
    assert task.task_id == "valid" and task.output == {"text":"synthetic"}

@pytest.mark.asyncio
@pytest.mark.parametrize("tid", ["foreign","orphan","mismatch"], ids=["A02_foreign","A03_orphan","A04_mismatch"])
async def test_detail_denial(authority, tid):
    await denied(router.get_agent_task(tid, authority.coordinator, authority.owner))

@pytest.mark.asyncio
async def test_A05_inactive(authority):
    await denied(router.get_agent_task("inactive", authority.coordinator, Identity(user_id="qa-off",auth_type="jwt")))

@pytest.mark.asyncio
@pytest.mark.parametrize("auth_type", ["guest","api_key"])
async def test_A06_non_jwt(authority, auth_type):
    await denied(router.get_agent_task("valid",authority.coordinator,Identity(user_id="qa-a",auth_type=auth_type)))

@pytest.mark.asyncio
async def test_A07_cancel_no_dispatch_or_mutation(authority):
    c = authority.coordinator
    cancel = AsyncMock(side_effect=AssertionError("unauthorized cancel dispatch"))
    c.task_budget_service = SimpleNamespace(cancel_task=cancel)
    query = select(AgentTaskRecord.status, AgentTaskRecord.revision).where(AgentTaskRecord.id == "mismatch")
    async with authority.sessions() as db:
        before = (await db.execute(query)).one()
    try:
        await denied(router.cancel_agent_task("mismatch",c,authority.owner))
    finally:
        async with authority.sessions() as db:
            assert (await db.execute(query)).one() == before
        cancel.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize("by_id", [False,True])
async def test_A08_branch_denial(authority, by_id):
    c = authority.coordinator
    if by_id:
        await denied(router.get_agent_task_branch("branch-mismatch",c,authority.owner))
    else:
        await denied(router.list_agent_task_branches("mismatch",c,authority.owner))

@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["fork","retry","adopt","discard","aggregate"])
async def test_A09_no_executor_dispatch(authority, operation):
    c = authority.coordinator
    executor = AsyncMock(side_effect=AssertionError("unauthorized executor dispatch"))
    setattr(c,operation+"_executor",executor)
    method = {"fork":c.fork_task,"retry":c.retry_task,"adopt":c.adopt_task_branch,
              "discard":c.discard_task_branch,"aggregate":c.aggregate_task_branches}[operation]
    # Gate must reject before inspecting request or dispatching. Not a wire test.
    try:
        with pytest.raises((PermissionError, LookupError)):
            await method("mismatch",object(),authority.owner)
    finally:
        executor.assert_not_awaited()

@pytest.mark.asyncio
async def test_A10_cold_readback(authority):
    cold = MultiAgentCoordinator(AgentRegistry(),durable_store=DurableAgentStore(lambda: Uow(authority.sessions)))
    task = await router.get_agent_task("valid",cold,authority.owner)
    assert task.task_id == "valid" and task.status.value == "ASSIGNED"
    assert not cold._tasks and not cold._sessions and not cold._running_tasks
