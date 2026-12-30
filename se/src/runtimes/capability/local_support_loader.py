"""Manifest discovery and lazy materialization for server Skills and Agents."""
from __future__ import annotations

import json
from pathlib import Path
from threading import RLock
from typing import Any, Mapping

from ...domain.schemas.agent import AgentDefinition
from .contracts.context import CapabilityExecutionContext
from .contracts.error import CapabilityError
from .contracts.definition import (
    CapabilityDefinition,
    CapabilityExecutionMode,
    CapabilityKind,
)
from .contracts.implementation import (
    CapabilityExecutionLocation,
    CapabilityImplementation,
    CapabilityImplementationState,
    CapabilityOwnerType,
)
from .contracts.skill_manifest import (
    SkillManifestV2,
    normalize_skill_manifest,
    trusted_skill_runtime_metadata,
)
from .drivers.agent_driver import AgentCapabilityDriver
from .drivers.base import BaseCapabilityDriver


class LazyAgentCapabilityDriver(BaseCapabilityDriver):
    def __init__(self, definition: CapabilityDefinition, loader: "LocalSupportLoader"):
        super().__init__(definition)
        self._loader = loader

    async def execute(
        self, context: CapabilityExecutionContext, arguments: Mapping[str, Any]
    ) -> Any:
        agent = self._loader.load_agent(self.definition.capability_id)
        delegate = AgentCapabilityDriver(
            self.definition,
            agent,
            self._loader.container.agent_runtime,
            execution_supervisor=getattr(
                self._loader.container,
                "agent_execution_supervisor",
                None,
            ),
            execution_id_factory=getattr(
                self._loader.container, "agent_execution_id_factory", None
            ),
        )
        return await delegate.execute(context, arguments)


class SkillLoadDriver(BaseCapabilityDriver):
    """Return one authorized skill instruction to the calling agent."""

    def __init__(self, definition: CapabilityDefinition, loader: "LocalSupportLoader"):
        super().__init__(definition)
        self._loader = loader

    async def execute(
        self, context: CapabilityExecutionContext, arguments: Mapping[str, Any]
    ) -> Any:
        if context.caller_agent_execution_id != context.execution_id:
            raise CapabilityError(
                code="CAPABILITY_UNAUTHORIZED",
                message="skill.load is available only inside an agent execution.",
                category="AUTHORIZATION",
                safe_for_client=True,
            )
        skill_id = arguments.get("skill_id")
        if not isinstance(skill_id, str) or skill_id not in self._loader._skill_manifests:
            raise CapabilityError(
                code="CAPABILITY_INVALID_ARGUMENT",
                message="Unknown skill_id.",
                category="VALIDATION",
                safe_for_client=True,
            )
        definition = self._loader.container.capability_runtime.catalog.get_definition(skill_id)
        authorization = (
            getattr(self._loader.container, "authorization_service", None)
            or self._loader.container.capability_runtime.authorization
        )
        if not authorization.is_allowed(context.identity, definition):
            raise CapabilityError(
                code="CAPABILITY_UNAUTHORIZED",
                message="Skill is not available to this identity.",
                category="AUTHORIZATION",
                safe_for_client=True,
            )
        loaded = self._loader.load_skill(skill_id)
        return {
            "skill_id": skill_id,
            "name": loaded.name,
            "description": loaded.description,
            "version": loaded.version,
            "instruction": loaded.metadata["instruction"],
        }


