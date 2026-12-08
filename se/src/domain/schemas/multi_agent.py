from enum import Enum
from typing import Any, Dict, List, Optional

from .base import GatewayBaseModel
from .tool_risk import ToolRiskWarning
from pydantic import Field, model_validator


class AgentSessionStatus(str, Enum):
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class AgentTaskStatus(str, Enum):
    CREATED = "CREATED"
    ASSIGNED = "ASSIGNED"
    RUNNING = "RUNNING"
    WAITING = "WAITING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    WAITING_FOR_CONNECTION = "WAITING"


class TaskMode(str, Enum):
    FINITE = "FINITE"
    RECURRING = "RECURRING"


class AgentMessageType(str, Enum):
    USER = "user.message"
    TASK_REQUEST = "task.request"
    TASK_RESULT = "task.result"
    AGENT_MESSAGE = "agent.message"


class BranchResolutionState(str, Enum):
    OPEN = "OPEN"
    ADOPTED = "ADOPTED"
    SUPERSEDED = "SUPERSEDED"
    DISCARDED = "DISCARDED"
    CANCELLED = "CANCELLED"


class AgentSession(GatewayBaseModel):
    session_id: str
    owner_user_id: str
    agent_ids: List[str] = Field(default_factory=list)
    status: AgentSessionStatus = AgentSessionStatus.ACTIVE
    created_at: float
    updated_at: float


class AgentMessage(GatewayBaseModel):
    message_id: str
    session_id: str
    sender_id: str
    recipient_id: Optional[str] = None
    message_type: AgentMessageType
    payload: Dict[str, Any] = Field(default_factory=dict)
    created_at: float


class AgentTask(GatewayBaseModel):
    task_id: str
    session_id: str
    created_by: str
    assigned_agent_id: str
    revision: int = Field(default=0, ge=0)
    parent_task_id: Optional[str] = None
    connection_id: Optional[str] = None
    client_id: Optional[str] = None
    task_mode: TaskMode = TaskMode.FINITE
    task_horizon_at: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    review_horizon_at: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    status: AgentTaskStatus = AgentTaskStatus.CREATED
    wait_reasons: List[str] = Field(default_factory=list)
    input: Dict[str, Any] = Field(default_factory=dict)
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: float
    updated_at: float

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_waiting(cls, values):
        if not isinstance(values, dict):
            return values
        values = dict(values)
        if values.get("status") == "WAITING_FOR_CONNECTION":
            values["status"] = AgentTaskStatus.WAITING
            values.setdefault("wait_reasons", ["CONNECTION"])
        return values


class AgentTaskRiskReadback(AgentTask):
    tool_risk_warnings: list[ToolRiskWarning]


class TaskBranch(GatewayBaseModel):
    branch_id: str
    task_id: str
    parent_branch_id: Optional[str] = None
    base_execution_id: Optional[str] = None
    base_checkpoint_id: Optional[str] = None
    current_execution_id: Optional[str] = None
    resolution_state: BranchResolutionState = BranchResolutionState.OPEN
    revision: int = Field(default=0, ge=0)
    created_by: str
    reason: Optional[str] = None
    created_at: Optional[float] = None
    updated_at: Optional[float] = None


class TaskBranchContext(GatewayBaseModel):
    branch_id: str
    revision: int = Field(default=0, ge=0)
    overlay_messages: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: Optional[float] = None
    updated_at: Optional[float] = None


class AgentSessionCreateRequest(GatewayBaseModel):
    agent_ids: List[str] = Field(default_factory=list)


class AgentJoinRequest(GatewayBaseModel):
    agent_id: str


class AgentMessageRequest(GatewayBaseModel):
    session_id: str
    sender_id: str
    message_type: AgentMessageType = AgentMessageType.AGENT_MESSAGE
    payload: Dict[str, Any] = Field(default_factory=dict)
    recipient_id: Optional[str] = None


class AgentSelectionRef(GatewayBaseModel):
    selection_id: str = Field(min_length=1, max_length=255, strict=True)
    expected_revision: int = Field(ge=1, le=2147483647, strict=True)


class AgentTaskCreateRequest(GatewayBaseModel):
    session_id: str
    assigned_agent_id: str
    selection: Optional[AgentSelectionRef] = None
    input: Dict[str, Any] = Field(default_factory=dict)
    parent_task_id: Optional[str] = None
    connection_id: Optional[str] = None
    task_mode: TaskMode = TaskMode.FINITE
    task_horizon_at: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    review_horizon_at: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)


class AgentTaskForkRequest(GatewayBaseModel):
    fork_request_id: str
    source_branch_id: str
    source_execution_id: str
    source_checkpoint_id: str
    overlay_messages: List[Dict[str, Any]] = Field(default_factory=list)


class AgentTaskForkResponse(GatewayBaseModel):
    task_id: str
    fork_request_id: str
    branch_id: str
    execution_id: str
    execution_state: str
    execution_revision: int = Field(ge=0)
    started: bool = False


class AgentTaskRetryRequest(GatewayBaseModel):
    retry_request_id: str
    branch_id: str
    source_execution_id: str
    source_checkpoint_id: Optional[str] = None


class AgentTaskRetryResponse(GatewayBaseModel):
    task_id: str
    retry_request_id: str
    branch_id: str
    execution_id: str
    execution_state: str
    execution_revision: int = Field(ge=0)
    started: bool = False


class AgentTaskBranchResolutionRequest(GatewayBaseModel):
    branch_id: str


class AgentTaskBranchResolutionResponse(GatewayBaseModel):
    task_id: str
    branch_id: str
    resolution_state: str
    task_status: str
    execution_id: Optional[str] = None


class AgentTaskAggregateRequest(GatewayBaseModel):
    aggregate_request_id: str
    target_branch_id: str
    source_branch_ids: List[str] = Field(min_length=2)

    @model_validator(mode="after")
    def _validate_aggregate_sources(self):
        if len(set(self.source_branch_ids)) != len(self.source_branch_ids):
            raise ValueError("source_branch_ids must contain unique branches")
        if self.target_branch_id not in self.source_branch_ids:
            raise ValueError(
                "target_branch_id must be included in source_branch_ids"
            )
        return self


class AgentTaskAggregateResponse(GatewayBaseModel):
    task_id: str
    aggregate_request_id: str
    target_branch_id: str
    source_branch_ids: List[str]
    execution_id: str
    execution_state: str
    execution_revision: int = Field(ge=0)
    started: bool = False
