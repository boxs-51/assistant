"""MOD01 S2 FIX-02 P1 RED oracles: legacy writes bypass durable receipt fence.

Baseline dc123e92. SQLite deliberately demonstrates same-process SQL defects.
This file does NOT prove PostgreSQL trigger ordering, old-binary coexistence,
two OS workers, or production admission. Keep failures RED until real fix.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from se.src.application.messages import CanonicalMessageService
from se.src.application.messages.errors import MessagePersistenceError
from se.src.infrastructure.storage.models.sql.chat_data.session import Message
from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatTurnOutput, ChatTurnReceipt,
)
from se.tests.architecture.test_f4_message_asset_integration import (
    _Uow, _database, _image, _seed_asset,
)

OWNER = "synthetic-mixed-owner"
SESSION = "s2-mixed-writer-p1-session"
TURN = "s2-mixed-durable-turn"
POLICY = "b" * 64
DENIAL = (MessagePersistenceError, SQLAlchemyError)


def _service(factory):
    return CanonicalMessageService(lambda: _Uow(factory))


def _request(turn=TURN, content="durable request", *, durable=True, messages=None):
    kwargs = dict(
        session_id=SESSION, owner_user_id=OWNER, organization_id=None,
        turn_id=turn, messages=messages if messages is not None else [
            {"role": "user", "content": content},
        ],
    )
    if durable:
        kwargs.update(
            durable_turn=True, policy_fingerprint=POLICY,
            agent_id="synthetic-coordinator",
        )
    return kwargs


async def _snapshot(factory):
    """Independent session readback after the competing writer transaction."""
    async with _Uow(factory) as uow:
        session = await uow.sessions.get_by_id(SESSION)
        messages = await uow.sessions.get_messages_by_session_id(SESSION)
        receipts = (await uow.session.execute(select(ChatTurnReceipt))).scalars().all()
        outputs = (await uow.session.execute(select(ChatTurnOutput))).scalars().all()
        return session, messages, receipts, outputs


@pytest.mark.asyncio
async def test_r00_durable_then_legacy_request_must_not_append_same_turn():
    engine, factory = await _database()
    try:
        svc = _service(factory)
        assert (await svc.persist_request_messages(**_request())).created
        rejected = False
        try:
            await svc.persist_request_messages(
                **_request(content="unpatched legacy replay", durable=False)
            )
        except DENIAL:
            rejected = True
        session, messages, receipts, _ = await _snapshot(factory)
        contested = [m for m in messages if m.turn_id == TURN]
        assert len(contested) == 1, "R00: legacy appended into durable-owned turn"
        assert session.next_message_sequence == 1
        assert len(receipts) == 1
        assert rejected, "R00: competing legacy request must be denied"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r01_durable_final_then_legacy_assistant_must_not_append():
    engine, factory = await _database()
    try:
        svc = _service(factory)
        await svc.persist_request_messages(**_request())
        final = await svc.persist_message(
            session_id=SESSION, owner_user_id=OWNER, role="assistant",
            content="committed final", turn_id=TURN, durable_output=True,
        )
        rejected = False
        try:
            await svc.persist_message(
                session_id=SESSION, role="assistant",
                content="stale legacy final", turn_id=TURN,
            )
        except DENIAL:
            rejected = True
        session, messages, receipts, outputs = await _snapshot(factory)
        assert len([m for m in messages if m.turn_id == TURN]) == 2, (
            "R01: legacy assistant created a second final Message"
        )
        assert session.next_message_sequence == 2
        assert len(receipts) == len(outputs) == 1
        assert outputs[0].message_id == final.id
        assert rejected, "R01: legacy final must be denied"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r04_direct_orm_insert_must_be_blocked_by_database():
    engine, factory = await _database()
    try:
        await _service(factory).persist_request_messages(**_request())
        rejected = False
        try:
            async with _Uow(factory) as uow:
                # Bypasses CanonicalMessageService and SessionRepository.
                uow.session.add(Message(
                    id="s2-r04-direct-orm", session_id=SESSION,
                    role="user", content={"type": "text", "data": "raw"},
                    turn_id=TURN, sequence=0,
                ))
                await uow.commit()
        except DENIAL:
            rejected = True
        _, messages, receipts, _ = await _snapshot(factory)
        assert len([m for m in messages if m.turn_id == TURN]) == 1, (
            "R04: direct ORM INSERT bypasses receipt-owned turn"
        )
        assert len(receipts) == 1
        assert rejected, "R04: database fence must reject raw INSERT"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r05_legacy_message_update_cannot_reclassify_to_durable_turn():
    engine, factory = await _database()
    try:
        svc = _service(factory)
        await svc.persist_request_messages(**_request())
        await svc.persist_request_messages(
            **_request(turn="s2-other-legacy-turn", durable=False)
        )
        rejected = False
        try:
            async with _Uow(factory) as uow:
                await uow.session.execute(
                    update(Message)
                    .where(Message.session_id == SESSION)
                    .where(Message.turn_id == "s2-other-legacy-turn")
                    .values(turn_id=TURN)
                )
                await uow.commit()
        except DENIAL:
            rejected = True
        _, messages, receipts, _ = await _snapshot(factory)
        assert len([m for m in messages if m.turn_id == TURN]) == 1, (
            "R05: direct UPDATE reclassified legacy Message into durable turn"
        )
        assert len(receipts) == 1
        assert rejected, "R05: database fence must reject UPDATE reclassification"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r08_rejected_legacy_asset_write_must_rollback_sequence_and_refs():
    engine, factory = await _database()
    try:
        await _seed_asset(
            factory, asset_id="s2-r08-asset-a", owner=OWNER,
            filename="fixture.png", mime_type="image/png",
        )
        svc = _service(factory)
        await svc.persist_request_messages(**_request())
        rejected = False
        try:
            await svc.persist_request_messages(**_request(
                durable=False, messages=[{
                    "role": "user", "content": [_image("s2-r08-asset-a")],
                }],
            ))
        except DENIAL:
            rejected = True
        session, messages, receipts, _ = await _snapshot(factory)
        async with _Uow(factory) as uow:
            refs = await uow.assets.list_references_for_file("s2-r08-asset-a")
            asset = await uow.assets.get_file("s2-r08-asset-a")
        actual = (
            session.next_message_sequence,
            len([m for m in messages if m.turn_id == TURN]),
            len(receipts), len(refs), asset.revision,
        )
        assert actual == (1, 1, 1, 0, 0), (
            "R08: legacy Message/sequence/AssetRef/revision must rollback"
        )
        assert rejected, "R08: legacy Message+AssetRefs must be rejected"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r03_control_legacy_first_durable_must_refuse_reclaim():
    from se.src.application.messages.errors import MessageTurnLegacyCollisionError

    engine, factory = await _database()
    try:
        svc = _service(factory)
        assert await svc.persist_request_messages(
            **_request(durable=False)
        ) is True
        with pytest.raises(MessageTurnLegacyCollisionError):
            await svc.persist_request_messages(**_request())
        session, messages, receipts, outputs = await _snapshot(factory)
        assert session.next_message_sequence == 1
        assert len(messages) == 1 and not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r10_control_legacy_multi_message_turn_is_valid():
    engine, factory = await _database()
    try:
        svc = _service(factory)
        assert await svc.persist_request_messages(**_request(
            durable=False, messages=[
                {"role": "system", "content": "system context"},
                {"role": "user", "content": "prompt"},
            ]
        )) is True
        await svc.persist_message(
            session_id=SESSION, turn_id=TURN, role="assistant",
            content="legacy final",
        )
        session, messages, receipts, outputs = await _snapshot(factory)
        assert session.next_message_sequence == 3
        assert [m.sequence for m in messages] == [1, 2, 3]
        assert [m.turn_id for m in messages] == [TURN] * 3
        assert not receipts and not outputs
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r11_control_durable_multi_message_and_one_final_is_valid():
    engine, factory = await _database()
    try:
        svc = _service(factory)
        outcome = await svc.persist_request_messages(**_request(
            messages=[
                {"role": "system", "content": "system context"},
                {"role": "user", "content": "durable prompt"},
            ],
        ))
        assert outcome.created and outcome.session_created
        final = await svc.persist_message(
            session_id=SESSION, owner_user_id=OWNER, turn_id=TURN,
            role="assistant", content="durable final", durable_output=True,
        )
        session, messages, receipts, outputs = await _snapshot(factory)
        assert session.next_message_sequence == 3
        assert [m.sequence for m in messages] == [1, 2, 3]
        assert [m.turn_id for m in messages] == [TURN] * 3
        assert len(receipts) == len(outputs) == 1
        assert receipts[0].request_message_count == 2
        assert outputs[0].message_id == final.id
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_r12_control_unrelated_legacy_turn_in_same_session_remains_writable():
    engine, factory = await _database()
    try:
        svc = _service(factory)
        await svc.persist_request_messages(**_request())
        assert await svc.persist_request_messages(**_request(
            durable=False, turn="s2-unrelated-legacy-turn",
        )) is False
        session, messages, receipts, outputs = await _snapshot(factory)
        assert session.next_message_sequence == 2
        assert [m.sequence for m in messages] == [1, 2]
        assert {m.turn_id for m in messages} == {
            TURN, "s2-unrelated-legacy-turn",
        }
        assert len(receipts) == 1 and not outputs
    finally:
        await engine.dispose()
