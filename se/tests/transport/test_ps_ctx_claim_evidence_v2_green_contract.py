"""Additional V2 anti-forgery, replay and compaction acceptance (synthetic SQL)."""
import pytest
from se.src.context.manager import ContextEngine
from se.src.domain.schemas.identity import Identity
from se.src.domain.schemas.model import ContextLimits
from se.src.context.compaction import compact_model_context
from se.tests.transport.test_ps_ctx_claim_evidence_v2_red import (
    transcript, claim_payload, propose, ClaimModel,
)


@pytest.mark.asyncio
async def test_v2_quote_must_assert_the_claim_it_evidences():
    original = "Tôi chọn SQLite. Nội dung hội thoại dùng để kiểm toán."
    engine, repo, uow = transcript([
        ("user", original), ("assistant", "Đã ghi nhận SQLite."),
    ])
    candidate = claim_payload(
        "SQLite", "Nội dung hội thoại dùng để kiểm toán.", 1)
    with pytest.raises(ValueError, match="evidence|claim|quote"):
        await propose(engine, candidate)
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_v2_owner_read_and_replay_use_only_canonical_receipt():
    quote = "Tôi chọn SQLite làm nơi lưu hội thoại."
    engine, repo, uow = transcript([
        ("user", quote), ("assistant", "Tôi ghi nhận SQLite."),
    ])
    candidate = claim_payload("SQLite", quote, 1)
    model = ClaimModel(candidate)
    owner = Identity(user_id="owner", auth_type="jwt")
    first = await engine.summarize_session(
        "qa-summary", model, object(), identity=owner, model="qa-model")
    second = await engine.summarize_session(
        "qa-summary", model, object(), identity=owner, model="qa-model")
    assert second == first and model.calls == 1 and uow.commits == 1
    assert await engine.read_session_summary("qa-summary", owner) == first
    assert await engine.get_verified_compaction_summary("qa-summary", "foreign") is None
    repo.messages.append(type(repo.messages[0])(
        id="qa-m3", sequence=3, role="user", turn_id="qa-t2",
        content={"type": "text", "data": "Một câu hỏi khác về RAM."}))
    proof = await engine.get_verified_compaction_summary("qa-summary", "owner")
    assert proof is not None and proof.through_sequence == 2
    assert "SQLite" in proof.summary
    assert "Người dùng đã chốt" not in proof.summary  # render sourced claims only


@pytest.mark.asyncio
async def test_v2_tampered_stored_claim_evidence_fails_closed():
    quote = "Tôi chọn SQLite."
    engine, repo, uow = transcript([
        ("user", quote), ("assistant", "Đã ghi nhận."),
    ])
    record, _ = await propose(engine, claim_payload("SQLite", quote, 1))
    repo.session.metadata_json["summary_v2"]["claims"][0][
        "evidence"][0]["message_id"] = "foreign-session-m1"
    assert await engine.get_verified_compaction_summary(
        "qa-summary", "owner") is None
    assert await engine.read_session_summary(
        "qa-summary", Identity(user_id="owner", auth_type="jwt")
    ) == {"status": "UNVERIFIED"}


@pytest.mark.asyncio
async def test_v2_correction_after_watermark_rejects_old_active_claim():
    quote = "Tôi chọn SQLite."
    engine, repo, uow = transcript([
        ("user", quote), ("assistant", "Đã ghi nhận SQLite."),
    ])
    await propose(engine, claim_payload("SQLite", quote, 1))
    repo.messages.append(type(repo.messages[0])(
        id="qa-m3", sequence=3, role="user", turn_id="qa-t2",
        content={"type": "text", "data":
                 "Tôi đính chính: từ giờ hãy dùng PostgreSQL thay cho SQLite."}))
    assert await engine.get_verified_compaction_summary(
        "qa-summary", "owner") is None


@pytest.mark.asyncio
async def test_verified_v2_compaction_retains_current_user_without_using_raw_prose():
    quote = "Tôi chọn SQLite " + "đối với lưu trữ " * 45
    engine, repo, uow = transcript([
        ("user", quote), ("assistant", "Đã ghi nhận SQLite " + "nội dung " * 30),
    ])
    await propose(engine, claim_payload("SQLite", quote, 1))
    repo.messages.append(type(repo.messages[0])(
        id="qa-m3", sequence=3, role="user", turn_id="qa-t2",
        content={"type": "text", "data": "Câu hỏi mới nhất là gì?"}))
    receipt = await engine.get_verified_compaction_summary(
        "qa-summary", "owner")
    assert receipt is not None
    body = {"model": "mock-chat", "config": {"max_tokens": 90},
            "messages": [{"role": "system", "content": "Owner policy"},
                         {"role": "user", "content": quote},
                         {"role": "assistant", "content":
                          "Đã ghi nhận SQLite " + "nội dung " * 30},
                         {"role": "user", "content": "Câu hỏi mới nhất là gì?"}]}
    result = compact_model_context(
        body, ContextLimits(context_window=1200, max_output_tokens=150),
        verified_summary=receipt, owner_user_id="owner", session_id="qa-summary")
    summaries = [msg for msg in result["messages"]
                 if msg.get("metadata", {}).get("source_kind") == "SESSION_SUMMARY"]
    assert len(summaries) == 1
    assert summaries[0]["role"] == "assistant"
    assert "storage.database: SQLite" in summaries[0]["content"]
    assert "Người dùng đã chốt" not in summaries[0]["content"]
    assert result["messages"][0] == body["messages"][0]
    assert result["messages"][-1] == body["messages"][-1]
