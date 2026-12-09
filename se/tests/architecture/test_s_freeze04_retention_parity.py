"""S-FREEZE-04 RED-first: deterministic replay, TTL and GC tombstones.

SQLite/fixture only. PostgreSQL row-lock/physical cleanup is final-wave HOLD.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select, update

from se.src.application.messages.status import ChatTurnStatusService
from se.src.application.messages.outbox import ChatOutputOutboxDispatcher
from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatRequestIdempotency, ChatTurnOutput, ChatTurnReceipt
)
from se.tests.architecture.test_s_freeze01_durable_terminal import _setup, ATTEMPT
from se.tests.architecture.test_f4_message_asset_integration import _Uow

async def _status(factory, req, grant):
    return await ChatTurnStatusService(lambda:_Uow(factory), grant).find(
        owner_user_id=req["owner_user_id"],
        organization_id="synthetic-org",
        key_digest=req["idempotency_key_digest"],
        expected_intent_digest=req["client_intent_digest"],
    )

async def _commit_failed_terminal(svc, req, execution_id="exec-A"):
    # Expiry/GC apply to terminal results. An active execution remains
    # owner-pollable after TTL, but an expired key cannot mint a new turn.
    await svc.persist_execution_terminal(
        session_id=req["session_id"], turn_id=req["turn_id"],
        owner_user_id=req["owner_user_id"], execution_id=execution_id,
        execution_epoch=1, terminal_state="FAILED",
        failure_code="AGENT_TASK_TIMEOUT", failure_status_code=504,
        attempt_id=ATTEMPT, require_grant_epoch=True,
    )


@pytest.mark.asyncio
async def test_committed_http_and_status_replay_equal_canonical_body():
    engine,factory,svc,req,grant=await _setup()
    try:
        message=await svc.persist_message(
            session_id=req["session_id"],turn_id=req["turn_id"],
            role="assistant",content="same response",durable_output=True,
            execution_id="exec-A",execution_epoch=1,attempt_id=ATTEMPT,
            require_grant_epoch=True,
        )
        status=await _status(factory,req,grant)
        assert status.status_code==200
        bus=SimpleNamespace(publish=AsyncMock())
        dispatch=ChatOutputOutboxDispatcher(
            lambda:_Uow(factory),bus,grant_epoch_authority=grant,
            require_grant_epoch=True)
        assert await dispatch.drain_once()==1
        evt=bus.publish.await_args.args[0]
        assert evt.event_name=="chat.output.committed"
        assert evt.payload["response"]==status.body["response"]
        from se.src.application.messages.response import committed_response
        assert committed_response(message)==evt.payload["response"]
    finally:await engine.dispose()

@pytest.mark.asyncio
async def test_new_key_ttl_and_legacy_null_ttl_compatibility():
    from se.src.application.messages.idempotency import IDEMPOTENCY_TTL_DAYS
    assert IDEMPOTENCY_TTL_DAYS==7
    engine,factory,svc,req,grant=await _setup()
    try:
        async with _Uow(factory) as uow:
            row=(await uow.session.execute(select(ChatRequestIdempotency))).scalar_one()
            assert row.expires_at is not None and row.tombstoned_at is None
            row.expires_at=None
            await uow.commit()
        assert (await _status(factory,req,grant)).status_code==202
    finally:await engine.dispose()

@pytest.mark.asyncio
async def test_expired_key_returns_410_even_before_gc_and_never_runs_again():
    from se.src.application.messages import MessageTurnResultExpiredError
    engine,factory,svc,req,grant=await _setup()
    try:
        await _commit_failed_terminal(svc, req)
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(ChatRequestIdempotency).values(
                    expires_at=datetime.now(timezone.utc)-timedelta(seconds=15)
                ))
            await uow.commit()
        status=await _status(factory,req,grant)
        assert status.status_code==410
        assert status.body["status"]=="IDEMPOTENCY_KEY_EXPIRED"
        with pytest.raises(MessageTurnResultExpiredError):
            await svc.persist_request_messages(
                **{**req,"session_id":"different-provisional-session",
                   "turn_id":"different-provisional-turn"}
            )
        async with _Uow(factory) as uow:
            assert (await uow.session.execute(
                select(ChatTurnReceipt)
            )).scalars().all().__len__()==1
    finally:await engine.dispose()

@pytest.mark.asyncio
async def test_gc_marks_tombstone_without_purging_key_mapping_or_receipt():
    from se.src.application.messages.retention import ChatIdempotencyRetention
    engine,factory,svc,req,grant=await _setup()
    try:
        await _commit_failed_terminal(svc, req)
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(ChatRequestIdempotency).values(
                    expires_at=datetime.now(timezone.utc)-timedelta(seconds=10)
                ))
            await uow.commit()
        gc=ChatIdempotencyRetention(lambda:_Uow(factory))
        assert await gc.tombstone_expired(limit=10)==1
        assert await gc.tombstone_expired(limit=10)==0
        async with _Uow(factory) as uow:
            key=(await uow.session.execute(select(ChatRequestIdempotency))).scalar_one()
            assert key.tombstoned_at is not None
            assert key.key_digest==req["idempotency_key_digest"]
            assert (await uow.session.execute(select(ChatTurnReceipt))).scalar_one()
        assert (await _status(factory,req,grant)).status_code==410
    finally:await engine.dispose()

@pytest.mark.asyncio
async def test_deleted_output_message_link_is_410_tombstone_not_new_execution():
    engine,factory,svc,req,grant=await _setup()
    try:
        await svc.persist_message(
            session_id=req["session_id"],turn_id=req["turn_id"],
            role="assistant",content="will expire",durable_output=True,
            execution_id="exec-A",execution_epoch=1,attempt_id=ATTEMPT,
            require_grant_epoch=True,
        )
        async with _Uow(factory) as uow:
            await uow.session.execute(update(ChatTurnOutput).values(message_id=None))
            await uow.commit()
        result=await _status(factory,req,grant)
        assert result.status_code==410
        assert result.body["status"]=="RESULT_EXPIRED"
        assert result.body["detail"] == {
            "error": "Durable output is no longer available.",
            "error_code": "DURABLE_OUTPUT_EXPIRED",
            "failure_domain": "MESSAGE_PERSISTENCE",
            "retryable": False,
        }
    finally: await engine.dispose()


@pytest.mark.asyncio
async def test_failed_first_terminal_and_replay_share_public_detail():
    from se.src.transport.gateway.api.v1.chat_router import _transport_failure_detail
    engine,factory,svc,req,grant=await _setup()
    try:
        await svc.persist_execution_terminal(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],execution_id="exec-A",
            execution_epoch=1,terminal_state="FAILED",
            failure_code="AGENT_TASK_TIMEOUT",failure_status_code=504,
            attempt_id=ATTEMPT,require_grant_epoch=True,
        )
        status=await _status(factory,req,grant)
        assert status.status_code==504
        bus=SimpleNamespace(publish=AsyncMock())
        dispatch=ChatOutputOutboxDispatcher(
            lambda:_Uow(factory),bus,grant_epoch_authority=grant,
            require_grant_epoch=True)
        assert await dispatch.drain_once()==1
        event=bus.publish.await_args.args[0]
        assert event.event_name=="chat.output.failed"
        assert status.body["detail"]==_transport_failure_detail(event.payload)
    finally:await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("case",["FAILED","IDEMPOTENCY_KEY_EXPIRED"])
async def test_preflight_error_replay_is_equivalent_to_first_http_error(
    monkeypatch,case,
):
    import json
    from se.src.domain.schemas.identity import Identity
    from se.src.domain.schemas.request import GatewayChatRequest
    from se.src.application.messages.status import DurableTurnStatus
    from se.src.transport.gateway.api.v1 import chat_router
    from se.src.application.messages.response import expired_key_detail
    from types import SimpleNamespace
    status_code=504 if case=="FAILED" else 410
    detail=(
        {"error":"Durable Agent execution failed.",
         "error_code":"AGENT_TASK_TIMEOUT",
         "failure_domain":"AGENT","retryable":False,
         "execution_id":"exec-A"}
        if case=="FAILED" else expired_key_detail()
    )
    prior=DurableTurnStatus(status_code,{
        "status":case,"session_id":"s","turn_id":"t",
        "detail":detail,
    })
    async def find(self,**kwargs):
        return prior
    monkeypatch.setattr(chat_router.ChatTurnStatusService,"find",find)
    headers=SimpleNamespace(getlist=lambda n:["A"*24])
    request=SimpleNamespace(headers=headers)
    payload=GatewayChatRequest(model="synthetic",messages=[
        {"role":"user","content":"test"}
    ],agent_enabled=True)
    container=SimpleNamespace(
        chat_grant_epoch_authority=object(),
        uow_factory=lambda:pytest.fail("Preflight must not run Agent/Tool"),
    )
    config=SimpleNamespace(agent=SimpleNamespace(
        selection_policy=SimpleNamespace(mode="ENFORCED"),
        durable_turn_writer_enabled=True,post_audit_lifecycle_enabled=True,
    ))
    cached,proof=await chat_router._durable_http_idempotency_preflight(
        request,payload,Identity(
            auth_type="jwt",user_id="synthetic",
            organization_id="synthetic-org",
        ),config,container,
    )
    assert proof is None
    assert cached.status_code==status_code
    assert json.loads(cached.body)=={"detail":detail}


@pytest.mark.asyncio
async def test_revoked_grant_epoch_cannot_read_even_expired_replay():
    from se.src.application.messages.errors import MessageSessionAccessDeniedError
    engine,factory,svc,req,grant=await _setup()
    try:
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(ChatRequestIdempotency).values(
                    expires_at=datetime.now(timezone.utc)-timedelta(days=1)
                ))
            await uow.commit()
        grant.current_epoch=5
        with pytest.raises(MessageSessionAccessDeniedError):
            await _status(factory,req,grant)
    finally:await engine.dispose()


@pytest.mark.asyncio
async def test_gc_invalid_batch_bound_and_no_unrelated_deletion():
    from se.src.application.messages.retention import ChatIdempotencyRetention
    from se.src.application.messages.errors import MessageTurnNotReadyError
    engine,factory,svc,req,grant=await _setup()
    try:
        gc=ChatIdempotencyRetention(lambda:_Uow(factory))
        for limit in (0,101,-1,True,1.5):
            with pytest.raises(MessageTurnNotReadyError):
                await gc.tombstone_expired(limit=limit)
        assert await gc.tombstone_expired(limit=2)==0
        async with _Uow(factory) as uow:
            mapping=(await uow.session.execute(
                select(ChatRequestIdempotency))).scalar_one()
            assert mapping.tombstoned_at is None
            assert (await uow.session.execute(select(ChatTurnReceipt))).scalar_one()
    finally:await engine.dispose()


def test_32h_retention_migration_linear_non_destructive_and_default_off():
    import importlib
    from pathlib import Path
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from se.src.infrastructure.config.schemas import AgentSettings
    mod=importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions."
        "32h_s_freeze04_key_retention"
    )
    root=Path(__file__).resolve().parents[3]
    cfg=Config(str(root/"alembic.ini"))
    cfg.set_main_option("script_location",
        str(root/"se/src/infrastructure/storage/migrations/sql"))
    s=ScriptDirectory.from_config(cfg)
    assert s.get_current_head() is not None
    assert "32h_s_freeze04_key_retention" in {revision.revision for revision in s.walk_revisions()}
    assert mod.down_revision=="32g_s_freeze03_sql_grant_contract"
    cols=ChatRequestIdempotency.__table__.c
    assert cols.expires_at.nullable and cols.tombstoned_at.nullable
    assert AgentSettings().post_audit_lifecycle_enabled is False


@pytest.mark.asyncio
async def test_bounded_gc_batches_keep_both_keys_and_all_receipts():
    from se.src.application.messages.retention import ChatIdempotencyRetention
    engine,factory,svc,req,grant=await _setup()
    try:
        second={**req,"session_id":"another-session",
                "turn_id":"another-turn","idempotency_key_digest":"a"*64}
        assert (await svc.persist_request_messages(**second)).created is True
        await svc.claim_execution(
            session_id=second["session_id"], turn_id=second["turn_id"],
            owner_user_id=second["owner_user_id"],
            organization_id="synthetic-org", agent_id=second["agent_id"],
            execution_id="exec-B", require_grant_epoch=True,
        )
        await _commit_failed_terminal(svc, req)
        await _commit_failed_terminal(svc, second, execution_id="exec-B")
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(ChatRequestIdempotency).values(
                    expires_at=datetime.now(timezone.utc)-timedelta(days=1)
                ))
            await uow.commit()
        gc=ChatIdempotencyRetention(lambda:_Uow(factory))
        assert await gc.tombstone_expired(limit=1)==1
        assert await gc.tombstone_expired(limit=1)==1
        assert await gc.tombstone_expired(limit=1)==0
        async with _Uow(factory) as uow:
            keys=(await uow.session.execute(
                select(ChatRequestIdempotency)
            )).scalars().all()
            receipts=(await uow.session.execute(
                select(ChatTurnReceipt)
            )).scalars().all()
            assert len(keys)==len(receipts)==2
            assert all(k.tombstoned_at is not None for k in keys)
    finally:await engine.dispose()


@pytest.mark.asyncio
async def test_expired_key_changed_intent_still_conflicts_no_re_admission():
    from se.src.application.messages.errors import MessageTurnConflictError
    engine,factory,svc,req,grant=await _setup()
    try:
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(ChatRequestIdempotency).values(
                    expires_at=datetime.now(timezone.utc)-timedelta(days=1)
                ))
            await uow.commit()
        with pytest.raises(MessageTurnConflictError):
            await svc.persist_request_messages(**{
                **req,"session_id":"other-provisional",
                "turn_id":"other-turn",
                "client_intent_digest":"a"*64,
            })
        async with _Uow(factory) as uow:
            assert len((await uow.session.execute(
                select(ChatTurnReceipt)
            )).scalars().all())==1
    finally:await engine.dispose()


def test_gc_sql_runtime_role_requires_only_tombstone_column_update():
    from se.src.infrastructure.storage.sql_contracts.chat_permissions import (
        build_reviewed_grant_plan, expected_privilege_keys,
    )
    grants=build_reviewed_grant_plan(
        runtime_role="s2_chat_worker",mutation_role="s2_auth_mutator")
    assert ('GRANT UPDATE (tombstoned_at) ON '
            'public.chat_request_idempotency TO "s2_chat_worker";') in grants
    assert ("column:chat_request_idempotency.tombstoned_at:UPDATE"
            in expected_privilege_keys("runtime"))
    assert not any("GRANT DELETE ON public.chat_request_idempotency" in g
                   for g in grants)


def test_32h_pg_downgrade_refuses_without_live_ddl(monkeypatch):
    import importlib
    mod=importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions."
        "32h_s_freeze04_key_retention"
    )
    monkeypatch.setattr(
        mod.op,"get_bind",
        lambda:SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
    )
    with pytest.raises(RuntimeError,match="Refusing live PostgreSQL"):
        mod.downgrade()


def test_32h_sqlite_downgrade_refuses_retained_key_evidence(monkeypatch):
    import importlib
    mod=importlib.import_module(
        "se.src.infrastructure.storage.migrations.sql.versions."
        "32h_s_freeze04_key_retention"
    )
    bind=SimpleNamespace(
        dialect=SimpleNamespace(name="sqlite"),
        execute=lambda _sql:SimpleNamespace(scalar_one_or_none=lambda:1),
    )
    monkeypatch.setattr(mod.op,"get_bind",lambda:bind)
    with pytest.raises(RuntimeError,match="Refusing rollback"):
        mod.downgrade()
