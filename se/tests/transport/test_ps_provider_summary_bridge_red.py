"""RED-first Provider/Session Summary bridge with trusted owner scope."""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from se.src.provider.handlers.chat_handler import ChatExecutionHandler
from se.src.domain.schemas.model import ContextLimits
from se.tests.transport.test_ps_summary_compact_provenance_red import history, summary, limits


def make_handler(proof=None):
    handler = ChatExecutionHandler.__new__(ChatExecutionHandler)
    handler.timeout = 4
    handler.context_compaction_enabled = True
    calls = []
    class Models:
        async def model(self, **kwargs):
            assert kwargs["model_id"] == "mock-chat"
            return SimpleNamespace(id="mock-chat", limits=limits())
    async def resolver(session_id, owner_user_id):
        calls.append((session_id, owner_user_id))
        return proof if proof is not None else summary()
    handler.context_summary_resolver = resolver
    return handler, SimpleNamespace(models=Models()), calls


@pytest.mark.asyncio
async def test_direct_provider_injects_only_owned_sql_verified_summary():
    handler, provider, calls = make_handler()
    before = history()
    original = deepcopy(before)
    output = await handler._prepare_model_context(
        provider, before, object(), owner_user_id="owner-qa")
    assert calls == [("qa-owned", "owner-qa")]
    assert original == before
    receipts = [m for m in output["messages"] if
                m.get("metadata", {}).get("source_kind") == "SESSION_SUMMARY"]
    assert len(receipts) == 1
    assert receipts[0]["metadata"]["source_digest"] == "a" * 64
    assert output["messages"][-1] == before["messages"][-1]


@pytest.mark.asyncio
async def test_no_sql_lookup_when_ample_room_or_no_trusted_owner():
    handler, provider, calls = make_handler()
    body = history()
    await handler._prepare_model_context(provider, body, object())
    assert calls == []
    body["metadata"]["chat_execution_mode"] = "AGENT"
    await handler._prepare_model_context(
        provider, body, object(), owner_user_id="owner-qa")
    assert calls == []
    body["metadata"]["chat_execution_mode"] = "DIRECT"
    huge = SimpleNamespace(models=SimpleNamespace(
        model=lambda **_: None))
    # Normal model limits, but tiny current prompt: no summary retrieval.
    body["messages"] = [{"role": "user", "content": "hello"}]
    res = await handler._prepare_model_context(
        provider, body, object(), owner_user_id="owner-qa")
    assert res["messages"] == body["messages"]
    assert calls == []


@pytest.mark.asyncio
async def test_summary_sql_unavailable_falls_back_to_existing_pruning():
    handler, provider, calls = make_handler()
    async def broken(*args):
        raise RuntimeError("QA database offline")
    handler.context_summary_resolver = broken
    result = await handler._prepare_model_context(
        provider, history(), object(), owner_user_id="owner-qa")
    assert all(m.get("metadata", {}).get("source_kind") != "SESSION_SUMMARY"
               for m in result["messages"])
    assert result["messages"][-1] == history()["messages"][-1]
