"""Owner-authored executable Agent definitions; not trusted manifests."""
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, func, true
from sqlalchemy.orm import Mapped, mapped_column
from ..base import Base


class PersonalAgentDefinitionRecord(Base):
    __tablename__ = "personal_agent_definitions"
    __table_args__ = (
        CheckConstraint("format_version = 1 AND revision > 0", name="ck_personal_agent_version"),
        CheckConstraint("state IN ('ACTIVE', 'REVOKED')", name="ck_personal_agent_state"),
        CheckConstraint("admission_revision > 0", name="ck_personal_agent_admission_revision"),
        CheckConstraint("origin = 'HTTP_CALLER'", name="ck_personal_agent_origin"),
    )
    agent_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    definition_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    canonical_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    format_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    origin: Mapped[str] = mapped_column(String(16), nullable=False, default="HTTP_CALLER")
    admission_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    admission_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_at = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PersonalAgentSelectionRecord(Base):
    """Owner-local selection; never rewrites physical Agent definitions."""
    __tablename__ = "personal_agent_selections"
    __table_args__ = (
        CheckConstraint("revision > 0", name="ck_personal_agent_selection_revision"),
    )
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    selection_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("personal_agent_definitions.agent_id"), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
