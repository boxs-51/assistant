"""Recover committed Chat output notifications without reexecuting Agent/Tool.

At-least-once delivery: event IDs are stable, and a crash between publish and
the delivered_at acknowledgement may repeat an event. Consumers dedupe.
The SQL order is User/Member -> Session -> Receipt -> Outbox.
"""
from __future__ import annotations
from typing import Any
from .response import committed_response, failed_detail

from sqlalchemy import select

from ...domain.schemas.event import BaseEvent
from ...infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatTurnReceipt, ChatTurnOutbox,
)
from ...infrastructure.storage.repositories.chat_data.turn_receipts import (
    TurnReceiptRepository,
)


class ChatOutputOutboxDispatcher:
    def __init__(
        self, uow_factory, event_bus, *, grant_epoch_authority=None,
        require_grant_epoch: bool = False,
    ) -> None:
        self.uow_factory = uow_factory
        self.event_bus = event_bus
        self.grant_epoch_authority = grant_epoch_authority
        self.require_grant_epoch = require_grant_epoch

    async def drain_once(self, *, limit: int = 25) -> int:
        """Reconcile pending output IDs, claiming one row per transaction.

        Discovery is intentionally UNLOCKED. A recovery worker must never
        lock an Outbox row before the Member/Session/Receipt locks used by
        the canonical output writer.
        """
        async with self.uow_factory() as uow:
            repo = TurnReceiptRepository(uow.session)
            ids = [
                item.id for item in
                await repo.peek_pending_output_events(
                    batch_size=limit,
                    require_grant_epoch=self.require_grant_epoch,
                )
            ]
        count = 0
        for event_id in ids:
            async with self.uow_factory() as uow:
                repo = TurnReceiptRepository(uow.session)
                snapshot = (await uow.session.execute(
                    select(ChatTurnOutbox).where(
                        ChatTurnOutbox.id == event_id,
                        ChatTurnOutbox.delivered_at.is_(None),
                    )
                )).scalar_one_or_none()
                if snapshot is None:
                    continue
                session = await uow.sessions.get_by_id(snapshot.session_id)
                receipt = (await uow.session.execute(
                    select(ChatTurnReceipt).where(
                        ChatTurnReceipt.session_id == snapshot.session_id,
                        ChatTurnReceipt.turn_id == snapshot.turn_id,
                    )
                )).scalar_one_or_none()
                if session is None or receipt is None:
                    # Missing owner is not authority to publish message data.
                    raise RuntimeError("Outbox canonical owner unavailable.")
                if self.require_grant_epoch and (
                    receipt.active_grant_epoch is None
                    or snapshot.execution_id is None
                    or snapshot.execution_epoch is None
                ):
                    raise RuntimeError("Unfenced outbox result is not deliverable.")

                expected_grant_epoch = receipt.active_grant_epoch
                expected_agent_id = receipt.active_agent_id
                expected_grant_org = receipt.active_grant_organization_id
                authorized = True
                if (
                    snapshot.execution_id is not None
                    or receipt.active_grant_epoch is not None
                ):
                    if (
                        self.grant_epoch_authority is None
                        or receipt.active_grant_epoch is None
                        or not receipt.active_agent_id
                        or not receipt.active_grant_organization_id
                    ):
                        raise RuntimeError("CR-02 outbox authority unavailable.")
                    try:
                        grant = await self.grant_epoch_authority.lock_current(
                            uow=uow, user_id=receipt.owner_user_id,
                            organization_id=receipt.active_grant_organization_id,
                            agent_id=receipt.active_agent_id,
                        )
                        authorized = grant.epoch == receipt.active_grant_epoch
                    except PermissionError:
                        authorized = False

                # Canonical lock ordering after optional Auth grant row.
                locked_session = await uow.sessions.get_by_id(
                    snapshot.session_id, for_update=True,
                )
                if (
                    locked_session is None
                    or locked_session.user_id != receipt.owner_user_id
                ):
                    raise RuntimeError("Outbox Session owner changed.")
                locked_receipt = await repo.lock_request_for_output(
                    session_id=snapshot.session_id,
                    turn_id=snapshot.turn_id,
                    owner_user_id=receipt.owner_user_id,
                )
                if locked_receipt is None:
                    raise RuntimeError("Outbox receipt disappeared.")
                item = await repo.lock_pending_output_event(event_id=event_id)
                if item is None:
                    continue
                if (
                    locked_receipt.active_grant_epoch is not None
                    and (
                        not authorized
                        or locked_receipt.active_grant_epoch
                            != expected_grant_epoch
                        or locked_receipt.active_agent_id != expected_agent_id
                        or locked_receipt.active_grant_organization_id
                            != expected_grant_org
                        or locked_receipt.active_execution_id
                            != item.execution_id
                        or locked_receipt.active_execution_epoch
                            != item.execution_epoch
                    )
                ):
                    authorized = False

                if authorized:
                    message = (
                        await uow.sessions.get_message(
                            item.session_id, item.message_id,
                        )
                        if item.message_id is not None else None
                    )
                else:
                    message = None
                if item.event_name == "chat.output.failed" and authorized:
                    name = "chat.output.failed"
                    status_code = item.payload.get("status_code")
                    payload: dict[str, Any] = failed_detail(
                        item.payload.get("error_code"),
                        item.execution_id,
                    )
                    payload["status_code"] = (
                        status_code if type(status_code) is int
                        and 400 <= status_code <= 599 else 503
                    )
                elif message is None:
                    name = "chat.output.failed"
                    payload: dict[str, Any] = {
                        "error": "Committed output is unavailable.",
                        "error_code": (
                            "CURRENT_GRANT_REVOKED"
                            if not authorized else "DURABLE_OUTPUT_EXPIRED"
                        ),
                        "failure_domain": "MESSAGE_PERSISTENCE",
                        "retryable": False,
                        "status_code": 403 if not authorized else 410,
                    }
                else:
                    name = "chat.output.committed"
                    payload = {
                        "response": committed_response(message),
                        "_server_durable_turn": True,
                        "message_id": item.message_id,
                        "execution_id": item.execution_id,
                        "execution_epoch": item.execution_epoch,
                        "attempt_id": item.payload.get("attempt_id"),
                        "recovered": True,
                    }

                # Correlate unsuccessful as well as successful terminal
                # with the owning HTTP attempt and execution generation.
                payload.update({
                    "attempt_id": item.payload.get("attempt_id"),
                    "execution_id": item.execution_id,
                    "execution_epoch": item.execution_epoch,
                })
                await self.event_bus.publish(BaseEvent(
                    event_id=item.id,
                    event_name=name,
                    session_id=item.session_id,
                    turn_id=item.turn_id,
                    payload=payload,
                ))
                await repo.mark_output_delivered(item)
                await uow.commit()
                count += 1
        return count
