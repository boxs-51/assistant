"""Runtime admission/result correlation for S2 opt-in SQL Durable Writer."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.config.schemas import AgentSettings
from se.src.runtimes.session.runtime import SessionRuntime
from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow
from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import (
    OWNER, SESSION, snapshot,
)


async def runtime_fixture(*, enabled=True):
    engine, factory = await _database()
    bus = SimpleNamespace(
        subscribe=lambda *_: None,
        unsubscribe=lambda *_: None,
        publish=AsyncMock(),
    )
    container = SimpleNamespace(
        message_service=None,
        config=SimpleNamespace(agent=SimpleNamespace(
            durable_turn_writer_enabled=enabled,
        )),
    )
    runtime = SessionRuntime()
    await runtime.initialize(SimpleNamespace(
        event_bus=bus, uow_factory=lambda: _Uow(factory),
        container=container,
    ))
    return engine, factory, runtime, bus


def admitted_event(*, content="first synthetic input"):
    return BaseEvent(
        event_name="chat.command.persist_admitted",
        session_id=SESSION,
        turn_id="runtime-turn",
        payload={
            "identity": Identity(
                auth_type="api_key", user_id=OWNER
            ).model_dump(),
            "request_body": {
                "messages": [{"role": "user", "content": content}],
                "_chat_execution_mode": "AGENT",
            },
            "_server_route": {
                "enforced": True,
                "agent_id": "agent-coordinator",
                "policy_fingerprint": "a" * 64,
            },
        },
    )


def emitted(bus, name):
    return [
        call.args[0]
        for call in bus.publish.await_args_list
        if call.args[0].event_name == name
    ]


@pytest.mark.asyncio
async def test_runtime_replay_emits_single_safe_terminal_and_no_second_loaded():
    engine, factory, runtime, bus = await runtime_fixture()
    try:
        event = admitted_event()
        await runtime._persist_admitted_request(event)
        await runtime._persist_admitted_request(event.model_copy(deep=True))
        assert len(emitted(bus, "session.event.loaded")) == 1
        failed = emitted(bus, "provider.failed")
        assert len(failed) == 1
        assert failed[0].payload["error_code"] == "TURN_ALREADY_ADMITTED"
        assert failed[0].payload["status_code"] == 409
        assert OWNER not in str(failed[0].payload)
        messages, receipts, _ = await snapshot(factory)
        assert len(messages) == len(receipts) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_runtime_changed_turn_is_sanitized_409_and_does_not_reload():
    engine, factory, runtime, bus = await runtime_fixture()
    try:
        await runtime._persist_admitted_request(admitted_event())
        await runtime._persist_admitted_request(
            admitted_event(content="different synthetic prompt")
        )
        assert len(emitted(bus, "session.event.loaded")) == 1
        failed = emitted(bus, "provider.failed")
        assert len(failed) == 1
        assert failed[0].payload["error_code"] == "TURN_PAYLOAD_CONFLICT"
        assert failed[0].payload["status_code"] == 409
        assert "different synthetic prompt" not in str(failed[0].payload)
        messages, receipts, _ = await snapshot(factory)
        assert len(messages) == len(receipts) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_runtime_provider_replay_uses_one_final_output_sql_slot():
    engine, factory, runtime, bus = await runtime_fixture()
    try:
        await runtime._persist_admitted_request(admitted_event())
        event = BaseEvent(
            event_name="provider.chat.responded",
            session_id=SESSION, turn_id="runtime-turn",
            payload={"response": {"choices": [{
                "message": {"role": "assistant", "content": "result"},
            }]}},
        )
        await runtime._on_provider_responded(event)
        await runtime._on_provider_responded(event.model_copy(deep=True))
        messages, receipts, outputs = await snapshot(factory)
        assert len(messages) == 2
        assert len(receipts) == len(outputs) == 1
        assert outputs[0].output_slot == "assistant.final.0"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_disabled_rollout_gate_keeps_existing_writer_and_no_receipts():
    engine, factory, runtime, bus = await runtime_fixture(enabled=False)
    try:
        await runtime._persist_admitted_request(admitted_event())
        await runtime._persist_admitted_request(admitted_event())
        assert len(emitted(bus, "session.event.loaded")) == 2
        messages, receipts, outputs = await snapshot(factory)
        assert len(messages) == 2
        assert not receipts and not outputs
    finally:
        await engine.dispose()


def test_agent_config_durable_writer_defaults_off_and_legacy_cannot_opt_in():
    assert AgentSettings().durable_turn_writer_enabled is False
    with pytest.raises(ValueError, match="requires ENFORCED"):
        AgentSettings(durable_turn_writer_enabled=True)


@pytest.mark.asyncio
async def test_committed_server_marker_survives_rollout_switch_off_before_output():
    engine, factory, runtime, bus = await runtime_fixture()
    try:
        await runtime._persist_admitted_request(admitted_event())
        loaded = emitted(bus, "session.event.loaded")
        assert len(loaded) == 1
        assert loaded[0].payload["_server_durable_turn"] is True
        # Runtime flag changes after SQL commit. The committed route must
        # still require a durable output, never fallback to legacy.
        runtime.context.container.config.agent.durable_turn_writer_enabled = False
        response = BaseEvent(
            event_name="provider.chat.responded",
            session_id=SESSION, turn_id="runtime-turn",
            payload={
                "_server_durable_turn": loaded[0].payload["_server_durable_turn"],
                "response": {"choices": [{
                    "message": {"role": "assistant", "content": "stable output"},
                }]},
            },
        )
        await runtime._on_provider_responded(response)
        await runtime._on_provider_responded(response.model_copy(deep=True))
        messages, receipts, outputs = await snapshot(factory)
        assert len(messages) == 2
        assert len(receipts) == len(outputs) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_strict_durable_response_missing_receipt_never_falls_back_to_legacy():
    engine, factory, runtime, bus = await runtime_fixture(enabled=False)
    try:
        async with _Uow(factory) as uow:
            await uow.sessions.create_session(
                user_id=OWNER, organization_id=None, session_id=SESSION
            )
            await uow.commit()
        response = BaseEvent(
            event_name="provider.chat.responded",
            session_id=SESSION, turn_id="runtime-turn",
            payload={
                "_server_durable_turn": True,
                "response": {"choices": [{
                    "message": {"role": "assistant", "content": "orphan"},
                }]},
            },
        )
        await runtime._on_provider_responded(response)
        messages, receipts, outputs = await snapshot(factory)
        assert not messages and not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_workflow_final_provider_event_keeps_server_durable_marker(stream):
    from se.src.runtimes.agent.contracts import (
        AgentExecutionResult, AgentLoopState, InferenceMessage,
    )
    from se.tests.architecture.mod01_s2_fix02a_admission_red_oracles import (
        registered_pipeline, request_event,
    )

    pipeline = await registered_pipeline()
    pipeline.workflow.event_bus = SimpleNamespace(publish=AsyncMock())
    pipeline.container.agent_runtime.execute = AsyncMock(return_value=AgentExecutionResult(
        execution_id="durable-output-synthetic-execution",
        agent_id="agent-coordinator",
        state=AgentLoopState.COMPLETED,
        final_message=InferenceMessage(role="assistant", content="durable result"),
    ))
    event = request_event()
    event.payload["_server_durable_turn"] = True
    event.payload["_server_route"] = {
        "enforced": True,
        "agent_id": "agent-coordinator",
        "source": "SERVER_DEFAULT",
        "policy_fingerprint": pipeline.workflow._policy_fingerprint(
            pipeline.container.config.agent.selection_policy
        ),
    }
    await pipeline.workflow._execute_agent(event, {
        "messages": [{"role": "user", "content": "synthetic input"}],
        "config": {"stream": stream},
    })
    published = [
        call.args[0] for call in pipeline.workflow.event_bus.publish.await_args_list
    ]
    final_name = "provider.stream.completed" if stream else "provider.chat.responded"
    finals = [e for e in published if e.event_name == final_name]
    assert len(finals) == 1
    assert finals[0].payload["_server_durable_turn"] is True
    assert not [e for e in published if e.event_name == "provider.failed"]


@pytest.mark.asyncio
async def test_rollout_with_unmigrated_database_returns_sanitized_503():
    from sqlalchemy import text

    engine, factory, runtime, bus = await runtime_fixture()
    try:
        async with engine.begin() as connection:
            await connection.execute(text("DROP TABLE chat_turn_outputs"))
            await connection.execute(text("DROP TABLE chat_turn_receipts"))
        await runtime._persist_admitted_request(admitted_event())
        assert not emitted(bus, "session.event.loaded")
        failed = emitted(bus, "provider.failed")
        assert len(failed) == 1
        assert failed[0].payload["status_code"] == 503
        assert failed[0].payload["error_code"] == "DURABLE_TURN_STORAGE_UNAVAILABLE"
        assert "sql" not in str(failed[0].payload).lower()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_failed_strict_stream_persistence_retains_retry_buffer():
    engine, factory, runtime, bus = await runtime_fixture(enabled=False)
    try:
        async with _Uow(factory) as uow:
            await uow.sessions.create_session(
                user_id=OWNER, organization_id=None, session_id=SESSION
            )
            await uow.commit()
        await runtime._on_stream_chunk(BaseEvent(
            event_name="provider.stream.chunk_emitted",
            session_id=SESSION, turn_id="runtime-turn",
            payload={"chunk": {
                "choices": [{"delta": {"content": "synthetic streamed reply"}}]
            }},
        ))
        key = (SESSION, "runtime-turn")
        assert key in runtime._stream_buffers
        await runtime._on_stream_completed(BaseEvent(
            event_name="provider.stream.completed",
            session_id=SESSION, turn_id="runtime-turn",
            payload={"_server_durable_turn": True},
        ))
        # A failed strict SQL write must not pretend finalization succeeded.
        assert key in runtime._stream_buffers
        messages, receipts, outputs = await snapshot(factory)
        assert not messages and not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_runtime_legacy_to_durable_turn_collision_409_not_reloaded():
    engine, factory, runtime, bus = await runtime_fixture()
    try:
        from se.src.application.messages import CanonicalMessageService

        legacy = CanonicalMessageService(lambda: _Uow(factory))
        await legacy.persist_request_messages(
            session_id=SESSION, owner_user_id=OWNER,
            organization_id=None, turn_id="runtime-turn",
            messages=[{"role": "user", "content": "legacy input"}],
        )
        await runtime._persist_admitted_request(admitted_event())
        assert not emitted(bus, "session.event.loaded")
        failures = emitted(bus, "provider.failed")
        assert len(failures) == 1
        assert failures[0].payload["status_code"] == 409
        assert failures[0].payload["error_code"] == "TURN_UNTRACKED_LEGACY"
        messages, receipts, outputs = await snapshot(factory)
        assert len(messages) == 1 and not receipts and not outputs
    finally:
        await engine.dispose()
