"""Exercise Skill and Memory authority across the real Agent/Provider retry loop."""

from types import SimpleNamespace

import httpx
import pytest

from se.src.agent.registry import AgentRegistry
from se.src.application.policy.authorization import AuthorizationService
from se.src.domain.schemas.agent import AgentDefinition
from se.src.domain.schemas.agent_execution import AgentExecutionLimits
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.services.personal_memory_read import (
    PersonalMemorySelection, update_session_memory,
)
from se.src.provider.exceptions import ProviderRecoveryAuthorityLostError
from se.src.provider.executor import ProviderExecutor
from se.src.provider.handlers.chat_handler import ChatExecutionHandler
from se.src.provider.policies.retry import RetryPolicy
from se.src.runtimes.agent.adapters.context import ContextBuilderAdapter
from se.src.runtimes.agent.adapters.inference import ProviderInferenceAdapter
from se.src.runtimes.agent.adapters.policy import DefaultAgentExecutionPolicy, RegistryAgentToolPolicy
from se.src.runtimes.agent.assembly import DefaultAgentContextAssembler
from se.src.runtimes.agent.capabilities import RegistryAgentCapabilityResolver, RegistryAgentSkillResolver
from se.src.runtimes.agent.contracts import AgentLoopState
from se.src.runtimes.agent.contracts.context import AgentExecutionContext
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.runtimes.agent.runtime import AgentRuntime
from se.src.runtimes.agent.system_prompt import DefaultAgentSystemPromptProvider
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
from se.src.runtimes.capability.registry import CapabilityRegistry
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.context.memory_projection import AgentMemoryBinding
from se.tests.architecture.test_r2_1_stabilization_v2 import _context
from se.tests.integration.test_ctx_f5_3i_b5_tool_response_payload_memory_promotion import (
    _database, _seed_lineage, _service, _source_ref, OWNER, SESSION_ID,
)
from se.tests.integration.test_r12_c_execution_lease_authority import _Uow
from se.tests.integration.test_uar01b2_runtime_lease import runtime as leased_runtime
from se.tests.integration.test_uar01b3_lineage_activation import graph
from se.tests.unit.test_r12_f3b_recovered_next_iteration import (
    _HandlerRouting, _PassthroughCanonicalizer, _PerProviderBreakerManager,
)


