"""Model-facing projection of committed screenshot transcript; synthetic bytes only."""
from copy import deepcopy
import base64
import hashlib
import pytest
from se.tests.architecture.test_agent_context_builder_integration import make_context,make_adapter
from se.src.runtimes.agent.contracts.context_builder import AgentContextRequest,AgentContextHistoryMode
from se.src.runtimes.agent.contracts.tool import ToolExecutionResult
from se.src.runtimes.agent.runtime import _tool_results_to_messages
from se.src.runtimes.agent.adapters.context import _model_facing_success_output

def fixture():
    raw=b"synthetic-qa"
    return {"ok":True,"tool":"desktop_automation","action":"screenshot",
        "data":{"$f7t_media":{"contract":"F7T_INLINE_BASE64_V1","items":[{
            "ordinal":0,"media_kind":"image","mime_type":"image/png","filename":"desktop-screenshot.png",
            "encoding":"base64","size_bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),
            "data_base64":base64.b64encode(raw).decode()}]}},
        "error":None,"meta":{"version":"2.1.0","truncated":False,"warnings":[]}}

@pytest.mark.asyncio
@pytest.mark.parametrize("malformed",[False,True])
async def test_existing_transcript_projection_never_exposes_binary(malformed):
    context=make_context()
    output=fixture()
    if malformed:output["data"]["$f7t_media"]["items"][0]["sha256"]="0"*64
    original=deepcopy(output)
    result=ToolExecutionResult(execution_id=context.execution_id,iteration=1,invocation_id="i",tool_call_id="c",
        capability_id="desktop.screenshot",success=True,output=output)
    prior=[m.model_dump(mode="json") for m in _tool_results_to_messages([result])]
    snapshot=await make_adapter(context).build(context,AgentContextRequest(
        execution_id=context.execution_id,iteration=2,history_mode=AgentContextHistoryMode.EXPLICIT,
        prior_messages=prior,tool_results=[]))
    tools=[m for m in snapshot.messages if m.role=="tool"]
    assert len(tools)==1
    message=tools[0].model_dump(mode="json")
    assert message["content"]==_model_facing_success_output("desktop.screenshot",output)
    assert "data_base64" not in repr(message)
    assert message["tool_call_id"]=="c"
    assert result.output==original and output==original
    assert prior[0]["content"]==original
