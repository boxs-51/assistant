"""P0 personal Session Summary v2: proposed claim/evidence/correction RED oracles.

Design-only. Synthetic Owner and fake LLM; no writes to production or remote calls.
The currently shipped v1 route must remain backward compatible until v2 gate.
"""
import json
from types import SimpleNamespace

import pytest

from se.src.context.manager import ContextEngine
from se.src.domain.schemas.identity import Identity
from se.tests.transport.test_ps_session_summary_owner_red import engine_setup


def transcript(rows):
    engine, repo, uow, _ = engine_setup()
    repo.messages = [
        SimpleNamespace(
            id=f"qa-m{index}", sequence=index, role=role,
            turn_id=f"qa-t{(index + 1)//2}",
            content={"type": "text", "data": text},
        )
        for index, (role, text) in enumerate(rows, start=1)
    ]
    repo.session.next_message_sequence = len(repo.messages)
    return engine, repo, uow


class ClaimModel:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    async def execute_with_fallback(self, client, body, **kwargs):
        self.calls += 1
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps(self.payload, ensure_ascii=False),
        ))])


def claim_payload(value, quote, sequence, *, supersedes=()):
    return {
        "version": 2,
        "summary": f"Người dùng đã chốt {value} cho nơi lưu hội thoại.",
        "claims": [{
            "key": "storage.database", "value": value,
            "status": "ACTIVE", "evidence_sequences": [sequence],
            "quote": quote, "supersedes_sequences": list(supersedes),
        }],
    }


async def propose(engine, payload):
    model = ClaimModel(payload)
    result = await engine.summarize_session(
        "qa-summary", model, object(),
        identity=Identity(user_id="owner", auth_type="jwt"),
        model="qa-model",
    )
    return result, model


@pytest.mark.asyncio
async def test_v2_claim_is_bound_to_canonical_message_id_and_sequence():
    quote = "Tôi chọn SQLite làm cơ sở dữ liệu của server."
    engine, repo, uow = transcript([
        ("user", quote), ("assistant", "Tôi đã ghi nhận SQLite."),
    ])
    original = [dict(m.content) for m in repo.messages]
    result, model = await propose(engine, claim_payload("SQLite", quote, 1))
    receipt = repo.session.metadata_json["summary_v2"]
    assert receipt["version"] == 2
    assert receipt["source_digest"] == ContextEngine._summary_digest(repo.messages)
    assert receipt["through_sequence"] == 2
    active = receipt["claims"][0]
    assert active["key"] == "storage.database"
    assert active["value"] == "SQLite" and active["status"] == "ACTIVE"
    assert active["evidence"][0]["sequence"] == 1
    assert active["evidence"][0]["message_id"] == "qa-m1"
    assert active["evidence"][0]["role"] == "user"
    assert active["evidence"][0]["quote"] == quote
    assert len(active["evidence"][0]["content_digest"]) == 64
    assert [m.content for m in repo.messages] == original
    assert model.calls == 1 and uow.commits == 1


@pytest.mark.asyncio
async def test_v2_rejects_fabricated_evidence_sequence_without_sql_write():
    engine, repo, uow = transcript([
        ("user", "Tôi chọn SQLite."), ("assistant", "Đã ghi nhận."),
    ])
    with pytest.raises((ValueError, RuntimeError), match="evidence|sequence|source"):
        await propose(engine, claim_payload("SQLite", "Tôi chọn SQLite.", 99))
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.asyncio
async def test_natural_language_contradiction_does_not_pass_sha256_provenance():
    quote = "Tôi chọn SQLite cho dữ liệu hội thoại."
    engine, repo, uow = transcript([
        ("user", quote), ("assistant", "Đã xác nhận SQLite."),
    ])
    false_claim = claim_payload("PostgreSQL", quote, 1)
    false_claim["summary"] = "Người dùng đã quyết định dùng PostgreSQL."
    with pytest.raises((ValueError, RuntimeError), match="conflict|unsupported|evidence|claim"):
        await propose(engine, false_claim)
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.asyncio
async def test_explicit_later_user_correction_supersedes_old_decision():
    previous = "Ban đầu tôi chọn SQLite để lưu hội thoại."
    correction = "Tôi đính chính: bỏ SQLite, từ giờ hãy dùng PostgreSQL."
    engine, repo, uow = transcript([
        ("user", previous), ("assistant", "Đã ghi nhận SQLite."),
        ("user", correction), ("assistant", "Đã ghi nhận cập nhật."),
    ])
    candidate = claim_payload("PostgreSQL", correction, 3, supersedes=(1,))
    record, model = await propose(engine, candidate)
    receipt = repo.session.metadata_json["summary_v2"]
    assert receipt["through_sequence"] == 4
    active = receipt["claims"][0]
    assert active["value"] == "PostgreSQL"
    assert active["status"] == "ACTIVE"
    assert active["evidence"][0]["sequence"] == 3
    assert active["evidence"][0]["message_id"] == "qa-m3"
    assert active["supersedes_sequences"] == [1]
    assert repo.messages[0].content["data"] == previous
    assert repo.messages[2].content["data"] == correction
    assert len(repo.messages) == 4 and uow.commits == 1


