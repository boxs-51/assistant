from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from typing import Any, Mapping, Optional, Sequence
from sqlalchemy import select

from ...infrastructure.storage.repositories.chat_data.turn_receipts import TurnReceiptRepository
from ...infrastructure.storage.models.sql.chat_data.turn_receipt import ChatTurnReceipt
from ...infrastructure.storage.models.sql.chat_data.session import DURABLE_WRITER_MARKER_V1

from ...domain.schemas.message import GatewayMessage
from .errors import (
    MessageSessionAccessDeniedError,
    MessageAssetAccessDeniedError,
    MessageAssetStateError,
    MessageNotFoundError,
    MessageTurnConflictError,
    MessageStaleExecutionError,
    MessageTurnNotReadyError,
    MessageTurnLegacyCollisionError,
    MessageTurnResultExpiredError,
    NonCanonicalAssetContentError,
)


@dataclass(frozen=True)
class DurableRequestOutcome:
    created: bool
    session_created: bool
    idempotency_replay: bool = False
    canonical_session_id: str | None = None
    canonical_turn_id: str | None = None


_ASSET_PART_TYPES = {"image", "audio", "video", "file"}
_FILE_METADATA_FIELDS = {
    "page_count",
    "language",
    "encoding",
    "created_at",
    "modified_at",
}


