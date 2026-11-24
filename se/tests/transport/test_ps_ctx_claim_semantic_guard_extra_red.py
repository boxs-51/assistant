"""Additional RED-first semantics for Owner database correction and prefix safety.

Data are fully synthetic; no production SQL, external model or deployment.
"""
from types import SimpleNamespace

import pytest

from se.src.context.claim_evidence import owner_database_decision
from se.tests.transport.test_ps_ctx_claim_evidence_v2_red import (
    claim_payload, propose, transcript,
)


def appended(repo, sentence):
    repo.messages.append(SimpleNamespace(
        id="qa-m3", sequence=3, role="user", turn_id="qa-t2",
        content={"type": "text", "data": sentence},
    ))


@pytest.mark.parametrize("text", [
    "Tôi quyết định không dùng SQLite.",
    "Tôi chưa chọn PostgreSQL.",
    "Tôi không chọn SQLite.",
])
def test_negative_owner_decision_never_issues_active_claim(text):
    assert owner_database_decision(text) is None


@pytest.mark.parametrize("text", [
    "'Tôi chọn PostgreSQL' chỉ là ví dụ, không phải quyết định.",
    'Người khác nói "Tôi chọn SQLite".',
    "Trong tài liệu viết: 'Tôi đã chọn PostgreSQL'.",
])
def test_quoted_or_attributed_decision_never_issues_active_claim(text):
    assert owner_database_decision(text) is None


@pytest.mark.asyncio
async def test_direct_negative_revokes_active_sqlite_prefix():
    original = "Tôi chọn SQLite cho hội thoại."
    engine, repo, uow = transcript([
        ("user", original), ("assistant", "Tôi ghi nhận SQLite."),
    ])
    await propose(engine, claim_payload("SQLite", original, 1))
    appended(repo, "Tôi quyết định không dùng SQLite.")
    assert await engine.get_verified_compaction_summary(
        "qa-summary", "owner"
    ) is None


@pytest.mark.asyncio
async def test_same_value_owner_reaffirmation_does_not_revoke_prefix():
    original = "Tôi chọn SQLite cho hội thoại."
    engine, repo, uow = transcript([
        ("user", original), ("assistant", "Tôi ghi nhận SQLite."),
    ])
    await propose(engine, claim_payload("SQLite", original, 1))
    appended(repo, "Tôi đã chọn SQLite.")
    proof = await engine.get_verified_compaction_summary("qa-summary", "owner")
    assert proof is not None
    assert "storage.database: SQLite" in proof.summary

@pytest.mark.asyncio
async def test_colloquial_correction_is_saved_with_original_sql_evidence():
    before = "Tôi chọn SQLite cho dữ liệu hội thoại."
    after = "Tôi đổi ý, chọn PostgreSQL."
    engine, repo, uow = transcript([
        ("user", before), ("assistant", "Đã ghi nhận SQLite."),
        ("user", after), ("assistant", "Đã xác nhận cập nhật."),
    ])
    original = [dict(m.content) for m in repo.messages]
    record, model = await propose(
        engine, claim_payload("PostgreSQL", after, 3, supersedes=(1,)))
    assert record["version"] == 2
    assert record["claims"][0]["value"] == "PostgreSQL"
    assert record["claims"][0]["supersedes_sequences"] == [1]
    assert record["claims"][0]["evidence"][0]["message_id"] == "qa-m3"
    assert [m.content for m in repo.messages] == original
    assert model.calls == 1 and uow.commits == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    "Tôi quyết định không dùng SQLite.",
    "'Tôi chọn SQLite' chỉ là ví dụ, không phải quyết định.",
])
async def test_negative_or_quoted_statement_cannot_be_sql_claim_evidence(text):
    engine, repo, uow = transcript([
        ("user", text), ("assistant", "Đã nhận tin nhắn."),
    ])
    with pytest.raises(ValueError, match="claim|evidence"):
        await propose(engine, claim_payload("SQLite", text, 1))
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.asyncio
async def test_legacy_v1_old_choice_is_invalidated_by_later_new_affirmation():
    from se.src.context.manager import ContextEngine
    old = "Tôi chọn SQLite cho hội thoại."
    engine, repo, uow = transcript([
        ("user", old), ("assistant", "Đã ghi nhận SQLite."),
    ])
    digest = ContextEngine._summary_digest(repo.messages)
    repo.session.metadata_json["summary_v1"] = {
        "version": 1, "model": "qa", "summary": "Người dùng chọn SQLite.",
        "through_sequence": 2, "source_digest": digest, "covered_digest": digest,
    }
    appended(repo, "Tôi đã chọn PostgreSQL.")
    assert await engine.get_verified_compaction_summary("qa-summary", "owner") is None
    assert uow.commits == 0
