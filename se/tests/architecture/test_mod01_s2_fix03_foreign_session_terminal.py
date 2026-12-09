"""S2-FIX-03 RED-first: foreign-session terminal response and no disclosure.

These tests run the real Workflow/Session/EventDispatcher and Gateway bridge.
UoW repository and identity are synthetic; PostgreSQL network acceptance is separate.
"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.event import BaseEvent
from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy
from se.tests.transport.test_r2_1_failure_transport import _Request
from se.tests.architecture.mod01_s2_fix02a_admission_red_oracles import (
    registered_pipeline, request_event,
)
from se.tests.architecture.test_mod01_s2_server_agent_policy import policy


FOREIGN_OWNER = "SYNTHETIC_FOREIGN_OWNER_SECRET"
FOREIGN_SESSION = "synthetic-foreign-session"


def foreign_pipeline(pipeline):
    pipeline.repo.session = SimpleNamespace(
        id=FOREIGN_SESSION,
        user_id=FOREIGN_OWNER,
        organization_id="synthetic-other-org",
        messages=[],
        attachments=[],
    )
    return pipeline


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_foreign_session_gateway_has_one_sanitized_terminal(stream):
    pipeline = foreign_pipeline(await registered_pipeline())
    failures = []
    loaded = []
    async def observe_failure(event):
        failures.append(event)
    async def observe_loaded(event):
        loaded.append(event)
    pipeline.bus.subscribe("provider.failed", observe_failure)
    pipeline.bus.subscribe("session.event.loaded", observe_loaded)
    baseline_failure_handlers = tuple(pipeline.registry.get_handlers("provider.failed"))
    dispatcher_task = asyncio.create_task(pipeline.dispatcher.start())
    body = {
        "model": "mock",
        "session_id": FOREIGN_SESSION,
        "messages": [{"role": "user", "content": "synthetic request"}],
        "agent_enabled": True,
        "config": {"stream": stream},
    }
    try:
        call = chat_completions_proxy(
            _Request(body),
            identity=Identity(auth_type="guest", user_id="synthetic-owner"),
            event_bus=pipeline.bus,
            config=SimpleNamespace(provider=SimpleNamespace(timeout=5)),
            container=pipeline.container,
        )
        if stream:
            response = await asyncio.wait_for(call, timeout=2.0)
            frames = await asyncio.wait_for(
                collect_stream(response), timeout=0.65,
            )
            data_frames = [
                json.loads(frame[6:]) for frame in frames
                if frame.startswith("data: ") and frame != "data: [DONE]\n\n"
            ]
            assert len(data_frames) == 1
            terminal = data_frames[0]
            assert frames.count("data: [DONE]\n\n") == 1
            assert frames[-1] == "data: [DONE]\n\n"
            assert FOREIGN_OWNER not in repr(frames)
            assert FOREIGN_SESSION not in repr(frames)
        else:
            with pytest.raises(HTTPException) as error:
                await asyncio.wait_for(call, timeout=0.65)
            assert error.value.status_code == 404
            terminal = error.value.detail
        assert terminal["error_code"] == "SESSION_NOT_ACCESSIBLE"
        assert terminal["failure_domain"] == "SESSION_ACCESS"
        assert terminal["retryable"] is False
        assert FOREIGN_OWNER not in repr(terminal)
        assert FOREIGN_SESSION not in repr(terminal)
        assert "synthetic-other-org" not in repr(terminal)
        # The Gateway must unsubscribe its per-request failure handler.
        assert tuple(pipeline.registry.get_handlers("provider.failed")) == baseline_failure_handlers
        assert pipeline.uow.commits == 0
        assert not pipeline.repo.added_messages
        assert len(failures) == 1
        assert failures[0].session_id == FOREIGN_SESSION
        assert failures[0].turn_id
        assert not loaded
        pipeline.container.agent_runtime.execute.assert_not_awaited()
    finally:
        await pipeline.dispatcher.shutdown()
        dispatcher_task.cancel()
        await asyncio.gather(dispatcher_task, return_exceptions=True)


async def collect_stream(response):
    return [frame async for frame in response.body_iterator]


@pytest.mark.asyncio
async def test_foreign_session_denial_does_not_bypass_sql_writer_or_load_context():
    pipeline = foreign_pipeline(await registered_pipeline())
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())
    event = request_event()
    event.session_id = FOREIGN_SESSION
    event.payload["_server_route"] = {
        "enforced": True,
        "agent_id": "agent-coordinator",
        "version": "mod01-s2-v1",
    }
    await pipeline.session._persist_admitted_request(event)
    events = [
        call.args[0] for call in pipeline.session.event_bus.publish.await_args_list
    ]
    assert len(events) == 1
    assert events[0].event_name == "provider.failed"
    assert events[0].payload["status_code"] == 404
    assert events[0].payload["error_code"] == "SESSION_NOT_ACCESSIBLE"
    assert events[0].turn_id == event.turn_id
    assert events[0].payload["retryable"] is False
    assert FOREIGN_OWNER not in repr(events[0].payload)
    assert FOREIGN_SESSION not in repr(events[0].payload)
    assert pipeline.uow.commits == 0
    assert not pipeline.repo.added_messages


@pytest.mark.asyncio
async def test_legacy_foreign_session_denial_preserves_previous_silent_contract():
    pipeline = foreign_pipeline(await registered_pipeline())
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())
    pipeline.container.config.agent.selection_policy = policy(mode="LEGACY")
    event = request_event(mode="DIRECT")
    event.session_id = FOREIGN_SESSION
    await pipeline.session._persist_admitted_request(event)
    pipeline.session.event_bus.publish.assert_not_awaited()
    assert pipeline.uow.commits == 0
    assert not pipeline.repo.added_messages


@pytest.mark.asyncio
async def test_enforced_foreign_session_sqlite_transaction_preserves_history():
    """Real SQLite fixture: foreign-owner denial never inserts a message."""
    from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow
    from se.src.runtimes.session.runtime import SessionRuntime
    from se.tests.architecture.test_phase2 import FakeBus

    engine, sessions = await _database()
    try:
        async with _Uow(sessions) as uow:
            await uow.sessions.create_session(
                session_id=FOREIGN_SESSION,
                user_id=FOREIGN_OWNER,
                organization_id=None,
            )
            await uow.commit()
        bus = FakeBus()
        runtime = SessionRuntime()
        runtime.uow_factory = lambda: _Uow(sessions)
        runtime.event_bus = bus
        event = request_event()
        event.session_id = FOREIGN_SESSION
        event.payload["_server_route"] = {"enforced": True}
        await runtime._persist_admitted_request(event)

        assert len(bus.published) == 1
        assert bus.published[0].event_name == "provider.failed"
        assert bus.published[0].payload["error_code"] == "SESSION_NOT_ACCESSIBLE"
        async with _Uow(sessions) as uow:
            retained = await uow.sessions.get_by_id(FOREIGN_SESSION)
            assert retained is not None
            assert retained.user_id == FOREIGN_OWNER
            assert await uow.sessions.get_messages_by_session_id(FOREIGN_SESSION) == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_foreign_session_failures_are_one_per_turn_and_not_cross_correlated():
    pipeline = foreign_pipeline(await registered_pipeline())
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())
    for turn in ("synthetic-turn-A", "synthetic-turn-B"):
        event = request_event()
        event.session_id = FOREIGN_SESSION
        event.turn_id = turn
        event.payload["_server_route"] = {"enforced": True}
        await pipeline.session._persist_admitted_request(event)
    failures = [
        call.args[0] for call in pipeline.session.event_bus.publish.await_args_list
    ]
    assert [event.turn_id for event in failures] == [
        "synthetic-turn-A", "synthetic-turn-B",
    ]
    assert [event.event_name for event in failures] == [
        "provider.failed", "provider.failed",
    ]
    assert all(event.payload["error_code"] == "SESSION_NOT_ACCESSIBLE" for event in failures)
    assert pipeline.uow.commits == 0
    assert not pipeline.repo.added_messages


@pytest.mark.asyncio
async def test_direct_route_with_enforced_config_does_not_change_legacy_denial():
    pipeline = foreign_pipeline(await registered_pipeline())
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())
    event = request_event(mode="DIRECT")
    event.session_id = FOREIGN_SESSION
    await pipeline.session._persist_admitted_request(event)
    pipeline.session.event_bus.publish.assert_not_awaited()
    assert pipeline.uow.commits == 0


@pytest.mark.asyncio
async def test_enforced_foreign_asset_denial_is_not_mislabeled_as_foreign_session():
    """An owned Session with a foreign asset must not return Session-not-accessible."""
    from se.tests.architecture.test_f4_message_asset_integration import (
        _database, _Uow, _seed_asset, _image,
    )
    from se.src.runtimes.session.runtime import SessionRuntime
    from se.tests.architecture.test_phase2 import FakeBus

    engine, sessions = await _database()
    try:
        await _seed_asset(
            sessions,
            asset_id="asset-foreign",
            owner=FOREIGN_OWNER,
            filename="foreign.png",
            mime_type="image/png",
        )
        async with _Uow(sessions) as uow:
            await uow.sessions.create_session(
                session_id="synthetic-owned-session",
                user_id="synthetic-owner",
                organization_id=None,
            )
            await uow.commit()
        bus = FakeBus()
        runtime = SessionRuntime()
        runtime.uow_factory = lambda: _Uow(sessions)
        runtime.event_bus = bus
        event = request_event()
        event.session_id = "synthetic-owned-session"
        event.payload["_server_route"] = {"enforced": True}
        event.payload["request_body"]["messages"] = [
            {"role": "user", "content": [_image("asset-foreign")]},
        ]
        await runtime._persist_admitted_request(event)
        assert len(bus.published) == 1
        failed = bus.published[0]
        assert failed.event_name == "provider.failed"
        assert failed.payload["error_code"] == "ASSET_NOT_ACCESSIBLE"
        assert failed.payload["failure_domain"] == "MESSAGE_ASSET"
        assert failed.payload["status_code"] == 404
        assert FOREIGN_OWNER not in repr(failed.payload)
        async with _Uow(sessions) as uow:
            kept = await uow.sessions.get_by_id("synthetic-owned-session")
            assert kept.user_id == "synthetic-owner"
            assert await uow.sessions.get_messages_by_session_id(
                "synthetic-owned-session"
            ) == []
            assert await uow.assets.list_references_for_file("asset-foreign") == []
    finally:
        await engine.dispose()
