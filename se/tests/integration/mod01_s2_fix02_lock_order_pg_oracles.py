"""FIX-02 lock-order PostgreSQL two-transaction oracles (explicit opt-in only).

The RED case demonstrates the current Session->Receipt vs Receipt->Session
lock cycle. The model GREEN case proves only SQL lock ordering, NOT that
CanonicalMessageService was patched. NEVER run on non-S2 test databases.
The shared isolated_postgres() fixture attests ownership + emptiness before
any fixture DDL; otherwise these tests skip or fail closed.
"""
from __future__ import annotations

import asyncio
import time

import pytest
from sqlalchemy import text

from se.src.application.messages.service import CanonicalMessageService
from se.tests.architecture.test_f4_message_asset_integration import _Uow
from se.tests.integration.mod01_s2_fix02c_durable_pg_red_oracles import (
    _seed_user_and_session,
    isolated_postgres,
)

SESSION = "s2-pg-synthetic-session"
TURN = "s2-pg-lock-order-turn"
PARAMS = {"sid": SESSION, "tid": TURN}
SESSION_LOCK = (
    "SELECT id FROM sessions WHERE id=:sid FOR UPDATE"
)
RECEIPT_LOCK = (
    "UPDATE chat_turn_receipts SET updated_at=updated_at "
    "WHERE session_id=:sid AND turn_id=:tid RETURNING turn_id"
)
RECEIPT_FOR_UPDATE = (
    "SELECT turn_id FROM chat_turn_receipts "
    "WHERE session_id=:sid AND turn_id=:tid FOR UPDATE"
)
SESSION_INCREMENT = (
    "UPDATE sessions SET next_message_sequence=next_message_sequence+1 "
    "WHERE id=:sid RETURNING next_message_sequence"
)


async def _seed(factory):
    await _seed_user_and_session(factory)
    service = CanonicalMessageService(lambda: _Uow(factory))
    result = await service.persist_request_messages(
        session_id=SESSION,
        owner_user_id="s2-pg-synthetic-owner",
        organization_id=None,
        messages=[{"role": "user", "content": "synthetic lock-order fixture"}],
        turn_id=TURN,
        durable_turn=True,
        policy_fingerprint="a" * 64,
        agent_id="agent-coordinator",
    )
    assert result.created


async def _snapshot(factory):
    async with factory() as conn:
        data = (await conn.execute(text(
            "SELECT (SELECT next_message_sequence FROM sessions WHERE id=:sid),"
            "(SELECT count(*) FROM messages WHERE session_id=:sid),"
            "(SELECT count(*) FROM chat_turn_receipts "
            " WHERE session_id=:sid AND turn_id=:tid),"
            "(SELECT count(*) FROM chat_turn_outputs "
            " WHERE session_id=:sid AND turn_id=:tid)"
        ), PARAMS)).one()
        await conn.rollback()
        return tuple(data)


