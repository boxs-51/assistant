import asyncio
from types import SimpleNamespace

import pytest

from se.src.agent.registry import AgentRegistry
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.agent_execution import AgentExecutionLimits
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.assembly import DefaultAgentContextAssembler
from se.src.runtimes.agent.capabilities import (
    RegistryAgentCapabilityResolver,
    RegistryAgentSkillResolver,
)
from se.src.runtimes.agent.contracts.context import AgentExecutionContext
from se.src.runtimes.agent.system_prompt import DefaultAgentSystemPromptProvider
from se.src.runtimes.agent.adapters.policy import RegistryAgentToolPolicy
from se.src.runtimes.agent.adapters.policy import DefaultAgentExecutionPolicy
from se.src.runtimes.agent.adapters.context import ContextBuilderAdapter
from se.src.runtimes.agent.runtime import AgentRuntime
from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceResponse
from se.src.provider.exceptions import ProviderRecoveryAuthorityLostError
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
from se.src.runtimes.capability.registry import CapabilityRegistry
from se.src.application.policy.authorization import AuthorizationService


def test_assigned_skills_are_resolved_only_when_agent_context_is_assembled():
    async def scenario():
        agents = AgentRegistry()
        agents.register(
            AgentDefinition(
                name="reviewer",
                goal="Review code",
                instruction="Be concise.",
                skills=["review-skill"],
            )
        )
        registry = CapabilityRegistry()
        catalog = CapabilityCatalog()
        catalog.register_definition(
            CapabilityDefinition(
                id="review-skill",
                name="review-skill",
                description="Review workflow",
                execution_kind="SKILL",
                metadata={
                    "kind": "SKILL",
                    "instruction": "Inspect correctness before style.",
                },
            )
        )
        catalog.register_definition(
            CapabilityDefinition(
                id="unused-skill",
                name="unused-skill",
                description="Must not leak",
                execution_kind="SKILL",
                metadata={"kind": "SKILL", "instruction": "UNUSED SECRET"},
            )
        )
        policy = RegistryAgentToolPolicy(
            agents,
            registry,
            AuthorizationService(),
            capability_catalog=catalog,
        )
        assembler = DefaultAgentContextAssembler(
            DefaultAgentSystemPromptProvider(),
            RegistryAgentCapabilityResolver(
                agent_registry=agents,
                capability_registry=registry,
                capability_catalog=catalog,
                tool_policy=policy,
            ),
            RegistryAgentSkillResolver(
                agent_registry=agents,
                capability_catalog=catalog,
            ),
        )
        context = AgentExecutionContext.create(
            execution_id="exec-skill",
            agent_id="reviewer",
            session_id="session-skill",
            correlation_id="correlation-skill",
            identity=Identity(user_id="user-1", auth_type="jwt"),
            limits=AgentExecutionLimits(),
            agent=agents.get("reviewer"),
        )

        assembled = await assembler.assemble(context=context, prior_messages=[])

        assert [item.skill_id for item in assembled.skills] == ["review-skill"]
        assert "Inspect correctness before style." in assembled.system_prompt.content
        assert "UNUSED SECRET" not in assembled.system_prompt.content
        assert assembled.system_prompt.source.endswith("+skills")

    asyncio.run(scenario())


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["unchanged", "revoked_before_send", "revoked_before_retry"])
async def test_assigned_skill_is_revalidated_at_provider_attempt(mode):
    agents = AgentRegistry()
    agent = AgentDefinition(name="reviewer", goal="Review", instruction="Review.", skills=["review-skill"])
    agents.register(agent)
    registry = CapabilityRegistry()
    catalog = CapabilityCatalog()
    catalog.register_definition(CapabilityDefinition(
        id="review-skill", name="review-skill", description="Review workflow", execution_kind="SKILL",
        metadata={"kind": "SKILL", "instruction": "REVIEW_FIXTURE_BODY"},
    ))

    class Authorization(AuthorizationService):
        revoked = False

        def is_allowed(self, identity, capability):
            return not self.revoked and super().is_allowed(identity, capability)

    authorization = Authorization()
    policy = RegistryAgentToolPolicy(agents, registry, authorization, capability_catalog=catalog)
    assembler = DefaultAgentContextAssembler(
        DefaultAgentSystemPromptProvider(),
        RegistryAgentCapabilityResolver(agent_registry=agents, capability_registry=registry,
            capability_catalog=catalog, tool_policy=policy),
        RegistryAgentSkillResolver(agent_registry=agents, capability_catalog=catalog,
            authorization=authorization),
    )

    async def load_context(session_id, identity):
        return SimpleNamespace(session=SimpleNamespace(messages=[]))

    builder = ContextBuilderAdapter(SimpleNamespace(load_context=load_context),
        CapabilityRuntime(registry=registry, catalog=catalog), policy, context_assembler=assembler)
    context = AgentExecutionContext.create(execution_id="exec-skill-guard", agent_id=agent.name,
        session_id="session-skill", correlation_id="corr-skill",
        identity=Identity(user_id="user-1", auth_type="jwt"), limits=AgentExecutionLimits(),
        agent=agent, input={"prompt": "Review this"})
    requests = []
    dispatched = []
    denials = []

    class Inference:
        async def complete(self, request):
            requests.append(request)
            guard = request.context_pre_attempt_guard
            if mode == "revoked_before_send":
                authorization.revoked = True
            for attempt in range(2 if mode == "revoked_before_retry" else 1):
                try:
                    if guard is not None:
                        await guard()
                except ProviderRecoveryAuthorityLostError as error:
                    denials.append(error.reason_code)
                    raise
                dispatched.append(attempt)
                if mode == "revoked_before_retry":
                    authorization.revoked = True
            return InferenceResponse(request_id=request.request_id, execution_id=request.execution_id,
                iteration=request.iteration, message=InferenceMessage(role="assistant", content="Done"),
                provider="fixture", model="fixture")

    runtime = AgentRuntime(context_builder=builder, inference=Inference(), tool_execution=None,
        execution_policy=DefaultAgentExecutionPolicy())
    await runtime._execute_loop(context)
    request, = requests
    assert "REVIEW_FIXTURE_BODY" in request.messages[0].content
    assert request.context_pre_attempt_guard is not None
    assert "context_pre_attempt_guard" not in request.model_dump()
    assert dispatched == ([] if mode == "revoked_before_send" else [0])
    assert denials == ([] if mode == "unchanged" else ["AGENT_SKILL_CONTEXT_CHANGED"])