def _provider_handler(route, observe):
    class Provider:
        def __init__(self, name):
            self.name = name
            self.chat = SimpleNamespace(chat=self.send)

        async def has_capability(self, *args, **kwargs):
            return True

        async def send(self, *, body, **kwargs):
            await observe(self.name, body)
            message = SimpleNamespace(role="assistant", content="Reviewed", tool_calls=[])
            return SimpleNamespace(model="fixture", metadata={"provider": self.name},
                choices=[SimpleNamespace(message=message, finish_reason="stop")],
                usage=SimpleNamespace(total_tokens=1))

    providers = [Provider("primary"), Provider("secondary")]
    breakers = _PerProviderBreakerManager(providers)
    return ChatExecutionHandler(
        providers={p.name: p for p in providers}, routing_policy=_HandlerRouting(providers),
        executor=ProviderExecutor(breakers, retry_policy=RetryPolicy(max_retries=int(route == "retry"))),
        circuit_breaker_manager=breakers, timeout=30,
        generated_asset_canonicalizer=_PassthroughCanonicalizer(),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("route", "revoke", "expected"), [
    ("initial", True, []),
    ("initial", False, ["primary"]),
    ("retry", True, ["primary"]),
    ("retry", False, ["primary", "primary"]),
    ("fallback", True, ["primary"]),
    ("fallback", False, ["primary", "secondary"]),
])
async def test_agent_skill_authority_at_provider_send(route, revoke, expected):
    class Authorization(AuthorizationService):
        revoked = False

        def is_allowed(self, identity, capability):
            return not self.revoked and super().is_allowed(identity, capability)

    authorization = Authorization()
    agents = AgentRegistry()
    agent = AgentDefinition(name="reviewer", goal="Review", instruction="Review.", skills=["review-skill"])
    agents.register(agent)
    registry = CapabilityRegistry()
    catalog = CapabilityCatalog()
    marker = "QA_ASSIGNED_SKILL_INSTRUCTION"
    catalog.register_definition(CapabilityDefinition(
        id="review-skill", name="review-skill", description="Review workflow", execution_kind="SKILL",
        metadata={"kind": "SKILL", "instruction": marker},
    ))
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
    context = AgentExecutionContext.create(execution_id="exec-skill-provider", agent_id=agent.name,
        session_id="session-skill", correlation_id="corr-skill",
        identity=Identity(user_id="user-1", auth_type="jwt"), limits=AgentExecutionLimits(),
        agent=agent, input={"prompt": "Review this"})
    sends, denials, answers = [], [], []

    async def observe(name, body):
        sends.append((name, marker in body["messages"][0]["content"], authorization.revoked))
        if len(sends) == 1 and route != "initial":
            authorization.revoked = revoke
            raise httpx.ConnectError("Synthetic interruption")

    class ObservedAdapter(ProviderInferenceAdapter):
        async def complete(self, request):
            if route == "initial":
                authorization.revoked = revoke
            try:
                response = await super().complete(request)
            except ProviderRecoveryAuthorityLostError as exc:
                denials.append(exc.reason_code)
                raise
            answers.append(response.message.content)
            return response

    adapter = ObservedAdapter(SimpleNamespace(chat_handler=_provider_handler(route, observe)), object())
    runtime = AgentRuntime(context_builder=builder, inference=adapter, tool_execution=None,
        execution_policy=DefaultAgentExecutionPolicy())
    await runtime._execute_loop(context)
    assert sends == [(name, True, False) for name in expected]
    assert denials == (["AGENT_SKILL_CONTEXT_CHANGED"] if revoke else [])
    assert answers == ([] if revoke else ["Reviewed"])


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["retry", "fallback"])
@pytest.mark.parametrize("change", ["unchanged", "revoke", "correct"])
async def test_agent_memory_revision_at_provider_send(tmp_path, route, change):
    engine, sessions = await _database(tmp_path / "agent-retry.sqlite")
    try:
        async with sessions() as db:
            db.add(User(id=OWNER, email="memory-retry@qa.invalid", password_hash="disabled", status="active"))
            await db.commit()
        await _seed_lineage(sessions)
        record = await _service(sessions, lambda: "qa-retry").promote(
            source_ref=_source_ref(), owner_user_id=OWNER)
        marker = "QA_REVISION_PINNED_MEMORY"
        async with sessions() as db:
            await update_session_memory(db, owner_user_id=OWNER, session_id=SESSION_ID,
                memory_id=record.memory_id, expected_revision=0, action="correct", content=marker)

        def factory():
            return _Uow(sessions)

        ctx = _context("qa-memory-retry")
        ctx.identity = Identity(user_id=OWNER, auth_type="jwt")
        ctx.session_id = SESSION_ID
        ctx.request_id = ctx.chat_turn_id = "qa-memory-turn"
        ctx.input["_server_memory_binding"] = AgentMemoryBinding(
            owner_user_id=OWNER, session_id=SESSION_ID, execution_id=ctx.execution_id,
            turn_id=ctx.chat_turn_id, refs=[{"memory_id": record.memory_id, "expected_revision": 1}],
        ).model_dump(mode="json")
        sends, denials = [], []

        async def observe(name, body):
            sends.append((name, marker in body["messages"][-1]["content"], body["tools"]))
            if len(sends) == 1:
                if change != "unchanged":
                    async with sessions() as db:
                        await update_session_memory(db, owner_user_id=OWNER, session_id=SESSION_ID,
                            memory_id=record.memory_id, expected_revision=1, action=change,
                            content="QA_NEW_REVISION" if change == "correct" else None)
                raise httpx.ConnectError("Synthetic interruption after first send")

        class ObservedAdapter(ProviderInferenceAdapter):
            async def complete(self, request):
                try:
                    return await super().complete(request)
                except ProviderRecoveryAuthorityLostError as exc:
                    denials.append(exc.reason_code)
                    raise

        handler = _provider_handler(route, observe)
        adapter = ObservedAdapter(SimpleNamespace(chat_handler=handler), object())
        agent = leased_runtime(DurableAgentStore(factory), inference=adapter)
        agent.personal_memory_selection = PersonalMemorySelection(factory)
        result = await agent.execute(ctx)
        expected = ["primary"]
        if change == "unchanged":
            expected.append("primary" if route == "retry" else "secondary")
        assert sends == [(name, True, []) for name in expected]
        assert denials == ([] if change == "unchanged" else ["MEMORY_SELECTION_CHANGED"])
        assert result.state is (AgentLoopState.COMPLETED if change == "unchanged" else AgentLoopState.FAILED)
        row = await DurableAgentStore(factory).load_execution(ctx.execution_id)
        assert row.state == result.state.value
        if change != "unchanged":
            assert row.inference_response is None and row.result["retryable"] is False
        for field in (row.request, row.transcript, row.inference_request, row.context_state):
            assert marker not in str(field)
            assert "QA_NEW_REVISION" not in str(field)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["initial", "retry", "fallback"])
