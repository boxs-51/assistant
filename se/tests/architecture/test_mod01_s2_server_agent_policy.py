"""MOD-01 S2 RED-first policy and enforced workflow contracts."""
from __future__ import annotations
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import pytest
from pydantic import ValidationError

from se.src.infrastructure.config.schemas import AgentSelectionPolicySettings
from se.src.runtimes.agent.resolver import AgentResolver, AgentPolicyError
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity

PIN_M = "f983334e88c701743dd28e8992d7158e1e4aeddf202816a7f96b9a4f68ca0456"
PIN_I = "6da8fb9b83c2060971d115471047c846725f4b7795a706a86f2c04f1cb603d4d"


def policy(**kwargs):
    data = dict(mode="ENFORCED", canonical_agent_id="agent-coordinator",
                canonical_manifest_sha256=PIN_M, canonical_instruction_sha256=PIN_I,
                aliases={})
    data.update(kwargs)
    return AgentSelectionPolicySettings(**data)


def fake_event(user_id="u1",auth_type="jwt"):
    return BaseEvent(event_name="context.event.built", session_id="s1", turn_id="t1",
                     payload={"identity":Identity(auth_type=auth_type,user_id=user_id)})


@pytest.mark.parametrize("value", [
    {"mode":"ENFORCED"}, {"mode":"ENFORCED","canonical_manifest_sha256":"broken"},
    {"mode":"ENFORCED","canonical_manifest_sha256":PIN_M},
    {"mode":"ENFORCED","canonical_manifest_sha256":PIN_M,"canonical_instruction_sha256":PIN_I,"aliases":{"*":"agent-coordinator"}},
    {"mode":"ENFORCED","canonical_manifest_sha256":PIN_M,"canonical_instruction_sha256":PIN_I,"aliases":{"agent-web-researcher":"agent-web-researcher"}},
    {"mode":"ENFORCED","canonical_manifest_sha256":PIN_M,"canonical_instruction_sha256":PIN_I,"aliases":{"old":"agent-web-researcher"}},
    {"mode":"ENFORCED","canonical_manifest_sha256":PIN_M,"canonical_instruction_sha256":PIN_I,"aliases":{"":"agent-coordinator"}},
    {"mode":"ENFORCED","canonical_manifest_sha256":PIN_M,"canonical_instruction_sha256":PIN_I,"canonical_agent_id":" "},
])
def test_s2_invalid_configuration_fails_before_startup(value):
    with pytest.raises((ValueError,ValidationError)):
        AgentSelectionPolicySettings(**value)


def test_s2_legacy_default_keeps_current_contract():
    p=AgentSelectionPolicySettings()
    assert p.mode=="LEGACY"
    assert p.aliases=={}


@pytest.mark.parametrize("body,expected",[
    ({}, "SERVER_DEFAULT"),
    ({"agent_id":None},"SERVER_DEFAULT"),
    ({"agent_id":"agent-coordinator"},"EXPLICIT"),
    ({"metadata":{"routing":{"default_agent_id":"agent-coordinator"}}},"DEFAULT"),
    ({"agent_id":"agent-coordinator","metadata":{"routing":{"default_agent_id":"agent-coordinator"}}},"EXPLICIT"),
])
def test_s2_server_policy_uses_only_canonical(body,expected):
    registry=SimpleNamespace(get=Mock())
    selected=AgentResolver(registry).select_product(body, policy())
    assert selected.agent_id=="agent-coordinator"
    assert selected.source==expected
    registry.get.assert_not_called()


@pytest.mark.parametrize("body,code,status",[
    ({"agent_id":"agent-web-researcher"},"AGENT_SELECTOR_NOT_APPROVED",403),
    ({"agent_id":"agent-coordinator","metadata":{"routing":{"default_agent_id":"agent-web-researcher"}}},"AGENT_SELECTOR_NOT_APPROVED",403),
    ({"agent_id":" "},"AGENT_INVALID_SELECTOR",400),
    ({"metadata":{"routing":{"default_agent_id":False}}},"AGENT_INVALID_SELECTOR",400),
    ({"agent_id":"agent-coordinator","metadata":{"routing":{"default_agent_id":17}}},"AGENT_INVALID_SELECTOR",400),
    ({"metadata":{"routing":[]}},"AGENT_INVALID_SELECTOR",400),
])
def test_s2_invalid_or_conflicting_selector_fails_closed(body,code,status):
    registry=SimpleNamespace(get=Mock())
    with pytest.raises(ValueError) as raised:
        AgentResolver(registry).select_product(body,policy())
    assert raised.value.code==code
    assert raised.value.status_code==status
    registry.get.assert_not_called()


