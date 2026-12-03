"""UAR-01B1: renewable fresh taskless lease SQL authority, isolated SQLite."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from se.src.infrastructure.storage.models.sql.agent.execution import AgentExecutionRecord
from se.src.runtimes.agent.persistence import DurableAgentStore, LeaseAuthorityConflictError
from se.tests.integration.test_r12_c_execution_lease_authority import _Uow


@pytest_asyncio.fixture
async def store(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path / "lease.sqlite").as_posix())
    async with engine.begin() as conn:
        await conn.run_sync(AgentExecutionRecord.__table__.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield DurableAgentStore(lambda: _Uow(sessions))
    finally:
        await engine.dispose()


def values():
    return {"id": "fresh", "session_id": "s", "agent_id": "a",
            "correlation_id": "c", "request": {"prompt": "test"}}


def now():
    return datetime.now(timezone.utc)


async def create(store, owner="worker-a"):
    return await store.create_leased_taskless_execution(
        values(), owner_instance_id=owner, lease_seconds=30)


def fence(row):
    return {"owner_instance_id": row.owner_instance_id,
            "lease_generation": row.lease_generation}


@pytest.mark.asyncio
async def test_atomic_create_and_competing_owner(store):
    async def attempt(owner):
        try:
            return await create(store, owner)
        except LeaseAuthorityConflictError as exc:
            return exc
    results = await asyncio.gather(attempt("worker-a"), attempt("worker-b"))
    winners = [r for r in results if not isinstance(r, LeaseAuthorityConflictError)]
    assert len(winners) == 1
    row = await store.load_execution("fresh")
    assert row.state == "RUNNING" and row.revision == 1
    assert row.task_id is None and row.branch_id is None
    assert row.owner_instance_id == winners[0].owner_instance_id
    assert row.lease_generation == 1 and row.lease_expires_at > now()


@pytest.mark.asyncio
async def test_renewed_generation_can_checkpoint_and_terminalize(store):
    row = await create(store)
    old = fence(row)
    renewed = await store.renew_execution_lease(
        row.id, **old, now_utc=now(), new_lease_expires_at=now() + timedelta(seconds=90))
    assert renewed.lease_generation == row.lease_generation
    assert renewed.revision == 1
    await store.update_checkpoint(row.id, {"transcript": [{"role": "user", "content": "test"}]},
                                  fresh_lease=old)
    final = await store.compare_and_set_execution(row.id, 1, {
        "state": "COMPLETED", "completed_at": now(), "result": {"ok": True}},
        fresh_lease=old)
    assert final.revision == 2 and final.state == "COMPLETED"
    assert final.owner_instance_id is None and final.lease_expires_at is None
    assert final.lease_generation == 1
    assert final.transcript == [{"role": "user", "content": "test"}]
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(row.id, {"transcript": []}, fresh_lease=old)
@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["wrong_owner", "wrong_generation", "expired"])
async def test_stale_fence_cannot_write_or_finish(store, reason):
    row = await create(store)
    bad = fence(row)
    if reason == "wrong_owner":
        bad["owner_instance_id"] = "worker-b"
    elif reason == "wrong_generation":
        bad["lease_generation"] += 1
    else:
        # Advance authoritative mutation time, without sleeping or editing SQL.
        from unittest.mock import patch
        with patch("se.src.runtimes.agent.persistence._utc_now", return_value=now() + timedelta(seconds=60)):
            with pytest.raises(LeaseAuthorityConflictError):
                await store.update_checkpoint(row.id, {"transcript": []}, fresh_lease=bad)
            with pytest.raises(LeaseAuthorityConflictError):
                await store.compare_and_set_execution(row.id, 1, {"state": "FAILED"}, fresh_lease=bad)
        loaded = await store.load_execution(row.id)
        assert loaded.state == "RUNNING" and loaded.revision == 1 and loaded.transcript is None
        return
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(row.id, {"transcript": []}, fresh_lease=bad)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.compare_and_set_execution(row.id, 1, {"state": "FAILED"}, fresh_lease=bad)
    loaded = await store.load_execution(row.id)
    assert loaded.state == "RUNNING" and loaded.revision == 1 and loaded.transcript is None


@pytest.mark.asyncio
async def test_fresh_lease_cannot_mutate_identity_or_skip_waiting_authority(store):
    row = await create(store)
    for payload in [{"state": "WAITING"}, {"state": "COMPLETED", "lease_generation": 99},
                    {"state": "COMPLETED", "session_id": "foreign"}]:
        with pytest.raises(ValueError):
            await store.compare_and_set_execution(row.id, 1, payload, fresh_lease=fence(row))
    with pytest.raises(ValueError):
        await store.update_checkpoint(row.id, {"owner_instance_id": "worker-b"}, fresh_lease=fence(row))
    loaded = await store.load_execution(row.id)
    assert loaded.state == "RUNNING" and loaded.owner_instance_id == "worker-a"


@pytest.mark.asyncio
async def test_create_rejects_task_or_caller_lease_fields(store):
    for extra in [{"task_id": "task"}, {"branch_id": "branch"}, {"owner_instance_id": "forged"},
                  {"state": "COMPLETED"}, {"lease_generation": 99}]:
        with pytest.raises(ValueError):
            await store.create_leased_taskless_execution({**values(), **extra},
                owner_instance_id="worker-a", lease_seconds=30)
    assert await store.load_execution("fresh") is None

@pytest.mark.asyncio
async def test_heartbeat_renews_while_runner_is_active(store):
    from se.src.runtimes.agent.lease_heartbeat import FreshExecutionLeaseHeartbeat

    row = await create(store)
    renewed = asyncio.Event()
    cancel = asyncio.Event()
    original = store.renew_fresh_execution_lease

    async def renew(*args, **kwargs):
        result = await original(*args, **kwargs)
        renewed.set()
        return result

    store.renew_fresh_execution_lease = renew
    heartbeat = FreshExecutionLeaseHeartbeat(
        store, row.id, **fence(row), lease_seconds=30, interval_seconds=0.01)

    async def runner():
        await asyncio.wait_for(renewed.wait(), 3)
        return "done"

    assert await heartbeat.run(runner, cancellation_event=cancel) == "done"
    assert not cancel.is_set()
    loaded = await store.load_execution(row.id)
    assert loaded.lease_generation == 1 and loaded.revision == 1
    assert loaded.lease_expires_at > row.lease_expires_at
    assert not any(t.get_name() == "agent-lease-heartbeat:fresh" for t in asyncio.all_tasks())


@pytest.mark.asyncio
async def test_heartbeat_loss_cancels_runner_without_terminal_write(store):
    from se.src.runtimes.agent.lease_heartbeat import FreshExecutionLeaseHeartbeat

    row = await create(store)
    stopped = asyncio.Event()
    cancel = asyncio.Event()
    takeover = asyncio.Event()
    original = store.renew_fresh_execution_lease

    async def renew(*args, **kwargs):
        await takeover.wait()
        return await original(*args, **kwargs)

    store.renew_fresh_execution_lease = renew
    heartbeat = FreshExecutionLeaseHeartbeat(
        store, row.id, **fence(row), lease_seconds=30, interval_seconds=0.01)

    async def runner():
        try:
            await store.release_execution_lease(row.id, **fence(row))
            await store.acquire_execution_lease(row.id, owner_instance_id="worker-b",
                now_utc=now(), lease_expires_at=now() + timedelta(seconds=30))
            takeover.set()
            await asyncio.Event().wait()
        finally:
            stopped.set()

    with pytest.raises(LeaseAuthorityConflictError):
        await asyncio.wait_for(heartbeat.run(runner, cancellation_event=cancel), 5)
    assert cancel.is_set() and stopped.is_set()
    loaded = await store.load_execution(row.id)
    assert loaded.state == "RUNNING" and loaded.revision == 1
    assert loaded.owner_instance_id == "worker-b" and loaded.lease_generation == 2


@pytest.mark.asyncio
async def test_heartbeat_invalid_initial_fence_never_starts_runner(store):
    from se.src.runtimes.agent.lease_heartbeat import FreshExecutionLeaseHeartbeat
    from unittest.mock import AsyncMock

    row = await create(store)
    runner = AsyncMock()
    cancel = asyncio.Event()
    heartbeat = FreshExecutionLeaseHeartbeat(
        store, row.id, owner_instance_id="wrong", lease_generation=1,
        lease_seconds=30, interval_seconds=0.01)
    with pytest.raises(LeaseAuthorityConflictError):
        await heartbeat.run(runner, cancellation_event=cancel)
    runner.assert_not_called()
    assert cancel.is_set()

@pytest.mark.asyncio
async def test_fresh_renewal_uses_time_after_writer_lock(store):
    from unittest.mock import patch
    from se.src.infrastructure.storage.repositories.agent import AgentRepository

    row = await create(store)
    original = AgentRepository.lock_fresh_taskless_execution_lease
    locked = False

    async def lock(repo, *args, **kwargs):
        nonlocal locked
        record = await original(repo, *args, **kwargs)
        locked = True
        return record

    def wall_clock():
        return row.lease_expires_at + timedelta(seconds=1) if locked else now()

    with patch.object(AgentRepository, "lock_fresh_taskless_execution_lease", lock):
        with patch("se.src.runtimes.agent.persistence._utc_now", side_effect=wall_clock):
            with pytest.raises(LeaseAuthorityConflictError):
                await store.renew_fresh_execution_lease(row.id, **fence(row), lease_seconds=30)
    loaded = await store.load_execution(row.id)
    assert locked and loaded.lease_expires_at == row.lease_expires_at
    assert loaded.lease_generation == 1 and loaded.revision == 1


@pytest.mark.asyncio
async def test_fresh_renewal_preserves_semantic_revision(store):
    row = await create(store)
    await asyncio.sleep(0.01)
    renewed = await store.renew_fresh_execution_lease(
        row.id, **fence(row), lease_seconds=30)
    assert renewed.lease_expires_at > row.lease_expires_at
    assert renewed.revision == row.revision and renewed.lease_generation == row.lease_generation

@pytest.mark.asyncio
async def test_legacy_taskless_lease_cannot_use_fresh_authority(store):
    from se.src.runtimes.agent.lease_heartbeat import FreshExecutionLeaseHeartbeat
    from unittest.mock import AsyncMock

    await store.save_execution({**values(), "state": "RUNNING", "revision": 1})
    row = await store.acquire_execution_lease("fresh", owner_instance_id="legacy-worker",
        now_utc=now(), lease_expires_at=now() + timedelta(seconds=30))
    with pytest.raises(LeaseAuthorityConflictError):
        await store.renew_fresh_execution_lease(row.id, **fence(row), lease_seconds=30)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.update_checkpoint(row.id, {"transcript": []}, fresh_lease=fence(row))
    runner = AsyncMock()
    heartbeat = FreshExecutionLeaseHeartbeat(store, row.id, **fence(row),
        lease_seconds=30, interval_seconds=0.01)
    with pytest.raises(LeaseAuthorityConflictError):
        await heartbeat.run(runner, cancellation_event=asyncio.Event())
    runner.assert_not_called()


@pytest.mark.asyncio
async def test_reacquired_lease_cannot_reuse_fresh_generation_contract(store):
    row = await create(store)
    await store.release_execution_lease(row.id, **fence(row))
    replacement = await store.acquire_execution_lease(row.id, owner_instance_id="other",
        now_utc=now(), lease_expires_at=now() + timedelta(seconds=30))
    with pytest.raises(LeaseAuthorityConflictError):
        await store.renew_fresh_execution_lease(row.id, **fence(replacement), lease_seconds=30)
    with pytest.raises(LeaseAuthorityConflictError):
        await store.compare_and_set_execution(row.id, 1, {"state": "COMPLETED"},
            fresh_lease=fence(replacement))