@pytest.mark.parametrize("change", ["current", "revoked", "body", "manifest", "missing"])
async def test_owned_task_loaded_skill_revalidated_before_provider_send(tmp_path, graph, route, change):
    """Load a real local Skill, then interrupt the following inference at the Provider boundary."""
    import json

    from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
    from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
    from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceResponse, InferenceToolCall
    from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
    from se.src.runtimes.agent.tool_execution.coordinator import AgentToolExecutionCoordinator
    from se.src.runtimes.capability.builtins import register_builtin_support
    from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
    from se.src.runtimes.capability.policy import CapabilityRoutingPolicy
    from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime
    from se.tests.integration.test_uar01b3_root_runtime import root_context

    service, store, context = await root_context(graph)
    context.agent = context.agent.model_copy(update={"tools": ["skill.load"]})
    marker = "SYNTHETIC_PRIVATE_INSTRUCTION_13"
    source = tmp_path / "skills" / "review"
    source.mkdir(parents=True)
    manifest = {"name": "review", "version": "1.0", "description": "Review a draft.",
                "instruction_file": "instruction.md"}
    manifest_path, body_path = source / "manifest.json", source / "instruction.md"
    manifest_path.write_text(json.dumps(manifest), encoding="utf8")
    body_path.write_text(marker, encoding="utf8")
    agents = AgentRegistry()
    agents.register(context.agent)
    catalog = CapabilityCatalog()
    wire = SqlCapabilityInvocationStore(store.uow_factory)
    capability = CapabilityRuntime(catalog=catalog, routing_policy=CapabilityRoutingPolicy(),
                                   invocation_lifecycle=CapabilityInvocationLifecycle(wire))
    container = SimpleNamespace(agent_registry=agents, capability_runtime=capability)
    register_builtin_support(container, skills_dir=source.parent, agents_dir=tmp_path / "agents")
    loader = container.support_loader
    policy = RegistryAgentToolPolicy(agents, capability.registry, capability.authorization,
                                     capability_catalog=catalog)
    assembler = DefaultAgentContextAssembler(
        DefaultAgentSystemPromptProvider(),
        RegistryAgentCapabilityResolver(agent_registry=agents, capability_registry=capability.registry,
            capability_catalog=catalog, tool_policy=policy),
        RegistryAgentSkillResolver(agent_registry=agents, capability_catalog=catalog,
            authorization=capability.authorization, skill_loader=loader.load_skill),
    )

    async def load_context(session_id, identity):
        return SimpleNamespace(session=SimpleNamespace(messages=[]))

    def update_source():
        assert loader.is_loaded("review")
        if change == "revoked":
            protected = catalog.get_definition("review").model_copy(update={"required_scopes": ["review:private"]})
            catalog.register_definition(protected, allow_update=True)
        elif change == "body":
            body_path.write_text("CHANGED_PRIVATE_INSTRUCTION", encoding="utf8")
        elif change == "manifest":
            manifest_path.write_text(json.dumps({**manifest, "version": "2.0"}), encoding="utf8")
        elif change == "missing":
            body_path.rename(source / "unpublished.md")

    sends, denied = [], []

    async def observe(name, body):
        sends.append((name, marker in str(body["messages"])))
        if route != "initial" and len(sends) == 1:
            update_source()
            raise httpx.ConnectError("Synthetic interruption")

    class Adapter(ProviderInferenceAdapter):
        async def complete(self, request):
            if request.iteration == 1:
                await request.context_pre_attempt_guard()
                assert "skill.load" in {item.name for item in request.tools}
                assert marker not in str(request.messages)
                return InferenceResponse(
                    request_id=request.request_id, execution_id=request.execution_id, iteration=1,
                    message=InferenceMessage(role="assistant", content="", tool_calls=(
                        InferenceToolCall(id="read-skill", name="skill.load", arguments={"skill_id": "review"}),
                    )), provider="fixture", model="fixture",
                )
            if route == "initial":
                update_source()
            try:
                return await super().complete(request)
            except ProviderRecoveryAuthorityLostError as exc:
                denied.append(exc.reason_code)
                raise

    adapter = Adapter(SimpleNamespace(chat_handler=_provider_handler(route, observe)), object())
    agent = runtime(service, store, adapter)
    # This Skill/Provider authority test is not a heartbeat stress test.
    # Keep SQLite single-writer contention out of the behavior under test.
    agent._fresh_lease_interval_seconds = 30.0
    agent._context_builder = ContextBuilderAdapter(SimpleNamespace(load_context=load_context),
        capability, policy, context_assembler=assembler)
    agent._tool_execution = AgentToolExecutionCoordinator(
        CapabilityToolExecutionAdapter(capability, policy, DefaultAgentExecutionPolicy()),
    )
    supervisor = AgentExecutionSupervisor()
    try:
        result = await agent.run_owned_root_task(supervisor, context)
        projection = await store.load_tool_result(context.execution_id, "read-skill")
        assert projection.commit_state == "COMMITTED" and projection.output["instruction"] == marker
        expected = ["primary"] if change == "current" or route != "initial" else []
        if change == "current" and route != "initial":
            expected.append("primary" if route == "retry" else "secondary")
        assert sends == [(name, True) for name in expected]
        assert denied == ([] if change == "current" else ["AGENT_SKILL_CONTEXT_CHANGED"])
        assert result.state is (AgentLoopState.COMPLETED if change == "current" else AgentLoopState.FAILED)
        budget = await service.get_budget(context.task_id)
        assert budget.active_executions == 0 and budget.used_tool_calls == 1
    finally:
        await supervisor.shutdown()
