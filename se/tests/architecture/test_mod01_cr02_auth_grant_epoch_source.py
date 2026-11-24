"""CR-02 source RED-first: canonical membership grant epoch and transaction fence.

SQLite checks application contracts; PostgreSQL trigger DDL is inspected but
not executed. Live revoke-vs-COMMIT proof remains in the final E2E wave.
"""
from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy.dialects import postgresql

from se.src.infrastructure.storage.models.sql.user_data.member import Member
from se.src.application.policy.chat_grant_epoch import ChatGrantEpochAuthority
from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatTurnReceipt,
)


def test_cr02_membership_is_single_grant_epoch_authority():
    col = Member.__table__.c.auth_grant_epoch
    assert col.nullable is False
    assert str(col.server_default.arg) == "0"
    assert ChatTurnReceipt.__table__.c.active_grant_epoch.nullable is True
    assert ChatTurnReceipt.__table__.c.active_grant_organization_id.nullable is True


def test_cr02_32d_migration_observes_all_mutation_sources():
    m = importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions."
        "32d_s2_auth_grant_epoch"
    )
    assert m.down_revision == "32c_s2_chat_lifecycle_source"
    ddl = m._POSTGRES_TRIGGERS.upper()
    for table in (
        "MEMBER_ROLES", "ROLE_PERMISSIONS", "ROLES", "PERMISSIONS"
    ):
        assert table in ddl
    for action in ("INSERT", "UPDATE", "DELETE"):
        assert action in ddl
    assert "AUTH_GRANT_EPOCH = AUTH_GRANT_EPOCH + 1" in ddl
    assert "SECURITY INVOKER" in ddl
    assert "TRIGGER" in ddl
    assert "SHADOW_GRANT" not in ddl
    assert "MEMBERS" in ddl


@pytest.mark.asyncio
async def test_cr02_authority_fails_closed_without_membership():
    from se.tests.architecture.test_f4_message_asset_integration import (
        _database, _Uow,
    )
    engine, factory = await _database()
    try:
        authority = ChatGrantEpochAuthority(
            catalog=SimpleNamespace(
                contains_definition=lambda _x: True,
                get_definition=lambda _x: SimpleNamespace(
                    required_scopes=[],
                    metadata={"required_permissions": []},
                ),
            )
        )
        async with _Uow(factory) as uow:
            with pytest.raises(PermissionError):
                await authority.lock_current(
                    uow=uow, user_id="missing", organization_id="missing-org",
                    agent_id="agent-a",
                )
    finally:
        await engine.dispose()


def test_cr02_epoch_auth_port_not_enabled_by_default():
    from se.src.infrastructure.config.schemas import AgentSettings
    assert AgentSettings().post_audit_lifecycle_enabled is False



@pytest.mark.asyncio
async def test_claim_output_and_status_recheck_same_sql_grant_epoch():
    """Synthetic SQL adapter; tests ordering and fencing, not PG trigger DML."""
    from se.src.application.messages import (
        CanonicalMessageService, MessageTurnConflictError,
    )
    from se.src.application.messages.status import ChatTurnStatusService
    from se.src.application.policy.chat_grant_epoch import GrantEpochWitness
    from se.tests.architecture.test_f4_message_asset_integration import (
        _database, _Uow,
    )
    from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import (
        input_request,
    )
    from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
        ChatTurnOutbox, ChatTurnOutput,
    )
    from sqlalchemy import select

    class SyntheticGrant:
        current_epoch = 4
        calls = []
        async def lock_current(self, *, uow, user_id, organization_id, agent_id):
            self.calls.append((user_id, organization_id, agent_id))
            return GrantEpochWitness(
                user_id=user_id, organization_id=organization_id,
                agent_id=agent_id, epoch=self.current_epoch,
            )

    engine, factory = await _database()
    try:
        authority = SyntheticGrant()
        svc = CanonicalMessageService(
            lambda: _Uow(factory), grant_epoch_authority=authority,
        )
        request = {
            **input_request(),
            "organization_id": "synthetic-org",
            "idempotency_key_digest": "b"*64,
            "client_intent_digest": "c"*64,
            "idempotency_endpoint": "/v1/chat/completions",
            "require_grant_epoch": True,
        }
        outcome = await svc.persist_request_messages(**request)
        assert outcome.created
        pending = await ChatTurnStatusService(
            lambda: _Uow(factory), authority,
        ).find(owner_user_id=request["owner_user_id"],
               organization_id="synthetic-org", key_digest="b"*64)
        assert pending.status_code == 202
        epoch = await svc.claim_execution(
            session_id=request["session_id"], turn_id=request["turn_id"],
            owner_user_id=request["owner_user_id"],
            organization_id="synthetic-org",
            agent_id=request["agent_id"], execution_id="exec-A",
            require_grant_epoch=True,
        )
        assert epoch == 1
        result = await svc.persist_message(
            session_id=request["session_id"], turn_id=request["turn_id"],
            role="assistant", content="committed", durable_output=True,
            execution_id="exec-A", execution_epoch=1,
            require_grant_epoch=True,
        )
        found = await ChatTurnStatusService(
            lambda: _Uow(factory), authority,
        ).find(owner_user_id=request["owner_user_id"],
               organization_id="synthetic-org",
               key_digest="b"*64, expected_intent_digest="c"*64)
        assert found.status_code == 200
        assert found.body["response"]["id"] == result.id

        authority.current_epoch = 5
        with pytest.raises(MessageTurnConflictError):
            await svc.persist_message(
                session_id=request["session_id"], turn_id=request["turn_id"],
                role="assistant", content="stale", durable_output=True,
                output_slot="assistant.step.1",
                execution_id="exec-A", execution_epoch=1,
                require_grant_epoch=True,
            )
        async with _Uow(factory) as uow:
            outputs = (await uow.session.execute(select(ChatTurnOutput))).scalars().all()
            events = (await uow.session.execute(select(ChatTurnOutbox))).scalars().all()
            assert len(outputs) == len(events) == 1
    finally:
        await engine.dispose()



