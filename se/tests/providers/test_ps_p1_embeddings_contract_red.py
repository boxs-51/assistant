"""Text embedding components, offline native HTTP and response integrity."""
import json
from datetime import timedelta
import httpx
import pytest
from se.src.infrastructure.config.schemas import ProviderConfig
from se.src.provider.factory import ProviderFactory
from se.src.provider.exceptions import ResponseValidationError
from se.src.provider.gemini.converters.embeddings.response import ResponseEmbeddings

def create(name):
    # HTTP stays inside MockTransport. Exercise Gemini's production origin check.
    base_url = {
        "openai": "https://provider.invalid/v1",
        "gemini": "https://generativelanguage.googleapis.com",
        "ollama": "https://provider.invalid",
    }[name]
    return ProviderFactory.create_provider(name,ProviderConfig(
        enabled=True,api_key="qa-fake",base_url=base_url))

@pytest.mark.asyncio
@pytest.mark.parametrize("name,model,path,response",[
    ("openai","text-embedding-3-small","/v1/embeddings",
     {"model":"text-embedding-3-small","data":[{"index":1,"embedding":[3,4]},{"index":0,"embedding":[1,2]}],"usage":{"prompt_tokens":2,"total_tokens":2}}),
    ("ollama","nomic-embed-text","/api/embed",{"model":"nomic-embed-text","embeddings":[[1,2],[3,4]],"prompt_eval_count":2}),
    ("gemini","gemini-embedding-001","/v1beta/models/gemini-embedding-001:batchEmbedContents",
     {"embeddings":[{"values":[1,2]},{"values":[3,4]}]}),
])
async def test_native_components_normalize_batch(name,model,path,response):
    requests=[]
    def respond(request):
        requests.append(request)
        r=httpx.Response(200,json=response)
        r._elapsed=timedelta(milliseconds=1)
        return r
    provider=create(name)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False,follow_redirects=False) as client:
        result=await provider.embeddings.embeddings(http_client=client,timeout=5,
            body={"model":model,"input":["a","b"],"metadata":{"private":"qa"}})
    assert result["model"]==model
    assert [d["index"] for d in result["data"]]==[0,1]
    assert [d["embedding"] for d in result["data"]]==[[1,2],[3,4]]
    assert len(requests)==1 and requests[0].url.path==path
    payload=json.loads(requests[0].content)
    assert "metadata" not in payload
    if name!="gemini":assert payload["input"]==["a","b"] and payload["model"]==model

@pytest.mark.asyncio
@pytest.mark.parametrize("payload",[
    {},{"embedding":{"values":[]}},{"embedding":{"values":[True,2]}},
    {"embedding":{"values":["1",2]}},{"embeddings":[{"values":[1]},{"values":[2,3]}]},
    {"embeddings":[None,{"values":[1]}]}, {"error":{"message":"qa"}},
    {"embedding":{"values":[1]},"embeddings":[{"values":[2]}]},
])
async def test_invalid_gemini_vector_envelope_rejected(payload):
    with pytest.raises(ResponseValidationError):
        await ResponseEmbeddings().adapt_embeddings_response(httpx.Response(200,json=payload),"gemini-embedding-001")


@pytest.mark.asyncio
@pytest.mark.parametrize("name",["openai","ollama","gemini"])
@pytest.mark.parametrize("value",[[],[1],["a",None],"",None])
async def test_invalid_input_never_dispatches(name,value):
    provider=create(name)
    def unexpected(request):
        pytest.fail("invalid input reached HTTP")
    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected),trust_env=False) as client:
        with pytest.raises(ValueError):
            await provider.embeddings.embeddings(http_client=client,timeout=5,
                body={"model":"qa","input":value})

@pytest.mark.asyncio
@pytest.mark.parametrize("name,response",[
    ("gemini",{"embeddings":[{"values":[1,2]}]}),
    ("ollama",{"model":"qa","embeddings":[[1,2]]}),
    ("openai",{"model":"qa","data":[{"index":0,"embedding":[1,2]},{"index":0,"embedding":[3,4]}]}),
    ("openai",{"model":"qa","data":[{"index":False,"embedding":[1,2]},{"index":1,"embedding":[3,4]}]}),
    ("ollama",{"model":"qa","embeddings":[[1,2],[3]]}),
    ("gemini",{"embeddings":[{"values":[1]},{"values":[2]}]}),
])
async def test_batch_count_indices_and_requested_width(name,response):
    def respond(request):
        r=httpx.Response(200,json=response)
        r._elapsed=timedelta(milliseconds=1)
        return r
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False) as client:
        with pytest.raises(ResponseValidationError):
            await create(name).embeddings.embeddings(http_client=client,timeout=5,
                body={"model":"qa","input":["a","b"],"dimensions":2})

@pytest.mark.asyncio
async def test_nonfinite_vector_rejected_without_echo():
    with pytest.raises(ResponseValidationError,match="Invalid embedding response"):
        await ResponseEmbeddings().adapt_embeddings_response(
            httpx.Response(200,content=b'{"embedding":{"values":[NaN,1]}}'),"qa")


@pytest.mark.asyncio
async def test_discovery_handler_executor_native_openai(monkeypatch,tmp_path):
    from se.src.infrastructure.config.schemas import ProviderSettings
    from se.src.provider.discovery import ProviderDiscovery
    from se.src.provider.registry import ProviderRegistry
    from se.src.provider.policies.routing_policy import RoutingPolicy
    from se.src.provider.handlers.embedding_handler import EmbeddingExecutionHandler
    from se.src.provider.executor import ProviderExecutor
    from se.src.provider.core.capability import ModelCapabilityManager
    from se.tests.providers.test_ubq5b_provider_timeouts import _BreakerManager
    monkeypatch.setattr(ModelCapabilityManager,"_load_from_disk_cache",lambda self:None)
    monkeypatch.setattr(ModelCapabilityManager,"_save_to_disk_cache",lambda self:None)
    config=ProviderSettings(priority=["openai"],timeout=5,
        routing_rules_path=str(tmp_path/"none.yaml"),configs={"openai":ProviderConfig(
            enabled=True,api_key="qa-fake",base_url="https://provider.invalid/v1")})
    registry=ProviderRegistry()
    ProviderDiscovery(registry,config).run()
    providers=registry.list_all_providers()
    assert list(providers)==["openai"]
    model="text-embedding-3-small"
    calls=[]
    def respond(request):
        calls.append(request.url.path)
        data={"id":model,"owned_by":"qa"} if request.method=="GET" else {
            "model":model,"data":[{"index":0,"embedding":[1,2]}]}
        r=httpx.Response(200,json=data)
        r._elapsed=timedelta(milliseconds=1)
        return r
    manager=_BreakerManager()
    handler=EmbeddingExecutionHandler(providers=providers,routing_policy=RoutingPolicy(providers,config=config),
        executor=ProviderExecutor(manager,max_retries=0),circuit_breaker_manager=manager,timeout=5)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False) as client:
        result=await handler.execute(client,{"model":model,"input":"qa"})
    assert result["data"][0]["embedding"]==[1,2]
    assert calls==["/v1/models/"+model,"/v1/embeddings"]
