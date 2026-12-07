"""Read-only R12-F2 proof against the existing Agent SQL authority.

This module does NOT acquire, renew, release, or create Agent leases, consume
resume claims, or start any Agent/Tool. All checks run within the caller's
existing SQL UoW and its CR-02 Member -> Agent -> Session -> Receipt order.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from sqlalchemy import select, func

from ...infrastructure.storage.models.sql.agent.execution import AgentExecutionRecord
from ...infrastructure.storage.models.sql.agent.resume_claim import AgentResumeClaimRecord
from ...runtimes.agent.contracts.recovery import RecoveryActivationResult
from .errors import MessageTurnConflictError, MessageTurnNotReadyError


def _utc(value):
    if not isinstance(value, datetime):
        raise MessageTurnConflictError("Invalid R12 execution lease clock.")
    return (
        value.replace(tzinfo=timezone.utc) if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


async def _lock_running_r12_lease(
    uow, *, execution_id: str, session_id: str, agent_id: str,
    owner_instance_id: str, lease_generation: int,
):
    if (
        not isinstance(owner_instance_id, str) or not owner_instance_id
        or type(lease_generation) is not int or lease_generation <= 0
    ):
        raise MessageTurnConflictError("Invalid R12 execution fence.")
    # Renewable provenance is created with its execution and retained across
    # release/resume. Never wait on a known renewable row while holding the
    # Chat grant lock: its Task writer may be waiting for that same grant.
    preview = (await uow.session.execute(
        select(AgentExecutionRecord.context_state).where(
            AgentExecutionRecord.id == execution_id,
        )
    )).scalar_one_or_none()
    if isinstance(preview, Mapping) and "_uar_fresh_lease" in preview:
        raise MessageTurnConflictError("Renewable execution is not R12 authority.")
    # SELECT FOR UPDATE must precede the canonical Session/Receipt locks.
    # SQLite test fixture cannot prove physical SQL row-lock concurrency.
    record = (await uow.session.execute(
        select(AgentExecutionRecord).where(
            AgentExecutionRecord.id == execution_id,
        ).with_for_update().execution_options(populate_existing=True)
    )).scalar_one_or_none()
    now = _utc((await uow.session.execute(select(func.now()))).scalar_one())
    if (
        record is None or record.state != "RUNNING"
        or (isinstance(record.context_state, Mapping) and "_uar_fresh_lease" in record.context_state)
        or record.session_id != session_id or record.agent_id != agent_id
        or record.owner_instance_id != owner_instance_id
        or record.lease_generation != lease_generation
        or record.lease_expires_at is None
        or _utc(record.lease_expires_at) <= now
    ):
        raise MessageTurnConflictError("R12 Agent execution lease no longer active.")
    return record


def require_matching_r12_caller(
    *, expected_claim_id: str | None,
    expected_lease_generation: int | None,
    expected_owner_instance_id: str | None,
    caller_claim_id: str | None,
    caller_lease_generation: int | None,
    caller_owner_instance_id: str | None,
) -> None:
    """Fail closed unless the trusted R12 caller proves its own generation.

    A receipt snapshot is NOT caller authority. The witness must originate
    from the server's recovery activation/Agent execution context, never
    from client JSON, metadata or an Idempotency-Key.
    """
    if (
        not expected_claim_id
        or type(expected_lease_generation) is not int
        or expected_lease_generation <= 0
        or not expected_owner_instance_id
        or (
            caller_claim_id, caller_lease_generation,
            caller_owner_instance_id,
        ) != (
            expected_claim_id, expected_lease_generation,
            expected_owner_instance_id,
        )
    ):
        raise MessageTurnConflictError(
            "R12 execution caller lease witness missing or stale."
        )


async def require_active_r12_recovery_lease(
    uow, *, execution_id: str, session_id: str, agent_id: str,
    owner_instance_id: str, lease_generation: int,
):
    """Read the same Agent SQL lease before any Session/Receipt row lock."""
    return await _lock_running_r12_lease(
        uow, execution_id=execution_id, session_id=session_id,
        agent_id=agent_id, owner_instance_id=owner_instance_id,
        lease_generation=lease_generation,
    )


async def prove_consumed_r12_recovery(
    uow, *, activation: RecoveryActivationResult, session_id: str,
    agent_id: str, owner_user_id: str,
):
    """Verify the server activation against committed R12 Agent/ResumeClaim rows."""
    if not isinstance(activation, RecoveryActivationResult):
        raise MessageTurnNotReadyError("R12 recovery activation is required.")
    if (
        type(activation.source_execution_revision) is not int
        or type(activation.consumed_execution_revision) is not int
        or activation.source_execution_revision < 0
        or activation.consumed_execution_revision
            != activation.source_execution_revision + 1
    ):
        raise MessageTurnConflictError("R12 consumed execution revision invalid.")
    record = await _lock_running_r12_lease(
        uow, execution_id=activation.execution_id, session_id=session_id,
        agent_id=agent_id,
        owner_instance_id=activation.activation_owner_instance_id,
        lease_generation=activation.lease_generation,
    )
    now = _utc((await uow.session.execute(select(func.now()))).scalar_one())
    if (
        record.revision != activation.consumed_execution_revision
        or record.current_checkpoint_id != activation.checkpoint_id
        or _utc(activation.lease_expires_at) <= now
        or _utc(record.lease_expires_at) < _utc(activation.lease_expires_at)
    ):
        raise MessageTurnConflictError("R12 recovery lease/revision moved.")

    claim = (await uow.session.execute(
        select(AgentResumeClaimRecord).where(
            AgentResumeClaimRecord.claim_id == activation.claim_id,
        )
    )).scalar_one_or_none()
    if (
        claim is None or claim.state != "CONSUMED"
        or claim.execution_id != activation.execution_id
        or claim.resume_request_id != activation.resume_request_id
        or claim.checkpoint_id != activation.checkpoint_id
        or claim.expected_execution_revision
            != activation.source_execution_revision
        or claim.consumed_execution_revision
            != activation.consumed_execution_revision
        or claim.trigger_type != "SERVER_RECOVERY"
        or claim.wait_reason != "RECOVERY"
        or claim.user_id != owner_user_id
    ):
        raise MessageTurnConflictError("R12 consumed recovery claim mismatch.")
    handoff = (claim.metadata_json or {}).get("r12_f2_activation_handoff")
    if not isinstance(handoff, dict) or any((
        handoff.get("version") != 1,
        handoff.get("kind") != "SERVER_RECOVERY_ACTIVATION",
        handoff.get("execution_id") != activation.execution_id,
        handoff.get("checkpoint_id") != activation.checkpoint_id,
        handoff.get("activation_owner_instance_id")
            != activation.activation_owner_instance_id,
        handoff.get("lease_generation") != activation.lease_generation,
        handoff.get("consumed_execution_revision")
            != activation.consumed_execution_revision,
        handoff.get("recovery_plan_fingerprint") != claim.plan_fingerprint,
    )):
        raise MessageTurnConflictError("R12 activation handoff is not canonical.")
    try:
        witnessed_expiry = _utc(datetime.fromisoformat(
            handoff["lease_expires_at"]
        ))
    except (KeyError, TypeError, ValueError) as exc:
        raise MessageTurnConflictError("R12 handoff expiry malformed.") from exc
    if witnessed_expiry != _utc(activation.lease_expires_at):
        raise MessageTurnConflictError("R12 activation expiry changed.")
    return record
