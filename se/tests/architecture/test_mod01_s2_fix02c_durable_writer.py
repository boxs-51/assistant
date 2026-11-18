"""MOD-01 S2 durable writer RED-first acceptance on real SQLite UoWs.

The feature is explicitly opt-in. LEGACY/DIRECT remain compatible and
must not read/write SQL receipts until the server-owned rollout gate is ON.
PostgreSQL multiworker and CR-02 revoke-versus-commit are separate HOLDs.
"""
from __future__ import annotations

import asyncio
from sqlalchemy import select
import pytest

from se.src.application.messages import CanonicalMessageService
from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatTurnReceipt, ChatTurnOutput,
)
from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow


OWNER = "synthetic-owner"
SESSION = "s2-durable-test-session"
POLICY = "a" * 64


def input_request(content="synthetic input", *, agent="agent-coordinator",
                  messages=None):
    return {
        "session_id": SESSION,
        "owner_user_id": OWNER,
        "organization_id": None,
        "turn_id": "s2-test-turn",
        "messages": messages if messages is not None
        else [{"role": "user", "content": content}],
        "durable_turn": True,
        "policy_fingerprint": POLICY,
        "agent_id": agent,
    }


async def snapshot(sessions):
    async with _Uow(sessions) as uow:
        messages = await uow.sessions.get_messages_by_session_id(SESSION)
        receipts = (await uow.session.execute(select(ChatTurnReceipt))).scalars().all()
        outputs = (await uow.session.execute(select(ChatTurnOutput))).scalars().all()
        return messages, receipts, outputs


