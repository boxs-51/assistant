from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from .base import GatewayBaseModel
from .attachment import GatewayAttachment
from .message import GatewayMessage
from .tool import GatewayToolDefinition
from .enums import ChatExecutionMode
from .agent_execution import AgentExecutionLimits

# =================================================================
# 7. GATEWAY REQUEST DTO
# =================================================================

class RequestConfig(GatewayBaseModel):
    """Cấu hình tham số sinh văn bản (Generation Parameters) cho LLM."""
    temperature: Optional[float] = Field(default=None, description="Điều khiển tính sáng tạo của câu trả lời")
    top_p: Optional[float] = Field(default=None, description="Nucleus sampling")
    max_tokens: Optional[int] = Field(default=None, description="Số lượng token tối đa sinh ra")
    stream: bool = Field(default=False, description="Bật/Tắt chế độ streaming")
    agent_activity_stream: bool = Field(default=False, description="Include public Agent activity events in SSE.")
    presence_penalty: Optional[float] = Field(default=None, description="Phạt dựa trên sự xuất hiện của từ")
    frequency_penalty: Optional[float] = Field(default=None, description="Phạt dựa trên tần suất của từ")
    response_format: Dict[str, Any] = Field(default=None, description="Chọn định dạng trả về của LLM")

    
class RequestMetadata(GatewayBaseModel):
    """Metadata được phân tầng rõ ràng trong request."""
    user: Dict[str, Any] = Field(default_factory=dict)
    trace: Dict[str, Any] = Field(default_factory=dict)
    routing: Dict[str, Any] = Field(default_factory=dict)
    cache: Dict[str, Any] = Field(default_factory=dict)

class MemorySelectionRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    memory_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_revision: StrictInt = Field(ge=0, le=2147483647)


class GatewayChatRequest(GatewayBaseModel):
    """DTO chuẩn hóa cho mọi request chat, để Adapter chỉ nhận một object duy nhất."""

    model: str = Field(..., description="Định danh model sử dụng (e.g., gpt-4o, claude-3-5-sonnet)")
    messages: List[GatewayMessage] = Field(..., description="Danh sách lịch sử hội thoại")
    session_id: Optional[str] = Field(default=None, description="ID của phiên hội thoại để duy trì ngữ cảnh. Nếu bỏ trống, một session mới sẽ được tạo.")
    connection_id: Optional[str] = Field(default=None, description="Active realtime connection affinity for client capabilities.")
    tools: Optional[List[GatewayToolDefinition]] = Field(default=None, description="Danh sách công cụ hỗ trợ (Function Calling)")
    agent_enabled: bool = Field(default=False, description="Select AGENT rather than DIRECT execution mode.")
    agent_id: Optional[str] = Field(default=None, description="Explicit agent for AGENT mode.")
    agent_limits: Optional[AgentExecutionLimits] = Field(
        default=None,
        description="Execution budgets for AGENT mode; independent of network connection timeouts.",
    )
    
    # Gom cụm các cấu hình và metadata
    config: RequestConfig = Field(default_factory=RequestConfig, description="Cấu hình tham số của request")
    metadata: RequestMetadata = Field(default_factory=RequestMetadata, description="Thông tin tracking và định tuyến")

    memory_selection: Optional[List[MemorySelectionRef]] = Field(default=None, max_length=4)

    @model_validator(mode="after")
    def validate_memory_selection(self):
        if self.memory_selection:
            if self.agent_enabled or not self.session_id:
                raise ValueError("Memory selection requires an existing DIRECT Session.")
            if len({item.memory_id for item in self.memory_selection}) != len(self.memory_selection):
                raise ValueError("Duplicate Memory selection.")
        return self

    @property
    def execution_mode(self) -> ChatExecutionMode:
        return ChatExecutionMode.AGENT if self.agent_enabled else ChatExecutionMode.DIRECT
