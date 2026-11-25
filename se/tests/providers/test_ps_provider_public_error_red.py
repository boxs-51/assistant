"""Provider failure events and executor diagnostics must not reflect secrets."""
from types import SimpleNamespace
import json
import pytest
import httpx
from se.src.domain.schemas.event import BaseEvent
from se.src.provider.exceptions import (
    ProviderRateLimitError, ProviderStreamIdleTimeoutError, ProviderError,
    NoAvailableProviderError, wrap_provider_exception,
)
from se.src.provider.executor import ProviderExecutor
from se.src.provider.policies.retry import RetryPolicy
from se.src.runtimes.provider.runtime import ProviderRuntime
from se.tests.providers.test_r10_h_exit_matrix import _BreakerManager, _Provider, _handler, _PublishingBus

CANARY = "QA_SYNTHETIC_SECRET_PROVIDER_20261125"


@pytest.mark.asyncio
@pytest.mark.parametrize("surface", ["chat","stream","embeddings","model","file"])
@pytest.mark.parametrize("kind", ["typed","unexpected"])
async def test_public_failure_and_logs_do_not_reflect_exception(surface, kind, capsys):
    error = (ProviderRateLimitError(CANARY, provider_name="gemini",status_code=429,
                                  raw_response={"secret":CANARY})
             if kind == "typed" else RuntimeError(CANARY))
    async def fail(*args, **kwargs):
        raise error
    async def stream(*args, **kwargs):
        raise error
        yield
    runtime = ProviderRuntime(circuit_breaker_manager=object())
    runtime.event_bus = _PublishingBus()
    runtime._http_client = object()
    runtime.chat_handler = SimpleNamespace(execute_with_fallback=fail, stream_with_fallback=stream)
    runtime.embedding_handler = runtime.model_handler = runtime.file_handler = SimpleNamespace(execute=fail)
    method = {"chat":runtime._handle_execute_chat,"stream":runtime._handle_execute_chat,
              "embeddings":runtime._handle_execute_embeddings,"model":runtime._handle_model_operation,
              "file":runtime._handle_file_operation}[surface]
    await method(BaseEvent(event_name="provider.execute",session_id="qa-session",turn_id="qa-turn",
                           payload={"request_body":{"config":{"stream":surface=="stream"}}}))
    assert len(runtime.event_bus.events)==1
    event = runtime.event_bus.events[0]
    assert event.event_name == "provider.failed"
    assert event.payload["status_code"] == 500
    assert CANARY not in json.dumps(event.payload)
    captured=capsys.readouterr()
    assert CANARY not in captured.out+captured.err
    if kind=="typed":
        assert event.payload["error_code"]=="PROVIDER_RATE_LIMITED"
        assert event.payload["retryable"] is True
        assert event.payload["provider"]=="gemini"
    if surface=="stream":
        assert event.payload["_server_stream_aborted"] is True


@pytest.mark.asyncio
async def test_executor_fallback_does_not_log_reflected_upstream_error(capsys):
    request=httpx.Request("POST","https://example.invalid")
    response=httpx.Response(401,request=request,json={"error":{"message":CANARY}})
    err=httpx.HTTPStatusError(CANARY,request=request,response=response)
    provider=_Provider("gemini",[err])
    executor=ProviderExecutor(_BreakerManager(),retry_policy=RetryPolicy(max_retries=0))
    handler=_handler([provider],executor)
    with pytest.raises(NoAvailableProviderError):
        await handler.execute_with_fallback(object(),{"model":"qa"})
    captured=capsys.readouterr()
    assert CANARY not in captured.out+captured.err
    assert provider.attempts==1
