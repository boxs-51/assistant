"""S-FREEZE-04 bounded, explicit idempotency tombstone maintenance.

Never deletes the key mapping, Message, receipt, output, or outbox.
Never schedules itself and never starts Agent/Tool. SQL time + row locks
ensure an expired key cannot be re-admitted by another worker. An owner
must separately authorize physical retention deletion after replay policy.
"""
from __future__ import annotations

from sqlalchemy import select, update, func, and_

from ...infrastructure.storage.models.sql.chat_data.turn_receipt import (
    ChatRequestIdempotency, ChatTurnReceipt,
)
from .errors import MessageTurnNotReadyError


class ChatIdempotencyRetention:
    def __init__(self, uow_factory):
        self.uow_factory = uow_factory

    async def tombstone_expired(self, *, limit: int = 50) -> int:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise MessageTurnNotReadyError("Invalid tombstone batch bound.")
        async with self.uow_factory() as uow:
            if not hasattr(uow, "session"):
                raise MessageTurnNotReadyError("SQL tombstone UoW unavailable.")
            if uow.session.get_bind().dialect.name not in {
                "postgresql", "sqlite",
            }:
                raise MessageTurnNotReadyError("SQL tombstone dialect unavailable.")
            rows = (await uow.session.execute(
                select(ChatRequestIdempotency).join(
                    ChatTurnReceipt,
                    and_(
                        ChatTurnReceipt.session_id
                            == ChatRequestIdempotency.session_id,
                        ChatTurnReceipt.turn_id
                            == ChatRequestIdempotency.turn_id,
                    ),
                ).where(
                    ChatTurnReceipt.state.in_(
                        ("OUTPUT_PERSISTED", "FAILED")
                    ),
                    ChatRequestIdempotency.expires_at.is_not(None),
                    ChatRequestIdempotency.expires_at <= func.now(),
                    ChatRequestIdempotency.tombstoned_at.is_(None),
                ).order_by(
                    ChatRequestIdempotency.expires_at,
                    ChatRequestIdempotency.owner_user_id,
                    ChatRequestIdempotency.endpoint,
                    ChatRequestIdempotency.key_digest,
                ).limit(limit).with_for_update(skip_locked=True)
            )).scalars().all()
            if not rows:
                return 0
            count = 0
            for row in rows:
                result = await uow.session.execute(
                    update(ChatRequestIdempotency).where(
                        ChatRequestIdempotency.owner_user_id == row.owner_user_id,
                        ChatRequestIdempotency.endpoint == row.endpoint,
                        ChatRequestIdempotency.key_digest == row.key_digest,
                        ChatRequestIdempotency.expires_at <= func.now(),
                        ChatRequestIdempotency.tombstoned_at.is_(None),
                    ).values(tombstoned_at=func.now())
                )
                count += result.rowcount
            await uow.commit()
            return count
