"""Durable personal Owner Agent admission using existing SQL and runtime stores."""
import asyncio
import hashlib
import json

from ..domain.schemas.agent import AgentDefinition
from ..runtimes.capability.contracts.definition import CapabilityDefinition, CapabilityKind, CapabilityExecutionMode
from ..runtimes.capability.contracts.implementation import (
    CapabilityImplementation, CapabilityExecutionLocation, CapabilityImplementationState, CapabilityOwnerType,
)
from ..runtimes.capability.drivers.agent_driver import AgentCapabilityDriver


class OwnerAgentConflict(ValueError):
    pass


def canonical_agent_values(agent: AgentDefinition, owner: str) -> dict:
    if not isinstance(owner, str) or not owner.strip() or len(owner) > 255:
        raise PermissionError("Authenticated Owner is required.")
    if not agent.name or len(agent.name) > 255 or agent.name.strip() != agent.name:
        raise ValueError("Invalid Agent identifier.")
    data = agent.model_dump(mode="json")
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf8")
    if len(raw) > 256 * 1024:
        raise ValueError("Agent definition exceeds size limit.")
    return dict(agent_id=agent.name, owner_user_id=owner, definition_json=data,
                canonical_digest=hashlib.sha256(raw).hexdigest(), format_version=1,
                revision=1, state="ACTIVE", origin="HTTP_CALLER")


def validate_owner_agent_configuration(row, owner: str):
    """Validate immutable physical definition without interpreting selection state."""
    try:
        body = AgentDefinition.model_validate(row.definition_json)
        canonical = canonical_agent_values(body, owner)
        keys = ("agent_id", "owner_user_id", "definition_json",
                "canonical_digest", "format_version", "origin")
        if (any(getattr(row, key) != canonical[key] for key in keys)
                or type(row.revision) is not int or row.revision != 1
                or row.state not in ("ACTIVE", "REVOKED")):
            raise ValueError("Invalid persisted definition.")
    except Exception:
        raise RuntimeError("Invalid persisted Owner Agent configuration.") from None
    return canonical


async def authorize_new_agent_execution(container, identity, agent_id: str, *, agent=None, expected_owner=None):
    """Authorize a fresh execution from durable state, not a cached runtime grant.

    The SQL fence is the admission point; do not hold it over inference.
    Existing Task/Execution continuation has its own authority path.
    """
    if (identity is None or identity.auth_type != "jwt" or not identity.user_id):
        raise PermissionError("Owner Agent admission denied.")
    try:
        catalog = container.capability_runtime.catalog
        if catalog.contains_definition(agent_id):
            definition = catalog.get_definition(agent_id)
            catalog_owner = definition.metadata.get("caller_owner_user_id")
            if expected_owner is not None and catalog_owner != expected_owner:
                raise PermissionError("Owner Agent admission denied.")
            expected_owner = catalog_owner
        if expected_owner is not None and expected_owner != identity.user_id:
            raise PermissionError("Owner Agent admission denied.")
        async with container.uow_factory() as uow:
            row = await uow.agents.lock_new_personal_agent(identity.user_id, agent_id)
            if row is None:
                if expected_owner is not None:
                    raise PermissionError("Owner Agent admission denied.")
            else:
                canonical = validate_owner_agent_configuration(row, identity.user_id)
                if agent is not None and canonical_agent_values(
                    agent, identity.user_id
                )["canonical_digest"] != canonical["canonical_digest"]:
                    raise RuntimeError("Agent definition differs from durable configuration.")
            await uow.commit()
    except PermissionError:
        raise PermissionError("Owner Agent admission denied.") from None
    except Exception:
        raise RuntimeError("Owner Agent admission unavailable.") from None


def owner_agent_definition(body: AgentDefinition, owner: str) -> CapabilityDefinition:
    return CapabilityDefinition(
        id=body.name, name=body.name, description=body.goal, input_schema={"type": "object"},
        source="HTTP_CALLER", require_auth=True,
        execution_kind="AGENT", kind=CapabilityKind.AGENT,
        execution_mode=CapabilityExecutionMode.LONG_RUNNING,
        metadata={"kind": "AGENT", "agent": body.model_dump(mode="json"),
                  "caller_owner_user_id": owner, "provenance": "HTTP_CALLER"},
    )


def check_namespace(container, definition):
    runtime = container.capability_runtime
    catalog = runtime.catalog
    name = definition.capability_id
    iid = f"server:agent:{name}"
    if catalog.contains_definition(name):
        existing = catalog.get_definition(name)
        if existing != definition:
            raise OwnerAgentConflict("Agent namespace or immutable definition conflicts.")
        if not catalog.contains_implementation(iid):
            raise OwnerAgentConflict("Existing Agent binding is incomplete.")
        item = catalog.get_implementation(iid)
        if (item.owner_type != CapabilityOwnerType.USER
                or item.owner_id != definition.metadata["caller_owner_user_id"]
                or item.state != CapabilityImplementationState.ENABLED
                or runtime.driver_registry.get(iid) is None
                or container.agent_registry.get_loaded(name) is None
                or runtime.registry.get_driver(name) is None):
            raise OwnerAgentConflict("Existing Agent binding is incomplete.")
        return item
    if (catalog.contains_implementation(iid) or runtime.driver_registry.get(iid)
            or runtime.registry.get(name) or container.agent_registry.get_loaded(name)):
        raise OwnerAgentConflict("Agent namespace is reserved.")
    return None