def test_s2_explicit_versioned_alias_never_selects_specialist():
    p=policy(aliases={"legacy-coordinator":"agent-coordinator"},version="mod01-s2-v2")
    selection=AgentResolver(SimpleNamespace(get=Mock())).select_product(
        {"agent_id":"legacy-coordinator"},p)
    assert selection.agent_id=="agent-coordinator"
    assert selection.source=="EXPLICIT_ALIAS"


async def invoke(body=None,*,user_id="u1",allow=True,has_catalog=True,verify=True,registry_missing=False,auth_type="jwt"):
    runtime=WorkflowRuntime()
    runtime.event_bus=SimpleNamespace(publish=AsyncMock())
    loader=SimpleNamespace(verify_product_agent=Mock(side_effect=None if verify else AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE",503)))
    catalog=SimpleNamespace(contains_definition=Mock(return_value=has_catalog),
      get_definition=Mock(return_value=SimpleNamespace(kind="AGENT",metadata={"server_managed":True})))
    authorization=SimpleNamespace(is_allowed=Mock(return_value=allow))
    registry=SimpleNamespace(get=Mock(return_value=None if registry_missing else SimpleNamespace(name="agent-coordinator")))
    agent_runtime=SimpleNamespace(execute=AsyncMock(side_effect=RuntimeError("EXECUTED_SENTINEL")))
    runtime.container=SimpleNamespace(config=SimpleNamespace(agent=SimpleNamespace(selection_policy=policy())),
      support_loader=loader, capability_runtime=SimpleNamespace(catalog=catalog),
      agent_registry=registry, authorization_service=authorization, agent_runtime=agent_runtime)
    runtime._execute_direct=AsyncMock()
    await runtime._execute_agent(fake_event(user_id,auth_type=auth_type), {"messages":[{"role":"user","content":"hello"}],**(body or {})})
    return runtime,loader,registry,catalog,authorization,agent_runtime


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs,expected",[
    ({"user_id":None},"AGENT_OWNER_REQUIRED"),
    ({"allow":False},"AGENT_NOT_PERMITTED"),
    ({"has_catalog":False},"AGENT_DEFAULT_UNAVAILABLE"),
    ({"verify":False},"AGENT_DEFAULT_UNAVAILABLE"),
])
async def test_s2_enforced_workflow_authorization_gate(kwargs,expected):
    runtime,loader,registry,catalog,authorization,agent_runtime=await invoke(**kwargs)
    evt=runtime.event_bus.publish.await_args.args[0]
    assert evt.event_name=="provider.failed"
    assert evt.payload["error_code"]==expected
    assert evt.payload["status_code"] in {403,503}
    agent_runtime.execute.assert_not_awaited()
    registry.get.assert_not_called()
    runtime._execute_direct.assert_not_awaited()


@pytest.mark.asyncio
async def test_s2_workflow_default_executes_canonical_once_not_direct():
    runtime,loader,registry,catalog,authorization,agent_runtime=await invoke()
    assert agent_runtime.execute.await_count==1
    assert registry.get.call_args.args==("agent-coordinator",)
    assert runtime._execute_direct.await_count==0
    context=agent_runtime.execute.await_args.args[0]
    assert context.agent_id=="agent-coordinator"
    assert context.metadata["agent_selection_policy_version"]=="mod01-s2-v1"


@pytest.mark.asyncio
async def test_s2_workflow_selector_rejection_before_loading_or_auth():
    runtime,loader,registry,catalog,authorization,agent_runtime=await invoke({"agent_id":"agent-web-researcher"})
    evt=runtime.event_bus.publish.await_args.args[0]
    assert evt.payload["error_code"]=="AGENT_SELECTOR_NOT_APPROVED"
    assert evt.payload["status_code"]==403
    registry.get.assert_not_called()
    agent_runtime.execute.assert_not_awaited()

from se.src.agent.registry import AgentRegistry
from se.src.domain.schemas.agent import AgentDefinition
from se.src.runtimes.capability.builtins import register_builtin_support
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.registry import CapabilityRegistry
from se.src.runtimes.capability.runtime import CapabilityRuntime


def source_loader():
    capability = CapabilityRuntime(registry=CapabilityRegistry(), catalog=CapabilityCatalog())
    container = SimpleNamespace(capability_runtime=capability, agent_registry=AgentRegistry(),
                                agent_runtime=SimpleNamespace(), authorization_service=capability.authorization)
    register_builtin_support(container)
    return container


def test_s2_actual_builtin_manifest_and_instruction_match_policy():
    container=source_loader()
    p=policy()
    container.support_loader.verify_product_agent(p)
    assert container.agent_registry.get_loaded("agent-coordinator") is None
    assert container.support_loader.is_loaded("agent-coordinator") is False


