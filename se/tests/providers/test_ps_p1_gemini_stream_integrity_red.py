"""Gemini stream wire integrity; synthetic bytes only."""
import json
import httpx
import pytest
from se.src.provider.gemini.converters.chats.response import ResponseChats
from se.src.provider.exceptions import ResponseValidationError

def packet(text="qa",finish=True):
    candidate={"content":{"parts":[{"text":text}]}}
    if finish:candidate["finishReason"]="STOP"
    return json.dumps({"candidates":[candidate]},ensure_ascii=False).encode("utf8")

class Bytes(httpx.AsyncByteStream):
    def __init__(self,parts):self.parts=parts
    async def __aiter__(self):
        for part in self.parts:yield part

async def collect(parts):
    response=httpx.Response(200,stream=Bytes(parts))
    return [item async for item in ResponseChats().adapt_chat_stream(response)]

@pytest.mark.asyncio
async def test_invalid_utf8_must_not_be_replaced_with_success():
    with pytest.raises(ResponseValidationError):
        await collect([packet().replace(b'"qa"',b'"\xff"')])

@pytest.mark.asyncio
async def test_unrecognized_prefix_must_not_be_discarded():
    with pytest.raises(ResponseValidationError):
        await collect([b'BROKEN-FRAME '+packet()])

@pytest.mark.asyncio
async def test_nonobject_json_array_entry_rejected():
    with pytest.raises(ResponseValidationError):
        await collect([b'[42,'+packet()+b']'])

@pytest.mark.asyncio
async def test_unclosed_array_rejected():
    with pytest.raises(ResponseValidationError):
        await collect([b'['+packet()])

@pytest.mark.asyncio
async def test_missing_array_separator_rejected():
    with pytest.raises(ResponseValidationError):
        await collect([b'['+packet()+packet()+b']'])

@pytest.mark.asyncio
@pytest.mark.parametrize("framing",["array","concatenated","data","payload"])
async def test_supported_framing_and_fragmented_unicode(framing):
    one=packet("Ti\u1ebfng Vi\u1ec7t",False);two=packet("OK")
    payload={"array":b'['+one+b','+two+b']',"concatenated":one+two,
             "data":b'data: '+one+b'\n\ndata: '+two+b'\n\n',
             "payload":b'payload: '+one+b'\npayload: '+two}[framing]
    chunks=await collect([payload[i:i+1] for i in range(len(payload))])
    assert chunks[0].choices[0].delta.content=="Ti\u1ebfng Vi\u1ec7t"
    assert chunks[-1].choices[0].finish_reason=="stop"


@pytest.mark.asyncio
@pytest.mark.parametrize("payload",[
    b"",b"data:",b"pay",b"[",b"[{},]",b"[]{}",b"{}garbage",b"{}data: {}",
    b"[{}]garbage",b"{}\xff",b"data: {} payload:",
])
async def test_invalid_boundary_variants(payload):
    with pytest.raises(ResponseValidationError):
        await collect([payload[i:i+1] for i in range(len(payload))])


@pytest.mark.asyncio
async def test_truncated_generated_media_does_not_ingest_or_fallback():
    import base64
    from se.tests.providers.test_cas_f7_s_streaming_generated_media import (
        _Provider,_Routing,_StreamExecutor,_AssetService,_chunk)
    from se.src.application.assets.generated import GeneratedAssetCanonicalizer
    from se.src.provider.handlers.chat_handler import ChatExecutionHandler
    first,second=_Provider("first"),_Provider("second")
    service=_AssetService()
    payload={"candidates":[{"content":{"parts":[{"inlineData":{
        "mimeType":"image/png","data":base64.b64encode(b"qa-media").decode("ascii")}}]},
        "finishReason":"STOP"}]}
    class Executor(_StreamExecutor):
        async def execute_stream(self,*,provider,**kwargs):
            self.calls.append(provider.name)
            if provider.name=="second":
                yield _chunk(content="must-not-run",finish_reason="stop")
                return
            response=httpx.Response(200,stream=Bytes([b"["+json.dumps(payload).encode()]))
            async for chunk in ResponseChats().adapt_chat_stream(response):
                yield chunk
    executor=Executor({})
    handler=ChatExecutionHandler(
        providers={"first":first,"second":second},
        routing_policy=_Routing([first,second]),executor=executor,
        circuit_breaker_manager=object(),timeout=30,
        generated_asset_canonicalizer=GeneratedAssetCanonicalizer(asset_service=service,max_bytes=4096))
    with pytest.raises(ResponseValidationError):
        async for chunk in handler.stream_with_fallback(object(),{"model":"logical-model"},owner_user_id="qa-owner"):
            assert all(choice.finish_reason is None for choice in chunk.choices)
    assert executor.calls==["first"]
    assert service.calls==[]
