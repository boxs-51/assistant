"""P0 summary→compact provenance: RED-first, no production secrets."""
from copy import deepcopy
from dataclasses import replace
from se.src.domain.schemas.model import ContextLimits
from se.src.context.compaction import (
    VerifiedSessionSummary, compact_model_context,
)


def history():
    return {
        "model": "mock-chat",
        "config": {"max_tokens": 100},
        "metadata": {"chat_execution_mode": "DIRECT", "session_id": "qa-owned"},
        "messages": [
            {"role": "system", "content": "Original safety instructions"},
            {"role": "user", "content": "Long old request " * 34},
            {"role": "assistant", "content": "Long old answer " * 34},
            {"role": "user", "content": "Recent question " * 22},
            {"role": "assistant", "content": "Recent answer " * 22},
            {"role": "user", "content": "What is the next concrete action?"},
        ],
        "tools": [],
    }


def summary():
    return VerifiedSessionSummary(
        session_id="qa-owned", owner_user_id="owner-qa",
        source_digest="a" * 64, through_sequence=2,
        summary="Old discussion established SQLite and owner-only policy.",
        covered_messages=(
            ("user", "Long old request " * 34),
            ("assistant", "Long old answer " * 34),
        ),
    )


def limits():
    return ContextLimits(context_window=1250, max_output_tokens=200)


def test_verified_summary_is_injected_as_data_with_traceable_source():
    body = history()
    untouched = deepcopy(body)
    projected = compact_model_context(
        body, limits(), verified_summary=summary(), owner_user_id="owner-qa",
        session_id="qa-owned",
    )
    assert body == untouched
    assert projected["messages"][0] == body["messages"][0]
    assert projected["messages"][-1] == body["messages"][-1]
    assert all("Long old request" not in str(m) for m in projected["messages"])
    injected = [m for m in projected["messages"]
                if m.get("metadata", {}).get("source_kind") == "SESSION_SUMMARY"]
    assert len(injected) == 1
    assert injected[0]["role"] == "assistant"  # never elevated to system
    assert "SQLite and owner-only" in injected[0]["content"]
    assert injected[0]["metadata"]["source_digest"] == "a" * 64
    assert injected[0]["metadata"]["through_sequence"] == 2
    assert "session_id" not in injected[0]["metadata"]
    assert projected["config"] == untouched["config"]


def test_forged_owner_session_and_transcript_never_inject():
    for forged in (
        replace(summary(), session_id="someone-else"),
        replace(summary(), owner_user_id="foreign"),
        replace(summary(), source_digest="not-a-digest"),
        replace(summary(), covered_messages=(("user", "wrong"),)),
        replace(summary(), covered_messages=(("user", "Long old request " * 34),)),
    ):
        body = history()
        projected = compact_model_context(
            body, limits(), verified_summary=forged,
            owner_user_id="owner-qa", session_id="qa-owned")
        assert all(
            m.get("metadata", {}).get("source_kind") != "SESSION_SUMMARY"
            for m in projected["messages"]
        )
    assert history()["messages"][1]["content"].startswith("Long old request")


def test_cannot_summarize_active_tool_exchange_or_latest_user():
    body = history()
    body["messages"][2]["tool_calls"] = [
        {"id": "call-1", "type": "function",
         "function": {"name": "audit", "arguments": "{}"}}
    ]
    projected = compact_model_context(
        body, limits(), verified_summary=summary(),
        owner_user_id="owner-qa", session_id="qa-owned")
    assert all(
        m.get("metadata", {}).get("source_kind") != "SESSION_SUMMARY"
        for m in projected["messages"]
    )

    current = replace(summary(), through_sequence=3,
        covered_messages=summary().covered_messages
        + (("user", "Recent question " * 22),))
    projected = compact_model_context(
        history(), limits(), verified_summary=current,
        owner_user_id="owner-qa", session_id="qa-owned")
    assert all(
        m.get("metadata", {}).get("source_kind") != "SESSION_SUMMARY"
        for m in projected["messages"])


def test_ample_context_does_not_inject_or_call_summarizer():
    body = history()
    projected = compact_model_context(
        body, ContextLimits(context_window=32000, max_output_tokens=1000),
        verified_summary=summary(), owner_user_id="owner-qa",
        session_id="qa-owned")
    assert projected == body

def test_summary_too_large_for_remaining_window_falls_back_to_plain_pruning():
    body = history()
    bulky = replace(summary(), summary="S" * 1200)
    projected = compact_model_context(
        body, limits(), verified_summary=bulky,
        owner_user_id="owner-qa", session_id="qa-owned")
    assert all(
        m.get("metadata", {}).get("source_kind") != "SESSION_SUMMARY"
        for m in projected["messages"]
    )
    assert projected["messages"][-1] == body["messages"][-1]


def test_invalid_message_shape_is_rejected_not_interpreted_as_source():
    import pytest
    from se.src.context.compaction import ContextWindowExceeded
    body = history()
    body["messages"][3] = None
    with pytest.raises(ContextWindowExceeded):
        compact_model_context(
            body, limits(), verified_summary=summary(),
            owner_user_id="owner-qa", session_id="qa-owned")
