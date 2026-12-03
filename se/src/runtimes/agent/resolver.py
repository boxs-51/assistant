from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class AgentSelection:
    """Compatibility-normalized Agent selection before registry resolution."""

    agent_id: str | None
    source: str


@dataclass(frozen=True)
class AgentResolution:
    """Resolved Agent definition plus the request source that selected it."""

    agent_id: str
    agent: Any
    source: str


class AgentResolutionError(LookupError):
    """Deterministic failure for an explicitly/default-selected unknown Agent."""

    code = "AGENT_NOT_FOUND"

    def __init__(self, *, agent_id: str, source: str) -> None:
        self.agent_id = agent_id
        self.source = source
        super().__init__(f"Agent '{agent_id}' is unavailable.")


class AgentSelectionError(ValueError):
    """A supplied compatibility selector is malformed; no implicit route change."""

    code = "AGENT_INVALID_SELECTOR"
    failure_domain = "AGENT_SELECTION"
    status_code = 400

    def __init__(self, *, source: str, field: str) -> None:
        self.source = source
        self.field = field
        # Do not include the untrusted selector value in error output.
        super().__init__(f"{field} must be a non-empty string.")


class AgentPolicyError(ValueError):
    """Product Agent selection failure with nonleaking transport status."""

    failure_domain = "AGENT_SELECTION"
    retryable = False

    _MESSAGES = {
        "AGENT_SELECTOR_NOT_APPROVED": "Selected Agent is not approved for this route.",
        "AGENT_OWNER_REQUIRED": "Owner-scoped Agent access is not permitted.",
        "AGENT_NOT_PERMITTED": "Agent is not permitted for this identity.",
        "AGENT_DEFAULT_UNAVAILABLE": "Approved server Agent is unavailable.",
        "AGENT_RUNTIME_UNAVAILABLE": "Agent execution runtime is unavailable.",
        "AGENT_ADMISSION_UNAVAILABLE": "Owner Agent admission unavailable.",
    }

    def __init__(self, code: str, status_code: int) -> None:
        if code not in self._MESSAGES:
            raise ValueError("Unknown Agent policy error code")
        self.code = code
        self.status_code = status_code
        self.retryable = status_code == 503
        super().__init__(self._MESSAGES[code])


class AgentResolver:
    """Canonical AOS-1 Agent selection and registry-resolution authority."""

    def __init__(self, agent_registry) -> None:
        self._agent_registry = agent_registry

    @staticmethod
    def _normalized_id(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        value = value.strip()
        return value or None

    def select(self, request_body: Mapping[str, Any]) -> AgentSelection:
        explicit_value = request_body.get("agent_id")
        if explicit_value is not None:
            explicit_id = self._normalized_id(explicit_value)
            if explicit_id is None:
                raise AgentSelectionError(source="EXPLICIT", field="agent_id")
            return AgentSelection(agent_id=explicit_id, source="EXPLICIT")

        metadata = request_body.get("metadata")
        if not isinstance(metadata, Mapping):
            metadata = {}
        routing = metadata.get("routing")
        if not isinstance(routing, Mapping):
            routing = {}

        default_value = routing.get("default_agent_id")
        if default_value is not None:
            default_id = self._normalized_id(default_value)
            if default_id is None:
                raise AgentSelectionError(
                    source="DEFAULT", field="metadata.routing.default_agent_id"
                )
            return AgentSelection(agent_id=default_id, source="DEFAULT")

        return AgentSelection(agent_id=None, source="UNSPECIFIED")

    def select_product(
        self, request_body: Mapping[str, Any], policy: Any
    ) -> AgentSelection:
        """Select server-approved canonical Agent, never a request-controlled target."""
        if policy.mode != "ENFORCED":
            if getattr(policy, "server_default_enabled", False) is not True:
                return self.select(request_body)
            metadata = request_body.get("metadata")
            if metadata is not None and not isinstance(metadata, Mapping):
                raise AgentSelectionError(source="DEFAULT", field="metadata.routing")
            routing = metadata.get("routing") if metadata is not None else None
            if routing is not None and not isinstance(routing, Mapping):
                raise AgentSelectionError(source="DEFAULT", field="metadata.routing")
            default = routing.get("default_agent_id") if routing is not None else None
            if default is not None:
                normalized = self._normalized_id(default)
                if normalized is None:
                    raise AgentSelectionError(source="DEFAULT", field="metadata.routing.default_agent_id")
                if normalized != policy.canonical_agent_id:
                    raise AgentPolicyError("AGENT_SELECTOR_NOT_APPROVED", 403)
            # Explicit authorized Agents remain available; metadata cannot choose a default.
            explicit = self.select({"agent_id": request_body.get("agent_id")})
            if explicit.agent_id is not None:
                return explicit
            return AgentSelection(agent_id=policy.canonical_agent_id, source="SERVER_DEFAULT")

        # Validate both supplied inputs, even if the explicit selector wins.
        explicit = request_body.get("agent_id")
        metadata = request_body.get("metadata")
        if metadata is not None and not isinstance(metadata, Mapping):
            raise AgentSelectionError(source="DEFAULT", field="metadata.routing")
        routing = metadata.get("routing") if isinstance(metadata, Mapping) else None
        if routing is not None and not isinstance(routing, Mapping):
            raise AgentSelectionError(source="DEFAULT", field="metadata.routing")
        default = routing.get("default_agent_id") if isinstance(routing, Mapping) else None

        canonical = policy.canonical_agent_id
        aliases = policy.aliases
        resolved_sources: list[tuple[str, str]] = []
        for source, field, value in (
            ("EXPLICIT", "agent_id", explicit),
            ("DEFAULT", "metadata.routing.default_agent_id", default),
        ):
            if value is None:
                continue
            normalized = self._normalized_id(value)
            if normalized is None:
                raise AgentSelectionError(source=source, field=field)
            if normalized != canonical and aliases.get(normalized) != canonical:
                raise AgentPolicyError("AGENT_SELECTOR_NOT_APPROVED", 403)
            resolved_sources.append(
                (source, source + "_ALIAS" if normalized != canonical else source)
            )
        return AgentSelection(
            agent_id=canonical,
            source=resolved_sources[0][1] if resolved_sources else "SERVER_DEFAULT",
        )

    def resolve(self, selection: AgentSelection) -> AgentResolution | None:
        if selection.agent_id is None:
            return None

        agent = self._agent_registry.get(selection.agent_id)
        if agent is None:
            raise AgentResolutionError(
                agent_id=selection.agent_id,
                source=selection.source,
            )
        return AgentResolution(
            agent_id=selection.agent_id,
            agent=agent,
            source=selection.source,
        )
