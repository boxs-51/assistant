"""Personal P0 context compaction: behavioral RED-first, synthetic model limits."""
from copy import deepcopy
import pytest
from se.src.domain.schemas.model import ContextLimits
from se.src.context.compaction import (
    compact_model_context, ContextWindowExceeded, ContextLimitsUnavailable,
)


def sample_body():
    history = [{"role": "system", "content": "Keep the system instruction"}]
    for n in range(7):
        history.extend([
            {"role": "user", "content": ("old-turn-%s " % n) * 26},
            {"role": "assistant", "content": ("old-answer-%s " % n) * 26},
        ])
    history.append({"role": "user", "content": "latest request must stay"})
    return {"model": "test-model", "messages": history, "tools": [],
            "config": {"max_tokens": 100}, "metadata": {"request_id": "qa"}}


def test_compact_prunes_old_complete_turns_but_never_edits_canonical_input():
    body = sample_body()
    original = deepcopy(body)
    projected = compact_model_context(
        body, ContextLimits(context_window=750, max_input_tokens=560,
                            max_output_tokens=200))
    assert body == original
    assert projected is not body
    assert projected["messages"][0] == body["messages"][0]
    assert projected["messages"][-1] == body["messages"][-1]
    assert len(projected["messages"]) < len(body["messages"])
    assert projected["model"] == body["model"]
    assert projected["config"] == body["config"]


def test_compact_preserves_tool_exchange_and_system_when_removing_older_turns():
    body = sample_body()
    body["messages"].extend([
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "tool-17", "name": "echo", "arguments": {}}]},
        {"role": "tool", "tool_call_id": "tool-17", "content": "done"},
    ])
    projected = compact_model_context(
        body, ContextLimits(context_window=980, max_input_tokens=750,
                            max_output_tokens=200))
    assert projected["messages"][-2:] == body["messages"][-2:]


def test_compact_fails_closed_when_latest_user_or_tools_cannot_fit():
    body = {"messages": [{"role": "user", "content": "x" * 2000}],
            "config": {"max_tokens": 100}}
    with pytest.raises(ContextWindowExceeded):
        compact_model_context(body, ContextLimits(context_window=500,
                              max_output_tokens=100))
    tool_body = {"messages": [{"role": "user", "content": "okay"}],
                 "tools": [{"name": "large", "parameters": {"p": "x" * 2000}}],
                 "config": {"max_tokens": 100}}
    with pytest.raises(ContextWindowExceeded):
        compact_model_context(tool_body, ContextLimits(context_window=500,
                              max_output_tokens=100))


def test_compact_requires_valid_output_reserve_and_known_limits():
    with pytest.raises((ContextWindowExceeded, ContextLimitsUnavailable)):
        compact_model_context({"messages": [{"role": "user", "content": "hi"}]},
                              ContextLimits(context_window=100,
                                            max_output_tokens=150))
    with pytest.raises(ContextLimitsUnavailable):
        compact_model_context({"messages": []}, None)


def test_compact_keeps_all_when_prompt_fits():
    body = {"messages": [{"role": "user", "content": "hi"}],
            "config": {"max_tokens": 30}}
    projected = compact_model_context(
        body, ContextLimits(context_window=2048, max_output_tokens=100))
    assert projected == body
    assert projected is not body
