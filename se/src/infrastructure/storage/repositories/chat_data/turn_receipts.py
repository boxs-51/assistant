"""SQL-only Chat turn receipt ownership; shares the caller's message UoW.

All writes are in one SQLAlchemy AsyncSession transaction. Unique indexes and
row locks, not EventBus cache or process memory, serialize independent workers.
"""
from __future__ import annotations

from sqlalchemy import select, update, func, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ...models.sql.chat_data.session import Session, Message
from ...models.sql.chat_data.turn_receipt import (
    ChatTurnReceipt, ChatTurnOutput, ChatRequestIdempotency, ChatTurnOutbox,
)
from .....application.messages.idempotency import IDEMPOTENCY_TTL_DAYS
from .....application.messages.errors import (
    MessageSessionAccessDeniedError,
    MessageTurnNotReadyError,
    MessageTurnConflictError,
    MessageTurnResultExpiredError,
    MessageStaleExecutionError,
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
        agent_id: str | None = None,
    ) -> tuple[ChatTurnReceipt, bool]:
        stmt = (
            self._insert(ChatTurnReceipt)
            .values(
                session_id=session_id, turn_id=turn_id,
                owner_user_id=owner_user_id, request_hash=request_hash,
                policy_fingerprint=policy_fingerprint,
                admitted_agent_id=agent_id,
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
            ).with_for_update().execution_options(populate_existing=True)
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
            ).with_for_update().execution_options(populate_existing=True)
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
        execution_id: str | None = None,
        execution_epoch: int | None = None,
    ) -> None:
        self.session.add(ChatTurnOutput(
            session_id=receipt.session_id,
            turn_id=receipt.turn_id,
            output_slot=output_slot,
            response_hash=response_hash,
            message_id=message_id,
            committed_execution_id=execution_id,
            committed_execution_epoch=execution_epoch,
        ))
        receipt.state = "OUTPUT_PERSISTED"
        await self.session.flush()


    def _key_expiry_expression(self):
        # Database time, not local clock: deterministic for all HTTP workers.
        dialect = self.session.get_bind().dialect.name
        if dialect == "postgresql":
            return func.now() + text(
                f"INTERVAL '{IDEMPOTENCY_TTL_DAYS} days'"
            )
        if dialect == "sqlite":
            return func.datetime(
                "now", f"+{IDEMPOTENCY_TTL_DAYS} days"
            )
        raise MessageTurnNotReadyError("SQL TTL dialect unavailable.")

    async def idempotency_expired(
        self, row: ChatRequestIdempotency,
    ) -> bool:
        if row.tombstoned_at is not None:
            return True
        if row.expires_at is None:
            # Legacy pre-32h key, no retroactive expiry or backfill.
            return False
        return bool((await self.session.execute(
            select(
                ChatRequestIdempotency.expires_at <= func.now()
            ).where(
                ChatRequestIdempotency.owner_user_id == row.owner_user_id,
                ChatRequestIdempotency.endpoint == row.endpoint,
                ChatRequestIdempotency.key_digest == row.key_digest,
            )
        )).scalar_one())

    async def claim_idempotency(
        self, *, owner_user_id: str, endpoint: str, key_digest: str,
        intent_digest: str, session_id: str, turn_id: str,
        digest_scheme: str | None = None, mac_key_id: str | None = None,
        identity_digest: str | None = None, legacy_key_digest: str | None = None,
    ) -> tuple[ChatRequestIdempotency, bool]:
        """Claim a client key BEFORE the owned Session lock, in one SQL UoW."""
        if digest_scheme is not None:
            if digest_scheme != "HMAC_V2" or None in (mac_key_id, identity_digest, legacy_key_digest):
                raise MessageTurnNotReadyError("Incomplete HMAC v2 idempotency authority.")
            return await self._claim_idempotency_v2(owner_user_id=owner_user_id, endpoint=endpoint, writer_digest=key_digest, intent_digest=intent_digest, session_id=session_id, turn_id=turn_id, mac_key_id=mac_key_id, identity_digest=identity_digest, legacy_key_digest=legacy_key_digest)
        import hmac
        if (
            not owner_user_id or not session_id or not turn_id
            or endpoint != "/v1/chat/completions"
            or len(key_digest) != 64 or len(intent_digest) != 64
            or any(c not in "0123456789abcdef" for c in key_digest + intent_digest)
        ):
            raise MessageTurnNotReadyError("Invalid idempotency authority.")
        stmt = (
            self._insert(ChatRequestIdempotency)
            .values(owner_user_id=owner_user_id, endpoint=endpoint,
                key_digest=key_digest, intent_digest=intent_digest,
                session_id=session_id, turn_id=turn_id,
                expires_at=self._key_expiry_expression())
            .on_conflict_do_nothing(index_elements=[
                ChatRequestIdempotency.owner_user_id,
                ChatRequestIdempotency.endpoint,
                ChatRequestIdempotency.key_digest,
            ])
            .returning(ChatRequestIdempotency.key_digest)
        )
        created = (await self.session.execute(stmt)).scalar_one_or_none() is not None
        row = (await self.session.execute(
            select(ChatRequestIdempotency).where(
                ChatRequestIdempotency.owner_user_id == owner_user_id,
                ChatRequestIdempotency.endpoint == endpoint,
                ChatRequestIdempotency.key_digest == key_digest,
            ).with_for_update()
        )).scalar_one()
        if not hmac.compare_digest(row.intent_digest, intent_digest):
            raise MessageTurnConflictError(
                "Idempotency key was already used with different intent."
            )
        if not created and await self.idempotency_expired(row):
            # Mapping remains committed forever as an anti-replay tombstone.
            # Never mint another Session, receipt, Agent or Tool for this key.
            raise MessageTurnResultExpiredError(
                "Idempotency replay eligibility has expired."
            )
        return row, created

    async def _claim_idempotency_v2(
        self, *, owner_user_id: str, endpoint: str, writer_digest: str,
        intent_digest: str, session_id: str, turn_id: str, mac_key_id: str,
        identity_digest: str, legacy_key_digest: str,
    ) -> tuple[ChatRequestIdempotency, bool]:
        import hmac
        from re import fullmatch
        values = (writer_digest, intent_digest, identity_digest, legacy_key_digest)
        if (not owner_user_id or not session_id or not turn_id
                or endpoint != "/v1/chat/completions"
                or any(not isinstance(v, str) or fullmatch(r"[0-9a-f]{64}", v) is None for v in values)
                or not isinstance(mac_key_id, str)
                or fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", mac_key_id) is None):
            raise MessageTurnNotReadyError("Invalid HMAC v2 idempotency authority.")

        async def candidates():
            legacy = (await self.session.execute(
                select(ChatRequestIdempotency).where(
                    ChatRequestIdempotency.owner_user_id == owner_user_id,
                    ChatRequestIdempotency.endpoint == endpoint,
                    ChatRequestIdempotency.key_digest == legacy_key_digest,
                    ChatRequestIdempotency.digest_scheme.is_(None),
                ).with_for_update()
            )).scalar_one_or_none()
            current = (await self.session.execute(
                select(ChatRequestIdempotency).where(
                    ChatRequestIdempotency.owner_user_id == owner_user_id,
                    ChatRequestIdempotency.endpoint == endpoint,
                    ChatRequestIdempotency.identity_digest == identity_digest,
                ).with_for_update()
            )).scalar_one_or_none()
            if legacy is not None and current is not None:
                raise MessageTurnNotReadyError("Ambiguous idempotency mapping.")
            return legacy or current

        row = await candidates()
        if row is not None:
            if not hmac.compare_digest(row.intent_digest, intent_digest):
                raise MessageTurnConflictError("Idempotency key was already used with different intent.")
            if await self.idempotency_expired(row):
                raise MessageTurnResultExpiredError("Idempotency replay eligibility has expired.")
            return row, False

        stmt = self._insert(ChatRequestIdempotency).values(
            owner_user_id=owner_user_id, endpoint=endpoint,
            key_digest=writer_digest, intent_digest=intent_digest,
            digest_scheme="HMAC_V2", mac_key_id=mac_key_id,
            identity_digest=identity_digest, session_id=session_id,
            turn_id=turn_id, expires_at=self._key_expiry_expression(),
        ).on_conflict_do_nothing().returning(ChatRequestIdempotency.identity_digest)
        created = (await self.session.execute(stmt)).scalar_one_or_none() is not None
        row = await candidates()
        if row is None:
            raise MessageTurnNotReadyError("HMAC v2 idempotency claim did not resolve.")
        if not hmac.compare_digest(row.intent_digest, intent_digest):
            raise MessageTurnConflictError("Idempotency key was already used with different intent.")
        if not created and await self.idempotency_expired(row):
            raise MessageTurnResultExpiredError("Idempotency replay eligibility has expired.")
        return row, created

    async def find_idempotency(
        self, *, owner_user_id: str, endpoint: str, key_digest: str,
        identity_digest: str | None = None, for_update: bool = False,
    ) -> ChatRequestIdempotency | None:
        if identity_digest is None:
            stmt = select(ChatRequestIdempotency).where(
                ChatRequestIdempotency.owner_user_id == owner_user_id,
                ChatRequestIdempotency.endpoint == endpoint,
                ChatRequestIdempotency.key_digest == key_digest,
            )
            if for_update:
                stmt = stmt.with_for_update().execution_options(populate_existing=True)
            return (await self.session.execute(stmt)).scalar_one_or_none()

        legacy_stmt = select(ChatRequestIdempotency).where(
            ChatRequestIdempotency.owner_user_id == owner_user_id,
            ChatRequestIdempotency.endpoint == endpoint,
            ChatRequestIdempotency.key_digest == key_digest,
            ChatRequestIdempotency.digest_scheme.is_(None),
        )
        identity_stmt = select(ChatRequestIdempotency).where(
            ChatRequestIdempotency.owner_user_id == owner_user_id,
            ChatRequestIdempotency.endpoint == endpoint,
            ChatRequestIdempotency.identity_digest == identity_digest,
        )
        if for_update:
            legacy_stmt = legacy_stmt.with_for_update().execution_options(populate_existing=True)
            identity_stmt = identity_stmt.with_for_update().execution_options(populate_existing=True)
        legacy = (await self.session.execute(legacy_stmt)).scalar_one_or_none()
        current = (await self.session.execute(identity_stmt)).scalar_one_or_none()
        if legacy is not None and current is not None:
            raise MessageTurnNotReadyError("Ambiguous idempotency mapping.")
        return legacy or current

    async def claim_execution(
        self, *, receipt: ChatTurnReceipt, execution_id: str,
    ) -> int:
        """Single live execution owner. Reclaim requires a separate owner gate."""
        if not isinstance(execution_id, str) or not 0 < len(execution_id) <= 255:
            raise MessageTurnNotReadyError("Invalid execution identity.")
        if receipt.state in {"FAILED", "OUTPUT_PERSISTED"}:
            raise MessageTurnConflictError(
                "Terminal durable turn cannot claim another execution."
            )
        if receipt.recovery_claim_id is not None:
            # The R12 F2 -> Chat CAS attach path owns takeover. Reclaiming
            # the same execution ID here would hand a stale worker its new
            # epoch without proving its new lease-generation owner.
            raise MessageStaleExecutionError(
                "Recovered execution requires R12-owned activation."
            )
        if receipt.active_execution_id is None:
            receipt.active_execution_id = execution_id
            receipt.active_execution_epoch += 1
            receipt.state = "RUNNING"
            await self.session.flush()
        elif receipt.active_execution_id != execution_id:
            raise MessageTurnConflictError("Turn already has an active execution.")
        return receipt.active_execution_epoch

    async def enqueue_output(
        self, *, receipt: ChatTurnReceipt, output_slot: str,
        message_id: str | None,
        execution_id: str | None, execution_epoch: int | None,
        attempt_id: str | None = None,
        event_name: str = "chat.output.committed",
        failure_details: dict | None = None,
    ) -> ChatTurnOutbox:
        if event_name not in {"chat.output.committed", "chat.output.failed"}:
            raise MessageTurnNotReadyError("Unknown durable terminal event.")
        if (event_name == "chat.output.failed") != (message_id is None):
            raise MessageTurnNotReadyError("Durable terminal message link mismatch.")
        item = ChatTurnOutbox(
            session_id=receipt.session_id, turn_id=receipt.turn_id,
            output_slot=output_slot, message_id=message_id,
            event_name=event_name,
            execution_id=execution_id, execution_epoch=execution_epoch,
            payload={
                "message_id": message_id,
                "output_slot": output_slot,
                **({"attempt_id": attempt_id} if attempt_id is not None else {}),
                **(failure_details or {}),
            },
        )
        self.session.add(item)
        await self.session.flush()
        return item

    async def peek_pending_output_events(
        self, *, batch_size: int = 25,
        require_grant_epoch: bool = False,
    ):
        # Non-locking discovery only. Recovery must acquire Member -> Session
        # -> Receipt before locking an Outbox row to avoid a reverse order.
        if not 1 <= batch_size <= 100:
            raise MessageTurnNotReadyError("Invalid outbox batch size.")
        stmt = select(ChatTurnOutbox).where(
            ChatTurnOutbox.delivered_at.is_(None)
        )
        if require_grant_epoch:
            # A pre-CR02 output must stay HOLD; it cannot starve 25 newer,
            # properly fenced outputs in the active advanced recovery lane.
            stmt = stmt.join(
                ChatTurnReceipt,
                (ChatTurnReceipt.session_id == ChatTurnOutbox.session_id)
                & (ChatTurnReceipt.turn_id == ChatTurnOutbox.turn_id),
            ).where(
                ChatTurnReceipt.active_grant_epoch.is_not(None),
                ChatTurnOutbox.execution_id.is_not(None),
                ChatTurnOutbox.execution_epoch.is_not(None),
            )
        return (await self.session.execute(
            stmt.order_by(ChatTurnOutbox.created_at, ChatTurnOutbox.id)
            .limit(batch_size)
        )).scalars().all()

    async def lock_pending_output_event(self, *, event_id: str):
        return (await self.session.execute(
            select(ChatTurnOutbox).where(
                ChatTurnOutbox.id == event_id,
                ChatTurnOutbox.delivered_at.is_(None),
            ).with_for_update(skip_locked=True)
        )).scalar_one_or_none()

    async def pending_output_events(self, *, batch_size: int = 25):
        if not 1 <= batch_size <= 100:
            raise MessageTurnNotReadyError("Invalid outbox batch size.")
        return (await self.session.execute(
            select(ChatTurnOutbox)
            .where(ChatTurnOutbox.delivered_at.is_(None))
            .order_by(ChatTurnOutbox.created_at, ChatTurnOutbox.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )).scalars().all()

    async def mark_output_delivered(self, item: ChatTurnOutbox) -> None:
        item.delivered_at = func.now()
        item.attempt_count += 1
        await self.session.flush()
