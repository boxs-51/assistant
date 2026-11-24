"""FIX-02 Assistant Session->Receipt lock-order contract.

Tests only the application/repository correction. It does not certify
PostgreSQL two-process deadlock freedom or the separate 32b SQL trigger.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from se.src.application.messages import CanonicalMessageService
from se.src.application.messages.errors import (
    MessageSessionAccessDeniedError, MessageTurnNotReadyError,
)
from se.src.infrastructure.storage.repositories.chat_data.sessions import (
    SessionRepository,
)
from se.src.infrastructure.storage.repositories.chat_data.turn_receipts import (
    TurnReceiptRepository,
)
from se.tests.architecture.test_f4_message_asset_integration import _Uow, _database
from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import input_request

SESSION = "s2-durable-test-session"
TURN = "s2-test-turn"
OWNER = "synthetic-owner"


class _StatementRecorder:
    def __init__(self):
        self.statement = None

    async def execute(self, statement):
        self.statement = statement
        return SimpleNamespace(
            scalar_one_or_none=lambda: SimpleNamespace(id=SESSION),
        )


@pytest.mark.asyncio
async def test_get_by_id_compiles_row_lock_only_when_requested():
    recorder = _StatementRecorder()
    repo = SessionRepository(recorder)

    await repo.get_by_id(SESSION)
    default_sql = str(recorder.statement.compile(
        dialect=postgresql.dialect()
    )).upper()
    assert "FOR UPDATE" not in default_sql

    await repo.get_by_id(SESSION, for_update=True)
    locked_sql = str(recorder.statement.compile(
        dialect=postgresql.dialect()
    )).upper()
    assert "FOR UPDATE" in locked_sql


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["strict", "if_present"])
async def test_durable_assistant_locks_session_before_receipt(monkeypatch, mode):
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())
        observed = []

        original_session = SessionRepository.get_by_id
        original_receipt = TurnReceiptRepository.lock_request_for_output

        async def record_session(self, session_id, options=None, *, for_update=False):
            observed.append(("session", for_update))
            return await original_session(
                self, session_id, options, for_update=for_update
            )

        async def record_receipt(self, *, session_id, turn_id, owner_user_id):
            observed.append(("receipt", True))
            return await original_receipt(
                self, session_id=session_id, turn_id=turn_id,
                owner_user_id=owner_user_id,
            )

        monkeypatch.setattr(SessionRepository, "get_by_id", record_session)
        monkeypatch.setattr(
            TurnReceiptRepository, "lock_request_for_output", record_receipt
        )

        attrs = dict(
            session_id=SESSION, owner_user_id=OWNER, turn_id=TURN,
            role="assistant", content="synthetic reply",
        )
        attrs["durable_output" if mode == "strict" else "durable_output_if_present"] = True
        result = await service.persist_message(**attrs)
        assert result.role == "assistant"
        assert observed[:2] == [("session", True), ("receipt", True)]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_output_preserves_unlocked_session_read(monkeypatch):
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        legacy = input_request()
        for field in ("durable_turn", "policy_fingerprint", "agent_id"):
            legacy.pop(field)
        await service.persist_request_messages(**legacy)
        observed = []

        original_session = SessionRepository.get_by_id

        async def record_session(self, session_id, options=None, *, for_update=False):
            observed.append(("session", for_update))
            return await original_session(
                self, session_id, options, for_update=for_update
            )

        monkeypatch.setattr(SessionRepository, "get_by_id", record_session)
        await service.persist_message(
            session_id=SESSION, turn_id=TURN, role="assistant",
            content="legacy output",
        )
        assert observed == [("session", False)]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_foreign_owner_is_denied_before_receipt_lookup(monkeypatch):
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())

        observed = []
        original_session = SessionRepository.get_by_id
        original_receipt = TurnReceiptRepository.lock_request_for_output

        async def record_session(self, session_id, options=None, *, for_update=False):
            observed.append(("session", for_update))
            return await original_session(
                self, session_id, options, for_update=for_update
            )

        async def record_receipt(self, **kwargs):
            observed.append(("receipt", True))
            return await original_receipt(self, **kwargs)

        monkeypatch.setattr(SessionRepository, "get_by_id", record_session)
        monkeypatch.setattr(
            TurnReceiptRepository, "lock_request_for_output", record_receipt
        )
        with pytest.raises(MessageSessionAccessDeniedError):
            await service.persist_message(
                session_id=SESSION, owner_user_id="foreign-owner",
                turn_id=TURN, role="assistant", content="denied",
                durable_output=True,
            )
        assert observed == [("session", True)]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_durable_without_sql_uow_fails_before_any_read():
    class _NoSqlUow:
        async def __aenter__(self):
            self.sessions = SimpleNamespace(
                get_by_id=lambda *_: pytest.fail("unexpected Session read"),
            )
            return self

        async def __aexit__(self, *args):
            pass

    service = CanonicalMessageService(lambda: _NoSqlUow())
    with pytest.raises(MessageTurnNotReadyError):
        await service.persist_message(
            session_id=SESSION, turn_id=TURN, role="assistant",
            content="denied", durable_output=True,
        )
