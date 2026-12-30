from __future__ import annotations

from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from .context import AgentExecutionContext

if TYPE_CHECKING:
    from ...capability.contracts.invocation import CapabilityInvocation


class ToolExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    iteration: int
    invocation_id: str
    tool_call_id: str
    capability_id: str
    connection_id: str | None = None
    arguments: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    _initial_dispatch_guard: Callable[[CapabilityInvocation], Awaitable[None]] | None = PrivateAttr(default=None)
    _owned_child_runner: Callable[..., Awaitable[Any]] | None = PrivateAttr(default=None)


class ToolExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    iteration: int
    invocation_id: str
    tool_call_id: str
    capability_id: str
    success: bool
    output: Any = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ToolExecutionPort(Protocol):
    async def execute(
        self,
        context: AgentExecutionContext,
        request: ToolExecutionRequest,
    ) -> ToolExecutionResult:
        ...

    async def execute_many(
        self,
        context: AgentExecutionContext,
        requests: Sequence[ToolExecutionRequest],
        *,
        max_parallel: int,
    ) -> Sequence[ToolExecutionResult]:
        ...
