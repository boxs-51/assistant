"""SQL-only Chat turn receipt ownership; shares the caller's message UoW.

All writes are in one SQLAlchemy AsyncSession transaction. Unique indexes and
row locks, not EventBus cache or process memory, serialize independent workers.
"""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ...models.sql.chat_data.session import Session, Message
from ...models.sql.chat_data.turn_receipt import ChatTurnReceipt, ChatTurnOutput
from .....application.messages.errors import (
    MessageSessionAccessDeniedError,
    MessageTurnNotReadyError,
)


class TurnReceiptRepository:
    def __init__(self, session):
        self.session = session

    def _insert(self, model):
        dialect = self.session.get_bind().dialect.name
        if dialect == "postgresql":
            return pg_insert(model)
        if dialect == "sqlite":
            return sqlite_insert(model)
        # No fallback that could race or silently disable persistence.
        raise MessageTurnNotReadyError("Durable turn dialect is unavailable.")

    async def ensure_owned_session(
        self, *, session_id: str, owner_user_id: str,
        organization_id: str | None,
    ):
        # INSERT/ON CONFLICT first serializes even when no Session row exists.
        # PostgreSQL waits for conflicting in-flight inserts. SQLite obtains a
        # write intent before SELECT (its FOR UPDATE is a no-op).
        stmt = (
            self._insert(Session)
            .values(
                id=session_id, user_id=owner_user_id,
                organization_id=organization_id,
                status="active", next_message_sequence=0,
            )
            .on_conflict_do_nothing(index_elements=[Session.id])
            .returning(Session.id)
        )
        created = (await self.session.execute(stmt)).scalar_one_or_none() is not None
        row = (await self.session.execute(
            select(Session).where(Session.id == session_id).with_for_update()
        )).scalar_one_or_none()
        if row is None or row.user_id != owner_user_id:
            raise MessageSessionAccessDeniedError(
                "Session is not accessible."
            )
        return row, created

    async def existing_message_for_turn(
        self, *, session_id: str, turn_id: str,
    ) -> bool:
        # Historical Session Messages may predate schema 32a. Never create a
        # new receipt for an already-persisted untracked turn.
        prior = (await self.session.execute(
            select(Message.id).where(
                Message.session_id == session_id,
                Message.turn_id == turn_id,
            ).limit(1)
        )).scalar_one_or_none()
        return prior is not None

    async def claim_request(
        self, *, session_id: str, turn_id: str, owner_user_id: str,
        request_hash: str, policy_fingerprint: str | None,
    ) -> tuple[ChatTurnReceipt, bool]:
        stmt = (
            self._insert(ChatTurnReceipt)
            .values(
                session_id=session_id, turn_id=turn_id,
                owner_user_id=owner_user_id, request_hash=request_hash,
                policy_fingerprint=policy_fingerprint,
                canonical_version=1, state="REQUEST_PERSISTED",
                request_message_count=0,
            )
            .on_conflict_do_nothing(index_elements=[
                ChatTurnReceipt.session_id, ChatTurnReceipt.turn_id,
            ])
            .returning(ChatTurnReceipt.turn_id)
        )
        created = (await self.session.execute(stmt)).scalar_one_or_none() is not None
        receipt = (await self.session.execute(
            select(ChatTurnReceipt).where(
                ChatTurnReceipt.session_id == session_id,
                ChatTurnReceipt.turn_id == turn_id,
            ).with_for_update()
        )).scalar_one()
        if receipt.owner_user_id != owner_user_id:
            raise MessageSessionAccessDeniedError("Turn is not accessible.")
        return receipt, created

    async def lock_request_for_output(
        self, *, session_id: str, turn_id: str,
        owner_user_id: str,
    ) -> ChatTurnReceipt | None:
        # A no-op UPDATE obtains a transaction-scoped write lock on SQLite
        # and an exclusive row lock on PostgreSQL BEFORE checking output slot.
        matched = (await self.session.execute(
            update(ChatTurnReceipt).where(
                ChatTurnReceipt.session_id == session_id,
                ChatTurnReceipt.turn_id == turn_id,
            ).values(updated_at=ChatTurnReceipt.updated_at)
            .returning(ChatTurnReceipt.turn_id)
        )).scalar_one_or_none()
        if matched is None:
            return None
        receipt = (await self.session.execute(
            select(ChatTurnReceipt).where(
                ChatTurnReceipt.session_id == session_id,
                ChatTurnReceipt.turn_id == turn_id,
            ).with_for_update()
        )).scalar_one()
        if receipt.owner_user_id != owner_user_id:
            raise MessageSessionAccessDeniedError("Turn is not accessible.")
        return receipt

    async def get_output(
        self, *, session_id: str, turn_id: str, output_slot: str,
    ) -> ChatTurnOutput | None:
        return (await self.session.execute(
            select(ChatTurnOutput).where(
                ChatTurnOutput.session_id == session_id,
                ChatTurnOutput.turn_id == turn_id,
                ChatTurnOutput.output_slot == output_slot,
            ).with_for_update()
        )).scalar_one_or_none()

    async def bind_output(
        self, *, receipt: ChatTurnReceipt, output_slot: str,
        response_hash: str, message_id: str,
    ) -> None:
        self.session.add(ChatTurnOutput(
            session_id=receipt.session_id,
            turn_id=receipt.turn_id,
            output_slot=output_slot,
            response_hash=response_hash,
            message_id=message_id,
        ))
        receipt.state = "OUTPUT_PERSISTED"
        await self.session.flush()
