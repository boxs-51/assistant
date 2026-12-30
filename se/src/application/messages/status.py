"""Owner-scoped read-only durable chat result status/replay.

Never reexecute Agent/Tool on a retry. The Auth/Capability membership
authorization is re-evaluated under the existing SQL grant-epoch row lock.
"""
from __future__ import annotations

from dataclasses import dataclass
import hmac

from sqlalchemy import select

from .response import (
    committed_response, failed_detail,
    expired_key_detail, expired_result_detail,
)
from .errors import (
    MessageSessionAccessDeniedError, MessageTurnConflictError,
    MessageTurnNotReadyError,
)
from ...infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatTurnReceipt, ChatTurnOutput, ChatTurnOutbox,
)
from ...infrastructure.storage.repositories.chat_data.turn_receipts import (
    TurnReceiptRepository,
)


@dataclass(frozen=True)
class DurableTurnStatus:
    status_code: int
    body: dict


class ChatTurnStatusService:
    """Read already-persisted outcomes; no extra write/store or status cache."""

    def __init__(self, uow_factory, grant_epoch_authority):
        self.uow_factory = uow_factory
        self.grant_epoch_authority = grant_epoch_authority

    async def find(
        self, *, owner_user_id: str, organization_id: str | None,
        key_digest: str, identity_digest: str | None = None,
        endpoint: str = "/v1/chat/completions",
        expected_intent_digest: str | None = None,
        expected_delivery: tuple[str, str, str, int] | None = None,
    ) -> DurableTurnStatus | None:
        if self.grant_epoch_authority is None:
            raise MessageTurnNotReadyError("CR-02 grant authority unavailable.")
        async with self.uow_factory() as uow:
            if not hasattr(uow, "session"):
                raise MessageTurnNotReadyError("SQL turn authority unavailable.")
            mapping = await TurnReceiptRepository(uow.session).find_idempotency(
                owner_user_id=owner_user_id,
                endpoint=endpoint, key_digest=key_digest,
                identity_digest=identity_digest,
                for_update=True,
            )
            if mapping is None:
                return None
            session = await uow.sessions.get_by_id(mapping.session_id)
            receipt = (await uow.session.execute(
                select(ChatTurnReceipt).where(
                    ChatTurnReceipt.session_id == mapping.session_id,
                    ChatTurnReceipt.turn_id == mapping.turn_id,
                )
            )).scalar_one_or_none()
            if (
                session is None or receipt is None
                or not receipt.admitted_agent_id
                or session.user_id != owner_user_id
                or session.organization_id != organization_id
                or receipt.owner_user_id != owner_user_id
            ):
                raise MessageSessionAccessDeniedError(
                    "Canonical durable status is not accessible."
                )
            admitted_agent_id = receipt.admitted_agent_id
            try:
                grant = await self.grant_epoch_authority.lock_current(
                    uow=uow, user_id=owner_user_id,
                    organization_id=organization_id,
                    agent_id=admitted_agent_id,
                )
            except PermissionError as exc:
                raise MessageSessionAccessDeniedError(
                    "Canonical durable status is not accessible."
                ) from exc
            # A nonlocking preview may be stale after waiting on the Member
            # row: refresh canonical owner and receipt under their locks,
            # before exposing any pending/completed response metadata.
            locked_session = await uow.sessions.get_by_id(
                mapping.session_id, for_update=True,
            )
            locked_receipt = (await uow.session.execute(
                select(ChatTurnReceipt).where(
                    ChatTurnReceipt.session_id == mapping.session_id,
                    ChatTurnReceipt.turn_id == mapping.turn_id,
                ).with_for_update().execution_options(
                    populate_existing=True,
                )
            )).scalar_one_or_none()
            if (
                locked_session is None
                or locked_receipt is None
                or locked_session.user_id != owner_user_id
                or locked_session.organization_id != organization_id
                or locked_receipt.owner_user_id != owner_user_id
                or locked_receipt.admitted_agent_id != admitted_agent_id
                or admitted_agent_id != grant.agent_id
                or organization_id != grant.organization_id
            ):
                raise MessageSessionAccessDeniedError(
                    "Canonical durable status is not accessible."
                )
            if expected_delivery is not None and expected_delivery != (
                mapping.session_id, mapping.turn_id,
                locked_receipt.active_execution_id,
                locked_receipt.active_execution_epoch,
            ):
                raise MessageSessionAccessDeniedError(
                    "Canonical delivery execution has changed."
                )
            unclaimed_pending = (
                locked_receipt.state == "REQUEST_PERSISTED"
                and locked_receipt.active_execution_id is None
                and locked_receipt.active_execution_epoch == 0
                and locked_receipt.active_grant_epoch is None
                and locked_receipt.active_grant_organization_id is None
                and locked_receipt.active_agent_id is None
            )
            if not unclaimed_pending and (
                locked_receipt.active_grant_epoch != grant.epoch
                or locked_receipt.active_grant_organization_id
                    != grant.organization_id
                or locked_receipt.active_agent_id != grant.agent_id
            ):
                raise MessageSessionAccessDeniedError(
                    "Canonical durable grant epoch has changed."
                )
            if (
                expected_intent_digest is not None
                and not hmac.compare_digest(
                    mapping.intent_digest, expected_intent_digest
                )
            ):
                raise MessageTurnConflictError(
                    "Idempotency key was used for a different intent."
                )

            # TTL limits terminal replay eligibility, not authenticated
            # visibility of a still-running / reconnecting durable execution.
            # Expired keys can NEVER enter a new admission/Agent/Tool path;
            # status is read-only and owner/grant/epoch verified above.
            if locked_receipt.state in {
                "REQUEST_PERSISTED", "RUNNING", "WAITING_FOR_CONNECTION",
            }:
                common = {
                    "session_id": mapping.session_id,
                    "turn_id": mapping.turn_id,
                }
                if locked_receipt.state == "WAITING_FOR_CONNECTION":
                    return DurableTurnStatus(202, {
                        "status": "WAITING_FOR_CONNECTION", **common,
                        "retryable": True,
                    })
                return DurableTurnStatus(202, {
                    "status": "PENDING_OR_RECOVERABLE", **common,
                })

            if await TurnReceiptRepository(uow.session).idempotency_expired(
                mapping
            ):
                # Owner and current Auth grant already checked. An expired
                # key remains a durable anti-replay tombstone; never fall
                # through to Agent admission or a different Session.
                return DurableTurnStatus(410, {
                    "status": "IDEMPOTENCY_KEY_EXPIRED",
                    "session_id": mapping.session_id,
                    "turn_id": mapping.turn_id,
                    "retryable": False,
                    "detail": expired_key_detail(),
                })
            if locked_receipt.state == "FAILED":
                failure = (await uow.session.execute(
                    select(ChatTurnOutbox).where(
                        ChatTurnOutbox.session_id == mapping.session_id,
                        ChatTurnOutbox.turn_id == mapping.turn_id,
                        ChatTurnOutbox.event_name == "chat.output.failed",
                    )
                )).scalar_one_or_none()
                code = failure.payload.get("error_code") if failure else None
                code = (
                    code if isinstance(code, str)
                    and code.isascii() and code.replace("_", "").isalnum()
                    else "DURABLE_EXECUTION_FAILED"
                )
                status_code = failure.payload.get("status_code") if failure else None
                status_code = (
                    status_code if type(status_code) is int
                    and 400 <= status_code <= 599 else 503
                )
                return DurableTurnStatus(status_code, {
                    "status": "FAILED",
                    "session_id": mapping.session_id,
                    "turn_id": mapping.turn_id,
                    "error_code": code,
                    "retryable": False,
                    "detail": failed_detail(
                        code, failure.execution_id if failure else None,
                    ),
                })
            output = (await uow.session.execute(
                select(ChatTurnOutput).where(
                    ChatTurnOutput.session_id == mapping.session_id,
                    ChatTurnOutput.turn_id == mapping.turn_id,
                    ChatTurnOutput.output_slot == "assistant.final.0",
                )
            )).scalar_one_or_none()
            common = {
                "session_id": mapping.session_id,
                "turn_id": mapping.turn_id,
            }
            if output is None:
                return DurableTurnStatus(202, {
                    "status": "PENDING_OR_RECOVERABLE", **common,
                })
            message = (
                await uow.sessions.get_message(
                    mapping.session_id, output.message_id
                )
                if output.message_id else None
            )
            if message is None:
                return DurableTurnStatus(410, {
                    "status": "RESULT_EXPIRED", **common,
                    "detail": expired_result_detail(),
                })
            return DurableTurnStatus(200, {
                "status": "OUTPUT_COMMITTED", **common,
                "response": committed_response(message),
            })
