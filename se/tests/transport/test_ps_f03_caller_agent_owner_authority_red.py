"""P0-03 RED-first caller Agent must be Owner-owned, never SYSTEM or foreign visible."""
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from se.src.agent.registry import AgentRegistry
from se.src.application.policy.authorization import AuthorizationService
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.coordinator import MultiAgentCoordinator
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.registry import CapabilityRegistry
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.capability.contracts.implementation import CapabilityOwnerType
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability, list_capabilities
from se.src.transport.gateway.api.v1.agent_router import list_agents, get_agent


def harness():
    catalog=CapabilityCatalog()
    auth=AuthorizationService()
    runtime=CapabilityRuntime(registry=CapabilityRegistry(), catalog=catalog,
                              authorization=auth)
    agents=AgentRegistry()
    container=SimpleNamespace(
        capability_runtime=runtime, authorization_service=auth,
        agent_registry=agents, agent_runtime=SimpleNamespace(),
        agent_execution_supervisor=None, agent_execution_id_factory=None,
        tool_registry=SimpleNamespace(get=lambda name: None),
        support_loader=None)
    coordinator=MultiAgentCoordinator(agents)
    coordinator.agent_authorizer=lambda identity,name: (
        catalog.contains_definition(name)
        and auth.is_allowed(identity,catalog.get_definition(name))
    )
    return container, coordinator


def ident(owner):
    return Identity(user_id=owner,auth_type="jwt")


def agent():
    return AgentDefinition(name="qa-personal-owner-agent",goal="Synthetic request",
                           instruction="Reply briefly",tools=[],skills=[])


@pytest.mark.asyncio
async def test_p003_registered_caller_agent_keeps_user_owner_provenance():
    container,_=harness()
    reply=await register_agent_capability(agent(),ident("qa-owner-A"),container)
    item=container.capability_runtime.catalog.get_definition(agent().name)
    assert reply.capability_id==agent().name
    assert item.metadata.get("caller_owner_user_id")=="qa-owner-A"
    assert item.metadata.get("provenance")=="HTTP_CALLER"
    impl=container.capability_runtime.catalog.get_implementation("server:agent:"+agent().name)
    assert impl.owner_type is CapabilityOwnerType.USER
    assert impl.owner_id=="qa-owner-A"


@pytest.mark.asyncio
async def test_p003_foreign_owner_cannot_list_or_read_caller_agent():
    container,_=harness()
    await register_agent_capability(agent(),ident("qa-owner-A"),container)
    assert [x.name for x in await list_agents(container,ident("qa-owner-A"))]==[agent().name]
    assert [x.name for x in await list_agents(container,ident("qa-owner-B"))]==[]
    with pytest.raises(HTTPException) as denied:
        await get_agent(agent().name,container,ident("qa-owner-B"))
    assert denied.value.status_code==404
    assert await list_capabilities(identity=ident("qa-owner-B"),container=container)==[]


@pytest.mark.asyncio
async def test_p003_foreign_owner_cannot_select_agent_for_new_task():
    container,coordinator=harness()
    await register_agent_capability(agent(),ident("qa-owner-A"),container)
    owned=coordinator.create_session(ident("qa-owner-A"),[agent().name])
    assert owned.agent_ids==[agent().name]
    with pytest.raises(PermissionError):
        coordinator.create_session(ident("qa-owner-B"),[agent().name])


@pytest.mark.asyncio
async def test_p003_foreign_registration_replay_is_denied_without_mutation():
    container,_=harness()
    await register_agent_capability(agent(),ident("qa-owner-A"),container)
    with pytest.raises(HTTPException) as denied:
        await register_agent_capability(agent(),ident("qa-owner-B"),container)
    assert denied.value.status_code in (403,409)
    assert container.agent_registry.get(agent().name)==agent()
    impl=container.capability_runtime.catalog.get_implementation("server:agent:"+agent().name)
    assert impl.owner_id=="qa-owner-A"


@pytest.mark.asyncio
async def test_p003_caller_cannot_replace_trusted_system_manifest():
    from se.src.runtimes.capability.contracts.definition import (
        CapabilityDefinition, CapabilityKind,
    )
    container,_=harness()
    catalog=container.capability_runtime.catalog
    trusted=CapabilityDefinition(
        id=agent().name,name=agent().name,description="Trusted operator",
        kind=CapabilityKind.AGENT,
        metadata={"kind":"AGENT","server_managed":True},
    )
    catalog.register_definition(trusted)
    with pytest.raises(HTTPException) as denied:
        await register_agent_capability(agent(),ident("qa-owner-A"),container)
    assert denied.value.status_code==409
    assert catalog.get_definition(agent().name)==trusted
    assert container.agent_registry.get_loaded(agent().name) is None


def test_p003_owner_guard_denies_bare_untrusted_principals():
    container,_=harness()
    from se.src.runtimes.capability.contracts.definition import (
        CapabilityDefinition, CapabilityKind,
    )
    capability=CapabilityDefinition(
        id="owner-only-agent",name="owner-only-agent",description="Owner",
        kind=CapabilityKind.AGENT,require_auth=False,
        metadata={"caller_owner_user_id":"qa-owner-A"},
    )
    auth=container.authorization_service
    for foreign in (None, {}, {"user_id":"qa-owner-B"},ident("qa-owner-B")):
        assert auth.is_allowed(foreign,capability) is False
    assert auth.is_allowed(ident("qa-owner-A"),capability) is True
