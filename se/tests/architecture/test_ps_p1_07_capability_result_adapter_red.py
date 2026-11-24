"""Capability successful-return contract at fresh and continuation seams."""
from types import SimpleNamespace
import pytest
from se.tests.architecture.test_phase5_adapters import make_context
from se.src.runtimes.agent.adapters.tool import CapabilityToolExecutionAdapter
from se.src.runtimes.agent.adapters.policy import DefaultAgentExecutionPolicy
from se.src.runtimes.agent.contracts.policy import PolicyDecision
from se.src.runtimes.agent.contracts.tool import ToolExecutionRequest
from se.src.runtimes.agent.contracts.resume import ResumeInvocationActionKind
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
from se.src.runtimes.capability.contracts.result import CapabilityResult
from se.src.runtimes.capability.contracts.error import CapabilityError

@pytest.mark.asyncio
@pytest.mark.parametrize("resume",[False,True])
@pytest.mark.parametrize("variant",["foreign_invocation","foreign_capability","false_success","valid","typed_error"])
async def test_capability_return_contract(resume,variant):
    context=make_context(tools=["qa.read"])
    context.iteration=1
    if resume:context.connection_id="qa-connection"
    request=ToolExecutionRequest(execution_id=context.execution_id,iteration=1,
        invocation_id="qa-i",tool_call_id="qa-c",capability_id="qa.read",connection_id=context.connection_id)
    result=CapabilityResult(invocation_id="other" if variant=="foreign_invocation" else "qa-i",
        capability_id="other" if variant=="foreign_capability" else "qa.read",
        success=variant!="false_success",output={"value":7},metadata={"attempt":1})
    calls=[]
    async def invoke(*args,**kwargs):
        calls.append((args,kwargs))
        if variant=="typed_error":
            raise CapabilityError(code="CAPABILITY_EXECUTION_FAILED",message="fixture failure",
                category="EXECUTION",retryable=False,safe_for_client=True,
                invocation_id="qa-i",capability_id="qa.read")
        return result
    definition=CapabilityDefinition(id="qa.read",name="qa.read",description="qa",
        input_schema={"type":"object"})
    runtime=SimpleNamespace(registry=SimpleNamespace(get=lambda _:SimpleNamespace(definition=definition,executable=True)),
        execute_capability=invoke,continue_invocation=invoke)
    adapter=CapabilityToolExecutionAdapter(runtime,
        SimpleNamespace(is_visible=lambda **k:True,authorize=lambda **k:PolicyDecision.ALLOW),
        DefaultAgentExecutionPolicy())
    action=SimpleNamespace(action=ResumeInvocationActionKind.REPLAY_SAFE,invocation_id="qa-i",
        tool_call_id="qa-c",capability_id="qa.read",expected_invocation_revision=1,request_fingerprint="a"*64)
    async def execute():
        if resume:return await adapter.continue_invocation(context,action)
        return await adapter.execute(context,request)
    if variant in {"foreign_invocation","foreign_capability","false_success"}:
        with pytest.raises(ValueError,match="Capability result"):
            await execute()
    else:
        actual=await execute()
        assert actual.invocation_id=="qa-i" and actual.capability_id=="qa.read"
        assert actual.tool_call_id=="qa-c"
        assert actual.success is (variant=="valid")
        if variant=="valid":assert actual.output=={"value":7}
        else:assert actual.error_code=="CAPABILITY_EXECUTION_FAILED" and actual.output is None
    assert len(calls)==1
