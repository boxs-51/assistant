"""Documented RED gaps in limited natural-language correction ontology.

These tests intentionally FAIL until semantic decision handling is extended.
Do not reinterpret them as live-model inference scores.
"""
from types import SimpleNamespace

import pytest

from se.src.context.claim_evidence import owner_database_decision
from se.tests.transport.test_ps_ctx_claim_evidence_v2_red import (
    transcript, claim_payload, propose,
)


def test_negated_choice_is_not_an_affirmative_owner_decision():
    assert owner_database_decision("Tôi quyết định không dùng SQLite.") is None


def test_quoted_example_without_known_intro_is_not_a_decision():
    assert owner_database_decision(
        "'Tôi chọn PostgreSQL' chỉ là ví dụ, không phải quyết định."
    ) is None


def test_common_paraphrased_change_of_mind_is_a_user_correction():
    assert owner_database_decision(
        "Tôi đổi ý, chọn PostgreSQL."
    ) == ("PostgreSQL", True)


@pytest.mark.asyncio
async def test_new_explicit_choice_must_revoke_old_prefix_even_without_correction_keyword():
    old="Tôi chọn SQLite làm nơi lưu hội thoại."
    engine,repo,uow=transcript([
        ("user",old),("assistant","Đã ghi nhận lựa chọn SQLite.")
    ])
    await propose(engine,claim_payload("SQLite",old,1))
    repo.messages.append(SimpleNamespace(
        id="qa-m3", sequence=3, role="user", turn_id="qa-t2",
        content={"type":"text","data":"Tôi đã chọn PostgreSQL."}))
    assert await engine.get_verified_compaction_summary(
        "qa-summary", "owner") is None
