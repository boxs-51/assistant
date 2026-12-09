from datetime import datetime, timezone
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


CAPABILITY_AUTHORITY_V1 = "capability_authority_v1"


RealtimeMessageType = Literal[
    "connection.register",
    "connection.registered",
    "connection.heartbeat",
    "connection.state",
    "capability.register",
    "capability.registered",
    "capability.unregister",
    "capability.invoke",
    "capability.authority.check",
    "capability.authority.decision",
    "capability.progress",
    "capability.result",
    "capability.error",
    "capability.cancel",
    "capability.cancelled",
    "capability.reconcile",
    "capability.reconciliation",
    "assistant.delta",
    "assistant.completed",
    "assistant.error",
    "execution.waiting",
    "execution.resume",
    "execution.resume.preflight",
    "execution.resume.accepted",
    "execution.resume.rejected",
    "execution.resume.failed",
]


class RealtimeEnvelope(BaseModel):
    """Shared envelope for multiplexed realtime connection messages."""

    model_config = ConfigDict(extra="forbid")

    protocol_version: Literal[1] = 1
    type: RealtimeMessageType
    message_id: str
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    session_id: Optional[str] = None
    connection_id: Optional[str] = None
    execution_id: Optional[str] = None
    invocation_id: Optional[str] = None
    trace_id: Optional[str] = None

    payload: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_correlation_contract(self) -> "RealtimeEnvelope":
        invocation_required = {
            "capability.invoke",
            "capability.authority.check",
            "capability.authority.decision",
            "capability.progress",
            "capability.result",
            "capability.error",
            "capability.cancel",
            "capability.cancelled",
            "capability.reconcile",
            "capability.reconciliation",
        }

        if self.type in invocation_required and not self.invocation_id:
            raise ValueError(
                f"Realtime message '{self.type}' requires invocation_id"
            )

        connection_required = invocation_required | {
            "connection.register",
            "capability.register",
            "capability.registered",
            "execution.waiting",
            "execution.resume",
            "execution.resume.preflight",
            "execution.resume.accepted",
            "execution.resume.rejected",
            "execution.resume.failed",
        }
        if self.type in connection_required and not self.connection_id:
            raise ValueError(
                f"Realtime message '{self.type}' requires connection_id"
            )

        return self
