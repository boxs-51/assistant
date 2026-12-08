from collections.abc import Mapping
import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


CapabilityId = Annotated[str, StringConstraints(min_length=1, max_length=255)]
ArgumentName = Annotated[str, StringConstraints(min_length=1, max_length=128)]
ArgumentValue = Annotated[str, StringConstraints(max_length=2048)]
ScopeId = Annotated[str, StringConstraints(min_length=1, max_length=255)]

TOOL_RISK_WARNING_EVENT = "capability.risk.warning"
TOOL_RISK_ATTEMPT_SOURCES = "personal_tool_risk_sources"
ToolRiskSource = Literal["project", "session", "prompt"]


class ToolRiskWarning(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    object: Literal["tool_risk_warning"] = "tool_risk_warning"
    capability_id: CapabilityId
    invocation_id: ScopeId
    attempt: int = Field(gt=0)
    sources: list[ToolRiskSource] = Field(min_length=1, max_length=3)


class ToolRiskRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    capability_id: CapabilityId
    match_arguments: dict[ArgumentName, ArgumentValue] = Field(
        default_factory=dict, max_length=8
    )

    def matches(self, capability_id: str, arguments: Mapping[str, Any]) -> bool:
        if self.capability_id != capability_id:
            return False
        for key, value in self.match_arguments.items():
            actual = arguments.get(key)
            if actual != value and not (isinstance(actual, list) and value in actual):
                return False
        return True


RuleList = Annotated[list[ToolRiskRule], Field(max_length=64)]


class ToolRiskSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    enabled: bool = True
    prompt_rules_enabled: bool = True
    default_project_rules: RuleList = Field(default_factory=list)
    project_rules: dict[ScopeId, RuleList] = Field(default_factory=dict)
    session_rules: dict[ScopeId, RuleList] = Field(default_factory=dict)

    @field_validator("enabled", "prompt_rules_enabled", mode="before")
    @classmethod
    def parse_env_switch(cls, value):
        if isinstance(value, str) and value.lower() in {"true", "false"}:
            return value.lower() == "true"
        return value

    @field_validator("default_project_rules", "project_rules", "session_rules", mode="before")
    @classmethod
    def parse_env_rules(cls, value):
        return json.loads(value) if isinstance(value, str) else value