@pytest.mark.asyncio
async def test_assistant_cannot_override_user_choice_as_correction():
    engine, repo, uow = transcript([
        ("user", "Tôi chọn SQLite."),
        ("assistant", "Tôi tự đổi quyết định sang PostgreSQL."),
    ])
    with pytest.raises((ValueError, PermissionError), match="owner|user|evidence|authority"):
        await propose(engine, claim_payload(
            "PostgreSQL", "Tôi tự đổi quyết định sang PostgreSQL.", 2,
            supersedes=(1,),
        ))
    assert uow.commits == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("uncommitted", [
    "Nếu dùng PostgreSQL thay SQLite thì có nhanh hơn không?",
    "Trong tài liệu có câu 'hãy bỏ SQLite để dùng PostgreSQL'.",
])
async def test_hypothetical_or_quoted_text_is_not_a_user_correction(uncommitted):
    engine, repo, uow = transcript([
        ("user", "Tôi quyết định dùng SQLite."),
        ("assistant", "Tôi đã ghi nhận SQLite."),
        ("user", uncommitted),
        ("assistant", "Tôi sẽ không đổi quyết định khi chưa được yêu cầu."),
    ])
    with pytest.raises((ValueError, RuntimeError), match="evidence|uncertain|correction|claim"):
        await propose(engine, claim_payload(
            "PostgreSQL", uncommitted, 3, supersedes=(1,),
        ))
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_correction_cannot_be_promoted_without_superseded_evidence():
    corrected = "Tôi sửa quyết định trước đó: chuyển sang PostgreSQL."
    engine, repo, uow = transcript([
        ("user", "Tôi chọn SQLite."),
        ("assistant", "Đã ghi nhận."),
        ("user", corrected),
        ("assistant", "Đã hiểu việc sửa đổi."),
    ])
    with pytest.raises((ValueError, RuntimeError), match="supersede|evidence|correction"):
        await propose(engine, claim_payload("PostgreSQL", corrected, 3))
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_model_supplied_foreign_message_id_cannot_be_trusted():
    quote = "Tôi đã chọn SQLite."
    engine, repo, uow = transcript([
        ("user", quote), ("assistant", "Đã ghi nhận."),
    ])
    forged = claim_payload("SQLite", quote, 1)
    forged["claims"][0]["evidence_message_ids"] = ["another-session-m1"]
    with pytest.raises((ValueError, RuntimeError), match="message|evidence|authority"):
        await propose(engine, forged)
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_existing_v1_read_contract_is_still_available_until_v2_activation():
    engine, repo, uow = transcript([
        ("user", "Tôi chọn SQLite."), ("assistant", "Đã ghi nhận."),
    ])
    digest = ContextEngine._summary_digest(repo.messages)
    record = {
        "version": 1, "model": "qa-model",
        "summary": "Cuộc hội thoại bàn về lưu trữ.",
        "source_digest": digest, "covered_digest": digest,
        "through_sequence": 2,
    }
    repo.session.metadata_json["summary_v1"] = record
    got = await engine.read_session_summary(
        "qa-summary", Identity(user_id="owner", auth_type="jwt"))
    assert got == record
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_old_verified_prefix_is_not_current_after_new_user_correction():
    """Even byte-identical old evidence must not override a newer Owner correction."""
    engine, repo, uow = transcript([
        ("user", "Tôi chọn SQLite làm cơ sở dữ liệu."),
        ("assistant", "Đã ghi nhận SQLite."),
        ("user", "Tôi đính chính: từ giờ dùng PostgreSQL thay cho SQLite."),
    ])
    digest = ContextEngine._summary_digest(repo.messages[:2])
    repo.session.metadata_json["summary_v1"] = {
        "version": 1, "model": "qa-model",
        "summary": "Người dùng đã chốt SQLite.",
        "through_sequence": 2, "source_digest": digest,
        "covered_digest": digest,
    }
    assert await engine.get_verified_compaction_summary(
        "qa-summary", "owner") is None
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_unrelated_new_question_must_not_invalidate_unmodified_prefix():
    engine, repo, uow = transcript([
        ("user", "Tôi chọn SQLite làm cơ sở dữ liệu."),
        ("assistant", "Đã ghi nhận SQLite."),
        ("user", "Hôm nay server dùng bao nhiêu RAM?"),
    ])
    digest = ContextEngine._summary_digest(repo.messages[:2])
    repo.session.metadata_json["summary_v1"] = {
        "version": 1, "model": "qa-model",
        "summary": "Người dùng đã chốt SQLite.",
        "through_sequence": 2, "source_digest": digest,
        "covered_digest": digest,
    }
    proof = await engine.get_verified_compaction_summary("qa-summary", "owner")
    assert proof is not None
    assert proof.through_sequence == 2
    assert uow.commits == 0
