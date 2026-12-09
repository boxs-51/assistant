"""S-FREEZE-01 RED: SQL terminal states and outbox failure are atomic."""
import pytest
from sqlalchemy import select
from se.src.application.messages import CanonicalMessageService
from se.src.application.messages.status import ChatTurnStatusService
from se.src.application.policy.chat_grant_epoch import GrantEpochWitness
from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatTurnReceipt, ChatTurnOutbox, ChatTurnOutput
)
from se.tests.architecture.test_f4_message_asset_integration import _database,_Uow
from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import input_request

ATTEMPT="11111111-1111-4111-8111-111111111111"

class _Grant:
    current_epoch=4
    async def lock_current(self,*,uow,user_id,organization_id,agent_id):
        return GrantEpochWitness(user_id,organization_id,agent_id,self.current_epoch)

async def _setup():
    engine,factory=await _database()
    grant=_Grant()
    svc=CanonicalMessageService(lambda:_Uow(factory),grant_epoch_authority=grant)
    request={**input_request(),"organization_id":"synthetic-org",
             "idempotency_key_digest":"d"*64,"client_intent_digest":"e"*64,
             "idempotency_endpoint":"/v1/chat/completions","require_grant_epoch":True}
    await svc.persist_request_messages(**request)
    epoch=await svc.claim_execution(
        session_id=request["session_id"],turn_id=request["turn_id"],
        owner_user_id=request["owner_user_id"],organization_id="synthetic-org",
        agent_id=request["agent_id"],execution_id="exec-A",require_grant_epoch=True)
    assert epoch==1
    return engine,factory,svc,request,grant

@pytest.mark.asyncio
async def test_waiting_is_persisted_before_replay_status_202():
    engine,factory,svc,req,grant=await _setup()
    try:
        await svc.persist_execution_terminal(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],execution_id="exec-A",
            execution_epoch=1,terminal_state="WAITING_FOR_CONNECTION",
            attempt_id=ATTEMPT,require_grant_epoch=True,
        )
        async with _Uow(factory) as uow:
            receipt=(await uow.session.execute(select(ChatTurnReceipt))).scalar_one()
            assert receipt.state=="WAITING_FOR_CONNECTION"
        status=await ChatTurnStatusService(lambda:_Uow(factory),grant).find(
            owner_user_id=req["owner_user_id"],
            organization_id="synthetic-org",key_digest="d"*64)
        assert status.status_code==202
        assert status.body["status"]=="WAITING_FOR_CONNECTION"
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_failed_sql_receipt_outbox_and_owner_status():
    engine,factory,svc,req,grant=await _setup()
    try:
        await svc.persist_execution_terminal(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],execution_id="exec-A",
            execution_epoch=1,terminal_state="FAILED",
            failure_code="AGENT_TASK_TIMEOUT",failure_status_code=504,
            attempt_id=ATTEMPT,require_grant_epoch=True,
        )
        result=await ChatTurnStatusService(lambda:_Uow(factory),grant).find(
            owner_user_id=req["owner_user_id"],
            organization_id="synthetic-org",key_digest="d"*64)
        assert result.status_code==504
        assert result.body["status"]=="FAILED"
        assert result.body["error_code"]=="AGENT_TASK_TIMEOUT"
        async with _Uow(factory) as uow:
            receipt=(await uow.session.execute(select(ChatTurnReceipt))).scalar_one()
            output=(await uow.session.execute(select(ChatTurnOutput))).scalars().all()
            events=(await uow.session.execute(select(ChatTurnOutbox))).scalars().all()
            assert receipt.state=="FAILED" and not output
            assert len(events)==1 and events[0].event_name=="chat.output.failed"
            assert events[0].payload["attempt_id"]==ATTEMPT
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from se.src.application.messages.outbox import ChatOutputOutboxDispatcher
        bus=SimpleNamespace(publish=AsyncMock())
        dispatcher=ChatOutputOutboxDispatcher(
            lambda:_Uow(factory),bus,
            grant_epoch_authority=grant,require_grant_epoch=True)
        assert await dispatcher.drain_once()==1
        assert await dispatcher.drain_once()==0
        event=bus.publish.await_args.args[0]
        assert event.event_name=="chat.output.failed"
        assert event.payload["error_code"]=="AGENT_TASK_TIMEOUT"
        assert event.payload["status_code"]==504
        assert event.payload["attempt_id"]==ATTEMPT
        assert event.payload["execution_id"]=="exec-A"
        assert event.payload["execution_epoch"]==1
        from se.src.application.messages import (
            MessageStaleExecutionError, MessageTurnConflictError,
        )
        # A repeated server claim cannot restart Agent/Tool after FAILED.
        with pytest.raises(MessageTurnConflictError):
            await svc.claim_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],
                organization_id="synthetic-org",
                agent_id=req["agent_id"],execution_id="exec-A",
                require_grant_epoch=True,
            )
        with pytest.raises(MessageStaleExecutionError):
            await svc.persist_message(
                session_id=req["session_id"],turn_id=req["turn_id"],
                role="assistant", content="late-callback", durable_output=True,
                execution_id="exec-A",execution_epoch=1,
                require_grant_epoch=True,attempt_id=ATTEMPT,
            )
        async with _Uow(factory) as uow:
            assert not (await uow.session.execute(
                select(ChatTurnOutput)
            )).scalars().all()
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_stale_failure_cannot_replace_current_execution():
    from se.src.application.messages import MessageStaleExecutionError
    engine,factory,svc,req,grant=await _setup()
    try:
        with pytest.raises(MessageStaleExecutionError):
            await svc.persist_execution_terminal(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],execution_id="exec-OLD",
                execution_epoch=1,terminal_state="FAILED",
                failure_code="AGENT_TASK_TIMEOUT",failure_status_code=504,
                attempt_id=ATTEMPT,require_grant_epoch=True,
            )
        async with _Uow(factory) as uow:
            receipt=(await uow.session.execute(select(ChatTurnReceipt))).scalar_one()
            assert receipt.state=="RUNNING"
            assert not (await uow.session.execute(select(ChatTurnOutbox))).scalars().all()
    finally: await engine.dispose()


def test_32e_waiting_source_is_linear_child_and_rollout_off():
    from pathlib import Path
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from se.src.infrastructure.config.schemas import AgentSettings
    from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
        ChatTurnReceipt,
    )
    root=Path(__file__).resolve().parents[3]
    cfg=Config(str(root/"alembic.ini"))
    cfg.set_main_option("script_location",
        str(root/"se/src/infrastructure/storage/migrations/sql"))
    scripts=ScriptDirectory.from_config(cfg)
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
    ).down_revision=="32e_s_freeze01_terminal_states"
    assert scripts.get_revision(
        "32e_s_freeze01_terminal_states"
    ).down_revision=="32d_s2_auth_grant_epoch"
    clauses=[
        str(x.sqltext)
        for x in ChatTurnReceipt.__table__.constraints
        if getattr(x,"name",None)=="ck_chat_turn_receipts_state"
    ]
    assert len(clauses)==1 and "WAITING_FOR_CONNECTION" in clauses[0]
    assert AgentSettings().post_audit_lifecycle_enabled is False
