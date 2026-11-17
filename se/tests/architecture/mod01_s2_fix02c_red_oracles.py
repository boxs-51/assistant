"""S2-FIX-02C explicit RED oracles for durable turn and revoke races.

Do not auto-collect this file. Expected RED cases document gaps requiring
persistent transactional authority, not a process-local replacement for SQL.
"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from se.src.application.messages.service import CanonicalMessageService
from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow
from se.tests.architecture.mod01_s2_fix02a_admission_red_oracles import (
    registered_pipeline, request_event,
)


async def _sqlite_message_snapshot(*, changed=False):
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        attrs = dict(
            session_id="s2-fix02c-session",
            owner_user_id="synthetic-owner",
            organization_id=None,
            turn_id="synthetic-duplicate-turn",
        )
        await service.persist_request_messages(
            **attrs,
            messages=[{"role": "user", "content": "first synthetic payload"}],
        )
        await service.persist_request_messages(
            **attrs,
            messages=[{
                "role": "user",
                "content": "changed synthetic payload" if changed
                else "first synthetic payload",
            }],
        )
        async with _Uow(sessions) as uow:
            return await uow.sessions.get_messages_by_session_id(
                "s2-fix02c-session"
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_identical_turn_redelivery_is_exactly_once_in_real_sqlite():
    messages = await _sqlite_message_snapshot()
    assert len(messages) == 1, "Same turn replay created a second durable Message"


@pytest.mark.asyncio
async def test_same_turn_with_changed_payload_never_adds_second_durable_message():
    messages = await _sqlite_message_snapshot(changed=True)
    assert len(messages) == 1, "Conflicting turn replay mutated persisted history"
    assert messages[0].content["data"] == "first synthetic payload"


@pytest.mark.asyncio
async def test_new_admission_ticket_for_same_turn_cannot_double_persist():
    pipeline = await registered_pipeline()
    dispatcher = asyncio.create_task(pipeline.dispatcher.start())
    try:
        first = request_event()
        await asyncio.wait_for(pipeline.bus.publish(first), 3)
        # EventBus cache is intentionally unavailable; same transport event ID
        # may be redelivered after a process restart or broker recovery.
        await asyncio.wait_for(pipeline.bus.publish(first.model_copy(deep=True)), 3)
        assert pipeline.uow.commits == 1
        assert len(pipeline.repo.added_messages) == 1
    finally:
        await pipeline.dispatcher.shutdown()
        dispatcher.cancel()
        await asyncio.gather(dispatcher, return_exceptions=True)


@pytest.mark.asyncio
async def test_revocation_during_sql_writer_prevents_stale_admission_commit():
    pipeline = await registered_pipeline()
    writer_entered = asyncio.Event()
    release_writer = asyncio.Event()
    original = pipeline.session.message_service.persist_request_messages

    async def blocked_writer(**kwargs):
        writer_entered.set()
        await release_writer.wait()
        return await original(**kwargs)

    pipeline.session.message_service.persist_request_messages = blocked_writer
    dispatcher = asyncio.create_task(pipeline.dispatcher.start())
    publishing = pipeline.bus.publish(request_event())
    try:
        await asyncio.wait_for(writer_entered.wait(), 3)
        pipeline.container.authorization_service.is_allowed.return_value = False
        release_writer.set()
        await asyncio.wait_for(publishing, 3)
        assert pipeline.uow.commits == 0
        assert not pipeline.repo.added_messages
    finally:
        release_writer.set()
        await asyncio.gather(publishing, return_exceptions=True)
        await pipeline.dispatcher.shutdown()
        dispatcher.cancel()
        await asyncio.gather(dispatcher, return_exceptions=True)


@pytest.mark.asyncio
async def test_parallel_independent_admissions_same_turn_are_transactionally_unique():
    pipeline = await registered_pipeline()
    dispatcher = asyncio.create_task(pipeline.dispatcher.start())
    try:
        event = request_event()
        first, second = pipeline.bus.publish(event), pipeline.bus.publish(
            event.model_copy(deep=True)
        )
        await asyncio.wait_for(asyncio.gather(first, second), 3)
        assert pipeline.uow.commits == 1
        assert len(pipeline.repo.added_messages) == 1
    finally:
        await pipeline.dispatcher.shutdown()
        dispatcher.cancel()
        await asyncio.gather(dispatcher, return_exceptions=True)



@pytest.mark.asyncio
async def test_replayed_assistant_response_is_not_appended_twice_in_sqlite():
    engine, sessions = await _database()
    try:
        async with _Uow(sessions) as uow:
            await uow.sessions.create_session(
                session_id="s2-fix02c-response-session",
                user_id="synthetic-owner",
                organization_id=None,
            )
            await uow.commit()
        service = CanonicalMessageService(lambda: _Uow(sessions))
        fields = dict(
            session_id="s2-fix02c-response-session",
            role="assistant",
            content="synthetic stable assistant reply",
            turn_id="synthetic-response-turn",
            owner_user_id="synthetic-owner",
        )
        await service.persist_message(**fields)
        await service.persist_message(**fields)
        async with _Uow(sessions) as uow:
            messages = await uow.sessions.get_messages_by_session_id(
                "s2-fix02c-response-session"
            )
        assert len(messages) == 1, "Replayed provider result appended a second Assistant message"
    finally:
        await engine.dispose()
