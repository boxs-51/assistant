"""RED-first contract: explicitly asserted key=value facts need SQL-source evidence."""
from se.src.context.compaction import VerifiedSessionSummary, compact_model_context
from se.src.domain.schemas.model import ContextLimits


def project(user_fact, assistant_fact, claim):
    user = user_fact + " " + ("long conversation " * 45)
    assistant = assistant_fact + " " + ("the task remains owner-only " * 35)
    body = {"model": "qa", "config": {"max_tokens": 95},
        "messages": [
            {"role": "system", "content": "Keep original system instruction"},
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
            {"role": "user", "content": "Tell me the confirmed decision."},
        ]}
    proof = VerifiedSessionSummary("s1","owner","a"*64,2,claim,(
        ("user",user),("assistant",assistant)))
    result = compact_model_context(body,ContextLimits(
        context_window=1000,max_output_tokens=130),
        verified_summary=proof,owner_user_id="owner",session_id="s1")
    marks = [m for m in result["messages"] if
             m.get("metadata",{}).get("source_kind") == "SESSION_SUMMARY"]
    return result, marks


def test_mismatched_structured_fact_is_not_promoted():
    result, marks = project("CONFIRMED_DB=SQLite", "CONFIRMED_DB=SQLite",
                            "CONFIRMED_DB=PostgreSQL")
    assert marks == []
    assert "CONFIRMED_DB=PostgreSQL" not in str(result)


def test_unsupported_structured_fact_is_not_promoted():
    result, marks = project("DB=SQLite", "DB=SQLite", "DB=PostgreSQL AUTH=public")
    assert marks == []


def test_conflicted_original_source_is_not_silently_resolved():
    result, marks = project("DB=SQLite", "DB=PostgreSQL", "DB=SQLite")
    assert marks == []


def test_supported_structured_facts_remain_available():
    result, marks = project("DB=SQLite AUTH=owner", "DB=SQLite AUTH=owner",
                            "DB=SQLite AUTH=owner")
    assert len(marks) == 1
    assert marks[0]["role"] == "assistant"
    assert result["messages"][-1]["role"] == "user"

import pytest
from types import SimpleNamespace
from se.src.domain.schemas.identity import Identity
from se.src.context.manager import ContextEngine
from se.tests.transport.test_ps_session_summary_owner_red import engine_setup


def setup_sql_facts(fact="CONFIRMED_DB=SQLite"):
    engine, repo, uow, router = engine_setup()
    repo.messages[0].content = {"type": "text", "data": fact}
    repo.messages[1].content = {"type": "text", "data": fact}
    return engine, repo, uow, router


def fix_router(router, answer):
    async def execute(_client, _body, **_kwargs):
        router.calls.append(_body)
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=answer))])
    router.execute_with_fallback = execute


@pytest.mark.asyncio
async def test_generated_summary_conflicting_with_sql_facts_is_not_committed():
    engine, repo, uow, router = setup_sql_facts()
    fix_router(router, "CONFIRMED_DB=PostgreSQL")
    with pytest.raises(ValueError, match="fact|conflict|unsupported"):
        await engine.summarize_session(
            "qa-summary", router, object(),
            identity=Identity(user_id="owner", auth_type="jwt"),
            model="qa-model")
    assert len(router.calls) == 1
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.asyncio
async def test_cached_summary_conflicting_with_sql_is_regenerated():
    # Exercise generic structured facts separately from the stricter V1
    # Owner database-decision contract.
    engine, repo, uow, router = setup_sql_facts("CONFIRMED_MODE=offline")
    digest = ContextEngine._summary_digest(repo.messages)
    repo.session.metadata_json["summary_v1"] = {
        "version": 1, "model": "qa-model",
        "summary": "CONFIRMED_MODE=online",
        "source_digest": digest, "covered_digest": digest,
        "through_sequence": 2,
    }
    fix_router(router, "CONFIRMED_MODE=offline")
    result = await engine.summarize_session(
        "qa-summary", router, object(),
        identity=Identity(user_id="owner", auth_type="jwt"),
        model="qa-model")
    assert result["summary"] == "CONFIRMED_MODE=offline"
    assert len(router.calls) == 1
    assert uow.commits == 1
    assert "CONFIRMED_MODE=online" not in router.calls[0]["messages"][1]["content"]
    assert repo.session.metadata_json["summary_v1"] == result


@pytest.mark.asyncio
async def test_cached_bare_database_marker_cannot_be_regenerated_as_owner_decision():
    engine, repo, uow, router = setup_sql_facts()
    digest = ContextEngine._summary_digest(repo.messages)
    cached = {
        "version": 1, "model": "qa-model",
        "summary": "CONFIRMED_DB=PostgreSQL",
        "source_digest": digest, "covered_digest": digest,
        "through_sequence": 2,
    }
    repo.session.metadata_json["summary_v1"] = dict(cached)
    fix_router(router, "CONFIRMED_DB=SQLite")
    owner = Identity(user_id="owner", auth_type="jwt")
    with pytest.raises(ValueError, match="fact|conflict|unsupported"):
        await engine.summarize_session(
            "qa-summary", router, object(), identity=owner, model="qa-model")
    assert len(router.calls) == 1
    assert cached["summary"] not in router.calls[0]["messages"][1]["content"]
    assert uow.commits == 0
    assert repo.session.metadata_json["summary_v1"] == cached
    assert await engine.read_session_summary("qa-summary", owner) == {"status": "UNVERIFIED"}


@pytest.mark.asyncio
async def test_unverified_summary_cannot_be_served_as_valid_sql_history():
    engine, repo, uow, router = setup_sql_facts()
    digest = ContextEngine._summary_digest(repo.messages)
    repo.session.metadata_json["summary_v1"] = {
        "version": 1, "model": "qa-model",
        "summary": "CONFIRMED_DB=PostgreSQL",
        "source_digest": digest, "covered_digest": digest,
        "through_sequence": 2,
    }
    assert await engine.get_verified_compaction_summary(
        "qa-summary", "owner") is None
    reported = await engine.read_session_summary(
        "qa-summary", Identity(user_id="owner", auth_type="jwt"))
    assert reported == {"status": "UNVERIFIED"}
    assert uow.commits == 0
