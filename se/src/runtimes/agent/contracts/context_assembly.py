# se/src/runtimes/agent/contracts/context_assembly.py

from __future__ import annotations

from typing import Any, Awaitable, Callable, Mapping, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field

from .inference import InferenceMessage, InferenceToolDefinition
from .selection import CapabilityWorkingSet
from .skills import ActiveSkillSet


class AgentSystemPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    content: str
    source: str = "agent"
    version: str = "1"


class AgentCapabilityView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    capability_id: str
    name: str
    description: str = ""
    parameters: Mapping[str, Any] = Field(default_factory=dict)


class AgentSkillView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    skill_id: str
    name: str
    description: str = ""
    instruction: str
    version: str = "1.0"


class AgentContextAssembly(BaseModel):
    """
    Canonical semantic context assembled for one Agent iteration.

    AgentRuntime consumes the resulting snapshot but does not know how
    system prompt, capabilities or constraints were resolved.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    system_prompt: AgentSystemPrompt
    capabilities: tuple[AgentCapabilityView, ...] = ()
    skills: tuple[AgentSkillView, ...] = ()
    constraints: Mapping[str, Any] = Field(default_factory=dict)
    messages: tuple[InferenceMessage, ...] = ()
    tools: tuple[InferenceToolDefinition, ...] = ()
    working_set: CapabilityWorkingSet | None = None
    active_skill_set: ActiveSkillSet = Field(default_factory=ActiveSkillSet)
    context_pre_attempt_guard: Callable[[], Awaitable[None]] | None = Field(
        default=None, exclude=True, repr=False,
    )


class AgentSystemPromptProvider(Protocol):
    async def build(
        self,
        *,
        agent,
        context,
    ) -> AgentSystemPrompt:
        ...


class AgentCapabilityResolver(Protocol):
    async def resolve(
        self,
        *,
        agent_id: str,
        identity,
    ) -> Sequence[AgentCapabilityView]:
        ...


class AgentContextAssembler(Protocol):
    async def assemble(
        self,
        *,
        context,
        prior_messages: Sequence[Mapping[str, Any]],
    ) -> AgentContextAssembly:
        ...
