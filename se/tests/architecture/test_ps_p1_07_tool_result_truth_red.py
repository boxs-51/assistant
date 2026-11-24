"""Synthetic Agent tool commitment and result identity regressions."""
from types import SimpleNamespace
import pytest
from se.tests.architecture.test_agent_event_publication import (
    Publisher,ContextBuilder,ToolInference,ToolPort,make_context)
from se.src.runtimes.agent.runtime import AgentRuntime,_order_tool_results
from se.src.runtimes.agent.adapters.policy import DefaultAgentExecutionPolicy
from se.src.runtimes.agent.contracts import ToolExecutionRequest,ToolExecutionResult,AgentEventName

def req():
    return ToolExecutionRequest(execution_id="e",iteration=1,invocation_id="i",
        tool_call_id="c",capability_id="qa.read")

@pytest.mark.parametrize("field,value",[("execution_id","other"),("iteration",2),
    ("invocation_id","other"),("capability_id","qa.other")])
def test_batch_rejects_mismatched_result_identity(field,value):
    request=req()
    result=ToolExecutionResult(**request.model_dump(exclude={"arguments","connection_id","metadata"}),
        success=True).model_copy(update={field:value})
    with pytest.raises(ValueError):
        _order_tool_results([request],[result])

def test_valid_result_order():
    request=req()
    result=ToolExecutionResult(**request.model_dump(exclude={"arguments","connection_id","metadata"}),success=True)
    assert _order_tool_results([request],[result])==[result]

class Store:
    def __init__(self,mode):
        self.mode=mode
        self.saved=None
    async def load_iteration(self,*a,**k):return None
    async def save_iteration(self,values):return values
    async def update_checkpoint(self,*a):pass
    async def save_tool_call(self,values):return values
    async def save_tool_result(self,values):
        self.saved=values
        return values
    async def load_committed_tool_result(self,execution_id,tool_call_id):
        if self.mode=="pending":return None
        values=dict(self.saved)
        values.update(commit_state="COMMITTED",success=self.mode=="success",
            output={"value":9} if self.mode=="success" else None,
            error_code=None if self.mode=="success" else "CAPABILITY_EXECUTION_FAILED",
            error_message=None if self.mode=="success" else "Synthetic committed failure")
        return SimpleNamespace(**values)

@pytest.mark.asyncio
@pytest.mark.parametrize("mode",["failure","pending","success"])
async def test_activity_uses_committed_outcome(mode):
    context=make_context()
    context.limits.max_iterations=2
    publisher=Publisher()
    inference=ToolInference()
    store=Store(mode)
    runtime=AgentRuntime(context_builder=ContextBuilder(),inference=inference,
        tool_execution=ToolPort(),execution_policy=DefaultAgentExecutionPolicy(),
        event_publisher=publisher,durable_store=store)
    await runtime.execute(context)
    assert store.saved is not None
    events=[e for e in publisher.events if e.event_name in (
        AgentEventName.TOOL_COMPLETED,AgentEventName.TOOL_FAILED)]
    if mode=="pending":
        assert not any(e.event_name==AgentEventName.TOOL_COMPLETED for e in events)
        assert inference.calls==1
    else:
        assert len(events)==1
        assert events[0].event_name==(AgentEventName.TOOL_COMPLETED if mode=="success" else AgentEventName.TOOL_FAILED)
        assert events[0].payload["error_code"]==(None if mode=="success" else "CAPABILITY_EXECUTION_FAILED")
        assert inference.calls==2
