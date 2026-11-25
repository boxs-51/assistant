from fastapi import APIRouter, Depends, HTTPException, status

from .....application.container import ApplicationContainer
from .....domain.schemas.agent import AgentDefinition, AgentRegistrationResponse, AgentSelectionUpdate, AgentAdmissionUpdate
from .....domain.schemas.identity import Identity
from ...authentication.dependency import get_current_identity
from ...dependencies import get_container


router = APIRouter(prefix="/v1/agents", tags=["Agents"])


def _authorization(container):
    return (
        getattr(container, "authorization_service", None)
        or container.capability_runtime.authorization
    )


@router.get("/", response_model=list[AgentDefinition])
async def list_agents(
    container: ApplicationContainer = Depends(get_container),
    identity: Identity = Depends(get_current_identity),
):
    loader = getattr(container, "support_loader", None)
    agents = loader.list_agent_summaries(identity) if loader is not None else []
    known = {agent.name for agent in agents}
    catalog = getattr(container.capability_runtime, "catalog", None)
    for agent in container.agent_registry.list_all():
        if agent.name in known:
            continue
        if catalog is not None and catalog.contains_definition(agent.name):
            definition = catalog.get_definition(agent.name)
            if not _authorization(container).is_allowed(identity, definition):
                continue
        agents.append(agent)
    return agents


@router.get("/{agent_name}/configuration")
async def get_personal_agent_configuration(
    agent_name: str,
    container: ApplicationContainer = Depends(get_container),
    identity: Identity = Depends(get_current_identity),
):
    """Read the canonical immutable personal definition, not a runtime cache."""
    if (not getattr(container, "personal_agent_durability", False)
            or identity.auth_type != "jwt" or not identity.user_id):
        raise HTTPException(status_code=404, detail="Owner Agent configuration not found.")
    from .....application.personal_agents import validate_owner_agent_configuration
    try:
        async with container.uow_factory() as uow:
            row = await uow.agents.get_personal_agent_configuration(agent_name, identity.user_id)
            if row is None:
                raise HTTPException(status_code=404, detail="Owner Agent configuration not found.")
            canonical = validate_owner_agent_configuration(row, identity.user_id)
            return _configuration_payload(row, canonical)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Owner Agent configuration unavailable.") from None


@router.get("/{agent_name}", response_model=AgentDefinition)
async def get_agent(
    agent_name: str,
    container: ApplicationContainer = Depends(get_container),
    identity: Identity = Depends(get_current_identity),
):
    catalog = getattr(container.capability_runtime, "catalog", None)
    if catalog is not None and catalog.contains_definition(agent_name):
        definition = catalog.get_definition(agent_name)
        if not _authorization(container).is_allowed(identity, definition):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown agent: {agent_name}",
            )
    agent = container.agent_registry.get(agent_name)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown agent: {agent_name}",
        )
    return agent


@router.post(
    "/",
    response_model=AgentRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an Agent",
)
async def register_agent(
    agent_definition: AgentDefinition,
    container: ApplicationContainer = Depends(get_container),
    identity: Identity = Depends(get_current_identity),
):
    """Compatibility endpoint delegating to the capability control plane."""
    from .capability_router import register_agent_capability

    await register_agent_capability(agent_definition, identity, container)
    return AgentRegistrationResponse(
        name=agent_definition.name,
        message=f"Agent '{agent_definition.name}' has been registered successfully.",
    )


def _require_selection_owner(container, identity, selection_id):
    if (not getattr(container, "personal_agent_durability", False)
            or identity.auth_type != "jwt" or not identity.user_id):
        raise HTTPException(status_code=404, detail="Owner Agent selection not found.")
    if not selection_id or len(selection_id) > 255 or selection_id.strip() != selection_id:
        raise HTTPException(status_code=422, detail="Invalid Agent selection identifier.")


def _selection_payload(record, identity):
    from .....application.personal_agents import validate_owner_agent_configuration
    row, target = record
    canonical = validate_owner_agent_configuration(target, identity.user_id)
    if (row.owner_user_id != identity.user_id or row.agent_id != canonical["agent_id"]
            or target.state != "ACTIVE" or type(row.revision) is not int or row.revision < 1
            or type(row.enabled) is not bool):
        raise RuntimeError("Invalid persisted Owner Agent selection.")
    return {"selection_id": row.selection_id, "agent_id": row.agent_id,
            "revision": row.revision, "enabled": row.enabled,
            "canonical_digest": canonical["canonical_digest"]}


@router.get("/selections/{selection_id}/current")
async def get_personal_agent_selection(
    selection_id: str,
    container: ApplicationContainer = Depends(get_container),
    identity: Identity = Depends(get_current_identity),
):
    _require_selection_owner(container, identity, selection_id)
    try:
        async with container.uow_factory() as uow:
            record = await uow.agents.get_personal_agent_selection(identity.user_id, selection_id)
            if record is None:
                raise HTTPException(status_code=404, detail="Owner Agent selection not found.")
            return _selection_payload(record, identity)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Owner Agent selection unavailable.") from None


@router.put("/selections/{selection_id}/current")
async def put_personal_agent_selection(
    selection_id: str,
    body: AgentSelectionUpdate,
    container: ApplicationContainer = Depends(get_container),
    identity: Identity = Depends(get_current_identity),
):
    _require_selection_owner(container, identity, selection_id)
    try:
        async with container.uow_factory() as uow:
            record = await uow.agents.put_personal_agent_selection(
                identity.user_id, selection_id, agent_id=body.agent_id,
                expected_revision=body.expected_revision, enabled=body.enabled,
            )
            result = _selection_payload(record, identity)
            await uow.commit()
            return result
    except PermissionError:
        raise HTTPException(status_code=404, detail="Owner Agent selection target not found.") from None
    except ValueError:
        raise HTTPException(status_code=409, detail="Agent selection revision conflict.") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner Agent selection unavailable.") from None


def _configuration_payload(row, canonical):
    return {"definition": canonical["definition_json"], "revision": row.revision,
            "state": row.state, "canonical_digest": row.canonical_digest,
            "admission_enabled": row.admission_enabled,
            "admission_revision": row.admission_revision}


@router.put("/{agent_name}/admission")
async def put_personal_agent_admission(
    agent_name: str, body: AgentAdmissionUpdate,
    container: ApplicationContainer = Depends(get_container),
    identity: Identity = Depends(get_current_identity),
):
    if (not getattr(container, "personal_agent_durability", False)
            or identity.auth_type != "jwt" or not identity.user_id):
        raise HTTPException(status_code=404, detail="Owner Agent unavailable.")
    from .....application.personal_agents import validate_owner_agent_configuration
    try:
        async with container.uow_factory() as uow:
            row = await uow.agents.set_personal_agent_admission(
                identity.user_id, agent_name, enabled=body.enabled,
                expected_revision=body.expected_revision)
            canonical = validate_owner_agent_configuration(row, identity.user_id)
            result = _configuration_payload(row, canonical)
            await uow.commit()
            return result
    except PermissionError:
        raise HTTPException(status_code=404, detail="Owner Agent unavailable.") from None
    except ValueError:
        raise HTTPException(status_code=409, detail="Agent admission revision conflict.") from None
    except Exception:
        raise HTTPException(status_code=503, detail="Agent admission update unavailable.") from None
