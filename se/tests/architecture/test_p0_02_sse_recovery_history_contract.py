"""G1 RED-only history/correlation contracts: no actual SQLite connection."""
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.repositories.chat_data.sessions import SessionRepository
from se.src.transport.gateway.api.v1.session_router import get_session

FIXTURE = json.loads(
    (Path("cl/tests/fixtures/p0_02_sse_recovery_g1.json")).read_text(encoding="utf8")
)


class Repo:
    def __init__(self, rows):
        self.rows = [SimpleNamespace(
            id=x["id"],role=x["role"],content=x["content"],
            turn_id=x["turn_id"],sequence=x["sequence"],
            created_at=None,completed_at=None,
        ) for x in rows]
        self.session = SimpleNamespace(
            id=FIXTURE["session_id"], user_id=FIXTURE["owner"],
            organization_id=None, status="active",title="synthetic",
            created_at=None, updated_at=None,
        )

    async def get_by_id(self, name):
        return self.session if name == self.session.id else None

    async def get_messages_by_session_id(self, name):
        return self.rows


class Uow:
    def __init__(self, rows):
        self.sessions = Repo(rows)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


async def history(rows):
    return await get_session(
        FIXTURE["session_id"],
        identity=Identity(user_id=FIXTURE["owner"], auth_type="jwt"),
        container=SimpleNamespace(uow_factory=lambda: Uow(rows)),
    )


@pytest.mark.asyncio
async def test_sr_r09_user_message_without_assistant_is_not_proof_of_failure():
    payload = await history(FIXTURE["history"]["user_only"])
    assert payload["user_id"] == FIXTURE["owner"]
    assert len(payload["messages"]) == 1
    assert payload["messages"][0]["role"] == "user"
    assert not any(item["role"] == "assistant" for item in payload["messages"])
    # No production status is inferred from a temporarily incomplete read.


@pytest.mark.asyncio
async def test_sr_r08_ambiguous_identical_turns_cannot_be_matched_by_text():
    payload = await history(FIXTURE["history"]["identical_turns"])
    messages = payload["messages"]
    assert [x["sequence"] for x in messages] == [1,2,3,4]
    assert len({x["turn_id"] for x in messages}) == 2
    assert messages[0]["content"] == messages[2]["content"]
    assert messages[1]["content"] == messages[3]["content"]
    assert all("client_request_id" not in x for x in messages), (
        "Observed absence of Client operation binding (not a recovery PASS)"
    )


def test_sr_r11_recovery_needs_history_cursor_beyond_oldest_100():
    """Intentional RED: current read API cannot ask for newer sequence."""
    signature = inspect.signature(SessionRepository.get_messages_by_session_id)
    assert "after_sequence" in signature.parameters, (
        "SR-R11: owner readback with default LIMIT 100 ASC cannot "
        "prove a new turn is absent in a long conversation"
    )


@pytest.mark.asyncio
async def test_sr_r11_existing_query_has_bounded_ascending_sequence():
    """Comparator of observed SQL, not a successful reconciliation."""
    collected = []

    class Results:
        def scalars(self):
            return self

        def all(self):
            return []

    class FakeSql:
        async def execute(self, stmt):
            collected.append(str(stmt))
            return Results()

    await SessionRepository(FakeSql()).get_messages_by_session_id(
        FIXTURE["session_id"], limit=100,
    )
    assert collected
    assert "ORDER BY messages.sequence ASC" in collected[0]
    assert "LIMIT" in collected[0]
