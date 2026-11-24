"""Model-selected Provider context budget; no external provider or network."""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from se.src.domain.schemas.model import ContextLimits
from se.src.provider.handlers.chat_handler import ChatExecutionHandler
from se.src.context.compaction import ContextLimitsUnavailable


@pytest.mark.asyncio
async def test_provider_compact_uses_exact_selected_model_and_pure_projection():
    calls = []
    class Models:
        async def model(self, **kwargs):
            calls.append(kwargs["model_id"])
            return SimpleNamespace(
                id=kwargs["model_id"],
                limits=ContextLimits(context_window=650,
                                     max_output_tokens=128))
    handler = ChatExecutionHandler.__new__(ChatExecutionHandler)
    handler.timeout = 5
    handler.context_compaction_enabled = True
    provider = SimpleNamespace(models=Models())
    body = {
        "model": "test-compact",
        "messages": (
            [{"role": "system", "content": "keep"}] +
            [{"role": "user", "content": "older"*90},
             {"role": "assistant", "content": "response"*70}] * 3 +
            [{"role": "user", "content": "latest"}]
        ),
        "config": {"max_tokens": 90},
    }
    original = deepcopy(body)
    projected = await handler._prepare_model_context(provider, body, object())
    assert calls == ["test-compact"]
    assert projected["messages"][-1] == original["messages"][-1]
    assert len(projected["messages"]) < len(original["messages"])
    assert original == body


@pytest.mark.asyncio
async def test_provider_compact_does_not_trust_mismatched_model_info():
    class Models:
        async def model(self, **kwargs):
            return SimpleNamespace(id="wrong-model",
                limits=ContextLimits(context_window=10000,
                                     max_output_tokens=100))
    handler = ChatExecutionHandler.__new__(ChatExecutionHandler)
    handler.timeout = 5
    handler.context_compaction_enabled = True
    with pytest.raises(ContextLimitsUnavailable):
        await handler._prepare_model_context(
            SimpleNamespace(models=Models()),
            {"model": "expected-model", "messages": []}, object())


@pytest.mark.asyncio
async def test_legacy_provider_context_path_keeps_backward_compatibility():
    handler = ChatExecutionHandler.__new__(ChatExecutionHandler)
    handler.context_compaction_enabled = False
    original = {"model": "legacy", "messages": []}
    assert await handler._prepare_model_context(
        SimpleNamespace(), original, object()) is original
