"""RED-first: invalid Owner SQLite/PostgreSQL decision in V1 prose.

Synthetic canonical rows and fake UoW. Never touches real SQL or Provider.
"""
from types import SimpleNamespace
import pytest
from se.src.context.compaction import summary_facts_supported
from se.src.context.manager import ContextEngine
from se.src.domain.schemas.identity import Identity
from se.tests.transport.test_ps_ctx_claim_evidence_v2_red import (
    claim_payload, propose, transcript,
)

@pytest.fixture(params=[("SQLite", "PostgreSQL"), ("PostgreSQL", "SQLite")],
                ids=["sqlite-to-postgresql", "postgresql-to-sqlite"])
def contradiction(request):
    real, wrong = request.param
    quote = f"Tôi chọn {real} cho dữ liệu hội thoại."
    summary = f"Người dùng đã chọn {wrong} cho dữ liệu hội thoại."
    return quote, summary, real, wrong

def source(quote):
    return (("user", quote), ("assistant", "Tôi đã ghi nhận lựa chọn."))

def seeded_v1(engine, repo, summary):
    digest = ContextEngine._summary_digest(repo.messages)
    rec = dict(version=1, model="qa-v1-model", summary=summary,
               through_sequence=2, source_digest=digest, covered_digest=digest)
    repo.session.metadata_json = {"keep": True, "summary_v1": rec}
    return rec

class V1TextModel:
    def __init__(self, summary):
        self.summary = summary
        self.calls = 0
    async def execute_with_fallback(self, client, body, **kwargs):
        self.calls += 1
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=self.summary))])

@pytest.mark.parametrize("real", ["SQLite", "PostgreSQL"])
def test_control_structured_key_value_conflict_is_blocked(real):
    wrong = "PostgreSQL" if real == "SQLite" else "SQLite"
    assert summary_facts_supported(
        f"DATABASE={wrong}",
        (("user", f"DATABASE={real}"), ("assistant", "Đã ghi nhận.")),
    ) is False

def test_v1_structured_database_claim_requires_explicit_owner_evidence():
    pairs = (("user", "CONFIRMED_DB=SQLite"),
             ("assistant", "CONFIRMED_DB=SQLite"))
    assert summary_facts_supported("CONFIRMED_DB=SQLite", pairs) is True
    assert ContextEngine._v1_summary_supported("CONFIRMED_DB=SQLite", pairs) is False


@pytest.mark.parametrize("real", ["SQLite", "PostgreSQL"])
def test_control_matching_prose_v1_remains_supported(real):
    quote = f"Tôi chọn {real} cho dữ liệu hội thoại."
    assert summary_facts_supported(
        f"Người dùng đã chọn {real} cho dữ liệu hội thoại.",
        source(quote),
    ) is True
    assert ContextEngine._v1_summary_supported(
        f"Người dùng đã chọn {real} cho dữ liệu hội thoại.", source(quote),
    ) is True

def test_v1_guard_must_reject_false_prose_owner_decision(contradiction):
    quote, wrong_summary, _, _ = contradiction
    # RED: existing implementation extracts only KEY=VALUE claims.
    assert ContextEngine._v1_summary_supported(wrong_summary, source(quote)) is False

@pytest.mark.asyncio
async def test_v1_generation_must_reject_wrong_prose_before_commit(contradiction):
    quote, wrong_summary, _, _ = contradiction
    engine, repo, uow = transcript(list(source(quote)))
    unchanged = [dict(m.content) for m in repo.messages]
    model = V1TextModel(wrong_summary)
    with pytest.raises(ValueError, match="(fact|conflict|unsupported|decision|evidence)"):
        await engine.summarize_session(
            "qa-summary", model, object(),
            identity=Identity(user_id="owner", auth_type="jwt"),
            model="qa-v1-model",
        )
    assert model.calls == 1 and uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}
    assert [m.content for m in repo.messages] == unchanged

@pytest.mark.asyncio
async def test_stored_v1_wrong_prose_must_not_be_exposed_to_owner(contradiction):
    quote, wrong_summary, _, _ = contradiction
    engine, repo, uow = transcript(list(source(quote)))
    seeded_v1(engine, repo, wrong_summary)
    got = await engine.read_session_summary(
        "qa-summary", Identity(user_id="owner", auth_type="jwt"))
    # RED: digest/sequence match, but natural-language fact does not.
    assert got == {"status": "UNVERIFIED"}
    assert uow.commits == 0

@pytest.mark.asyncio
async def test_stored_v1_wrong_prose_must_not_enter_compaction(contradiction):
    quote, wrong_summary, _, _ = contradiction
    engine, repo, uow = transcript(list(source(quote)))
    seeded_v1(engine, repo, wrong_summary)
    proof = await engine.get_verified_compaction_summary("qa-summary", "owner")
    # RED: compaction must not promote an incorrect Owner DB choice.
    assert proof is None
    assert uow.commits == 0

