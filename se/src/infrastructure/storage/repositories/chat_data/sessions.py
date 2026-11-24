import structlog
from typing import Optional, List, Dict, Any
from sqlalchemy import delete, or_, select, update
from datetime import datetime, timezone
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from ...interfaces.repository import BaseRepository
from ...interfaces.database import DatabaseDriver
from ...models.sql.chat_data.session import Session, Message, DURABLE_WRITER_MARKER_V1
from ...models.sql.chat_data.attachment import Attachment
from ...models.sql.assets import FileReferenceRecord

logger = structlog.get_logger(__name__)


class SessionAssetReferenceRetentionError(RuntimeError):
    pass

class SessionRepository(BaseRepository):
    """
    Repository cho các thao tác trên đối tượng Session và Message.
    """
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_session(
        self,
        user_id: str,
        organization_id: str,
        project_id: Optional[str] = None,
        title: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> Session:
        """Tạo một phiên hội thoại (session) mới."""
        new_session = Session(
            id=session_id,
            user_id=user_id, 
            organization_id=organization_id, 
            project_id=project_id,
            title=title
        )
        self.session.add(new_session)
        await self.session.flush()
        logger.info("New session created", session_id=new_session.id, user_id=user_id, project_id=project_id)
        return new_session

    async def add_message(
        self,
        session_id: str,
        role: str,
        content: Dict[str, Any],
        *,
        turn_id: Optional[str] = None,
        created_at: Optional[datetime] = None,
        completed_at: Optional[datetime] = None,
        durable_writer_marker: str | None = None,
    ) -> Message:
        """Thêm một tin nhắn vào session."""
        # Never reserve a sequence for an invalid origin marker. Only the
        # server-owned Durable authority may opt in to this argument.
        if durable_writer_marker not in (None, DURABLE_WRITER_MARKER_V1):
            raise ValueError("Invalid durable writer marker.")
        sequence_result = await self.session.execute(
            update(Session)
            .where(Session.id == session_id)
            .values(next_message_sequence=Session.next_message_sequence + 1)
            .returning(Session.next_message_sequence)
        )
        sequence = sequence_result.scalar_one()
        new_message = Message(
            session_id=session_id,
            role=role,
            content=content,
            turn_id=turn_id or f"legacy_{uuid.uuid4().hex}",
            sequence=sequence,
            durable_writer_marker=durable_writer_marker,
            created_at=created_at or datetime.now(timezone.utc),
            completed_at=completed_at,
        )
        self.session.add(new_message)
        await self.session.flush()
        logger.debug("New message added to session", message_id=new_message.id, session_id=session_id)
        return new_message

    async def get_messages_by_session_id(
        self, session_id: str, limit: int = 100, *, after_sequence: int | None = None
    ) -> List[Message]:
        """Get bounded canonical history; optional exclusive sequence cursor."""
        if after_sequence is not None:
            if type(after_sequence) is not int or after_sequence < 0:
                raise ValueError("Invalid message sequence cursor.")
            if type(limit) is not int or not 1 <= limit <= 500:
                raise ValueError("Cursor history page limit must be 1..500.")
        stmt = select(Message).where(Message.session_id == session_id)
        if after_sequence is not None:
            stmt = stmt.where(Message.sequence > after_sequence)
        stmt = stmt.order_by(Message.sequence.asc()).limit(limit)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_message(
        self,
        session_id: str,
        message_id: str,
    ) -> Optional[Message]:
        result = await self.session.execute(
            select(Message).where(
                Message.id == message_id,
                Message.session_id == session_id,
            )
        )
        return result.scalar_one_or_none()

    async def update_message_content(
        self, session_id: str, message_id: str, content: Any
    ) -> Optional[Message]:
        """Edit one message while preventing cross-session mutation."""
        stmt = select(Message).where(
            Message.id == message_id,
            Message.session_id == session_id,
        )
        result = await self.session.execute(stmt)
        message = result.scalar_one_or_none()
        if message is None:
            return None
        message.content = content if isinstance(content, dict) else {"type": "text", "data": content}
        await self.session.flush()
        return message

    async def get_by_id(
        self, session_id: str, options: Optional[List] = None,
        *, for_update: bool = False,
    ) -> Optional[Session]:
        """Get a Session; optionally lock its row before a durable SQL write.

        Default callers keep the existing read-only SELECT behavior.
        PostgreSQL FOR UPDATE is transaction-scoped; SQLite ignores it.
        """
        stmt = select(Session).where(Session.id == session_id)
        if options:
            stmt = stmt.options(*options)
        if for_update:
            # A prior nonlocking preview may already be present in this
            # transaction's identity map. Refresh from the row returned by
            # SELECT FOR UPDATE, never revalidate ownership against a stale
            # Python ORM instance.
            stmt = stmt.with_for_update().execution_options(
                populate_existing=True,
            )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_user_id(self, user_id: str, limit: int = 100) -> List[Session]:
        stmt = select(Session).where(Session.user_id == user_id).order_by(Session.updated_at.desc()).limit(limit)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def claim_by_user_id(
        self,
        guest_user_id: str,
        target_user_id: str,
        target_organization_id: Optional[str],
    ) -> int:
        result = await self.session.execute(
            update(Session)
            .where(Session.user_id == guest_user_id)
            .values(
                user_id=target_user_id,
                organization_id=target_organization_id,
            )
        )
        await self.session.flush()
        return int(result.rowcount or 0)

    async def delete_owned_session(self, session_id: str, owner_user_id: str) -> bool:
        owned = await self.session.execute(
            select(Session.id).where(
                Session.id == session_id,
                Session.user_id == owner_user_id,
            )
        )
        if owned.scalar_one_or_none() is None:
            return False

        message_ids = select(Message.id).where(
            Message.session_id == session_id
        )
        retained_ref = await self.session.execute(
            select(FileReferenceRecord.id)
            .where(
                or_(
                    (
                        (FileReferenceRecord.reference_type == "MESSAGE_CONTENT")
                        & FileReferenceRecord.message_id.in_(message_ids)
                    ),
                    (
                        (FileReferenceRecord.reference_type == "SESSION_RESOURCE")
                        & (FileReferenceRecord.session_id == session_id)
                    ),
                )
            )
            .limit(1)
        )
        if retained_ref.scalar_one_or_none() is not None:
            raise SessionAssetReferenceRetentionError(
                "Session deletion is blocked while canonical asset "
                "references require explicit release authority."
            )

        # Explicit child deletion is portable even when SQLite FK cascades are disabled.
        await self.session.execute(delete(Message).where(Message.session_id == session_id))
        await self.session.execute(delete(Attachment).where(Attachment.session_id == session_id))
        await self.session.execute(
            delete(Session).where(
                Session.id == session_id,
                Session.user_id == owner_user_id,
            )
        )
        await self.session.flush()
        return True

    async def update_session_metadata(self, session_id: str, metadata_update: Dict[str, Any]):
        """Cập nhật (merge) trường metadata của một session."""
        session = await self.get_by_id(session_id)
        if session:
            if session.metadata is None: session.metadata = {}
            session.metadata.update(metadata_update)
            await self.session.flush()
