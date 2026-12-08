from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field
from .base import GatewayBaseModel
from .message import GatewayMessage
from .tool import GatewayToolCall
from .enums import FinishReason
from .usage import GatewayUsage
import time
# =================================================================
# 8. MỞ RỘNG GATEWAY RESPONSE & STREAM CHUNK
# =================================================================

class GatewayChoice(GatewayBaseModel):
    index: int
    message: GatewayMessage
    finish_reason: Optional[FinishReason] = None

class ResponseMetaData(GatewayBaseModel) :
    created: int = Field(default_factory=lambda: int(time.time()))
    provider: str = Field(default="unknown", description="Provider thực tế đã xử lý request")
    content_parts: Optional[List[Dict[str, Any]]] = None

    agent_id: Optional[str] = None
    agent_fallback: Optional[Dict[str, Any]] = None

class GatewayToolRiskWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    object: Literal["tool_risk_warning"]
    capability_id: str = Field(min_length=1, max_length=255, pattern=r"^[a-zA-Z0-9_.:+/-]+$")
    invocation_id: str = Field(min_length=1, max_length=255)
    attempt: int = Field(ge=1)
    sources: List[Literal["project", "session", "prompt"]] = Field(min_length=1, max_length=3)


class GatewayResponse(GatewayBaseModel):
    """Phản hồi Non-Streaming hoàn chỉnh."""
    id: str = Field(default_factory=str)
    session_id: Optional[str] = None
    model: str
    choices: List[GatewayChoice] = Field(default_factory=list)
    usage: GatewayUsage = Field(default_factory=GatewayUsage)
    object: str = "gateway_response"
    system_fingerprint: Optional[str] = None
    metadata: ResponseMetaData = Field(default_factory=ResponseMetaData)
    tool_risk_warnings: Optional[List[GatewayToolRiskWarning]] = None

class GatewayStreamDelta(GatewayBaseModel):
    """Nội dung thay đổi trong một chunk stream."""
    content: Optional[str] = None
    reasoning_content: Optional[str] = None
    role: Optional[str] = None
    tool_calls: Optional[List[GatewayToolCall]] = None # Hỗ trợ streaming tool call
    
class GatewayStreamChoice(GatewayBaseModel):
    index: int
    delta: GatewayStreamDelta
    finish_reason: Optional[str] = None

class GatewayStreamChunk(GatewayBaseModel):
    """Phản hồi Streaming hoàn chỉnh theo chuẩn SSE."""
    id: str = Field(default_factory=str)
    session_id: Optional[str] = None
    turn_id: Optional[str] = None
    model: str
    choices: List[GatewayStreamChoice]
    object: str = "gateway_stream_chunk"
    usage: Optional[GatewayUsage] = None  # Thường trả về ở chunk cuối cùng
    metadata: ResponseMetaData = Field(default_factory=ResponseMetaData)
    
    def to_sse(self) -> str:
        """Chuyển đổi sang chuẩn Server-Sent Event (SSE)."""
        return f"data: {self.model_dump_json(exclude_none=True)}\n\n"
