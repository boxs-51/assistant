"""S2-FIX-01: unknown ENFORCED policy versions must fail before bootstrap."""
import pytest
from pydantic import ValidationError

from se.src.infrastructure.config.core import ConfigLoader
from se.src.infrastructure.config.exceptions import ConfigValidationError
from se.src.infrastructure.config.schemas import (
    AgentSelectionPolicySettings,
    ConfigSchema,
)
from se.tests.architecture.test_mod01_s2_server_agent_policy import PIN_I, PIN_M


def policy(**overrides):
    data = dict(
        mode="ENFORCED",
        version="mod01-s2-v1",
        canonical_agent_id="agent-coordinator",
        canonical_manifest_sha256=PIN_M,
        canonical_instruction_sha256=PIN_I,
        aliases={},
    )
    data.update(overrides)
    return data


@pytest.mark.parametrize(
    "version,canonical,aliases",
    [
        ("mod01-s2-v2", "agent-coordinator", {}),
        ("mod01-s2-v2", "agent-coordinator", {"legacy": "agent-coordinator"}),
        ("unapproved-experimental", "agent-web-researcher", {}),
        ("mod01-s2-v1-experimental", "agent-coordinator", {}),
        ("MOD01-S2-V1", "agent-coordinator", {}),
    ],
)
def test_unapproved_enforced_version_never_loads(version, canonical, aliases):
    with pytest.raises(ValidationError, match="Unsupported ENFORCED Agent selection policy version"):
        AgentSelectionPolicySettings(
            **policy(version=version, canonical_agent_id=canonical, aliases=aliases)
        )


def test_nested_config_cannot_accept_unapproved_version():
    with pytest.raises(ValidationError, match="Unsupported ENFORCED Agent selection policy version"):
        ConfigSchema.model_validate(
            {"agent": {"selection_policy": policy(version="unapproved-experimental")}}
        )


def test_config_loader_rejects_unapproved_version_before_return(monkeypatch):
    class Source:
        def load(self):
            return {"agent": {"selection_policy": policy(version="unapproved-experimental")}}

    monkeypatch.setattr(ConfigLoader, "_get_sources", lambda _: [Source()])
    with pytest.raises(ConfigValidationError, match="Configuration validation failed"):
        ConfigLoader(default_config_path="never-read.yaml").load_config()


def test_approved_v1_config_keeps_immutable_aliases():
    result = AgentSelectionPolicySettings(**policy())
    assert result.version == "mod01-s2-v1"
    assert result.canonical_agent_id == "agent-coordinator"
    assert result.aliases == {}
    with pytest.raises(TypeError):
        result.aliases["unapproved"] = "agent-coordinator"


def test_legacy_default_retains_opt_out():
    result = AgentSelectionPolicySettings()
    assert result.mode == "LEGACY"
    assert result.version == "mod01-s2-v1"
