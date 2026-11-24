"""Gemini public API must distinguish clean EOF from native completion."""
import json
import httpx
import pytest
from se.tests.providers.test_ps_gemini_qa_connection_preflight_red import provider,body
from se.src.provider.exceptions import ResponseValidationError

def candidate(text=None,reason=None):
    item={}
    if text is not None:item["content"]={"parts":[{"text":text}]}
    if reason is not None:item["finishReason"]=reason
    return {"candidates":[item]}

async def collect(frames):
    requests=[]
    def respond(request):
        requests.append(request)
        return httpx.Response(200,content=json.dumps(frames).encode())
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False,follow_redirects=False) as client:
        result=[chunk async for chunk in provider().chat.chat_stream(body=body(),http_client=client,timeout=5)]
    assert len(requests)==1
    return result

@pytest.mark.asyncio
@pytest.mark.parametrize("frames",[
    [],
    [candidate("partial")],
    [{"usageMetadata":{"promptTokenCount":3}}],
    [candidate("complete","STOP"),candidate("late partial")],
])
async def test_clean_eof_without_final_terminal_is_failure(frames):
    with pytest.raises(ResponseValidationError):
        await collect(frames)

@pytest.mark.asyncio
@pytest.mark.parametrize("reason,expected",[("STOP","stop"),("MAX_TOKENS","length"),("SAFETY","content_filter")])
async def test_terminal_and_usage_only_tail_preserved(reason,expected):
    chunks=await collect([candidate("qa"),candidate(reason=reason),
                         {"usageMetadata":{"promptTokenCount":3,"candidatesTokenCount":1}}])
    assert chunks[1].choices[0].finish_reason==expected
    assert chunks[-1].usage.total_tokens==4

@pytest.mark.asyncio
async def test_later_terminal_supersedes_earlier_terminal():
    chunks=await collect([candidate("qa","STOP"),candidate("more"),candidate(reason="STOP")])
    assert chunks[-1].choices[0].finish_reason=="stop"


@pytest.mark.asyncio
async def test_runtime_partial_native_stream_publishes_failure_not_completion():
    from se.src.domain.schemas.event import BaseEvent
    from se.src.provider.executor import ProviderExecutor
    from se.src.provider.handlers.chat_handler import ChatExecutionHandler
    from se.src.runtimes.provider.runtime import ProviderRuntime
    from se.tests.providers.test_r10_g_streaming_hardening import _Provider,_Routing,_PublishingBus
    from se.tests.providers.test_ubq5b_provider_timeouts import _BreakerManager
    first,second=_Provider("gemini"),_Provider("backup")
    first.chat=provider().chat
    manager=_BreakerManager()
    handler=ChatExecutionHandler(providers={"gemini":first,"backup":second},
        routing_policy=_Routing([first,second]),executor=ProviderExecutor(manager,max_retries=0),
        circuit_breaker_manager=manager,timeout=5)
    requests=[]
    def respond(request):
        requests.append(request)
        return httpx.Response(200,json=[candidate("partial")])
    runtime=ProviderRuntime(circuit_breaker_manager=manager)
    runtime.chat_handler=handler
    runtime.event_bus=_PublishingBus()
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False,follow_redirects=False) as client:
        runtime._http_client=client
        await runtime._handle_execute_chat(BaseEvent(event_name="provider.chat.execute",
            session_id="qa-session",turn_id="qa-turn",
            payload={"request_body":{**body(),"config":{"stream":True}}}))
    events=runtime.event_bus.events
    assert [event.event_name for event in events]==["provider.stream.chunk_emitted","provider.failed"]
    assert events[-1].payload["error_code"]=="PROVIDER_RESPONSE_INVALID"
    assert all(event.turn_id=="qa-turn" for event in events)
    assert len(requests)==1
    assert second.probe_calls==0
    assert manager.breaker.failures==1 and manager.breaker.successes==0
