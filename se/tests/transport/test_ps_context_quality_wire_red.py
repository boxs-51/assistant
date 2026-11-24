"""RED first: OpenAI wire boundary must never export server-only provenance."""
from copy import deepcopy

from se.src.provider.openai.converters.chats.request import RequestChats


def test_openai_converter_strips_message_metadata_across_roles():
    raw = {"model": "mock", "metadata": {"owner_id": "do-not-export"},
        "messages": [
            {"role": "system", "content": "rules", "metadata": {"trace": "sys"}},
            {"role": "assistant", "content": "summary",
             "metadata": {"source_kind": "SESSION_SUMMARY",
                          "source_digest": "a"*64, "through_sequence": 2}},
            {"role": "user", "content": "latest", "metadata": {"private": True}},
            {"role": "assistant", "content": None,
             "tool_calls": [{"id": "c1", "type": "function",
                 "function": {"name": "lookup", "arguments": {}}}],
             "metadata": {"trace": "tool-request"}},
            {"role": "tool", "tool_call_id": "c1", "content": "ok",
             "metadata": {"trace": "tool-result"}},
        ]}
    original = deepcopy(raw)
    native = RequestChats().adapt_chat_request(raw)
    assert raw == original
    assert "metadata" not in native
    assert all("metadata" not in msg for msg in native["messages"])
    assert native["messages"][1]["content"] == "summary"
    assert native["messages"][-2]["tool_calls"][0]["function"]["name"] == "lookup"
    assert native["messages"][-1]["tool_call_id"] == "c1"


def test_openai_converter_non_summary_messages_remain_unchanged():
    raw = {"model": "mock", "messages": [
        {"role": "system", "content": "policy"},
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "world"},
    ]}
    native = RequestChats().adapt_chat_request(raw)
    assert native["messages"] == raw["messages"]


import pytest
from types import SimpleNamespace
from se.src.provider.openai.api.chats import OpenAIChats


@pytest.mark.parametrize("stream", [False, True])
def test_openai_chat_entrypoint_uses_same_clean_wire_for_stream_and_direct(stream):
    class Mapper:
        def translate(self, model):
            return model
    provider = SimpleNamespace(mapper=Mapper())
    source = {
        "model": "qa", "config": {"stream": stream},
        "metadata": {"private": "owner-only"},
        "messages": [
            {"role": "system", "content": "system", "metadata": {"internal": True}},
            {"role": "assistant", "content": "summary",
             "metadata": {"source_digest": "a"*64}},
            {"role": "user", "content": "latest", "metadata": {"turn": "hidden"}},
        ],
    }
    native = OpenAIChats(provider).prepare_request(source)
    assert native["stream"] == stream
    assert native["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "assistant", "content": "summary"},
        {"role": "user", "content": "latest"},
    ]
    assert "metadata" in source["messages"][1]
    assert "metadata" not in native