class CanonicalMessageService:
    """Create-only authority for canonical messages + durable asset edges."""

    def __init__(self, uow_factory, *, grant_epoch_authority=None) -> None:
        self.uow_factory = uow_factory
        self.grant_epoch_authority = grant_epoch_authority

    async def persist_request_messages(
        self,
        *,
        session_id: str,
        owner_user_id: str,
        organization_id: Optional[str],
        messages: Sequence[Mapping[str, Any]],
        turn_id: str,
        durable_turn: bool = False,
        policy_fingerprint: str | None = None,
        agent_id: str | None = None,
        idempotency_key_digest: str | None = None,
        client_intent_digest: str | None = None,
        idempotency_endpoint: str | None = None,
        idempotency_digest_scheme: str | None = None,
        idempotency_mac_key_id: str | None = None,
        idempotency_identity_digest: str | None = None,
        legacy_idempotency_key_digest: str | None = None,
        require_grant_epoch: bool = False,
    ) -> bool | DurableRequestOutcome:
        v2_identity_fields = (idempotency_mac_key_id, idempotency_identity_digest, legacy_idempotency_key_digest)
        if idempotency_digest_scheme is None and any(value is not None for value in v2_identity_fields):
            raise MessageTurnNotReadyError("Incomplete idempotency identity.")
        if idempotency_digest_scheme not in (None, "HMAC_V2"):
            raise MessageTurnNotReadyError("Unsupported idempotency digest scheme.")
        if idempotency_key_digest is not None and not durable_turn:
            raise MessageTurnNotReadyError(
                "Idempotency mapping requires a durable admitted turn."
            )
        if durable_turn:
            return await self._persist_durable_request_messages(
                session_id=session_id, owner_user_id=owner_user_id,
                organization_id=organization_id, messages=messages,
                turn_id=turn_id, policy_fingerprint=policy_fingerprint,
                agent_id=agent_id,
                idempotency_key_digest=idempotency_key_digest,
                client_intent_digest=client_intent_digest,
                idempotency_endpoint=idempotency_endpoint,
                idempotency_digest_scheme=idempotency_digest_scheme,
                idempotency_mac_key_id=idempotency_mac_key_id,
                idempotency_identity_digest=idempotency_identity_digest,
                legacy_idempotency_key_digest=legacy_idempotency_key_digest,
                require_grant_epoch=require_grant_epoch,
            )
        async with self.uow_factory() as uow:
            session = await uow.sessions.get_by_id(session_id, for_update=True)
            is_new = session is None
            if is_new:
                session = await uow.sessions.create_session(
                    user_id=owner_user_id,
                    organization_id=organization_id,
                    session_id=session_id,
                )
            elif session.user_id != owner_user_id:
                raise MessageSessionAccessDeniedError(
                    f"Session {session_id} is not owned by this identity."
                )

            if not is_new:
                await self._reject_legacy_durable_turn(uow, session_id=session_id, turn_id=turn_id)
            selected = list(messages) if is_new else list(messages[-1:])
            for raw in selected:
                message = (
                    raw
                    if isinstance(raw, GatewayMessage)
                    else GatewayMessage.model_validate(raw)
                )
                canonical, occurrences = await self._canonicalize_content(
                    uow,
                    owner_user_id=owner_user_id,
                    role=message.role,
                    content=message.content,
                )
                record = await uow.sessions.add_message(
                    session_id=session_id,
                    role=message.role,
                    content=canonical,
                    turn_id=turn_id,
                    completed_at=datetime.now(timezone.utc),
                )
                if occurrences:
                    await uow.assets.create_message_references(
                        message_id=record.id,
                        owner_user_id=owner_user_id,
                        occurrences=occurrences,
                    )
            await uow.commit()
            return is_new

    @staticmethod
    async def _reject_legacy_durable_turn(uow, *, session_id: str, turn_id: str) -> None:
        """Reject legacy writes before content, assets or sequence mutate.

        Caller holds the parent Session row lock. PostgreSQL 32b remains the
        hard fence for direct SQL/ORM writers that bypass this service.
        """
        if not hasattr(uow, "session"):
            raise MessageTurnNotReadyError(
                "Durable turn collision authority is unavailable."
            )
        receipt = (await uow.session.execute(
            select(ChatTurnReceipt.turn_id).where(
                ChatTurnReceipt.session_id == session_id,
                ChatTurnReceipt.turn_id == turn_id,
            ).limit(1)
        )).scalar_one_or_none()
        if receipt is not None:
            raise MessageTurnLegacyCollisionError(
                "Legacy Message cannot enter a durable-owned turn."
            )

    @staticmethod
    def _stable_digest(payload: Mapping[str, Any]) -> str:
        """Versioned canonical JSON, no raw inputs retained in the receipt."""
        encoded = json.dumps(
            payload, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    async def _persist_durable_request_messages(
        self, *, session_id: str, owner_user_id: str,
        organization_id: Optional[str], messages: Sequence[Mapping[str, Any]],
        turn_id: str, policy_fingerprint: str | None, agent_id: str | None,
        idempotency_key_digest: str | None,
        client_intent_digest: str | None, idempotency_endpoint: str | None,
        idempotency_digest_scheme: str | None,
        idempotency_mac_key_id: str | None,
        idempotency_identity_digest: str | None,
        legacy_idempotency_key_digest: str | None,
        require_grant_epoch: bool,
    ) -> DurableRequestOutcome:
        # An opt-in durable request must have a verified server route and
        # nonempty turn. Never make the legacy writer a silent fallback.
        if (
            not isinstance(session_id, str)
            or not 0 < len(session_id) <= 255
            or not session_id.strip()
            or not isinstance(owner_user_id, str)
            or not 0 < len(owner_user_id) <= 255
            or not owner_user_id.strip()
            or (
                organization_id is not None
                and (
                    not isinstance(organization_id, str)
                    or not 0 < len(organization_id) <= 255
                    or not organization_id.strip()
                )
            )
            or not isinstance(turn_id, str) or not 0 < len(turn_id) <= 255
            or not isinstance(agent_id, str) or not 0 < len(agent_id) <= 255
            or not isinstance(policy_fingerprint, str)
            or not re.fullmatch(r"[0-9a-f]{64}", policy_fingerprint)
            or not messages
        ):
            raise MessageTurnNotReadyError("Durable admission is unavailable.")
        validated = [
            (
                message if isinstance(message, GatewayMessage)
                else GatewayMessage.model_validate(message)
            ).model_dump(mode="json", exclude_none=True)
            for message in messages
        ]
        request_hash = self._stable_digest({
            "version": 1, "session_id": session_id,
            "turn_id": turn_id, "owner_user_id": owner_user_id,
            "organization_id": organization_id,
            "agent_id": agent_id,
            "policy_fingerprint": policy_fingerprint,
            "messages": validated,
        })
        async with self.uow_factory() as uow:
            if not hasattr(uow, "session"):
                raise MessageTurnNotReadyError("SQL turn authority is unavailable.")
            receipts = TurnReceiptRepository(uow.session)
            if idempotency_key_digest is not None:
                row, claimed_key = await receipts.claim_idempotency(
                    owner_user_id=owner_user_id,
                    endpoint=idempotency_endpoint or "",
                    key_digest=idempotency_key_digest,
                    intent_digest=client_intent_digest or "",
                    digest_scheme=idempotency_digest_scheme,
                    mac_key_id=idempotency_mac_key_id,
                    identity_digest=idempotency_identity_digest,
                    legacy_key_digest=legacy_idempotency_key_digest,
                    session_id=session_id, turn_id=turn_id,
                )
                replay_row = row if not claimed_key else None
            else:
                replay_row = None
            v2_identity_fields = (idempotency_mac_key_id, idempotency_identity_digest, legacy_idempotency_key_digest)
            if idempotency_key_digest is None and (
                client_intent_digest is not None
                or idempotency_endpoint is not None
                or idempotency_digest_scheme is not None
                or any(value is not None for value in v2_identity_fields)
            ):
                raise MessageTurnNotReadyError("Incomplete idempotency identity.")
            if require_grant_epoch:
                if self.grant_epoch_authority is None:
                    raise MessageTurnNotReadyError("CR-02 grant authority unavailable.")
                try:
                    await self.grant_epoch_authority.lock_current(
                        uow=uow, user_id=owner_user_id,
                        organization_id=organization_id,
                        agent_id=agent_id,
                    )
                except PermissionError as exc:
                    raise MessageSessionAccessDeniedError(
                        "Current Agent grant is not available."
                    ) from exc
            if replay_row is not None:
                return DurableRequestOutcome(
                    created=False, session_created=False,
                    idempotency_replay=True,
                    canonical_session_id=replay_row.session_id,
                    canonical_turn_id=replay_row.turn_id,
                )
            _, session_created = await receipts.ensure_owned_session(
                session_id=session_id,
                owner_user_id=owner_user_id,
                organization_id=organization_id,
            )
            receipt, claimed = await receipts.claim_request(
                session_id=session_id, turn_id=turn_id,
                owner_user_id=owner_user_id,
                request_hash=request_hash,
                policy_fingerprint=policy_fingerprint,
                agent_id=agent_id,
            )
            if not claimed:
                if (
                    receipt.canonical_version != 1
                    or not hmac.compare_digest(receipt.request_hash, request_hash)
                    or receipt.policy_fingerprint != policy_fingerprint
                ):
                    raise MessageTurnConflictError(
                        "Turn was already accepted with different content."
                    )
                return DurableRequestOutcome(
                    created=False, session_created=False,
                )

            if await receipts.existing_message_for_turn(
                session_id=session_id, turn_id=turn_id,
            ):
                raise MessageTurnLegacyCollisionError(
                    "Turn is already recorded without a durable receipt."
                )
            selected = validated if session_created else validated[-1:]
            for raw in selected:
                message = GatewayMessage.model_validate(raw)
                canonical, occurrences = await self._canonicalize_content(
                    uow, owner_user_id=owner_user_id,
                    role=message.role, content=message.content,
                )
                record = await uow.sessions.add_message(
                    session_id=session_id, role=message.role,
                    content=canonical, turn_id=turn_id,
                    completed_at=datetime.now(timezone.utc),
                    durable_writer_marker=DURABLE_WRITER_MARKER_V1,
                )
                if occurrences:
                    await uow.assets.create_message_references(
                        message_id=record.id, owner_user_id=owner_user_id,
                        occurrences=occurrences,
                    )
            receipt.request_message_count = len(selected)
            await uow.commit()
            return DurableRequestOutcome(
                created=True, session_created=session_created,
            )

    async def claim_execution(
        self, *, session_id: str, turn_id: str, owner_user_id: str,
        execution_id: str,
        organization_id: str | None = None,
        agent_id: str | None = None,
        require_grant_epoch: bool = False,
    ) -> int:
        """Bind the current Agent execution after durable request commit.

        The existing canonical Session -> Receipt lock order is preserved.
        Another execution cannot replace the active owner without a separately
        reviewed recovery/lease-generation protocol.
        """
        async with self.uow_factory() as uow:
            if not hasattr(uow, "session"):
                raise MessageTurnNotReadyError("SQL turn authority unavailable.")
            grant = None
            if require_grant_epoch:
                if self.grant_epoch_authority is None:
                    raise MessageTurnNotReadyError("CR-02 grant authority unavailable.")
                try:
                    grant = await self.grant_epoch_authority.lock_current(
                        uow=uow, user_id=owner_user_id,
                        organization_id=organization_id,
                        agent_id=agent_id,
                    )
                except PermissionError as exc:
                    raise MessageSessionAccessDeniedError(
                        "Current Agent grant is not available."
                    ) from exc
            session = await uow.sessions.get_by_id(
                session_id, for_update=True
            )
            if (
                session is None or session.user_id != owner_user_id
                or (grant is not None
                    and session.organization_id != grant.organization_id)
            ):
                raise MessageSessionAccessDeniedError("Session is not accessible.")
            repo = TurnReceiptRepository(uow.session)
            receipt = await repo.lock_request_for_output(
                session_id=session_id, turn_id=turn_id,
                owner_user_id=owner_user_id,
            )
            if receipt is None:
                raise MessageTurnNotReadyError("Durable receipt unavailable.")
            if grant is not None and receipt.admitted_agent_id != grant.agent_id:
                raise MessageTurnConflictError("Agent route binding changed.")
            if receipt.recovery_claim_id is not None:
                raise MessageStaleExecutionError(
                    "Only the R12 recovery CAS may claim a recovered turn."
                )
            epoch = await repo.claim_execution(
                receipt=receipt, execution_id=execution_id,
            )
            if grant is not None:
                if (
                    receipt.active_grant_epoch is not None
                    and receipt.active_grant_epoch != grant.epoch
                ):
                    raise MessageTurnConflictError("Grant epoch has changed.")
                receipt.active_grant_epoch = grant.epoch
                receipt.active_grant_organization_id = grant.organization_id
                receipt.active_agent_id = grant.agent_id
            await uow.commit()
            return epoch

    async def attach_recovered_execution(
        self, *, session_id: str, turn_id: str, owner_user_id: str,
        organization_id: str, agent_id: str,
        expected_chat_execution_epoch: int,
        activation,
        require_grant_epoch: bool = True,
    ) -> int:
        """CAS-bind a committed R12-F2 recovery lease to the same Chat turn.

        This method never acquires/renews an R12 lease, consumes a claim,
        publishes an Agent event, nor executes Agent/Tool code. Only the R12
        recovery service owns side-effect continuation after its own gates.
        """
        from sqlalchemy import update
        from .recovery import prove_consumed_r12_recovery

        if not require_grant_epoch or self.grant_epoch_authority is None:
            raise MessageTurnNotReadyError("CR-02 recovery authority required.")
        if (
            type(expected_chat_execution_epoch) is not int
            or expected_chat_execution_epoch < 0
        ):
            raise MessageTurnNotReadyError("Invalid expected Chat epoch.")
        if any(
            not isinstance(value, str) or not value
            for value in (session_id, turn_id, owner_user_id,
                          organization_id, agent_id)
        ):
            raise MessageTurnNotReadyError("Missing canonical recovery owner.")
        async with self.uow_factory() as uow:
            if not hasattr(uow, "session"):
                raise MessageTurnNotReadyError("SQL recovery authority unavailable.")
            # Grant authorization is the first actual row lock.
            try:
                grant = await self.grant_epoch_authority.lock_current(
                    uow=uow, user_id=owner_user_id,
                    organization_id=organization_id, agent_id=agent_id,
                )
            except PermissionError as exc:
                raise MessageSessionAccessDeniedError(
                    "Current Agent grant is unavailable."
                ) from exc

            # Existing R12 AgentExecution lease is the only lease authority.
            # R12 recovery has already committed its ResumeClaim. The Agent
            # row lock precedes Session/Receipt to fence lease replacement.
            await prove_consumed_r12_recovery(
                uow, activation=activation, session_id=session_id,
                agent_id=agent_id, owner_user_id=owner_user_id,
            )
            session = await uow.sessions.get_by_id(
                session_id, for_update=True,
            )
            if (
                session is None or session.user_id != owner_user_id
                or session.organization_id != grant.organization_id
            ):
                raise MessageSessionAccessDeniedError(
                    "Recovered Session is not accessible."
                )
            repo = TurnReceiptRepository(uow.session)
            receipt = await repo.lock_request_for_output(
                session_id=session_id, turn_id=turn_id,
                owner_user_id=owner_user_id,
            )
            if (
                receipt is None
                or receipt.admitted_agent_id != agent_id
                or receipt.active_agent_id != agent_id
                or receipt.active_grant_epoch != grant.epoch
                or receipt.active_grant_organization_id != grant.organization_id
                or receipt.active_execution_id != activation.execution_id
                or receipt.state not in {"RUNNING", "WAITING_FOR_CONNECTION"}
            ):
                raise MessageTurnConflictError(
                    "Recovery turn/owner/grant is not current."
                )
            if (
                receipt.recovery_claim_id == activation.claim_id
                and receipt.recovery_lease_generation
                    == activation.lease_generation
                and receipt.recovery_owner_instance_id
                    == activation.activation_owner_instance_id
                and receipt.active_execution_epoch
                    == expected_chat_execution_epoch + 1
            ):
                # Same committed activation, no double generation increment.
                return receipt.active_execution_epoch

            if (
                receipt.active_execution_epoch != expected_chat_execution_epoch
                or activation.lease_generation
                    <= (receipt.recovery_lease_generation or 0)
            ):
                raise MessageTurnConflictError("Chat recovery CAS lost.")
            stmt = (
                update(ChatTurnReceipt)
                .where(
                    ChatTurnReceipt.session_id == session_id,
                    ChatTurnReceipt.turn_id == turn_id,
                    ChatTurnReceipt.active_execution_id
                        == activation.execution_id,
                    ChatTurnReceipt.active_execution_epoch
                        == expected_chat_execution_epoch,
                    ChatTurnReceipt.state.in_(
                        ("RUNNING", "WAITING_FOR_CONNECTION")
                    ),
                )
                .values(
                    active_execution_epoch=(
                        ChatTurnReceipt.active_execution_epoch + 1
                    ),
                    recovery_claim_id=activation.claim_id,
                    recovery_lease_generation=activation.lease_generation,
                    recovery_owner_instance_id=(
                        activation.activation_owner_instance_id
                    ),
                )
                .execution_options(synchronize_session=False)
            )
            result = await uow.session.execute(stmt)
            if result.rowcount != 1:
                raise MessageTurnConflictError("Chat recovery CAS lost.")
            await uow.commit()
            return expected_chat_execution_epoch + 1

    async def persist_execution_terminal(
        self, *, session_id: str, turn_id: str, owner_user_id: str,
        execution_id: str, execution_epoch: int,
        terminal_state: str, attempt_id: str,
        failure_code: str | None = None,
        failure_status_code: int | None = None,
        require_grant_epoch: bool = True,
        recovery_claim_id: str | None = None,
        recovery_lease_generation: int | None = None,
        recovery_owner_instance_id: str | None = None,
    ) -> None:
        """Commit WAITING/FAILED under Auth->Session->Receipt lock order."""
        if terminal_state not in {"WAITING_FOR_CONNECTION", "FAILED"}:
            raise MessageTurnNotReadyError("Invalid durable terminal state.")
        if not isinstance(attempt_id, str) or not attempt_id:
            raise MessageTurnNotReadyError("Missing server attempt.")
        if terminal_state == "FAILED":
            if (not isinstance(failure_code, str)
                or re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", failure_code) is None
                or type(failure_status_code) is not int
                or not 400 <= failure_status_code <= 599):
                raise MessageTurnNotReadyError("Invalid sanitized failure.")
        elif failure_code is not None or failure_status_code is not None:
            raise MessageTurnNotReadyError("WAITING is not a failure.")
        async with self.uow_factory() as uow:
            if not hasattr(uow, "session"):
                raise MessageTurnNotReadyError("SQL turn authority unavailable.")
            preview_session = await uow.sessions.get_by_id(session_id)
            preview_receipt = (await uow.session.execute(
                select(ChatTurnReceipt).where(
                    ChatTurnReceipt.session_id == session_id,
                    ChatTurnReceipt.turn_id == turn_id,
                )
            )).scalar_one_or_none()
            if (preview_session is None or preview_receipt is None
                or preview_session.user_id != owner_user_id
                or preview_receipt.owner_user_id != owner_user_id):
                raise MessageSessionAccessDeniedError("Owner unavailable.")
            grant = None
            if require_grant_epoch:
                if (self.grant_epoch_authority is None
                    or not preview_receipt.active_agent_id
                    or preview_receipt.active_grant_epoch is None):
                    raise MessageTurnNotReadyError("Grant claim missing.")
                try:
                    grant = await self.grant_epoch_authority.lock_current(
                        uow=uow, user_id=owner_user_id,
                        organization_id=preview_session.organization_id,
                        agent_id=preview_receipt.active_agent_id,
                    )
                except PermissionError as exc:
                    raise MessageSessionAccessDeniedError("Grant revoked.") from exc
            recovery_witness = None
            if preview_receipt.recovery_claim_id is not None:
                if not require_grant_epoch:
                    raise MessageTurnNotReadyError(
                        "Recovered output requires CR-02 authorization."
                    )
                from .recovery import (
                    require_active_r12_recovery_lease,
                    require_matching_r12_caller,
                )
                try:
                    require_matching_r12_caller(
                        expected_claim_id=preview_receipt.recovery_claim_id,
                        expected_lease_generation=(
                            preview_receipt.recovery_lease_generation
                        ),
                        expected_owner_instance_id=(
                            preview_receipt.recovery_owner_instance_id
                        ),
                        caller_claim_id=recovery_claim_id,
                        caller_lease_generation=recovery_lease_generation,
                        caller_owner_instance_id=recovery_owner_instance_id,
                    )
                except MessageTurnConflictError as exc:
                    raise MessageStaleExecutionError(
                        "Recovered terminal caller lacks R12 lease."
                    ) from exc
                recovery_witness = (
                    preview_receipt.recovery_claim_id,
                    preview_receipt.recovery_lease_generation,
                    preview_receipt.recovery_owner_instance_id,
                )
                try:
                    await require_active_r12_recovery_lease(
                        uow, execution_id=execution_id, session_id=session_id,
                        agent_id=preview_receipt.active_agent_id,
                        owner_instance_id=recovery_witness[2],
                        lease_generation=recovery_witness[1],
                    )
                except MessageTurnConflictError as exc:
                    raise MessageStaleExecutionError(
                        "Recovered Agent lease is no longer active."
                    ) from exc
            elif any(x is not None for x in (
                recovery_claim_id, recovery_lease_generation,
                recovery_owner_instance_id,
            )):
                raise MessageStaleExecutionError(
                    "Unexpected R12 recovery terminal witness."
                )
            session = await uow.sessions.get_by_id(session_id, for_update=True)
            if (session is None or session.user_id != owner_user_id
                or (grant is not None
                    and session.organization_id != grant.organization_id)):
                raise MessageSessionAccessDeniedError("Session owner changed.")
            repo = TurnReceiptRepository(uow.session)
            receipt = await repo.lock_request_for_output(
                session_id=session_id, turn_id=turn_id,
                owner_user_id=owner_user_id,
            )
            if receipt is None:
                raise MessageTurnNotReadyError("Receipt missing.")
            if (
                (receipt.recovery_claim_id,
                 receipt.recovery_lease_generation,
                 receipt.recovery_owner_instance_id) != (
                    recovery_witness if recovery_witness is not None
                    else (None, None, None)
                )
            ):
                raise MessageStaleExecutionError("Recovery lease witness moved.")
            if (receipt.active_execution_id != execution_id
                or receipt.active_execution_epoch != execution_epoch):
                raise MessageStaleExecutionError("Stale execution.")
            if grant is not None and (
                receipt.active_grant_epoch != grant.epoch
                or receipt.active_grant_organization_id != grant.organization_id
                or receipt.active_agent_id != grant.agent_id
            ):
                raise MessageTurnConflictError("Grant changed.")
            if receipt.state == "OUTPUT_PERSISTED":
                raise MessageTurnConflictError("Output already committed.")
            if receipt.state == "FAILED":
                if terminal_state == "FAILED":
                    return
                raise MessageTurnConflictError("FAILED cannot become WAITING.")
            receipt.state = terminal_state
            if terminal_state == "FAILED":
                await repo.enqueue_output(
                    receipt=receipt, output_slot="assistant.final.0",
                    message_id=None, execution_id=execution_id,
                    execution_epoch=execution_epoch, attempt_id=attempt_id,
                    event_name="chat.output.failed",
                    failure_details={
                        "error_code": failure_code,
                        "status_code": failure_status_code,
                        "retryable": False,
                    },
                )
            await uow.commit()

    async def persist_message(
        self,
        *,
        session_id: str,
        role: str,
        content: Any,
        turn_id: str,
        owner_user_id: Optional[str] = None,
        created_at: Optional[datetime] = None,
        completed_at: Optional[datetime] = None,
        durable_output: bool = False,
        durable_output_if_present: bool = False,
        output_slot: str = "assistant.final.0",
        execution_id: str | None = None,
        execution_epoch: int | None = None,
        require_grant_epoch: bool = False,
        attempt_id: str | None = None,
        recovery_claim_id: str | None = None,
        recovery_lease_generation: int | None = None,
        recovery_owner_instance_id: str | None = None,
    ):
        async with self.uow_factory() as uow:
            grant = None
            if require_grant_epoch:
                if (
                    not durable_output or self.grant_epoch_authority is None
                    or execution_id is None or execution_epoch is None
                ):
                    raise MessageTurnNotReadyError(
                        "CR-02 grant and execution identity are required."
                    )
                # Read identity without locking before taking the Member lock.
                # Recheck all fields under Session -> Receipt row locks below.
                preview_session = await uow.sessions.get_by_id(session_id)
                preview_receipt = (await uow.session.execute(
                    select(ChatTurnReceipt).where(
                        ChatTurnReceipt.session_id == session_id,
                        ChatTurnReceipt.turn_id == turn_id,
                    )
                )).scalar_one_or_none()
                if (
                    preview_session is None or preview_receipt is None
                    or preview_receipt.active_grant_epoch is None
                    or preview_receipt.active_agent_id is None
                ):
                    raise MessageTurnNotReadyError(
                        "Durable Agent grant claim is unavailable."
                    )
                canonical_owner = preview_session.user_id
                if (
                    not canonical_owner
                    or (
                        owner_user_id is not None
                        and owner_user_id != canonical_owner
                    )
                    or preview_receipt.owner_user_id != canonical_owner
                ):
                    raise MessageSessionAccessDeniedError(
                        "Durable Agent owner is not accessible."
                    )
                try:
                    grant = await self.grant_epoch_authority.lock_current(
                        uow=uow, user_id=canonical_owner,
                        organization_id=preview_session.organization_id,
                        agent_id=preview_receipt.active_agent_id,
                    )
                except PermissionError as exc:
                    raise MessageSessionAccessDeniedError(
                        "Current Agent grant is not available."
                    ) from exc
            recovery_witness = None
            if require_grant_epoch and preview_receipt.recovery_claim_id is not None:
                from .recovery import (
                    require_active_r12_recovery_lease,
                    require_matching_r12_caller,
                )
                try:
                    require_matching_r12_caller(
                        expected_claim_id=preview_receipt.recovery_claim_id,
                        expected_lease_generation=(
                            preview_receipt.recovery_lease_generation
                        ),
                        expected_owner_instance_id=(
                            preview_receipt.recovery_owner_instance_id
                        ),
                        caller_claim_id=recovery_claim_id,
                        caller_lease_generation=recovery_lease_generation,
                        caller_owner_instance_id=recovery_owner_instance_id,
                    )
                except MessageTurnConflictError as exc:
                    raise MessageStaleExecutionError(
                        "Recovered output caller lacks R12 lease."
                    ) from exc
                recovery_witness = (
                    preview_receipt.recovery_claim_id,
                    preview_receipt.recovery_lease_generation,
                    preview_receipt.recovery_owner_instance_id,
                )
                try:
                    await require_active_r12_recovery_lease(
                        uow, execution_id=execution_id, session_id=session_id,
                        agent_id=preview_receipt.active_agent_id,
                        owner_instance_id=recovery_witness[2],
                        lease_generation=recovery_witness[1],
                    )
                except MessageTurnConflictError as exc:
                    raise MessageStaleExecutionError(
                        "Recovered Agent lease is no longer active."
                    ) from exc
            elif any(x is not None for x in (
                recovery_claim_id, recovery_lease_generation,
                recovery_owner_instance_id,
            )):
                raise MessageStaleExecutionError(
                    "Unexpected R12 recovery output witness."
                )
            # Lock the parent Session BEFORE the receipt/output slot. The
            # durable request writer uses Session -> Receipt; reversing this
            # in the Assistant writer can deadlock on PostgreSQL.
            locking_output = durable_output or durable_output_if_present
            if locking_output:
                if not hasattr(uow, "session"):
                    raise MessageTurnNotReadyError(
                        "SQL turn authority is unavailable."
                    )
                session = await uow.sessions.get_by_id(
                    session_id, for_update=True,
                )
            else:
                session = await uow.sessions.get_by_id(session_id, for_update=True)
            if session is None:
                raise MessageNotFoundError(f"Session {session_id} not found.")
            owner = owner_user_id or session.user_id
            if not owner or session.user_id != owner:
                raise MessageSessionAccessDeniedError(
                    f"Session {session_id} is not owned by this identity."
                )
            if not locking_output:
                await self._reject_legacy_durable_turn(uow, session_id=session_id, turn_id=turn_id)
            receipts = None
            receipt = None
            response_hash = None
            if locking_output:
                receipts = TurnReceiptRepository(uow.session)
                receipt = await receipts.lock_request_for_output(
                    session_id=session_id, turn_id=turn_id,
                    owner_user_id=owner,
                )
                if receipt is None and durable_output:
                    raise MessageTurnNotReadyError(
                        "Durable request receipt is unavailable."
                    )
                if receipt is not None:
                    if receipt.recovery_claim_id is not None or recovery_witness:
                        if (
                            not require_grant_epoch or recovery_witness is None
                            or (
                                receipt.recovery_claim_id,
                                receipt.recovery_lease_generation,
                                receipt.recovery_owner_instance_id,
                            ) != recovery_witness
                        ):
                            raise MessageStaleExecutionError(
                                "Recovered Agent lease witness changed."
                            )
                    # Terminal failure is immutable under the same Session ->
                    # Receipt lock. A delayed Provider success cannot create
                    # Message/output after a committed FAILED receipt.
                    if receipt.state == "FAILED":
                        raise MessageStaleExecutionError(
                            "FAILED durable turn cannot accept late output."
                        )
                    if require_grant_epoch:
                        if (
                            grant is None
                            or session.organization_id != grant.organization_id
                            or receipt.active_grant_organization_id
                                != grant.organization_id
                            or receipt.active_agent_id != grant.agent_id
                            or receipt.active_grant_epoch != grant.epoch
                        ):
                            raise MessageTurnConflictError(
                                "Durable Agent grant epoch was revoked."
                            )
                    if receipt.active_execution_id is not None:
                        if (
                            receipt.active_execution_id != execution_id
                            or receipt.active_execution_epoch != execution_epoch
                        ):
                            raise MessageStaleExecutionError(
                                "Assistant execution owner is not current."
                            )
                    elif execution_id is not None or execution_epoch is not None:
                        raise MessageTurnNotReadyError(
                            "Assistant execution has not been claimed."
                        )
                    if (
                        role != "assistant"
                        or not isinstance(output_slot, str)
                        or not re.fullmatch(
                            r"assistant\.(?:final|step)\.[0-9]{1,8}",
                            output_slot,
                        )
                    ):
                        raise MessageTurnNotReadyError(
                            "Durable output slot is invalid."
                        )
                    normalized = GatewayMessage(
                        role=role, content=content
                    ).model_dump(mode="json", exclude_none=True)
                    response_hash = self._stable_digest({
                        "version": 1, "role": role,
                        "output_slot": output_slot,
                        "content": normalized["content"],
                    })
                    previous = await receipts.get_output(
                        session_id=session_id, turn_id=turn_id,
                        output_slot=output_slot,
                    )
                    if previous is not None:
                        if not hmac.compare_digest(
                            previous.response_hash, response_hash
                        ):
                            raise MessageTurnConflictError(
                                "Output slot was already committed."
                            )
                        if previous.message_id is None:
                            raise MessageTurnResultExpiredError(
                                "The original output is no longer available."
                            )
                        existing = await uow.sessions.get_message(
                            session_id, previous.message_id
                        )
                        if existing is None:
                            raise MessageTurnResultExpiredError(
                                "The original output is no longer available."
                            )
                        return existing

            canonical, occurrences = await self._canonicalize_content(
                uow,
                owner_user_id=owner,
                role=role,
                content=content,
            )
            record = await uow.sessions.add_message(
                session_id=session_id,
                role=role,
                content=canonical,
                turn_id=turn_id,
                created_at=created_at,
                completed_at=completed_at,
                durable_writer_marker=(
                    DURABLE_WRITER_MARKER_V1 if receipt is not None else None
                ),
            )
            if occurrences:
                await uow.assets.create_message_references(
                    message_id=record.id,
                    owner_user_id=owner,
                    occurrences=occurrences,
                )
            if receipt is not None:
                await receipts.bind_output(
                    receipt=receipt, output_slot=output_slot,
                    response_hash=response_hash, message_id=record.id,
                    execution_id=execution_id,
                    execution_epoch=execution_epoch,
                )
                await receipts.enqueue_output(
                    receipt=receipt, output_slot=output_slot,
                    message_id=record.id, execution_id=execution_id,
                    execution_epoch=execution_epoch, attempt_id=attempt_id,
                )
            await uow.commit()
            return record

    async def _canonicalize_content(
        self,
        uow,
        *,
        owner_user_id: str,
        role: str,
        content: Any,
    ) -> tuple[Any, tuple[tuple[int, str], ...]]:
        validated = GatewayMessage(role=role, content=content)
        if isinstance(validated.content, str):
            # Preserve the existing durable text envelope while structured
            # canonical media uses the F4 JSON-list representation.
            return {"type": "text", "data": validated.content}, ()

        normalized_parts: list[dict[str, Any]] = []
        occurrences: list[tuple[int, str]] = []
        pinned: dict[str, tuple[Any, Any]] = {}

        for index, part in enumerate(validated.content):
            raw = part.model_dump(mode="json", exclude_none=True)
            part_type = part.type.value
            if part_type in _ASSET_PART_TYPES:
                attachment = self._attachment_mapping(raw, part_type)
                if not attachment:
                    raise NonCanonicalAssetContentError(
                        f"{part_type} content requires an attachment."
                    )
                asset_id = attachment.get("asset_id")
                if not asset_id or attachment.get("source") != "asset":
                    raise NonCanonicalAssetContentError(
                        f"Durable {part_type} content must reference a canonical asset."
                    )
                records = pinned.get(asset_id)
                if records is None:
                    try:
                        records = await uow.assets.get_owned_ready_file(
                            file_id=asset_id,
                            owner_user_id=owner_user_id,
                        )
                    except PermissionError as exc:
                        raise MessageAssetAccessDeniedError(
                            "Canonical asset is not accessible."
                        ) from exc
                    except (KeyError, ValueError) as exc:
                        raise MessageAssetStateError(str(exc)) from exc
                    pinned[asset_id] = records
                file_record, blob_record = records
                canonical = self._canonical_attachment(file_record, blob_record)
                self._replace_attachment(raw, part_type, canonical)
                occurrences.append((index, asset_id))
            normalized_parts.append(raw)

        canonical_message = GatewayMessage(role=role, content=normalized_parts)
        return (
            canonical_message.model_dump(mode="json", exclude_none=True)["content"],
            tuple(occurrences),
        )

    @staticmethod
    def _attachment_mapping(
        part: Mapping[str, Any],
        part_type: str,
    ) -> Optional[dict[str, Any]]:
        data = part.get("data")
        if not isinstance(data, dict):
            return None
        if part_type == "file" and "attachment" not in data:
            return data
        attachment = data.get("attachment")
        return attachment if isinstance(attachment, dict) else None

    @staticmethod
    def _replace_attachment(
        part: dict[str, Any],
        part_type: str,
        canonical: dict[str, Any],
    ) -> None:
        data = part.get("data")
        if not isinstance(data, dict):
            raise NonCanonicalAssetContentError(
                f"{part_type} content has invalid data."
            )
        if part_type == "file" and "attachment" not in data:
            part["data"] = canonical
        else:
            data["attachment"] = canonical

    @staticmethod
    def _canonical_attachment(file_record, blob_record) -> dict[str, Any]:
        raw_metadata = dict(file_record.metadata_json or {})
        metadata = {
            key: raw_metadata[key]
            for key in _FILE_METADATA_FIELDS
            if key in raw_metadata
        }
        if blob_record.sha256:
            metadata["sha256"] = blob_record.sha256
        return {
            "asset_id": file_record.id,
            "filename": file_record.filename,
            "mime_type": file_record.mime_type,
            "size": blob_record.size_bytes,
            "extension": file_record.extension,
            "uri": f"asset://{file_record.id}",
            "source": "asset",
            "metadata": metadata,
        }