@pytest.mark.asyncio
async def test_same_turn_same_input_is_sql_idempotent_with_stable_receipt():
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        first = await service.persist_request_messages(**input_request())
        second = await service.persist_request_messages(**input_request())
        messages, receipts, _ = await snapshot(sessions)
        assert first.created and not second.created
        assert len(messages) == len(receipts) == 1
        assert receipts[0].request_message_count == 1
        assert receipts[0].owner_user_id == OWNER
        assert len(receipts[0].request_hash) == 64
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_new_session_multiple_initial_messages_replay_is_stable():
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        messages = [
            {"role": "system", "content": "synthetic system context"},
            {"role": "user", "content": "synthetic prompt"},
        ]
        first = await service.persist_request_messages(
            **input_request(messages=messages)
        )
        second = await service.persist_request_messages(
            **input_request(messages=messages)
        )
        stored, receipts, _ = await snapshot(sessions)
        assert first.created and not second.created
        assert len(stored) == 2
        assert len(receipts) == 1
        assert receipts[0].request_message_count == 2
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", ["content", "agent", "policy"])
async def test_changed_same_turn_input_is_typed_conflict_no_extra_write(changed):
    from se.src.application.messages import MessageTurnConflictError

    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())
        changed_input = input_request()
        if changed == "content":
            changed_input["messages"][0]["content"] = "different synthetic input"
        elif changed == "agent":
            changed_input["agent_id"] = "different-agent"
        else:
            changed_input["policy_fingerprint"] = "b" * 64
        with pytest.raises(MessageTurnConflictError):
            await service.persist_request_messages(**changed_input)
        messages, receipts, _ = await snapshot(sessions)
        assert len(messages) == len(receipts) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_assistant_final_output_slot_same_result_is_durable_idempotent():
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())
        attrs = dict(session_id=SESSION, owner_user_id=OWNER,
                     turn_id="s2-test-turn", role="assistant",
                     content="synthetic response",
                     durable_output=True, output_slot="assistant.final.0")
        first = await service.persist_message(**attrs)
        second = await service.persist_message(**attrs)
        messages, receipts, outputs = await snapshot(sessions)
        assert first.id == second.id
        assert len(messages) == 2
        assert len(outputs) == len(receipts) == 1
        assert outputs[0].message_id == first.id
        assert receipts[0].state == "OUTPUT_PERSISTED"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_changed_output_with_same_slot_is_typed_conflict():
    from se.src.application.messages import MessageTurnConflictError

    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())
        attrs = dict(session_id=SESSION, owner_user_id=OWNER,
                     turn_id="s2-test-turn", role="assistant",
                     durable_output=True, output_slot="assistant.final.0")
        await service.persist_message(**attrs, content="original")
        with pytest.raises(MessageTurnConflictError):
            await service.persist_message(**attrs, content="changed")
        messages, receipts, outputs = await snapshot(sessions)
        assert len(messages) == 2
        assert len(receipts) == len(outputs) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_durable_output_requires_prior_owned_request_receipt():
    from se.src.application.messages import MessageTurnNotReadyError

    engine, sessions = await _database()
    try:
        async with _Uow(sessions) as uow:
            await uow.sessions.create_session(
                user_id=OWNER, organization_id=None, session_id=SESSION
            )
            await uow.commit()
        service = CanonicalMessageService(lambda: _Uow(sessions))
        with pytest.raises(MessageTurnNotReadyError):
            await service.persist_message(
                session_id=SESSION, owner_user_id=OWNER,
                role="assistant", content="orphan response",
                turn_id="s2-test-turn",
                durable_output=True, output_slot="assistant.final.0",
            )
        messages, receipts, outputs = await snapshot(sessions)
        assert not messages and not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_fault_before_sql_commit_rolls_back_receipt_and_messages():
    engine, sessions = await _database()
    try:
        class FailCommitUow(_Uow):
            async def commit(self):
                raise RuntimeError("synthetic precommit fault")

        service = CanonicalMessageService(lambda: FailCommitUow(sessions))
        with pytest.raises(RuntimeError, match="synthetic precommit fault"):
            await service.persist_request_messages(**input_request())
        messages, receipts, outputs = await snapshot(sessions)
        assert not messages and not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_request_and_assistant_do_not_insert_receipt():
    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        attrs = input_request()
        attrs.pop("durable_turn")
        attrs.pop("policy_fingerprint")
        attrs.pop("agent_id")
        assert await service.persist_request_messages(**attrs) is True
        await service.persist_message(
            session_id=SESSION, role="assistant",
            content="legacy response", turn_id="s2-test-turn",
        )
        messages, receipts, outputs = await snapshot(sessions)
        assert len(messages) == 2
        assert not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_independent_sqlite_connections_racing_new_turn_claim(tmp_path):
    """Two independent database connections, no in-process de-duplication."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from se.src.infrastructure.storage.models.sql.base import Base

    url = "sqlite+aiosqlite:///" + (tmp_path / "s2_writer_race.sqlite").as_posix()
    engine = create_async_engine(url, connect_args={"timeout": 10})
    try:
        async with engine.begin() as con:
            await con.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        service = CanonicalMessageService(lambda: _Uow(factory))

        outcomes = await asyncio.wait_for(asyncio.gather(
            service.persist_request_messages(**input_request()),
            service.persist_request_messages(**input_request()),
        ), timeout=15)
        assert sum(outcome.created for outcome in outcomes) == 1
        messages, receipts, _ = await snapshot(factory)
        assert len(messages) == len(receipts) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_durable_request_asset_references_are_not_duplicated_on_replay():
    from se.tests.architecture.test_f4_message_asset_integration import _seed_asset, _image
    from se.src.infrastructure.storage.models.sql.assets import FileReferenceRecord

    engine, sessions = await _database()
    try:
        await _seed_asset(sessions, asset_id="s2-asset-a", owner=OWNER,
                          filename="fixture.png", mime_type="image/png")
        service = CanonicalMessageService(lambda: _Uow(sessions))
        attrs = input_request(messages=[{
            "role": "user", "content": [_image("s2-asset-a")]
        }])
        first = await service.persist_request_messages(**attrs)
        second = await service.persist_request_messages(**attrs)
        async with _Uow(sessions) as uow:
            refs = (await uow.session.execute(
                select(FileReferenceRecord).where(
                    FileReferenceRecord.message_id.is_not(None)
                )
            )).scalars().all()
        messages, receipts, _ = await snapshot(sessions)
        assert first.created and not second.created
        assert len(messages) == len(receipts) == len(refs) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_real_sqlalchemy_uow_uses_same_transaction_for_request_and_output():
    """Exercise the production SqlAlchemyUnitOfWork, not only the test fake."""
    from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork

    engine, sessions = await _database()
    try:
        class FakeDriver:
            def get_session(self):
                return sessions()

        service = CanonicalMessageService(
            lambda: SqlAlchemyUnitOfWork(FakeDriver())
        )
        outcome = await service.persist_request_messages(**input_request())
        assert outcome.created
        record = await service.persist_message(
            session_id=SESSION, role="assistant", content="verified result",
            turn_id="s2-test-turn", durable_output=True,
        )
        stored, receipts, outputs = await snapshot(sessions)
        assert len(stored) == 2
        assert len(receipts) == len(outputs) == 1
        assert outputs[0].message_id == record.id
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_sqlite_connections_same_assistant_slot_one_message(tmp_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from se.src.infrastructure.storage.models.sql.base import Base

    uri = "sqlite+aiosqlite:///" + (tmp_path / "s2_output_race.sqlite").as_posix()
    engine = create_async_engine(uri, connect_args={"timeout": 10})
    try:
        async with engine.begin() as con:
            await con.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())
        fields = dict(
            session_id=SESSION, owner_user_id=OWNER, turn_id="s2-test-turn",
            role="assistant", content="one durable response",
            durable_output=True, output_slot="assistant.final.0",
        )
        first, second = await asyncio.wait_for(asyncio.gather(
            service.persist_message(**fields),
            service.persist_message(**fields),
        ), timeout=15)
        stored, receipts, outputs = await snapshot(sessions)
        assert first.id == second.id
        assert len(stored) == 2
        assert len(receipts) == len(outputs) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_output_precommit_fault_rolls_back_message_and_output_receipt():
    engine, sessions = await _database()
    try:
        await CanonicalMessageService(
            lambda: _Uow(sessions)
        ).persist_request_messages(**input_request())

        class FailCommitUow(_Uow):
            async def commit(self):
                raise RuntimeError("synthetic output precommit fault")

        service = CanonicalMessageService(lambda: FailCommitUow(sessions))
        with pytest.raises(RuntimeError, match="synthetic output precommit fault"):
            await service.persist_message(
                session_id=SESSION, owner_user_id=OWNER,
                turn_id="s2-test-turn", role="assistant",
                content="must rollback", durable_output=True,
            )
        stored, receipts, outputs = await snapshot(sessions)
        assert len(stored) == len(receipts) == 1
        assert not outputs
        assert receipts[0].state == "REQUEST_PERSISTED"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_deleted_assistant_message_retains_tombstone_and_blocks_replay():
    from se.src.application.messages import MessageTurnResultExpiredError
    from sqlalchemy import text

    engine, sessions = await _database()
    try:
        async with engine.begin() as conn:
            await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            await conn.exec_driver_sql(
                "INSERT INTO users (id,email,password_hash) "
                "VALUES ('synthetic-owner','durable-tombstone@example.invalid',"
                "'not-a-real-password-hash')"
            )
        service = CanonicalMessageService(lambda: _Uow(sessions))
        await service.persist_request_messages(**input_request())
        fields = dict(
            session_id=SESSION, owner_user_id=OWNER,
            turn_id="s2-test-turn", role="assistant",
            content="old output", durable_output=True,
        )
        persisted = await service.persist_message(**fields)
        async with _Uow(sessions) as uow:
            await uow.session.execute(
                text("DELETE FROM messages WHERE id=:mid"), {"mid": persisted.id}
            )
            await uow.commit()
        with pytest.raises(MessageTurnResultExpiredError):
            await service.persist_message(**fields)
        stored, receipts, outputs = await snapshot(sessions)
        assert len(stored) == 1
        assert len(receipts) == len(outputs) == 1
        assert outputs[0].message_id is None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_preexisting_legacy_turn_without_receipt_refuses_durable_reclaim():
    from se.src.application.messages import MessageTurnLegacyCollisionError

    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        legacy = input_request()
        legacy.pop("durable_turn")
        legacy.pop("policy_fingerprint")
        legacy.pop("agent_id")
        assert await service.persist_request_messages(**legacy) is True
        with pytest.raises(MessageTurnLegacyCollisionError):
            await service.persist_request_messages(**input_request())
        stored, receipts, outputs = await snapshot(sessions)
        assert len(stored) == 1
        assert not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_foreign_asset_denial_rolls_back_new_session_receipt_and_message():
    from se.src.application.messages import MessageAssetAccessDeniedError
    from se.tests.architecture.test_f4_message_asset_integration import _seed_asset, _image

    engine, sessions = await _database()
    try:
        await _seed_asset(
            sessions, asset_id="s2-foreign-a", owner="different-owner",
            filename="fixture.png", mime_type="image/png",
        )
        service = CanonicalMessageService(lambda: _Uow(sessions))
        with pytest.raises(MessageAssetAccessDeniedError):
            await service.persist_request_messages(
                **input_request(messages=[{
                    "role": "user", "content": [_image("s2-foreign-a")]
                }])
            )
        stored, receipts, outputs = await snapshot(sessions)
        assert not stored and not receipts and not outputs
        async with _Uow(sessions) as uow:
            assert await uow.sessions.get_by_id(SESSION) is None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["session_id", "owner_user_id"])
async def test_durable_request_rejects_empty_session_or_owner_before_sql(missing):
    from se.src.application.messages import MessageTurnNotReadyError

    engine, sessions = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(sessions))
        attrs = input_request()
        attrs[missing] = ""
        with pytest.raises(MessageTurnNotReadyError):
            await service.persist_request_messages(**attrs)
        stored, receipts, outputs = await snapshot(sessions)
        assert not stored and not receipts and not outputs
    finally:
        await engine.dispose()
