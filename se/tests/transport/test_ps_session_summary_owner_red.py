"""P0 Session Summary: owner fence, source revision and immutable transcript."""
from types import SimpleNamespace
import pytest
from se.src.context.manager import ContextEngine
from se.src.domain.schemas.identity import Identity


class FakeRepo:
    def __init__(self):
        self.session = SimpleNamespace(id="qa-summary", user_id="owner",
            metadata_json={"keep": True}, next_message_sequence=2)
        self.messages = [
            SimpleNamespace(sequence=1, role="user", content={"type":"text","data":"need decision"}, turn_id="t1"),
            SimpleNamespace(sequence=2, role="assistant", content={"type":"text","data":"the decision"}, turn_id="t1"),
        ]
    async def get_by_id(self, sid, **kwargs):
        return self.session if sid == "qa-summary" else None
    async def get_messages_by_session_id(self, sid, limit=100):
        return list(self.messages[:limit])


class FakeUow:
    def __init__(self, repo):
        self.sessions = repo
        self.commits = 0
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        pass
    async def commit(self):
        self.commits += 1


class FakeRouter:
    def __init__(self, on_call=None):
        self.calls = []
        self.on_call = on_call
    async def execute_with_fallback(self, client, body, **kwargs):
        self.calls.append(body)
        if self.on_call:
            self.on_call()
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="Agreed on a safe personal server."))])


def engine_setup(on_call=None):
    repo = FakeRepo()
    uow = FakeUow(repo)
    router = FakeRouter(on_call)
    return ContextEngine(None, lambda: uow), repo, uow, router

@pytest.mark.asyncio
async def test_summary_does_not_read_foreign_owner_or_call_provider():
    engine, repo, uow, router = engine_setup()
    with pytest.raises((ValueError, PermissionError), match="denied|owner|Session"):
        await engine.summarize_session(
            "qa-summary", router, object(),
            identity=Identity(user_id="foreign", auth_type="jwt"),
            model="mock-chat")
    assert router.calls == [] and uow.commits == 0


@pytest.mark.asyncio
async def test_summary_persists_source_watermark_and_replay_is_idempotent():
    engine, repo, uow, router = engine_setup()
    actor = Identity(user_id="owner", auth_type="jwt")
    first = await engine.summarize_session(
        "qa-summary", router, object(), identity=actor, model="mock-chat")
    assert "personal server" in first["summary"]
    assert first["through_sequence"] == 2
    assert len(first["source_digest"]) == 64
    assert repo.session.metadata_json["keep"] is True
    assert repo.session.metadata_json["summary"] == first["summary"]
    assert uow.commits == 1
    old_contents = [m.content for m in repo.messages]
    repeated = await engine.summarize_session(
        "qa-summary", router, object(), identity=actor, model="mock-chat")
    assert repeated == first and len(router.calls) == 1
    assert [m.content for m in repo.messages] == old_contents


@pytest.mark.asyncio
async def test_summary_rejects_stale_transcript_after_external_inference():
    engine, repo, uow, router = engine_setup()
    def append_after_call():
        repo.messages.append(SimpleNamespace(sequence=3, role="user",
            content={"type":"text","data":"changed"}, turn_id="t2"))
        repo.session.next_message_sequence = 3
    router.on_call = append_after_call
    with pytest.raises((ValueError, RuntimeError), match="changed|stale|revision"):
        await engine.summarize_session(
            "qa-summary", router, object(),
            identity=Identity(user_id="owner", auth_type="jwt"),
            model="mock-chat")
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.asyncio
async def test_summary_incremental_new_turn_reuses_validated_previous_source():
    engine, repo, uow, router = engine_setup()
    actor = Identity(user_id="owner", auth_type="jwt")
    first = await engine.summarize_session(
        "qa-summary", router, object(), identity=actor, model="mock-chat")
    repo.messages.append(SimpleNamespace(
        sequence=3, role="user",
        content={"type": "text", "data": "a newly committed decision"}, turn_id="t2"))
    repo.session.next_message_sequence = 3
    second = await engine.summarize_session(
        "qa-summary", router, object(), identity=actor, model="mock-chat")
    assert second["through_sequence"] == 3
    assert second["source_digest"] != first["source_digest"]
    assert len(router.calls) == 2
    new_prompt = router.calls[-1]["messages"][-1]["content"]
    assert "Previous summary" in new_prompt
    assert "a newly committed decision" in new_prompt
    assert "need decision" not in new_prompt
    assert len(repo.messages) == 3 and uow.commits == 2
