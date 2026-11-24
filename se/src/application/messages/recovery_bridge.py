"""Optional S-FREEZE-02 handoff from R12-F2 to canonical Chat receipt.

No scheduling, Agent execution or Tool replay occurs here. Only call after
the existing R12 recovery activation has committed and returned its receipt.
"""
from __future__ import annotations

from sqlalchemy import select

from ...infrastructure.storage.models.sql.chat_data.turn_receipt import ChatTurnReceipt
from ...runtimes.agent.contracts.recovery import (
    RecoveryActivationResult, RecoveryPlan,
)
from ...runtimes.agent.contracts.resume import ResumeTriggerType
from .errors import MessageTurnConflictError, MessageTurnNotReadyError


class ChatRecoveryActivationBinding:
    def __init__(self, canonical_message_service):
        self._messages = canonical_message_service

    async def bind(
        self, *, plan: RecoveryPlan, activation: RecoveryActivationResult,
    ) -> int:
        if (
            not isinstance(activation, RecoveryActivationResult)
            or plan.target_trigger != ResumeTriggerType.SERVER_RECOVERY
            or plan.execution_id != activation.execution_id
        ):
            raise MessageTurnNotReadyError("R12 server recovery required.")
        async with self._messages.uow_factory() as uow:
            receipt = (await uow.session.execute(
                select(ChatTurnReceipt).where(
                    ChatTurnReceipt.session_id == plan.session_id,
                    ChatTurnReceipt.active_execution_id == activation.execution_id,
                    ChatTurnReceipt.admitted_agent_id == plan.agent_id,
                    ChatTurnReceipt.owner_user_id
                        == plan.resolved_recovery_principal,
                )
            )).scalar_one_or_none()
            if receipt is None:
                raise MessageTurnConflictError(
                    "No matching canonical Chat recovery receipt."
                )
            session = await uow.sessions.get_by_id(plan.session_id)
            if (
                session is None
                or session.user_id != plan.resolved_recovery_principal
            ):
                raise MessageTurnConflictError(
                    "Chat recovery owner mismatch."
                )
            expected_epoch = receipt.active_execution_epoch
            if receipt.recovery_claim_id == activation.claim_id:
                expected_epoch -= 1
            turn_id = receipt.turn_id
            org_id = session.organization_id
        # Unlocked discovery is never authorization. The service re-locks
        # CR-02 -> R12 Agent -> Session -> Receipt, then CASes the epoch.
        return await self._messages.attach_recovered_execution(
            session_id=plan.session_id, turn_id=turn_id,
            owner_user_id=plan.resolved_recovery_principal,
            organization_id=org_id, agent_id=plan.agent_id,
            expected_chat_execution_epoch=expected_epoch,
            activation=activation, require_grant_epoch=True,
        )
