"""Offline native streaming boundary regression."""
import json
import httpx
import pytest
from se.src.provider.openai.converters.chats.response import ResponseChats as OpenAI
from se.src.provider.ollama.converters.chat.response import ResponseChats as Ollama
from se.src.provider.exceptions import ResponseValidationError

def oa(text="qa",finish=None,index=0):
    return {"id":"qa","model":"qa","choices":[{"index":index,"delta":{"content":text},"finish_reason":finish}]}

def ol(text="qa",done=False,**kw):
    return {"model":"qa","message":{"role":"assistant","content":text},"done":done,**kw}

def sse(*frames):
    return "".join("data: "+(f if isinstance(f,str) else json.dumps(f))+"\n\n" for f in frames).encode()

def ndjson(*frames):
    return ("\n".join(json.dumps(f) for f in frames)+"\n").encode()

async def collect(adapter,payload):
    return [chunk async for chunk in adapter.adapt_chat_stream(httpx.Response(200,content=payload))]

@pytest.mark.asyncio
@pytest.mark.parametrize("payload",[
    sse(oa()),sse(oa(),"[DONE]"),sse("[DONE]"),
    sse(oa(finish="stop"),oa()),sse(oa(finish="future")),
    sse(oa(finish="stop"),{"error":{"message":"QA_MARKER"}}, "[DONE]"),
    sse(oa(index=0,finish="stop"),oa(index=1),"[DONE]"),
])
async def test_openai_incomplete_stream_rejected(payload):
    with pytest.raises(ResponseValidationError):
        await collect(OpenAI(),payload)

@pytest.mark.asyncio
@pytest.mark.parametrize("payload",[
    ndjson(ol()),ndjson(ol(done="true")),ndjson(ol(done=1)),
    ndjson(ol(done=True),ol()),ndjson(ol(done=True),ol(done=True)),
    ndjson({"error":"QA_MARKER"}),
])
async def test_ollama_invalid_stream_rejected(payload):
    with pytest.raises(ResponseValidationError):
        await collect(Ollama(),payload)

@pytest.mark.asyncio
async def test_ollama_length_preserved():
    packet=ol(done=True,done_reason="length")
    result=await Ollama().adapt_chat(httpx.Response(200,json=packet))
    chunks=await collect(Ollama(),ndjson(packet))
    assert result.choices[0].finish_reason=="length"
    assert chunks[-1].choices[0].finish_reason=="length"

@pytest.mark.asyncio
async def test_valid_streams_and_openai_usage_tail():
    chunks=await collect(OpenAI(),sse(oa(),oa("", "stop"),
        {"id":"qa","model":"qa","choices":[],"usage":{"total_tokens":4}},"[DONE]"))
    assert chunks[-2].choices[0].finish_reason=="stop"
    assert chunks[-1].usage.total_tokens==4
    chunks=await collect(Ollama(),ndjson(ol(),ol("",True)))
    assert chunks[-1].choices[0].finish_reason=="stop"


@pytest.mark.asyncio
async def test_openai_api_yields_before_upstream_body_finishes_and_closes():
    from se.src.provider.openai import OpenAIProvider
    from se.src.infrastructure.config.schemas import ProviderConfig
    delivered=[]
    requests=[]
    class Wire(httpx.AsyncByteStream):
        closed=False
        async def __aiter__(self):
            yield sse(oa())
            assert delivered==["qa"],"response buffered before first yield"
            yield sse(oa("", "stop"),"[DONE]")
        async def aclose(self):self.closed=True
    wire=Wire()
    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,stream=wire)
    provider=OpenAIProvider(ProviderConfig(enabled=True,api_key="synthetic",base_url="https://provider.invalid/v1"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False,follow_redirects=False) as client:
        async for chunk in provider.chat.chat_stream(body={"model":"qa","messages":[{"role":"user","content":"qa"}]},http_client=client,timeout=5):
            if chunk.choices[0].delta.content:delivered.append(chunk.choices[0].delta.content)
    assert delivered==["qa"] and wire.closed
    assert len(requests)==1 and requests[0]["stream"] is True


@pytest.mark.asyncio
async def test_openai_factory_model_component_supports_routing(monkeypatch):
    from se.src.provider.factory import ProviderFactory
    from se.src.infrastructure.config.schemas import ProviderConfig
    from se.src.domain.schemas import ModelInfo,ModelList,ModelCapability
    from se.src.provider.core.capability import ModelCapabilityManager
    monkeypatch.setattr(ModelCapabilityManager,"_load_from_disk_cache",lambda self:None)
    monkeypatch.setattr(ModelCapabilityManager,"_save_to_disk_cache",lambda self:None)
    provider=ProviderFactory.create_provider("openai",ProviderConfig(enabled=True,api_key="synthetic",base_url="https://provider.invalid/v1"))
    paths=[]
    def respond(request):
        paths.append(request.url.path)
        model={"id":"gpt-4o","owned_by":"qa"}
        from datetime import timedelta
        response=httpx.Response(200,json={"data":[model]} if request.url.path.endswith("/models") else model)
        response._elapsed=timedelta(milliseconds=1)
        return response
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False,follow_redirects=False) as client:
        listing=await provider.models.models(http_client=client,timeout=5)
        detail=await provider.models.model(model_id="gpt-4o",http_client=client,timeout=5)
        assert isinstance(listing,ModelList) and isinstance(detail,ModelInfo)
        assert listing.data[0].id==detail.id=="gpt-4o"
        assert await provider.has_capability("gpt-4o",ModelCapability.CHAT_STREAM,client,5)
    assert paths==["/v1/models","/v1/models/gpt-4o","/v1/models/gpt-4o"]
