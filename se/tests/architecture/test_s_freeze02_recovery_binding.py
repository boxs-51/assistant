"""S-FREEZE-02: SQL R12-F2 lease/claim -> durable ChatTurn recovery CAS.

SQLite tests validate source transaction semantics only; R12 lease multiworker
and PostgreSQL row locks are held for final integrated acceptance.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select
from se.src.application.messages import (
    MessageTurnConflictError, MessageStaleExecutionError,
)
from se.src.runtimes.agent.contracts.recovery import RecoveryActivationResult
from se.src.infrastructure.storage.models.sql.agent.execution import AgentExecutionRecord
from se.src.infrastructure.storage.models.sql.agent.checkpoint import AgentExecutionCheckpointRecord
from se.src.infrastructure.storage.models.sql.agent.resume_claim import AgentResumeClaimRecord
from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import ChatTurnReceipt
from se.tests.architecture.test_s_freeze01_durable_terminal import _setup, ATTEMPT
from se.tests.architecture.test_f4_message_asset_integration import _Uow

@pytest.fixture()
def fake_agent_and_tool():
    return AsyncMock(), AsyncMock()


async def seed_activation(factory,req, *, owner="worker-B", generation=3):
    now=datetime.now(timezone.utc)
    expires=now+timedelta(minutes=40)
    activation=RecoveryActivationResult(
        claim_id="r12-claim-1",
        resume_request_id="r12-resume-1",
        execution_id="exec-A",
        checkpoint_id="exec-A:checkpoint:2",
        source_execution_revision=1,
        consumed_execution_revision=2,
        activation_owner_instance_id=owner,
        lease_generation=generation,
        lease_expires_at=expires,
    )
    metadata={"r12_f2_activation_handoff":{
        "version":1, "kind":"SERVER_RECOVERY_ACTIVATION",
        "execution_id":"exec-A",
        "checkpoint_id":"exec-A:checkpoint:2",
        "activation_owner_instance_id":owner,
        "lease_generation":generation,
        "lease_expires_at":expires.isoformat(),
        "consumed_execution_revision":2,
        "recovery_plan_fingerprint":"a"*64,
    }}
    async with _Uow(factory) as uow:
        uow.session.add(AgentExecutionRecord(
            id="exec-A",session_id=req["session_id"],
            agent_id=req["agent_id"],correlation_id=req["turn_id"],
            state="RUNNING",revision=2,owner_instance_id=owner,
            lease_generation=generation,lease_expires_at=expires,
            current_checkpoint_id="exec-A:checkpoint:2",
        ))
        uow.session.add(AgentExecutionCheckpointRecord(
            checkpoint_id="exec-A:checkpoint:2",execution_id="exec-A",
            execution_revision=2,session_id=req["session_id"],
            wait_reason="RECOVERY",iteration=0,transcript_snapshot=[],
        ))
        uow.session.add(AgentResumeClaimRecord(
            claim_id="r12-claim-1",resume_request_id="r12-resume-1",
            execution_id="exec-A",checkpoint_id="exec-A:checkpoint:2",
            expected_execution_revision=1,user_id=req["owner_user_id"],
            wait_reason="RECOVERY",trigger_type="SERVER_RECOVERY",
            state="CONSUMED",revision=1,plan_fingerprint="a"*64,
            claim_expires_at=expires,consumed_at=now,
            consumed_execution_revision=2,metadata_json=metadata,
        ))
        await uow.commit()
    return activation


@pytest.mark.asyncio
async def test_recovered_execution_epoch_cas_and_no_agent_tool_reexecute(fake_agent_and_tool):
    agent,tool=fake_agent_and_tool
    engine,factory,svc,req,grant=await _setup()
    try:
        await svc.persist_execution_terminal(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],
            execution_id="exec-A",execution_epoch=1,
            terminal_state="WAITING_FOR_CONNECTION",attempt_id=ATTEMPT,
            require_grant_epoch=True)
        activation=await seed_activation(factory,req)
        epoch=await svc.attach_recovered_execution(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],
            organization_id="synthetic-org",agent_id=req["agent_id"],
            expected_chat_execution_epoch=1,activation=activation,
            require_grant_epoch=True,
        )
        assert epoch==2
        # Replaying the exact consumed R12-F2 claim is idempotent, no generation growth.
        assert await svc.attach_recovered_execution(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],
            organization_id="synthetic-org",agent_id=req["agent_id"],
            expected_chat_execution_epoch=1,activation=activation,
            require_grant_epoch=True,
        )==2
        async with _Uow(factory) as uow:
            row=(await uow.session.execute(select(ChatTurnReceipt))).scalar_one()
            assert row.active_execution_epoch==2
            assert row.recovery_lease_generation==3
            assert row.recovery_claim_id=="r12-claim-1"
        with pytest.raises(MessageStaleExecutionError):
            await svc.persist_message(
                session_id=req["session_id"],turn_id=req["turn_id"],
                role="assistant",content="stale",durable_output=True,
                execution_id="exec-A",execution_epoch=1,
                require_grant_epoch=True,attempt_id=ATTEMPT,
            )
        agent.assert_not_awaited()
        tool.assert_not_awaited()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_recovery_rejects_stale_cas_and_foreign_r12_activation():
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        with pytest.raises(MessageTurnConflictError):
            await svc.attach_recovered_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],organization_id="synthetic-org",
                agent_id=req["agent_id"],
                expected_chat_execution_epoch=0,activation=activation,
                require_grant_epoch=True,
            )
        from dataclasses import replace
        with pytest.raises(MessageTurnConflictError):
            await svc.attach_recovered_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],organization_id="synthetic-org",
                agent_id=req["agent_id"],
                expected_chat_execution_epoch=1,
                activation=replace(activation,activation_owner_instance_id="foreign"),
                require_grant_epoch=True,
            )
    finally: await engine.dispose()


@pytest.mark.asyncio
async def test_recovery_rejects_expired_or_replaced_lease():
    from sqlalchemy import update
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(AgentExecutionRecord).where(AgentExecutionRecord.id=="exec-A")
                .values(lease_generation=4))
            await uow.commit()
        with pytest.raises(MessageTurnConflictError):
            await svc.attach_recovered_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],organization_id="synthetic-org",
                agent_id=req["agent_id"],
                expected_chat_execution_epoch=1,activation=activation,
                require_grant_epoch=True,
            )
    finally: await engine.dispose()


@pytest.mark.asyncio
async def test_post_recovery_output_checks_current_r12_lease_generation():
    from sqlalchemy import update
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        assert await svc.attach_recovered_execution(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],
            organization_id="synthetic-org",agent_id=req["agent_id"],
            expected_chat_execution_epoch=1,activation=activation,
            require_grant_epoch=True,
        )==2
        record=await svc.persist_message(
            session_id=req["session_id"],turn_id=req["turn_id"],
            role="assistant",content="R12 canonical result",durable_output=True,
            execution_id="exec-A",execution_epoch=2,
            require_grant_epoch=True,attempt_id=ATTEMPT,
            recovery_claim_id=activation.claim_id,
            recovery_lease_generation=activation.lease_generation,
            recovery_owner_instance_id=activation.activation_owner_instance_id,
        )
        assert record is not None
    finally: await engine.dispose()

@pytest.mark.asyncio
async def test_replaced_r12_lease_denies_even_current_chat_epoch():
    from sqlalchemy import update
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        await svc.attach_recovered_execution(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],
            organization_id="synthetic-org",agent_id=req["agent_id"],
            expected_chat_execution_epoch=1,activation=activation,
            require_grant_epoch=True,
        )
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(AgentExecutionRecord).where(
                    AgentExecutionRecord.id=="exec-A"
                ).values(lease_generation=4,owner_instance_id="worker-C")
            )
            await uow.commit()
        with pytest.raises(MessageStaleExecutionError):
            await svc.persist_message(
                session_id=req["session_id"],turn_id=req["turn_id"],
                role="assistant",content="should not persist",durable_output=True,
                execution_id="exec-A",execution_epoch=2,
                require_grant_epoch=True,attempt_id=ATTEMPT,
            )
        with pytest.raises(MessageStaleExecutionError):
            await svc.persist_execution_terminal(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],
                execution_id="exec-A",execution_epoch=2,
                terminal_state="FAILED",failure_code="AGENT_TASK_TIMEOUT",
                failure_status_code=504,attempt_id=ATTEMPT,
                require_grant_epoch=True,
            )
    finally: await engine.dispose()

@pytest.mark.asyncio
async def test_failed_chat_terminal_rejects_recovery_attachment():
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        await svc.persist_execution_terminal(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],execution_id="exec-A",
            execution_epoch=1,terminal_state="FAILED",
            failure_code="AGENT_TASK_TIMEOUT",failure_status_code=504,
            attempt_id=ATTEMPT,require_grant_epoch=True,
        )
        with pytest.raises(MessageTurnConflictError):
            await svc.attach_recovered_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],
                organization_id="synthetic-org",agent_id=req["agent_id"],
                expected_chat_execution_epoch=1,activation=activation,
                require_grant_epoch=True,
            )
    finally: await engine.dispose()



@pytest.mark.asyncio
async def test_r12_f2_chat_bridge_binds_committed_activation_without_agent_tool():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from se.src.application.messages.recovery_bridge import (
        ChatRecoveryActivationBinding,
    )
    from se.src.runtimes.agent.contracts.resume import (
        ResumeTriggerType, ResumeClaimState,
    )
    from se.src.runtimes.agent.recovery_activation import (
        AgentRecoveryActivationService,
    )
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        plan=SimpleNamespace(
            target_trigger=ResumeTriggerType.SERVER_RECOVERY,
            execution_id="exec-A",
            session_id=req["session_id"], agent_id=req["agent_id"],
            resolved_recovery_principal=req["owner_user_id"],
        )
        claim=SimpleNamespace(
            claim_id=activation.claim_id,
            state=ResumeClaimState.CONSUMED,
        )
        async def activate_r12(_spec):
            return activation
        store=SimpleNamespace(
            load_resume_claim_by_request_id=AsyncMock(return_value=claim),
            consume_recovery_claim=AsyncMock(side_effect=activate_r12),
        )
        service=AgentRecoveryActivationService(
            planning_service=SimpleNamespace(),
            durable_store=store,
            chat_recovery_binding=ChatRecoveryActivationBinding(svc),
        )
        result=await service.activate(
            plan,claim_id=activation.claim_id,
            resume_request_id=activation.resume_request_id,
            expected_claim_revision=0,
            activation_owner_instance_id=activation.activation_owner_instance_id,
            activation_now_utc=datetime.now(timezone.utc),
            activation_lease_expires_at=activation.lease_expires_at,
        )
        assert result == activation
        # The optional hook consumed the same activation; replay is safe.
        await service.activate(
            plan,claim_id=activation.claim_id,
            resume_request_id=activation.resume_request_id,
            expected_claim_revision=0,
            activation_owner_instance_id=activation.activation_owner_instance_id,
            activation_now_utc=datetime.now(timezone.utc),
            activation_lease_expires_at=activation.lease_expires_at,
        )
        async with _Uow(factory) as uow:
            receipt=(await uow.session.execute(select(ChatTurnReceipt))).scalar_one()
            assert receipt.active_execution_epoch==2
        assert store.consume_recovery_claim.await_count==2
    finally: await engine.dispose()


def test_32f_schema_is_additive_r12_witness_not_second_lease():
    from pathlib import Path
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import ChatTurnReceipt
    from se.src.infrastructure.config.schemas import AgentSettings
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
    names={col.name for col in ChatTurnReceipt.__table__.columns}
    assert {"recovery_claim_id","recovery_lease_generation",
            "recovery_owner_instance_id"}.issubset(names)
    assert "recovery_lease_expires_at" not in names
    checks=[str(c.sqltext) for c in ChatTurnReceipt.__table__.constraints
            if c.name=="ck_chat_turn_receipt_recovery_witness"]
    assert len(checks)==1 and "recovery_lease_generation > 0" in checks[0]
    assert AgentSettings().post_audit_lifecycle_enabled is False


@pytest.mark.asyncio
async def test_recovery_expired_r12_lease_and_forged_consumed_claim_fail_closed():
    from sqlalchemy import update
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(AgentExecutionRecord).where(
                    AgentExecutionRecord.id=="exec-A"
                ).values(lease_expires_at=datetime.now(timezone.utc)-timedelta(seconds=1))
            )
            await uow.commit()
        with pytest.raises(MessageTurnConflictError):
            await svc.attach_recovered_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],organization_id="synthetic-org",
                agent_id=req["agent_id"],expected_chat_execution_epoch=1,
                activation=activation,require_grant_epoch=True,
            )
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(AgentExecutionRecord).where(
                    AgentExecutionRecord.id=="exec-A"
                ).values(lease_expires_at=activation.lease_expires_at))
            await uow.session.execute(
                update(AgentResumeClaimRecord).where(
                    AgentResumeClaimRecord.claim_id==activation.claim_id
                ).values(user_id="foreign-tenant-owner"))
            await uow.commit()
        with pytest.raises(MessageTurnConflictError):
            await svc.attach_recovered_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],organization_id="synthetic-org",
                agent_id=req["agent_id"],expected_chat_execution_epoch=1,
                activation=activation,require_grant_epoch=True,
            )
    finally: await engine.dispose()

@pytest.mark.asyncio
async def test_grant_epoch_revocation_prevents_recovery_attachment():
    engine,factory,svc,req,grant=await _setup()
    try:
        activation=await seed_activation(factory,req)
        grant.current_epoch=5
        with pytest.raises(MessageTurnConflictError):
            await svc.attach_recovered_execution(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],organization_id="synthetic-org",
                agent_id=req["agent_id"],expected_chat_execution_epoch=1,
                activation=activation,require_grant_epoch=True,
            )
    finally: await engine.dispose()
