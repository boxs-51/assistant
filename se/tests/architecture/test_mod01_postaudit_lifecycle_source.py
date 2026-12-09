"""Post-audit FIX-01/FIX-04/outbox source contracts; SQLite scoped only.

The PostgreSQL multiworker, HTTP/SSE, revoke and recovery acceptance lives
in the final E2E wave, not in this file.
"""
from __future__ import annotations
import pytest

from se.src.application.messages import CanonicalMessageService
from se.src.application.messages.idempotency import (
    fingerprint_client_intent,
    digest_idempotency_key,
)
from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatRequestIdempotency, ChatTurnOutbox, ChatTurnReceipt, ChatTurnOutput,
)
from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow
from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import input_request
from sqlalchemy import select


def test_key_normalizes_omitted_and_null_with_stable_canonical_intent():
    data = {"model": "test", "messages": [{"role": "user", "content": "x"}]}
    assert fingerprint_client_intent(data) == fingerprint_client_intent(
        {**data, "session_id": None}
    )
    assert fingerprint_client_intent(data) != fingerprint_client_intent(
        {**data, "session_id": "user-picked"}
    )
    assert len(digest_idempotency_key("A" * 24)) == 64
    with pytest.raises(ValueError):
        digest_idempotency_key("short")


@pytest.mark.asyncio
async def test_fix01_sql_map_is_atomic_with_durable_request_and_replay_no_duplicate():
    engine, factory = await _database()
    try:
        svc = CanonicalMessageService(lambda: _Uow(factory))
        kwargs = dict(
            idempotency_key_digest="b"*64,
            client_intent_digest="c"*64,
            idempotency_endpoint="/v1/chat/completions",
        )
        one = await svc.persist_request_messages(**input_request(), **kwargs)
        two = input_request()
        two["session_id"] = "losing-provisional-session"
        two["turn_id"] = "losing-provisional-turn"
        replay = await svc.persist_request_messages(**two, **kwargs)
        assert one.created is True
        assert replay.created is False
        assert replay.idempotency_replay is True
        assert replay.canonical_session_id == input_request()["session_id"]
        assert replay.canonical_turn_id == input_request()["turn_id"]
        async with _Uow(factory) as uow:
            maps = (await uow.session.execute(
                select(ChatRequestIdempotency)
            )).scalars().all()
            assert len(maps) == 1
            assert maps[0].key_digest == "b"*64
            assert len((await uow.sessions.get_messages_by_session_id(
                input_request()["session_id"]
            ))) == 1
            assert await uow.sessions.get_by_id(
                "losing-provisional-session"
            ) is None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_fix01_same_key_changed_intent_fails_with_no_extra_message():
    from se.src.application.messages import MessageTurnConflictError
    engine, factory = await _database()
    try:
        svc = CanonicalMessageService(lambda: _Uow(factory))
        kwargs = dict(
            idempotency_key_digest="b"*64,
            client_intent_digest="c"*64,
            idempotency_endpoint="/v1/chat/completions",
        )
        await svc.persist_request_messages(**input_request(), **kwargs)
        with pytest.raises(MessageTurnConflictError):
            await svc.persist_request_messages(
                **input_request(),
                **{**kwargs, "client_intent_digest": "d"*64},
            )
        async with _Uow(factory) as uow:
            assert len((await uow.sessions.get_messages_by_session_id(
                input_request()["session_id"]
            ))) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_fix04_first_execution_owns_final_slot_and_stale_is_denied():
    from se.src.application.messages import MessageTurnConflictError
    engine, factory = await _database()
    try:
        svc = CanonicalMessageService(lambda: _Uow(factory))
        await svc.persist_request_messages(**input_request())
        claim = await svc.claim_execution(
            session_id=input_request()["session_id"],
            turn_id=input_request()["turn_id"],
            owner_user_id=input_request()["owner_user_id"],
            execution_id="execution-A",
        )
        assert claim == 1
        with pytest.raises(MessageTurnConflictError):
            await svc.persist_message(
                session_id=input_request()["session_id"],
                turn_id=input_request()["turn_id"],
                owner_user_id=input_request()["owner_user_id"],
                role="assistant", content="stale", durable_output=True,
                execution_id="execution-B", execution_epoch=1,
            )
        message = await svc.persist_message(
            session_id=input_request()["session_id"],
            turn_id=input_request()["turn_id"],
            owner_user_id=input_request()["owner_user_id"],
            role="assistant", content="valid", durable_output=True,
            execution_id="execution-A", execution_epoch=1,
        )
        async with _Uow(factory) as uow:
            out = (await uow.session.execute(select(ChatTurnOutput))).scalar_one()
            assert out.committed_execution_id == "execution-A"
            assert out.committed_execution_epoch == 1
            events = (await uow.session.execute(select(ChatTurnOutbox))).scalars().all()
            assert len(events) == 1
            assert events[0].message_id == message.id
            assert events[0].event_name == "chat.output.committed"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_output_replay_does_not_create_second_outbox_event():
    engine, factory = await _database()
    try:
        svc = CanonicalMessageService(lambda: _Uow(factory))
        await svc.persist_request_messages(**input_request())
        kwargs = dict(
            session_id=input_request()["session_id"],
            turn_id=input_request()["turn_id"],
            role="assistant", content="valid", durable_output=True,
        )
        one = await svc.persist_message(**kwargs)
        two = await svc.persist_message(**kwargs)
        assert one.id == two.id
        async with _Uow(factory) as uow:
            assert len((await uow.session.execute(
                select(ChatTurnOutbox)
            )).scalars().all()) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_outbox_dispatcher_replays_committed_message_once():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from se.src.application.messages.outbox import ChatOutputOutboxDispatcher
    engine, factory = await _database()
    try:
        svc = CanonicalMessageService(lambda: _Uow(factory))
        await svc.persist_request_messages(**input_request())
        await svc.persist_message(
            session_id=input_request()["session_id"],
            turn_id=input_request()["turn_id"], role="assistant",
            content="persisted", durable_output=True,
        )
        bus = SimpleNamespace(publish=AsyncMock())
        dispatcher = ChatOutputOutboxDispatcher(lambda: _Uow(factory), bus)
        assert await dispatcher.drain_once() == 1
        assert await dispatcher.drain_once() == 0
        assert bus.publish.await_count == 1
        event = bus.publish.await_args.args[0]
        assert event.event_name == "chat.output.committed"
        assert event.payload["recovered"] is True
        assert event.payload["response"]["choices"][0]["message"]["role"] == "assistant"
        async with _Uow(factory) as uow:
            stored = (await uow.session.execute(select(ChatTurnOutbox))).scalar_one()
            assert stored.delivered_at is not None
            assert stored.attempt_count == 1
    finally:
        await engine.dispose()


