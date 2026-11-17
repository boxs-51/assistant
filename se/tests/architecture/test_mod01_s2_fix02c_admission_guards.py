"""CI-green process-local admission race/restart controls for S2-FIX-02C."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from se.tests.architecture.mod01_s2_fix02a_admission_red_oracles import (
    registered_pipeline, request_event,
)
@pytest.mark.asyncio
async def test_parallel_replay_of_same_bearer_ticket_reaches_writer_only_once():
    pipeline = await registered_pipeline()
    events = []
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())

    async def issue(command):
        events.append(command)
        await asyncio.gather(
            pipeline.session._on_admitted_request(command.model_copy(deep=True)),
            pipeline.session._on_admitted_request(command.model_copy(deep=True)),
        )

    pipeline.workflow.event_bus = SimpleNamespace(publish=issue)
    await pipeline.workflow._on_chat_request_received(request_event())
    assert len(events) == 1
    assert pipeline.uow.commits == 1
    assert len(pipeline.repo.added_messages) == 1
    failures = [
        call.args[0] for call in pipeline.session.event_bus.publish.await_args_list
        if call.args[0].event_name == "provider.failed"
    ]
    assert len(failures) == 1
    assert failures[0].payload["error_code"] == "AGENT_ADMISSION_REQUIRED"



@pytest.mark.asyncio
async def test_grant_revoked_before_ticket_consumption_fails_closed():
    pipeline = await registered_pipeline()
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())

    async def issue(command):
        pipeline.container.authorization_service.is_allowed.return_value = False
        await pipeline.session._on_admitted_request(command)

    pipeline.workflow.event_bus = SimpleNamespace(publish=issue)
    await pipeline.workflow._on_chat_request_received(request_event())
    assert pipeline.uow.commits == 0
    assert not pipeline.repo.added_messages
    assert any(
        call.args[0].event_name == "provider.failed"
        for call in pipeline.session.event_bus.publish.await_args_list
    )



@pytest.mark.asyncio
async def test_restart_drops_pending_admission_without_sql_side_effects():
    pipeline = await registered_pipeline()
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())

    async def restart_before_consume(command):
        await pipeline.workflow.stop()
        await pipeline.session._on_admitted_request(command)

    pipeline.workflow.event_bus = SimpleNamespace(
        publish=restart_before_consume,
        unsubscribe=lambda *_: None,
    )
    await pipeline.workflow._on_chat_request_received(request_event())
    assert pipeline.uow.commits == 0
    assert not pipeline.repo.added_messages
    assert not pipeline.workflow._pending_chat_admissions
    failures = [
        call.args[0] for call in pipeline.session.event_bus.publish.await_args_list
        if call.args[0].event_name == "provider.failed"
    ]
    assert len(failures) == 1
    assert failures[0].payload["error_code"] == "AGENT_ADMISSION_REQUIRED"