def attach_owner_agent(container, body, definition):
    """No await during publish; remove only our new bindings on failure."""
    runtime = container.capability_runtime
    catalog = runtime.catalog
    existing = check_namespace(container, definition)
    if existing is not None:
        return existing
    name = definition.capability_id
    iid = f"server:agent:{name}"
    if container.agent_runtime is None:
        raise RuntimeError("Agent runtime unavailable.")
    driver = AgentCapabilityDriver(
        definition, body, container.agent_runtime,
        execution_supervisor=getattr(container, "agent_execution_supervisor", None),
        execution_id_factory=getattr(container, "agent_execution_id_factory", None),
        admission_guard=lambda identity: authorize_new_agent_execution(
            container, identity, body.name, agent=body,
            expected_owner=definition.metadata["caller_owner_user_id"]),
    )
    item = CapabilityImplementation.from_definition(
        definition, implementation_id=iid, location=CapabilityExecutionLocation.SERVER,
        driver_kind="AGENT_RUNTIME", owner_type=CapabilityOwnerType.USER,
        owner_id=definition.metadata["caller_owner_user_id"],
    )
    try:
        catalog.register_definition(definition)
        catalog.register_implementation(item)
        runtime.register_capability(driver)
        runtime.driver_registry.bind(iid, driver)
        container.agent_registry.register(body)
        return catalog.transition_implementation(iid, CapabilityImplementationState.ENABLED)
    except BaseException:
        container.agent_registry.remove(name)
        runtime.driver_registry.unbind(iid)
        runtime.registry.unregister(name)
        catalog.discard_failed_owner_agent_binding(definition, iid)
        raise


async def admit_owner_agent(container, body, identity):
    """Commit before visibility; identical retries reattach a committed row."""
    if identity.auth_type != "jwt":
        raise PermissionError("Owner JWT is required.")
    values = canonical_agent_values(body, identity.user_id)
    definition = owner_agent_definition(body, identity.user_id)
    async with container.personal_agent_lock:
        check_namespace(container, definition)
        if container.agent_runtime is None:
            raise RuntimeError("Agent runtime unavailable.")
        await container.capability_runtime.reserve_caller_namespace(definition, identity=identity)
        async with container.uow_factory() as uow:
            await uow.agents.admit_personal_agent(values)
            await uow.commit()
        return definition, attach_owner_agent(container, body, definition)


async def hydrate_owner_agents(container):
    """Validate durable rows before serving; never manufacture runtime grants."""
    container.personal_agent_lock = asyncio.Lock()
    async with container.uow_factory() as uow:
        rows = await uow.agents.list_personal_agent_definitions()
        pending = {}
        for row in rows:
            body = AgentDefinition.model_validate(row.definition_json)
            values = canonical_agent_values(body, row.owner_user_id)
            if any(getattr(row, key) != val for key, val in values.items()):
                raise RuntimeError("Invalid persisted Owner Agent definition.")
            definition = owner_agent_definition(body, row.owner_user_id)
            check_namespace(container, definition)
            pending[body.name] = (body, definition)
    # Older personal databases may already hold Owner Agents from before
    # Skill publication was enabled. Reserve every persisted namespace before
    # attaching any Agent; collisions fail startup rather than stealing an ID.
    authority = getattr(container.capability_runtime, "publication_authority", None)
    if authority is not None:
        for name in sorted(pending):
            _, definition = pending[name]
            await authority.reserve_user_namespace(
                definition, publisher_id=definition.metadata["caller_owner_user_id"]
            )
    catalog = container.capability_runtime.catalog
    while pending:
        progressed = False
        for name, (body, definition) in list(pending.items()):
            owner = definition.metadata["caller_owner_user_id"]
            for skill in body.skills:
                if not catalog.contains_definition(skill):
                    raise RuntimeError("Persisted Agent skill unavailable.")
                dep = catalog.get_definition(skill)
                if dep.kind != CapabilityKind.SKILL or dep.metadata.get("server_managed") is not True:
                    raise RuntimeError("Persisted Agent skill is not trusted.")
            if any(tool in pending for tool in body.tools):
                continue
            for tool in body.tools:
                if not catalog.contains_definition(tool):
                    # Client Tools can reconnect only after Gateway readiness.
                    # Hydration grants no Tool access; current policy denies
                    # invocation until a live authorized capability exists.
                    continue
                dep = catalog.get_definition(tool)
                if (dep.kind not in {CapabilityKind.TOOL, CapabilityKind.AGENT}
                        or dep.metadata.get("caller_owner_user_id", owner) != owner):
                    raise RuntimeError("Persisted Agent dependency unavailable.")
            attach_owner_agent(container, body, definition)
            del pending[name]
            progressed = True
        if not progressed:
            raise RuntimeError("Persisted Agent dependency cycle.")
