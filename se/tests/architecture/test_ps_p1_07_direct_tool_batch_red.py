"""DIRECT read-tool batch admission and result projection; synthetic only."""
from types import SimpleNamespace
import pytest
from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.provider.exceptions import ProviderRecoveryAuthorityLostError
from se.src.runtimes.agent.contracts.inference import InferenceMessage,InferenceResponse,InferenceToolCall
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
from se.src.runtimes.capability.contracts.result import CapabilityResult
from se.src.runtimes.chat.direct import DirectChatRuntime, DirectSkillContextChangedError
from se.src.runtimes.chat.contracts import DirectChatPolicy
from se.src.runtimes.workflow.runtime import WorkflowRuntime

class Capabilities:
    def __init__(self,success=True):
        self.calls=[]
        self.success=success
    async def get_available_capabilities(self,*args):
        return [SimpleNamespace(capability_id="qa.read",description="fixture",parameters={})]
    async def get_direct_context_skills(self,*args):
        return []
    async def execute_capability(self,**kwargs):
        self.calls.append(kwargs["capability_id"])
        return CapabilityResult(invocation_id="qa",capability_id="qa.read",success=self.success,
            output={"value":7})

class Inference:
    def __init__(self,batch):
        self.batch=batch
        self.requests=[]
    async def complete(self,request):
        self.requests.append(request)
        calls=self.batch if len(self.requests)==1 else []
        return InferenceResponse(request_id=request.request_id,execution_id=request.execution_id,
            iteration=request.iteration,provider="qa",model="qa",
            message=InferenceMessage(role="assistant",content="" if calls else "done",tool_calls=calls))

def call(id,name="qa.read"):
    return InferenceToolCall(id=id,name=name,arguments={})

async def execute(capabilities,inference,parallel):
    return await DirectChatRuntime(inference=inference,capability_runtime=capabilities,
        policy=DirectChatPolicy(allow_parallel_tools=parallel)).execute(
            messages=[{"role":"user","content":"qa"}],identity=Identity(user_id="qa",auth_type="api_key"),
            session_id="qa",model="qa")

@pytest.mark.asyncio
@pytest.mark.parametrize("parallel",[False,True])
@pytest.mark.parametrize("batch",[[call("a"),call("b","qa.write")],[call("a"),call("a")],[call("a"),call("")]])
async def test_invalid_batch_has_zero_dispatch(parallel,batch):
    cap=Capabilities()
    inf=Inference(batch)
    with pytest.raises((ValueError,PermissionError)):
        await execute(cap,inf,parallel)
    assert cap.calls==[]
    assert len(inf.requests)==1

@pytest.mark.asyncio
async def test_failed_tool_result_is_not_projected_as_success():
    cap=Capabilities(success=False)
    inf=Inference([call("a")])
    await execute(cap,inf,False)
    tool=inf.requests[1].messages[-1]
    assert tool.role=="tool" and tool.tool_call_id=="a"
    assert tool.metadata.get("success") is False
    assert tool.content.get("error_code")
    assert "value" not in tool.content

@pytest.mark.asyncio
async def test_valid_batch_preserves_order_and_success_payload():
    cap=Capabilities()
    inf=Inference([call("a"),call("b")])
    await execute(cap,inf,True)
    tools=[m for m in inf.requests[1].messages if m.role=="tool"]
    assert [m.tool_call_id for m in tools]==["a","b"]
    assert [m.content for m in tools]==[{"value":7},{"value":7}]
    assert cap.calls==["qa.read","qa.read"]


@pytest.mark.asyncio
async def test_repeated_id_across_iterations_never_dispatches_again():
    cap=Capabilities()
    inf=Inference([call("a")])
    original=inf.complete
    async def repeat(request):
        response=await original(request)
        if len(inf.requests)==2:
            return response.model_copy(update={"message":InferenceMessage(role="assistant",
                content="",tool_calls=[call("a")])})
        return response
    inf.complete=repeat
    with pytest.raises(ValueError,match="repeated"):
        await execute(cap,inf,True)
    assert cap.calls==["qa.read"]


@pytest.mark.asyncio
async def test_context_skill_has_a_fresh_provider_attempt_guard():
    skill = CapabilityDefinition(name="fixture-skill", description="Fixture", kind="SKILL",
                                 execution_mode="CONTEXT_ONLY", metadata={"instruction": "fixture note"})
    other = skill.model_copy(update={"name": "unrelated-skill"})
    capabilities = Capabilities()
    visible = [skill]

    async def list_visible(identity):
        assert identity.user_id == "qa"
        return list(visible)

    capabilities.get_direct_context_skills = list_visible
    inference = Inference([])
    await execute(capabilities, inference, False)
    request, = inference.requests
    assert "fixture note" in request.messages[0].content
    guard = request.context_pre_attempt_guard
    assert guard is not None, "A request that includes Skill instructions needs a pre-attempt guard"
    assert "context_pre_attempt_guard" not in request.model_dump()
    await guard()

    visible.append(other)
    await guard()
    visible.remove(skill)
    with pytest.raises(ProviderRecoveryAuthorityLostError) as lost:
        await guard()
    assert lost.value.reason_code == "DIRECT_SKILL_CONTEXT_CHANGED"


@pytest.mark.asyncio
async def test_workflow_reports_skill_context_change_on_the_same_turn():
    events = []

    async def publish(event):
        events.append(event)

    async def execute_direct(**kwargs):
        raise DirectSkillContextChangedError()

    runtime = WorkflowRuntime()
    runtime.event_bus = SimpleNamespace(publish=publish)
    runtime.container = SimpleNamespace(direct_chat_runtime=SimpleNamespace(execute=execute_direct))
    event = BaseEvent(
        event_name="context.event.built", session_id="qa", turn_id="qa-turn",
        payload={"identity": Identity(user_id="qa", auth_type="jwt")},
    )

    await runtime._execute_direct(event, {"model": "qa"})

    failure, = events
    assert (failure.event_name, failure.session_id, failure.turn_id) == ("provider.failed", "qa", "qa-turn")
    assert failure.payload["error_code"] == "DIRECT_SKILL_CONTEXT_CHANGED"
    assert failure.payload["failure_domain"] == "CONTEXT"
    assert failure.payload["status_code"] == 409
    assert failure.payload["retryable"] is False
