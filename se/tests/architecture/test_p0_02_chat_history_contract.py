"""P0-02 RED01: owner-scoped Session/Context history, no live DB."""
from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from se.src.domain.schemas.identity import Identity
from se.src.transport.gateway.api.v1.session_router import get_session
from se.src.infrastructure.storage.repositories.chat_data.sessions import SessionRepository
from se.src.context.manager import ContextEngine


def records():
    return [
        SimpleNamespace(id="m1",role="user",content={"type":"text","data":"hello"},turn_id="t1",sequence=1,created_at=None,completed_at=None),
        SimpleNamespace(id="m2",role="assistant",content="response",turn_id="t1",sequence=2,created_at=None,completed_at=None),
        SimpleNamespace(id="m3",role="user",content="again",turn_id="t2",sequence=3,created_at=None,completed_at=None),
        SimpleNamespace(id="m4",role="assistant",content=[{"type":"text","text":"final"}],turn_id="t2",sequence=4,created_at=None,completed_at=None),
    ]


class Repo:
    def __init__(self):
        self.session = SimpleNamespace(
            id="personal-s1",user_id="owner-1",organization_id=None,
            status="active",title="Personal",created_at=None,updated_at=None,
        )
        self.messages = records()
    async def get_by_id(self, key):
        return self.session if key == self.session.id else None
    async def get_messages_by_session_id(self, key):
        assert key == "personal-s1"
        return self.messages


class Uow:
    def __init__(self, repo): self.sessions = repo
    async def __aenter__(self): return self
    async def __aexit__(self, *exc): return None


def owner(user="owner-1"):
    return Identity(user_id=user,auth_type="jwt")


def container(repo):
    return SimpleNamespace(uow_factory=lambda: Uow(repo))


@pytest.mark.asyncio
async def test_c15_read_two_turns_after_new_client_instance():
    repo = Repo()
    before = await get_session("personal-s1", identity=owner(), container=container(repo))
    # A fresh API caller with no Client-side in-memory SessionManager state.
    after = await get_session("personal-s1", identity=owner(), container=container(repo))
    assert after == before
    assert [item["sequence"] for item in after["messages"]] == [1,2,3,4]
    assert [item["turn_id"] for item in after["messages"]] == ["t1","t1","t2","t2"]


@pytest.mark.asyncio
async def test_c18_foreign_principal_cannot_read_owner_history():
    with pytest.raises(HTTPException) as error:
        await get_session("personal-s1", identity=owner("foreign"), container=container(Repo()))
    assert error.value.status_code in (403,404)
    assert "response" not in str(error.value.detail)


@pytest.mark.asyncio
async def test_c15_session_repository_query_orders_by_server_sequence():
    class Result:
        def scalars(self): return self
        def all(self): return records()
    class Sql:
        async def execute(self, stmt):
            query = str(stmt)
            assert "ORDER BY" in query and "messages.sequence ASC" in query
            return Result()
    result = await SessionRepository(Sql()).get_messages_by_session_id("personal-s1")
    assert [item.sequence for item in result] == [1,2,3,4]


def test_c22_context_codec_preserves_mixed_envelopes_and_turns():
    now = datetime(2026,11,19,tzinfo=timezone.utc)
    session = SimpleNamespace(
        id="personal-s1", user_id="owner-1",organization_id=None,
        status="active",metadata_json={},messages=records(),
        created_at=now,updated_at=now,
    )
    canonical = ContextEngine._session_schema(session)
    assert canonical.messages[0].content == "hello"
    assert canonical.messages[1].content == "response"
    assert canonical.messages[3].content[0].text == "final"
    assert [m.sequence for m in canonical.messages] == [1,2,3,4]