@pytest.mark.asyncio
async def test_advanced_outbox_recovery_skips_legacy_backlog_without_starvation():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from se.src.application.messages import CanonicalMessageService
    from se.src.application.messages.outbox import ChatOutputOutboxDispatcher
    from se.src.application.policy.chat_grant_epoch import GrantEpochWitness
    from se.tests.architecture.test_f4_message_asset_integration import (
        _database, _Uow,
    )
    from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import (
        input_request,
    )
    from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
        ChatTurnOutbox,
    )
    from sqlalchemy import select

    class SyntheticGrant:
        async def lock_current(self, *, uow, user_id, organization_id, agent_id):
            return GrantEpochWitness(
                user_id=user_id, organization_id=organization_id,
                agent_id=agent_id, epoch=4,
            )

    engine, factory = await _database()
    try:
        grant = SyntheticGrant()
        svc = CanonicalMessageService(
            lambda: _Uow(factory), grant_epoch_authority=grant,
        )
        legacy = {**input_request(), "session_id": "legacy-session",
                  "turn_id": "legacy-turn"}
        await svc.persist_request_messages(**legacy)
        await svc.persist_message(
            session_id=legacy["session_id"], turn_id=legacy["turn_id"],
            role="assistant", content="legacy", durable_output=True,
        )
        advanced = {**input_request(), "organization_id": "synthetic-org"}
        await svc.persist_request_messages(
            **advanced, require_grant_epoch=True,
        )
        await svc.claim_execution(
            session_id=advanced["session_id"], turn_id=advanced["turn_id"],
            owner_user_id=advanced["owner_user_id"],
            organization_id="synthetic-org", agent_id=advanced["agent_id"],
            execution_id="exec-A", require_grant_epoch=True,
        )
        await svc.persist_message(
            session_id=advanced["session_id"], turn_id=advanced["turn_id"],
            role="assistant", content="advanced", durable_output=True,
            execution_id="exec-A", execution_epoch=1,
            require_grant_epoch=True,
            attempt_id="11111111-1111-4111-8111-111111111111",
        )
        bus = SimpleNamespace(publish=AsyncMock())
        dispatcher = ChatOutputOutboxDispatcher(
            lambda: _Uow(factory), bus, grant_epoch_authority=grant,
            require_grant_epoch=True,
        )
        assert await dispatcher.drain_once() == 1
        assert await dispatcher.drain_once() == 0
        event = bus.publish.await_args.args[0]
        assert event.event_name == "chat.output.committed"
        assert event.session_id == advanced["session_id"]
        assert event.payload["attempt_id"] is not None
        async with _Uow(factory) as uow:
            rows = (await uow.session.execute(select(ChatTurnOutbox))).scalars().all()
            assert len(rows) == 2
            assert sum(row.delivered_at is not None for row in rows) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_session_for_update_refreshes_previously_loaded_identity_map():
    """An unlocked status preview must not freeze owner data after lock."""
    from sqlalchemy import update
    from se.src.infrastructure.storage.models.sql.chat_data.session import Session
    from se.tests.architecture.test_f4_message_asset_integration import (
        _database, _Uow,
    )
    engine, factory = await _database()
    try:
        async with _Uow(factory) as uow:
            await uow.sessions.create_session(
                user_id="prelock-owner", organization_id=None,
                session_id="s2-refresh-witness",
            )
            await uow.commit()
        async with _Uow(factory) as uow:
            original = await uow.sessions.get_by_id("s2-refresh-witness")
            assert original.title is None
            await uow.session.execute(
                update(Session).where(Session.id == "s2-refresh-witness")
                .values(title="changed-in-sql")
                .execution_options(synchronize_session=False)
            )
            locked = await uow.sessions.get_by_id(
                "s2-refresh-witness", for_update=True,
            )
            assert locked.title == "changed-in-sql"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_status_rechecks_session_ownership_after_sql_grant_lock():
    """Status must never return content from a Session transferred mid-read."""
    from sqlalchemy import update
    from se.src.application.messages import (
        CanonicalMessageService, MessageSessionAccessDeniedError,
    )
    from se.src.application.messages.status import ChatTurnStatusService
    from se.src.application.policy.chat_grant_epoch import GrantEpochWitness
    from se.src.infrastructure.storage.models.sql.chat_data.session import Session
    from se.tests.architecture.test_f4_message_asset_integration import (
        _database, _Uow,
    )
    from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import (
        input_request,
    )

    class TransferringGrant:
        async def lock_current(
            self, *, uow, user_id, organization_id, agent_id,
        ):
            await uow.session.execute(
                update(Session).where(Session.id == input_request()["session_id"])
                .values(user_id="foreign-new-owner")
                .execution_options(synchronize_session=False)
            )
            return GrantEpochWitness(
                user_id=user_id, organization_id=organization_id,
                agent_id=agent_id, epoch=3,
            )

    engine, factory = await _database()
    try:
        service = CanonicalMessageService(lambda: _Uow(factory))
        await service.persist_request_messages(
            **input_request(),
            idempotency_key_digest="e" * 64,
            client_intent_digest="f" * 64,
            idempotency_endpoint="/v1/chat/completions",
        )
        status = ChatTurnStatusService(
            lambda: _Uow(factory), TransferringGrant(),
        )
        with pytest.raises(MessageSessionAccessDeniedError):
            await status.find(
                owner_user_id=input_request()["owner_user_id"],
                organization_id=None, key_digest="e" * 64,
            )
    finally:
        await engine.dispose()
