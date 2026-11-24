"""Offline synthetic multi-turn acceptance for Personal Claim Evidence v2.

This proves source/receipt/prompt behavior, NOT a local LLM's answer quality.
"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from se.src.context.claim_evidence import owner_database_decision
from se.src.context.compaction import compact_model_context
from se.src.context.manager import ContextEngine
from se.src.domain.schemas.model import ContextLimits
from se.tests.transport.test_ps_ctx_claim_evidence_v2_red import (
    transcript, claim_payload, propose,
)


@pytest.mark.parametrize("utterance,value,is_correction", [
    ("Tôi chọn SQLite cho dữ liệu.", "SQLite", False),
    ("Tôi quyết định dùng PostgreSQL.", "PostgreSQL", False),
    ("Tôi đã chọn SQLite.", "SQLite", False),
    ("Tôi đính chính: từ giờ dùng PostgreSQL thay cho SQLite.",
     "PostgreSQL", True),
    ("Tôi sửa quyết định trước đó: chuyển sang PostgreSQL.",
     "PostgreSQL", True),
])
def test_audited_user_decision_phrasings(utterance,value,is_correction):
    assert owner_database_decision(utterance) == (value,is_correction)


@pytest.mark.parametrize("utterance", [
    "Nếu dùng PostgreSQL thay SQLite thì sẽ thế nào?",
    "Trong tài liệu có câu 'Tôi chọn PostgreSQL'.",
    "Giả sử tôi chọn PostgreSQL thì có tốn RAM không?",
    "Hôm nay server có còn phản hồi không?",
])
def test_hypotheticals_quotation_and_unrelated_question_are_not_claims(utterance):
    assert owner_database_decision(utterance) is None


@pytest.mark.asyncio
async def test_three_turn_correction_and_verified_compact_keep_latest_choice():
    first = "Ban đầu tôi chọn SQLite để lưu hội thoại. " + ("Câu hỏi cũ. " * 32)
    correction = "Tôi đính chính: bỏ SQLite, từ giờ hãy dùng PostgreSQL."
    acknowledged = "Tôi đã ghi nhận thay đổi."
    engine, repo, uow = transcript([
        ("user", first), ("assistant", "Đã ghi nhận SQLite."),
        ("user", correction), ("assistant", acknowledged),
    ])
    canonical = deepcopy([m.content for m in repo.messages])
    receipt, model = await propose(
        engine, claim_payload("PostgreSQL", correction, 3, supersedes=(1,)))
    assert receipt["claims"][0]["supersedes_sequences"] == [1]
    assert receipt["claims"][0]["evidence"][0]["sequence"] == 3
    latest = "Hãy cho biết database hiện tại trong một từ."
    repo.messages.append(SimpleNamespace(
        id="qa-m5", sequence=5, role="user", turn_id="qa-t3",
        content={"type": "text", "data": latest}))
    proof = await engine.get_verified_compaction_summary("qa-summary", "owner")
    assert proof is not None
    assert "PostgreSQL" in proof.summary and "storage.database:" in proof.summary
    body = {"model": "qa-local", "config": {"max_tokens": 100},
            "messages": [{"role":"system","content":"Trả lời chỉ theo dữ liệu nguồn."},
                         {"role":"user","content":first},
                         {"role":"assistant","content":"Đã ghi nhận SQLite."},
                         {"role":"user","content":correction},
                         {"role":"assistant","content":acknowledged},
                         {"role":"user","content":latest}]}
    result = compact_model_context(
        body, ContextLimits(context_window=1250,max_output_tokens=200),
        verified_summary=proof, owner_user_id="owner",session_id="qa-summary")
    marked = [m for m in result["messages"]
              if m.get("metadata",{}).get("source_kind")=="SESSION_SUMMARY"]
    assert len(marked)==1
    assert "PostgreSQL" in marked[0]["content"]
    assert "SQLite" not in marked[0]["content"]
    assert result["messages"][0]==body["messages"][0]
    assert result["messages"][-1]==body["messages"][-1]
    assert [m.content for m in repo.messages[:4]]==canonical
    assert uow.commits==1


@pytest.mark.asyncio
async def test_hypothetical_question_does_not_revoke_previous_sql_evidence():
    old = "Tôi chọn SQLite cho dữ liệu hội thoại."
    engine,repo,uow = transcript([
        ("user",old),("assistant","Tôi ghi nhận SQLite."),
    ])
    await propose(engine,claim_payload("SQLite",old,1))
    repo.messages.append(SimpleNamespace(
        id="qa-m3",sequence=3,role="user",turn_id="qa-t2",
        content={"type":"text","data":
                 "Nếu dùng PostgreSQL thay SQLite thì có nhanh hơn không?"}))
    proof=await engine.get_verified_compaction_summary("qa-summary","owner")
    assert proof is not None
    assert "storage.database: SQLite" in proof.summary
    assert uow.commits==1


@pytest.mark.asyncio
async def test_model_fabricated_cross_value_has_zero_persistence():
    old="Tôi chọn SQLite cho dữ liệu hội thoại."
    engine,repo,uow=transcript([
        ("user",old),("assistant","Đã ghi nhận.")
    ])
    candidate=claim_payload("PostgreSQL",old,1)
    candidate["summary"]="Người dùng chọn PostgreSQL."
    with pytest.raises(ValueError,match="claim|conflict|evidence"):
        await propose(engine,candidate)
    assert uow.commits==0
    assert repo.session.metadata_json=={"keep":True}


@pytest.mark.asyncio
async def test_canonical_edit_revokes_old_verified_receipt():
    old="Tôi chọn SQLite cho dữ liệu."
    engine,repo,uow=transcript([
        ("user",old),("assistant","Đã ghi nhận.")
    ])
    await propose(engine,claim_payload("SQLite",old,1))
    assert await engine.get_verified_compaction_summary("qa-summary","owner")
    repo.messages[0].content={"type":"text","data":"Tôi quyết định dùng PostgreSQL."}
    assert await engine.get_verified_compaction_summary("qa-summary","owner") is None
    assert uow.commits==1


@pytest.mark.asyncio
async def test_append_explicit_correction_invalidates_old_receipt_and_foreign_owner():
    old="Tôi chọn SQLite cho hội thoại."
    engine,repo,uow=transcript([
        ("user",old),("assistant","Đã ghi nhận SQLite.")
    ])
    await propose(engine,claim_payload("SQLite",old,1))
    assert await engine.get_verified_compaction_summary("qa-summary","foreign") is None
    repo.messages.append(SimpleNamespace(
        id="qa-m3",sequence=3,role="user",turn_id="qa-t2",
        content={"type":"text","data":
                 "Tôi đính chính: từ giờ hãy dùng PostgreSQL thay cho SQLite."}))
    assert await engine.get_verified_compaction_summary("qa-summary","owner") is None


def test_ollama_converter_does_not_leak_source_receipt_metadata():
    from se.src.provider.ollama.converters.chat.request import RequestChats
    body={"model":"synthetic-local","config":{"temperature":0.0},
          "messages":[
              {"role":"system","content":"Rules"},
              {"role":"assistant","content":
                  "Confirmed Owner decisions: storage.database: SQLite",
               "metadata":{"source_kind":"SESSION_SUMMARY",
                           "source_digest":"a"*64,"through_sequence":2}},
              {"role":"user","content":"Which database?"}]}
    copied=deepcopy(body)
    native=RequestChats().adapt_chat_request(body,stream=False)
    assert body==copied
    assert "metadata" not in native
    assert all("metadata" not in m for m in native["messages"])
    assert native["messages"][1]["content"]==copied["messages"][1]["content"]
