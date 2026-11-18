from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from typing import Any, Mapping, Optional, Sequence

from ...infrastructure.storage.repositories.chat_data.turn_receipts import TurnReceiptRepository

from ...domain.schemas.message import GatewayMessage
from .errors import (
    MessageSessionAccessDeniedError,
    MessageAssetAccessDeniedError,
    MessageAssetStateError,
    MessageNotFoundError,
    MessageTurnConflictError,
    MessageTurnNotReadyError,
    MessageTurnLegacyCollisionError,
    MessageTurnResultExpiredError,
    NonCanonicalAssetContentError,
)


@dataclass(frozen=True)
class DurableRequestOutcome:
    created: bool
    session_created: bool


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

    def __init__(self, uow_factory) -> None:
        self.uow_factory = uow_factory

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
    ) -> bool | DurableRequestOutcome:
        if durable_turn:
            return await self._persist_durable_request_messages(
                session_id=session_id, owner_user_id=owner_user_id,
                organization_id=organization_id, messages=messages,
                turn_id=turn_id, policy_fingerprint=policy_fingerprint,
                agent_id=agent_id,
            )
        async with self.uow_factory() as uow:
            session = await uow.sessions.get_by_id(session_id)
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
    ):
        async with self.uow_factory() as uow:
            session = await uow.sessions.get_by_id(session_id)
            if session is None:
                raise MessageNotFoundError(f"Session {session_id} not found.")
            owner = owner_user_id or session.user_id
            if not owner or session.user_id != owner:
                raise MessageSessionAccessDeniedError(
                    f"Session {session_id} is not owned by this identity."
                )
            receipts = None
            receipt = None
            response_hash = None
            if durable_output or durable_output_if_present:
                if not hasattr(uow, "session"):
                    raise MessageTurnNotReadyError("SQL turn authority is unavailable.")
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