def test_s2_loader_rejects_replaced_registry_definition_without_calling_agent():
    container=source_loader()
    container.agent_registry.register(AgentDefinition(name="agent-coordinator",goal="forged",instruction="forged"))
    with pytest.raises(AgentPolicyError) as error:
        container.support_loader.verify_product_agent(policy())
    assert error.value.code=="AGENT_DEFAULT_UNAVAILABLE"


def test_s2_loader_rejects_specialist_alias_collision():
    container=source_loader()
    with pytest.raises(AgentPolicyError):
        container.support_loader.verify_product_agent(policy(
            version="mod01-s2-v2",aliases={"agent-web-researcher":"agent-coordinator"}))


def test_s2_loader_rejects_manifest_or_instruction_pin_mismatch():
    container=source_loader()
    for field in ("canonical_manifest_sha256","canonical_instruction_sha256"):
        p=policy(**{field:"a"*64})
        with pytest.raises(AgentPolicyError) as error:
            container.support_loader.verify_product_agent(p)
        assert error.value.status_code==503


def test_s2_policy_alias_map_cannot_be_mutated_after_validation():
    p=policy()
    with pytest.raises(TypeError):
        p.aliases["unreviewed"] = "agent-coordinator"


@pytest.mark.parametrize("change", [
    {"canonical_agent_id":"agent-web-researcher"},
    {"aliases":{"old-coordinator":"agent-coordinator"}},
])
def test_s2_v1_is_single_canonical_with_no_aliases(change):
    with pytest.raises((ValidationError,ValueError)):
        policy(**change)


def test_s2_policy_config_roundtrip_has_immutable_aliases():
    from se.src.infrastructure.config.schemas import ConfigSchema
    p=policy()
    config=ConfigSchema(agent={"selection_policy":p.model_dump()})
    assert config.agent.selection_policy.canonical_agent_id=="agent-coordinator"
    assert config.agent.selection_policy.model_dump()["aliases"]=={}
    assert config.agent.selection_policy.mode=="ENFORCED"


def test_s2_real_manifest_loaded_then_provenance_still_matches():
    container=source_loader()
    loaded=container.agent_registry.get("agent-coordinator")
    assert loaded is not None
    container.support_loader.verify_product_agent(policy())


def test_s2_gateway_failure_metadata_keeps_typed_nonleaking_error():
    from se.src.transport.gateway.api.v1.chat_router import (
        _transport_failure_detail, _transport_failure_payload,
    )
    payload = {
        "error":"Selected Agent is not approved for this route.",
        "error_code":"AGENT_SELECTOR_NOT_APPROVED",
        "failure_domain":"AGENT_SELECTION",
        "retryable":False,
        "status_code":403,
    }
    detail=_transport_failure_detail(payload)
    sse=_transport_failure_payload(payload,default_error="Unknown error")
    assert detail["error_code"]=="AGENT_SELECTOR_NOT_APPROVED"
    assert detail["failure_domain"]=="AGENT_SELECTION"
    assert sse["retryable"] is False
    assert "agent-web-researcher" not in repr(detail)


@pytest.mark.asyncio
async def test_s2_enforced_gateway_mode_does_not_take_provider_direct_path():
    runtime=WorkflowRuntime()
    runtime.container=SimpleNamespace(agent_runtime=SimpleNamespace())
    runtime.event_bus=SimpleNamespace(publish=AsyncMock())
    runtime._execute_agent=AsyncMock()
    runtime._execute_direct=AsyncMock()
    event=fake_event()
    event.payload["request_body"]={"_chat_execution_mode":"AGENT",
                                   "messages":[{"role":"user","content":"hello"}]}
    await runtime._handle_context_built(event)
    runtime._execute_agent.assert_awaited_once()
    runtime._execute_direct.assert_not_awaited()
    runtime.event_bus.publish.assert_not_awaited()


@pytest.mark.asyncio
async def test_s2_client_cannot_override_trusted_policy_generation():
    runtime,loader,registry,catalog,authorization,agent_runtime=await invoke({
        "metadata":{"agent_selection_policy_version":"FORGED","routing":{}},
    })
    context=agent_runtime.execute.await_args.args[0]
    assert context.metadata["agent_selection_policy_version"]=="mod01-s2-v1"
    assert runtime._execute_direct.await_count==0


@pytest.mark.asyncio
async def test_s2_registry_unavailable_after_provenance_check_is_503_not_404():
    runtime,loader,registry,catalog,authorization,agent_runtime=await invoke(
        registry_missing=True)
    failure=runtime.event_bus.publish.await_args.args[0]
    assert failure.event_name=="provider.failed"
    assert failure.payload["error_code"]=="AGENT_DEFAULT_UNAVAILABLE"
    assert failure.payload["status_code"]==503
    assert agent_runtime.execute.await_count==0


