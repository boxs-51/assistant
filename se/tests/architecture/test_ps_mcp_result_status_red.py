"""PS-04 MCP protocol error must not become successful Tool output."""
from types import SimpleNamespace
import pytest
from mcp.types import CallToolResult, TextContent
from cl.src.mcp_client.mcp_adapter import MCPClientAdapter
from se.src.runtimes.capability.drivers.mcp_driver import McpCapabilityDriver
from se.src.runtimes.capability.contracts.definition import CapabilityDefinition
from se.src.runtimes.capability.contracts.error import CapabilityError
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.tests.architecture.test_phase3 import make_identity

MARKER="synthetic-private-mcp-error"


@pytest.mark.asyncio
@pytest.mark.parametrize("failed",[False,True])
async def test_client_mcp_result_status(failed,monkeypatch):
    adapter=MCPClientAdapter("qa",{},manager=object())
    monkeypatch.setattr(adapter,"_assert_owner_loop",lambda:None)
    async def call(*args,**kwargs):
        return CallToolResult(content=[TextContent(type="text",text=MARKER if failed else "ok")],isError=failed)
    adapter.client=SimpleNamespace(call_tool=call)
    if failed:
        with pytest.raises(RuntimeError,match="MCP tool reported failure") as err:
            await adapter.call_tool("qa",{})
        assert MARKER not in str(err.value)
    else:
        assert await adapter.call_tool("qa",{})=="ok"
    assert not adapter._inflight


@pytest.mark.asyncio
@pytest.mark.parametrize("failed",[False,True])
async def test_server_mcp_result_status(failed):
    async def call(*args,**kwargs):
        return CallToolResult(content=[TextContent(type="text",text=MARKER if failed else "ok")],isError=failed)
    manager=SimpleNamespace(get_raw_session=lambda _:SimpleNamespace(call_tool=call))
    definition=CapabilityDefinition(id="qa.mcp",name="qa.mcp",description="QA",
        source="MCP",execution_kind="MCP",metadata={"mcp_server":"qa","mcp_tool_name":"qa"})
    runtime=CapabilityRuntime()
    runtime.register_capability(McpCapabilityDriver(definition,manager))
    if failed:
        with pytest.raises(CapabilityError) as err:
            await runtime.execute_capability("qa.mcp",{},make_identity(),invocation_id="qa-fail")
        assert err.value.code=="MCP_TOOL_FAILED" and not err.value.retryable
        assert MARKER not in str(err.value.model_dump())
        invocation=await runtime.invocation_lifecycle.store.get("qa-fail")
        assert invocation.state.value=="FAILED" and invocation.output is None
        attempts=await runtime.invocation_lifecycle.store.list_attempts("qa-fail")
        assert len(attempts)==1 and attempts[0].state.value=="FAILED"
        assert MARKER not in str(invocation.error)
    else:
        result=await runtime.execute_capability("qa.mcp",{},make_identity())
        assert result.success and result.output=="ok"