class LocalSupportLoader:
    """Discover lightweight manifests at startup and load content on first use."""

    def __init__(self, container, skills_dir: Path, agents_dir: Path):
        self.container = container
        self.skills_dir = skills_dir.resolve()
        self.agents_dir = agents_dir.resolve()
        self._skill_manifests: dict[
            str, tuple[Path, dict[str, Any], SkillManifestV2]
        ] = {}
        self._agent_manifests: dict[str, tuple[Path, dict[str, Any]]] = {}
        self._loaded_skills: set[str] = set()
        self._loaded_skill_definitions: dict[str, CapabilityDefinition] = {}
        self._loaded_agents: set[str] = set()
        self._lock = RLock()

    @staticmethod
    def _read_manifest(path: Path) -> dict[str, Any]:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not str(data.get("name") or data.get("skill_id") or "").strip():
            raise ValueError(f"Invalid support manifest: {path}")
        return data

    @staticmethod
    def _manifest_files(root: Path):
        if not root.is_dir():
            return ()
        return tuple(sorted(root.glob("*/manifest.json")))

    @staticmethod
    def _metadata(_manifest_path: Path, manifest: dict[str, Any], kind: str):
        return {
            "kind": kind,
            "server_managed": True,
            "lazy": True,
            "loaded": False,
            "required_permissions": list(manifest.get("required_permissions", [])),
        }

    def discover(self) -> dict[str, list[str]]:
        catalog = self.container.capability_runtime.catalog
        for path in self._manifest_files(self.skills_dir):
            raw_manifest = self._read_manifest(path)
            manifest = normalize_skill_manifest(raw_manifest)
            skill_id = manifest.skill_id
            definition = CapabilityDefinition(
                id=skill_id,
                version=manifest.version,
                name=manifest.name,
                description=manifest.description or manifest.name,
                execution_kind="SKILL",
                kind=CapabilityKind.SKILL,
                execution_mode=CapabilityExecutionMode.CONTEXT_ONLY,
                require_auth=manifest.security.require_auth,
                required_scopes=list(manifest.security.required_scopes),
                metadata=trusted_skill_runtime_metadata(manifest),
            )
            catalog.register_definition(definition)
            self.container.capability_runtime.registry.register_definition(definition)
            self._skill_manifests[skill_id] = (path, raw_manifest, manifest)

        load_definition = CapabilityDefinition(
            id="skill.load",
            name="skill.load",
            description="Load the full instructions for one available skill by skill_id.",
            input_schema={
                "type": "object",
                "properties": {"skill_id": {"type": "string"}},
                "required": ["skill_id"],
                "additionalProperties": False,
            },
            metadata={"internal": True},
        )
        load_driver = SkillLoadDriver(load_definition, self)
        self.container.capability_runtime.register_capability(load_driver)
        catalog.register_definition(load_definition)
        load_implementation_id = "server:skill.load"
        implementation = CapabilityImplementation.from_definition(
            load_definition,
            implementation_id=load_implementation_id,
            location=CapabilityExecutionLocation.SERVER,
            driver_kind="SKILL_LOADER",
            owner_type=CapabilityOwnerType.SYSTEM,
            metadata={"internal": True},
        )
        catalog.register_implementation(implementation)
        catalog.transition_implementation(
            load_implementation_id, CapabilityImplementationState.ENABLED
        )
        self.container.capability_runtime.driver_registry.bind(
            load_implementation_id, load_driver, replace=True
        )

        pending_agents: list[tuple[Path, dict[str, Any], CapabilityDefinition]] = []
        for path in self._manifest_files(self.agents_dir):
            manifest = self._read_manifest(path)
            name = str(manifest["name"])
            definition = CapabilityDefinition(
                id=name,
                name=name,
                description=str(manifest.get("goal", name)),
                input_schema={
                    "type": "object",
                    "properties": {"prompt": {"type": "string"}},
                    "required": ["prompt"],
                },
                execution_kind="AGENT",
                kind=CapabilityKind.AGENT,
                execution_mode=CapabilityExecutionMode.LONG_RUNNING,
                require_auth=bool(manifest.get("require_auth", False)),
                required_scopes=list(manifest.get("required_scopes", [])),
                metadata={
                    **self._metadata(path, manifest, "AGENT"),
                    "agent_summary": self._agent_from_manifest(manifest, instruction="").model_dump(mode="json"),
                },
            )
            catalog.register_definition(definition)
            self._agent_manifests[name] = (path, manifest)
            pending_agents.append((path, manifest, definition))

        for _path, manifest, definition in pending_agents:
            driver = LazyAgentCapabilityDriver(definition, self)
            self.container.capability_runtime.register_capability(driver)
            implementation_id = f"server:agent:{definition.capability_id}"
            if not catalog.contains_implementation(implementation_id):
                implementation = CapabilityImplementation.from_definition(
                    definition,
                    implementation_id=implementation_id,
                    location=CapabilityExecutionLocation.SERVER,
                    driver_kind="LAZY_AGENT_RUNTIME",
                    owner_type=CapabilityOwnerType.SYSTEM,
                    metadata={"kind": "AGENT", "lazy": True},
                )
                catalog.register_implementation(implementation)
                catalog.transition_implementation(
                    implementation_id, CapabilityImplementationState.ENABLED
                )
            self.container.capability_runtime.driver_registry.bind(
                implementation_id, driver, replace=True
            )

        return {
            "skills": sorted(self._skill_manifests),
            "agents": sorted(self._agent_manifests),
        }

    @staticmethod
    def _instruction(
        path: Path,
        manifest: dict[str, Any],
        normalized: SkillManifestV2 | None = None,
    ) -> str:
        inline = manifest.get("instruction")
        if isinstance(inline, str) and inline.strip():
            return inline.strip()
        relative = (
            normalized.instruction.path
            if normalized is not None
            else str(manifest.get("instruction_file") or "instruction.md")
        )
        target = (path.parent / relative).resolve()
        if path.parent.resolve() not in target.parents:
            raise ValueError(f"Instruction path escapes manifest directory: {path}")
        return target.read_text(encoding="utf-8").strip()

    @staticmethod
    def _agent_from_manifest(
        manifest: dict[str, Any], *, instruction: str
    ) -> AgentDefinition:
        return AgentDefinition(
            name=str(manifest["name"]),
            goal=str(manifest.get("goal", manifest["name"])),
            instruction=instruction,
            tools=list(manifest.get("tools", [])),
            skills=list(manifest.get("skills", [])),
            workflow_definition=manifest.get("workflow_definition"),
            memory_config=manifest.get("memory_config") or {},
        )

    def load_skill(self, skill_id: str) -> CapabilityDefinition:
        with self._lock:
            path, raw_manifest, manifest = self._skill_manifests[skill_id]
            cached = self._loaded_skill_definitions.get(skill_id)
            # The Agent calls this again immediately before each Provider
            # attempt. A warm cache is not evidence that the source is current.
            # Never activate a changed package under its old discovery record.
            try:
                if self._read_manifest(path) != raw_manifest:
                    raise ValueError("Skill manifest changed.")
                instruction = self._instruction(path, raw_manifest, normalized=manifest)
                if not instruction or (
                    cached is not None and cached.metadata.get("instruction") != instruction
                ):
                    raise ValueError("Skill instruction changed.")
            except (OSError, ValueError, RuntimeError):
                raise CapabilityError(
                    code="CAPABILITY_UNAVAILABLE",
                    message="Skill source changed or is unavailable.",
                    category="EXECUTION",
                    retryable=False,
                    safe_for_client=True,
                    capability_id=skill_id,
                ) from None
            if cached is not None:
                return cached
            definition = self.container.capability_runtime.catalog.get_definition(skill_id)
            loaded = definition.model_copy(
                update={
                    "metadata": {
                        **definition.metadata,
                        "instruction": instruction,
                        "loaded": True,
                    }
                }
            )
            self._loaded_skill_definitions[skill_id] = loaded
            self._loaded_skills.add(skill_id)
            return loaded

    def verify_product_agent(self, policy) -> None:
        """Check system manifest, instruction, catalog and registry provenance."""
        import hashlib
        from ..agent.resolver import AgentPolicyError

        unavailable = lambda: AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
        with self._lock:
            entry = self._agent_manifests.get(policy.canonical_agent_id)
            if entry is None:
                raise unavailable()
            path, discovered = entry
            try:
                raw = path.read_bytes()
                manifest = json.loads(raw)
                if (
                    hashlib.sha256(raw).hexdigest() != policy.canonical_manifest_sha256
                    or manifest != discovered
                    or manifest.get("name") != policy.canonical_agent_id
                    or bool(manifest.get("instruction"))
                ):
                    raise unavailable()
                relative = manifest.get("instruction_file", "instruction.md")
                if not isinstance(relative, str) or not relative:
                    raise unavailable()
                instruction_path = (path.parent / relative).resolve()
                if path.parent.resolve() not in instruction_path.parents:
                    raise unavailable()
                instruction_bytes = instruction_path.read_bytes()
                if hashlib.sha256(instruction_bytes).hexdigest() != policy.canonical_instruction_sha256:
                    raise unavailable()
                canonical = self._agent_from_manifest(
                    manifest, instruction=instruction_bytes.decode("utf-8").strip()
                )
                catalog = self.container.capability_runtime.catalog
                if not catalog.contains_definition(policy.canonical_agent_id):
                    raise unavailable()
                definition = catalog.get_definition(policy.canonical_agent_id)
                if (
                    definition.kind != CapabilityKind.AGENT
                    or definition.metadata.get("server_managed") is not True
                    or definition.metadata.get("kind") != "AGENT"
                ):
                    raise unavailable()
                implementations = catalog.list_implementations(
                    policy.canonical_agent_id, routable_only=True
                )
                canonical_implementation_id = (
                    f"server:agent:{policy.canonical_agent_id}"
                )
                if (
                    len(implementations) != 1
                    or implementations[0].implementation_id != canonical_implementation_id
                    or implementations[0].capability_id != policy.canonical_agent_id
                    or implementations[0].owner_type != CapabilityOwnerType.SYSTEM
                    or implementations[0].location != CapabilityExecutionLocation.SERVER
                    or implementations[0].driver_kind != "LAZY_AGENT_RUNTIME"
                    or implementations[0].state != CapabilityImplementationState.ENABLED
                ):
                    raise unavailable()
                bound = self.container.capability_runtime.driver_registry.get(
                    canonical_implementation_id
                )
                if (
                    not isinstance(bound, LazyAgentCapabilityDriver)
                    or bound._loader is not self
                    or bound.definition.capability_id != policy.canonical_agent_id
                ):
                    raise unavailable()
                loaded = self.container.agent_registry.get_loaded(policy.canonical_agent_id)
                if loaded is not None and loaded != canonical:
                    raise unavailable()
                for alias in policy.aliases:
                    if (
                        catalog.contains_definition(alias)
                        or self.container.agent_registry.get_loaded(alias) is not None
                    ):
                        raise unavailable()
            except (OSError, UnicodeError, TypeError, KeyError, ValueError) as exc:
                if isinstance(exc, AgentPolicyError):
                    raise
                raise unavailable() from None

    def load_agent(self, agent_id: str) -> AgentDefinition | None:
        with self._lock:
            existing = self.container.agent_registry.get_loaded(agent_id)
            if existing is not None:
                return existing
            entry = self._agent_manifests.get(agent_id)
            if entry is None:
                return None
            path, manifest = entry
            agent = self._agent_from_manifest(
                manifest, instruction=self._instruction(path, manifest)
            )
            self.container.agent_registry.register(agent)
            self._loaded_agents.add(agent_id)
            return agent

    def list_agent_summaries(self, identity=None) -> list[AgentDefinition]:
        result = []
        authorization = (
            getattr(self.container, "authorization_service", None)
            or self.container.capability_runtime.authorization
        )
        catalog = self.container.capability_runtime.catalog
        for agent_id, (_path, manifest) in sorted(self._agent_manifests.items()):
            definition = catalog.get_definition(agent_id)
            if identity is not None and not authorization.is_allowed(identity, definition):
                continue
            loaded = self.container.agent_registry.get_loaded(agent_id)
            result.append(loaded or self._agent_from_manifest(manifest, instruction=""))
        return result

    def is_loaded(self, capability_id: str) -> bool:
        return capability_id in self._loaded_agents or capability_id in self._loaded_skills


__all__ = ["LazyAgentCapabilityDriver", "LocalSupportLoader"]