async def _pid(conn):
    isolation = str(
        (await conn.execute(text("SHOW transaction_isolation"))).scalar_one()
    ).lower()
    assert isolation == "read committed", (
        "PG lock-order oracle requires READ COMMITTED isolation"
    )
    return int((await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one())


async def _wait_blocked(observer, *, waiter, blocker, seconds=3.0):
    """Barrier is proven by PostgreSQL's lock graph, not a guessed sleep."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        blocked_by = (await observer.execute(
            text("SELECT pg_blocking_pids(:pid)"), {"pid": waiter}
        )).scalar_one()
        if blocker in blocked_by:
            return
        await asyncio.sleep(0.05)
    pytest.fail(
        "LOCK_GRAPH_NOT_OBSERVED: transaction interleaving was not proved",
        pytrace=False,
    )


def _sqlstate(exc):
    obj = exc
    for _ in range(4):
        if obj is None:
            break
        value = getattr(obj, "sqlstate", None) or getattr(obj, "pgcode", None)
        if value:
            return str(value)
        obj = getattr(obj, "orig", None) or getattr(obj, "__cause__", None)
    return type(exc).__name__


async def _red_cycle(factory):
    original = await _snapshot(factory)
    async with factory() as request, factory() as assistant, factory() as observer:
        req_pid, out_pid = await _pid(request), await _pid(assistant)
        assert req_pid != out_pid, "requires two distinct PG backends"
        assert (await request.execute(text(SESSION_LOCK), PARAMS)).scalar_one() == SESSION
        assert (await assistant.execute(
            text(RECEIPT_LOCK), PARAMS
        )).scalar_one() == TURN

        # Durable request holds Session and waits for Assistant's Receipt.
        waiting_req = asyncio.create_task(
            request.execute(text(RECEIPT_FOR_UPDATE), PARAMS)
        )
        try:
            await _wait_blocked(
                observer, waiter=req_pid, blocker=out_pid,
            )
        except BaseException:
            waiting_req.cancel()
            await asyncio.gather(waiting_req, return_exceptions=True)
            await request.rollback()
            await assistant.rollback()
            raise

        # Durable Assistant holds Receipt and waits for request's Session.
        waiting_out = asyncio.create_task(
            assistant.execute(text(SESSION_INCREMENT), PARAMS)
        )
        tasks = {waiting_req: request, waiting_out: assistant}
        done, pending = await asyncio.wait(
            tasks, return_when=asyncio.FIRST_COMPLETED, timeout=12,
        )
        if not done:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await request.rollback()
            await assistant.rollback()
            pytest.fail("LOCK_CYCLE_TIMEOUT: no terminal SQLSTATE", pytrace=False)

        failures = []
        for task in done:
            exc = task.exception()
            if exc is not None:
                failures.append(_sqlstate(exc))
                # Failed transaction must rollback to release its row locks.
                await tasks[task].rollback()

        for task in pending:
            try:
                await asyncio.wait_for(task, timeout=8)
            except Exception as exc:
                failures.append(_sqlstate(exc))
                await tasks[task].rollback()

        await request.rollback()
        await assistant.rollback()

    assert await _snapshot(factory) == original, (
        "RED lock reproduction changed committed Session/turn state"
    )
    return failures


async def _green_model(factory):
    """Correct lock order as a SQL MODEL only; no application writer edits."""
    original = await _snapshot(factory)
    async with factory() as request, factory() as assistant, factory() as observer:
        req_pid, out_pid = await _pid(request), await _pid(assistant)
        assert req_pid != out_pid
        assert (await request.execute(text(SESSION_LOCK), PARAMS)).scalar_one() == SESSION

        # The Assistant MUST block on Session before acquiring any Receipt lock.
        waiting_out = asyncio.create_task(
            assistant.execute(text(SESSION_LOCK), PARAMS)
        )
        try:
            await _wait_blocked(observer, waiter=out_pid, blocker=req_pid)
        except BaseException:
            waiting_out.cancel()
            await asyncio.gather(waiting_out, return_exceptions=True)
            await request.rollback()
            await assistant.rollback()
            raise

        # Request can now lock Receipt and complete without waiting on Assistant.
        assert (await request.execute(text(RECEIPT_LOCK), PARAMS)).scalar_one() == TURN
        await request.commit()
        await asyncio.wait_for(waiting_out, timeout=8)

        # Assistant acquires Receipt only AFTER it owns Session.
        assert (await assistant.execute(text(RECEIPT_LOCK), PARAMS)).scalar_one() == TURN
        await assistant.commit()
    assert await _snapshot(factory) == original


@pytest.mark.asyncio
async def test_pg_red_baseline_request_assistant_reverse_order_must_not_deadlock():
    async with isolated_postgres() as factory:
        await _seed(factory)
        failures = await _red_cycle(factory)
        # A real 40P01 is the EXPECTED RED failure for the current lock graph.
        # 55P03 / 57014 are inconclusive, not a successful deadlock witness.
        assert not any(code in ("55P03", "57014") for code in failures), (
            f"INCONCLUSIVE_LOCK_TIMEOUT: {failures}"
        )
        assert "40P01" not in failures, (
            "EXPECTED_RED: PostgreSQL deadlock_detected 40P01 "
            "from Receipt->Session versus Session->Receipt"
        )
        assert not failures, f"UNEXPECTED_SQL_ERROR: {failures}"


@pytest.mark.asyncio
async def test_pg_green_sql_model_session_first_no_deadlock():
    async with isolated_postgres() as factory:
        await _seed(factory)
        await _green_model(factory)