def test_32c_is_linear_child_and_opt_in_gate_stays_off():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from pathlib import Path
    from se.src.infrastructure.config.schemas import AgentSettings
    root = Path(__file__).resolve().parents[3]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option(
        "script_location", str(root / "se/src/infrastructure/storage/migrations/sql")
    )
    scripts = ScriptDirectory.from_config(cfg)
    assert scripts.get_current_head() is not None
    assert "32h_s_freeze04_key_retention" in {revision.revision for revision in scripts.walk_revisions()}
    assert scripts.get_revision(
        "32h_s_freeze04_key_retention"
    ).down_revision == "32g_s_freeze03_sql_grant_contract"
    assert scripts.get_revision(
        "32g_s_freeze03_sql_grant_contract"
    ).down_revision == "32f_s_freeze02_recovery_binding"
    assert scripts.get_revision(
        "32f_s_freeze02_recovery_binding"
    ).down_revision == "32e_s_freeze01_terminal_states"
    assert scripts.get_revision(
        "32e_s_freeze01_terminal_states"
    ).down_revision == "32d_s2_auth_grant_epoch"
    assert scripts.get_revision("32d_s2_auth_grant_epoch").down_revision == "32c_s2_chat_lifecycle_source"
    assert scripts.get_revision("32c_s2_chat_lifecycle_source").down_revision == (
        "32b_s2_mixed_writer_fence"
    )
    assert AgentSettings().post_audit_lifecycle_enabled is False
    with pytest.raises(ValueError, match="requires Durable Writer"):
        AgentSettings(post_audit_lifecycle_enabled=True)


@pytest.mark.asyncio
async def test_cr02_gateway_gate_denies_before_any_sql_or_lookup():
    from types import SimpleNamespace
    from fastapi import HTTPException
    from se.src.transport.gateway.api.v1.chat_router import (
        _durable_http_idempotency_preflight,
    )
    container = SimpleNamespace(
        chat_grant_epoch_authority=None,
        uow_factory=lambda: pytest.fail("CR02 denial must not contact DB"),
    )
    config = SimpleNamespace(agent=SimpleNamespace(
        selection_policy=SimpleNamespace(mode="ENFORCED"),
        durable_turn_writer_enabled=True,
        post_audit_lifecycle_enabled=True,
    ))
    with pytest.raises(HTTPException) as error:
        await _durable_http_idempotency_preflight(
            None, SimpleNamespace(agent_enabled=True),
            SimpleNamespace(user_id="synthetic-owner"),
            config, container,
        )
    assert error.value.status_code == 503
    assert error.value.detail["error_code"] == "CHAT_GRANT_EPOCH_UNAVAILABLE"


def test_gateway_and_runtime_are_opt_in_only():
    from se.src.infrastructure.config.schemas import AgentSettings
    from se.src.transport.gateway.api.v1.chat_router import (
        _durable_http_idempotency_preflight,
    )
    assert AgentSettings().post_audit_lifecycle_enabled is False
    assert callable(_durable_http_idempotency_preflight)
