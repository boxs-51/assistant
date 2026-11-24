"""Read-only provenance receipt from canonical Session and Message rows."""
from types import SimpleNamespace
import pytest
from se.src.context.manager import ContextEngine


class Repo:
    def __init__(self):
        self.messages = [
            SimpleNamespace(sequence=1, turn_id="t1", role="user",
                content={"type": "text", "data": "Tôi chọn SQLite cho dữ liệu hội thoại."}),
            SimpleNamespace(sequence=2, turn_id="t1", role="assistant",
                content={"type": "text", "data": "original answer"}),
        ]
        self.session = SimpleNamespace(id="s1", user_id="owner",
                                       metadata_json={})
    async def get_by_id(self, key):
        return self.session if key == self.session.id else None
    async def get_messages_by_session_id(self, key, limit=100):
        return list(self.messages[:limit])


class Uow:
    def __init__(self, repo):
        self.sessions = repo
        self.commits = 0
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        pass
    async def commit(self):
        self.commits += 1
        raise AssertionError("summary lookup must be read-only")


def engine_repo():
    repo = Repo()
    digest = ContextEngine._summary_digest(repo.messages)
    repo.session.metadata_json = {"summary_v1": {
        "version": 1, "model": "mock-chat",
        "summary": "Người dùng đã chọn SQLite cho dữ liệu hội thoại.",
        "through_sequence": 2,
        "source_digest": digest,
        "covered_digest": digest,
    }}
    uow = Uow(repo)
    return ContextEngine(None, lambda: uow), repo, uow


@pytest.mark.asyncio
async def test_summary_lookup_checks_owner_and_original_digest():
    engine, repo, uow = engine_repo()
    proof = await engine.get_verified_compaction_summary("s1", "owner")
    assert proof.session_id == "s1"
    assert proof.owner_user_id == "owner"
    assert proof.through_sequence == 2
    assert len(proof.source_digest) == 64
    assert proof.covered_messages == (
        ("user", "Tôi chọn SQLite cho dữ liệu hội thoại."), ("assistant", "original answer"))
    assert await engine.get_verified_compaction_summary("s1", "foreign") is None
    assert await engine.get_verified_compaction_summary("missing", "owner") is None
    assert await engine.get_verified_compaction_summary("s1", "") is None
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_proof_remains_valid_for_new_append_but_not_edited_source():
    engine, repo, uow = engine_repo()
    repo.messages.append(SimpleNamespace(
        sequence=3, turn_id="t2", role="user",
        content={"type": "text", "data": "new current request"}))
    assert (await engine.get_verified_compaction_summary("s1", "owner")
            ).through_sequence == 2
    repo.messages[0].content["data"] = "edited history"
    assert await engine.get_verified_compaction_summary("s1", "owner") is None
    assert uow.commits == 0


@pytest.mark.asyncio
async def test_summary_rejects_incomplete_turn_and_nontext_source():
    engine, repo, uow = engine_repo()
    repo.session.metadata_json["summary_v1"]["through_sequence"] = 1
    repo.session.metadata_json["summary_v1"]["source_digest"] = (
        ContextEngine._summary_digest(repo.messages[:1]))
    repo.session.metadata_json["summary_v1"]["covered_digest"] = (
        ContextEngine._summary_digest(repo.messages[:1]))
    assert await engine.get_verified_compaction_summary("s1", "owner") is None

    engine, repo, uow = engine_repo()
    repo.messages[0].content = {"type": "asset", "asset_id": "f-1"}
    source_digest = ContextEngine._summary_digest(repo.messages)
    repo.session.metadata_json["summary_v1"].update(
        source_digest=source_digest, covered_digest=source_digest)
    assert await engine.get_verified_compaction_summary("s1", "owner") is None


@pytest.mark.asyncio
async def test_summary_rejects_wrong_version_digest_or_missing_covered_messages():
    engine, repo, uow = engine_repo()
    repo.session.metadata_json["summary_v1"]["source_digest"] = "0" * 64
    assert await engine.get_verified_compaction_summary("s1", "owner") is None
    engine, repo, uow = engine_repo()
    repo.session.metadata_json["summary_v1"]["version"] = 999
    assert await engine.get_verified_compaction_summary("s1", "owner") is None
    engine, repo, uow = engine_repo()
    repo.messages.clear()
    assert await engine.get_verified_compaction_summary("s1", "owner") is None