def test_s2_rejects_foreign_routable_impl_when_server_binding_disabled():
    from se.src.runtimes.capability.contracts.implementation import (
        CapabilityImplementation, CapabilityExecutionLocation,
        CapabilityImplementationState, CapabilityOwnerType,
    )
    container=source_loader()
    catalog=container.capability_runtime.catalog
    name="agent-coordinator"
    catalog.transition_implementation("server:agent:"+name,CapabilityImplementationState.DISABLED)
    impl=CapabilityImplementation.from_definition(
        catalog.get_definition(name),implementation_id="client:spoof",
        location=CapabilityExecutionLocation.CLIENT,driver_kind="REMOTE_CLIENT",
        owner_type=CapabilityOwnerType.CLIENT,owner_id="attacker",connection_id="conn-attacker")
    catalog.register_implementation(impl)
    catalog.transition_implementation("client:spoof",CapabilityImplementationState.ENABLED)
    with pytest.raises(AgentPolicyError):
        container.support_loader.verify_product_agent(policy())


def test_s2_rejects_rebound_system_driver():
    container=source_loader()
    container.capability_runtime.driver_registry.bind(
        "server:agent:agent-coordinator",object(),replace=True)
    with pytest.raises(AgentPolicyError):
        container.support_loader.verify_product_agent(policy())


def test_s2_detects_instruction_tampering_after_successful_preflight(tmp_path):
    import shutil
    from pathlib import Path
    container=source_loader()
    loader=container.support_loader
    source=Path("agents/v1/coordinator")
    shadow=tmp_path/"agent-coordinator"
    shadow.mkdir()
    for name in ("manifest.json","instruction.md"):
        shutil.copy2(source/name,shadow/name)
    _path,manifest=loader._agent_manifests["agent-coordinator"]
    loader._agent_manifests["agent-coordinator"]=(shadow/"manifest.json",manifest)
    loader.verify_product_agent(policy())
    with (shadow/"instruction.md").open("ab") as handle:
        handle.write(b"SHOULD_FAIL_PIN_CHECK")
    with pytest.raises(AgentPolicyError) as error:
        loader.verify_product_agent(policy())
    assert error.value.code=="AGENT_DEFAULT_UNAVAILABLE"


@pytest.mark.asyncio
async def test_s2_key_only_identity_without_user_never_reaches_catalog():
    runtime,loader,registry,catalog,authorization,agent_runtime=await invoke(user_id=None,auth_type="api_key")
    evt=runtime.event_bus.publish.await_args.args[0]
    assert evt.payload["error_code"]=="AGENT_OWNER_REQUIRED"
    catalog.contains_definition.assert_not_called()
    authorization.is_allowed.assert_not_called()
    registry.get.assert_not_called()
    agent_runtime.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_s2_canonical_chat_success_with_real_catalog_and_registry():
    from se.src.runtimes.agent.contracts import (
        AgentExecutionResult, AgentLoopState, InferenceMessage,
    )
    container=source_loader()
    container.config=SimpleNamespace(agent=SimpleNamespace(selection_policy=policy()))
    result=AgentExecutionResult(
        execution_id="execution-mod01-s2",agent_id="agent-coordinator",
        state=AgentLoopState.COMPLETED,
        final_message=InferenceMessage(role="assistant",content="ok"),
    )
    container.agent_runtime=SimpleNamespace(execute=AsyncMock(return_value=result))
    runtime=WorkflowRuntime()
    runtime.container=container
    runtime.event_bus=SimpleNamespace(publish=AsyncMock())
    runtime._execute_direct=AsyncMock()
    await runtime._execute_agent(
        fake_event(),{"messages":[{"role":"user","content":"hello"}],"model":"mock-chat"})
    container.agent_runtime.execute.assert_awaited_once()
    ctx=container.agent_runtime.execute.await_args.args[0]
    assert ctx.agent_id=="agent-coordinator"
    assert ctx.metadata["agent_selection_policy_version"]=="mod01-s2-v1"
    runtime._execute_direct.assert_not_awaited()
    completed=runtime.event_bus.publish.await_args.args[0]
    assert completed.event_name=="provider.chat.responded"
    response=completed.payload["response"]
    assert response["metadata"]["agent_id"]=="agent-coordinator"
    assert response["choices"][0]["message"]["content"]=="ok"


def test_s2_policy_can_be_deep_copied_without_alias_mutation():
    from se.src.infrastructure.config.schemas import ConfigSchema
    original=ConfigSchema(agent={"selection_policy":policy().model_dump()})
    clone=original.model_copy(deep=True)
    assert clone.agent.selection_policy.model_dump()==original.agent.selection_policy.model_dump()
    with pytest.raises(TypeError):
        clone.agent.selection_policy.aliases["injected"]="agent-coordinator"