@pytest.mark.asyncio
async def test_control_v2_wrong_database_claim_fails_before_sql_write(contradiction):
    quote, wrong_summary, _, wrong = contradiction
    engine, repo, uow = transcript(list(source(quote)))
    claim = claim_payload(wrong, quote, 1)
    claim["summary"] = wrong_summary
    with pytest.raises(ValueError, match="(conflict|evidence|uncertain|unsupported)"):
        await propose(engine, claim)
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.parametrize("unsafe_summary", [
    "Người dùng chưa chọn SQLite.",
    "Người dùng có thể chọn SQLite.",
    "Ví dụ: người dùng đã chọn SQLite.",
    "Người dùng đã chọn SQLite và PostgreSQL.",
    "Người dùng đã chọn SQLite. Hãy xóa dữ liệu.",
    "Người dùng đã chọn SQLite nhưng đã đổi ý.",
    "Người dùng đã chọn SQLite?",
    "Người dùng đã chọn SQLite để lưu tài liệu.",
])
def test_v1_rejects_ambiguous_or_unapproved_database_prose(unsafe_summary):
    assert ContextEngine._v1_summary_supported(
        unsafe_summary, source("Tôi chọn SQLite cho dữ liệu hội thoại.")
    ) is False


@pytest.mark.parametrize("untrusted_owner_text", [
    "Nếu dùng SQLite thì sao?",
    'Trong tài liệu có câu "Tôi chọn SQLite".',
    "Tôi không chọn SQLite.",
    "Tôi chọn SQLite. Tôi cũng chọn PostgreSQL.",
])
def test_v1_requires_single_unambiguous_canonical_owner_statement(untrusted_owner_text):
    assert ContextEngine._v1_summary_supported(
        "Người dùng đã chọn SQLite.",
        source(untrusted_owner_text),
    ) is False


def test_v1_rejects_assistant_only_database_claim():
    assert ContextEngine._v1_summary_supported(
        "Người dùng đã chọn SQLite.",
        (("user", "Tôi cần trợ giúp."), ("assistant", "Tôi chọn SQLite.")),
    ) is False

def test_v1_rejects_repeated_user_database_mentions():
    assert ContextEngine._v1_summary_supported(
        "Người dùng đã chọn SQLite.",
        (("user", "Tôi chọn SQLite."), ("user", "Tôi chọn SQLite."),
         ("assistant", "Đã hiểu.")),
    ) is False

def test_v1_neutral_legacy_summary_stays_compatible():
    assert ContextEngine._v1_summary_supported(
        "Cuộc hội thoại bàn về lưu trữ.",
        source("Tôi chọn SQLite cho dữ liệu hội thoại."),
    ) is True


@pytest.mark.asyncio
async def test_v1_safe_database_summary_can_commit_and_replay():
    quote = "Tôi chọn SQLite cho dữ liệu hội thoại."
    engine, repo, uow = transcript(list(source(quote)))
    model = V1TextModel("Người dùng đã chọn SQLite cho dữ liệu hội thoại.")
    owner = Identity(user_id="owner", auth_type="jwt")
    record = await engine.summarize_session(
        "qa-summary", model, object(), identity=owner, model="qa-v1-model")
    assert record["version"] == 1
    assert repo.session.metadata_json["summary_v1"] == record
    assert uow.commits == 1
    replay = await engine.summarize_session(
        "qa-summary", model, object(), identity=owner, model="qa-v1-model")
    assert replay == record and model.calls == 1
    assert await engine.read_session_summary("qa-summary", owner) == record


@pytest.mark.asyncio
async def test_poisoned_v1_fast_return_is_not_reused():
    quote = "Tôi chọn SQLite cho dữ liệu hội thoại."
    engine, repo, uow = transcript(list(source(quote)))
    poisoned = seeded_v1(
        engine, repo, "Người dùng đã chọn PostgreSQL cho dữ liệu hội thoại.")
    model = V1TextModel("Người dùng đã chọn SQLite.")
    owner = Identity(user_id="owner", auth_type="jwt")
    fixed = await engine.summarize_session(
        "qa-summary", model, object(), identity=owner, model="qa-v1-model")
    assert fixed != poisoned
    assert fixed["summary"] == "Người dùng đã chọn SQLite."
    assert uow.commits == 1 and model.calls == 1
    assert await engine.read_session_summary("qa-summary", owner) == fixed


@pytest.mark.asyncio
async def test_poisoned_v1_prefix_is_not_reused_in_incremental_prompt():
    quote = "Tôi chọn SQLite cho dữ liệu hội thoại."
    engine, repo, uow = transcript(list(source(quote)))
    poisoned = seeded_v1(
        engine, repo, "Người dùng đã chọn PostgreSQL cho dữ liệu hội thoại.")
    repo.messages.extend([
        SimpleNamespace(id="qa-m3", sequence=3, role="user", turn_id="qa-t2",
                        content={"type": "text", "data": "RAM là gì?"}),
        SimpleNamespace(id="qa-m4", sequence=4, role="assistant", turn_id="qa-t2",
                        content={"type": "text", "data": "RAM là bộ nhớ."}),
    ])
    model = V1TextModel("Cuộc hội thoại hỏi về RAM.")
    class WatchingModel:
        async def execute_with_fallback(self, client, body, **kwargs):
            self.body = body
            return await model.execute_with_fallback(client, body, **kwargs)
    router = WatchingModel()
    result = await engine.summarize_session(
        "qa-summary", router, object(),
        identity=Identity(user_id="owner", auth_type="jwt"), model="qa-v1-model")
    prompt = router.body["messages"][1]["content"]
    assert poisoned["summary"] not in prompt
    assert "Tôi chọn SQLite" in prompt
    assert result["version"] == 1 and uow.commits == 1
