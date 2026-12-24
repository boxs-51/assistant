"""Client-ready reconnect must not revive a replaced WebSocket's R6 authority."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from se.src.transport.gateway.api.v1.events_router import (
    _reconcile_client_ready_r6_orphans,
)


@pytest.mark.asyncio
async def test_b5_client_ready_replaced_socket_aborts_before_terminal_probe():
    original = SimpleNamespace(
        user_id="owner", session_id="session-old",
        connected_at=datetime.now(timezone.utc), is_usable=True,
        metadata={"client_id": "client-origin"},
    )
    replaced = SimpleNamespace(
        user_id="owner", session_id="session-new",
        connected_at=original.connected_at + timedelta(seconds=3),
        is_usable=True, metadata={"client_id": "client-origin"},
    )
    class Registry:
        observations = 0
        def get(self, connection_id):
            self.observations += 1
            return original if self.observations == 1 else replaced
        def get_socket(self, connection_id):
            return socket
    socket = object()
    registry = Registry()
    store = SimpleNamespace(
        list_client_ready_marked_r6_orphan_observations=AsyncMock(return_value=[{
            "execution_id": "exec",
            "invocation_id": "inv",
            "expected_invocation_revision": 3,
            "expected_attempt_id": "attempt-3",
            "receipt_marked": True,
        }]),
        reconcile_marked_orphan_terminal=AsyncMock(return_value=True),
    )
    container = SimpleNamespace(
        agent_durable_store=store,
        capability_runtime=object(),
        connection_runtime=SimpleNamespace(registry=registry),
    )
    await _reconcile_client_ready_r6_orphans(
        SimpleNamespace(user_id="owner"), container,
        connection_id="reused-id", client_id="client-origin",
    )
    assert registry.observations >= 2
    store.reconcile_marked_orphan_terminal.assert_not_awaited()


@pytest.mark.asyncio
async def test_client_ready_rotates_past_unresolved_page_per_owner_client_session():
    socket = object()
    identity = SimpleNamespace(user_id="owner")
    client = "origin"
    current = SimpleNamespace(user_id="owner", session_id="A", is_usable=True,
                              connected_at=datetime.now(timezone.utc), metadata={"client_id": client})
    attempts = []
    rows = [dict(execution_id="exec", invocation_id=f"inv-{i:02}", waiting_child=True,
                 expected_invocation_revision=2, expected_attempt_id=f"attempt-{i}") for i in range(17)]

    async def page(*, after_execution_id, after_invocation_id, limit, **scope):
        assert scope["child_session_id"] == current.session_id
        assert scope["owner_user_id"] == current.user_id
        assert scope["client_id"] == current.metadata["client_id"]
        assert limit == 8
        return [row for row in rows if not after_execution_id
                or row["invocation_id"] > after_invocation_id][:limit]

    async def probe(**kw):
        attempts.append(kw["invocation_id"])
        if kw["invocation_id"] != "inv-16":
            raise RuntimeError("NOT_FOUND")

    store = SimpleNamespace(list_client_ready_marked_r6_orphan_observations=page,
                            reconcile_marked_orphan_terminal=AsyncMock(),
                            reconcile_waiting_child_terminal=probe)
    container = SimpleNamespace(agent_durable_store=store, capability_runtime=object(),
                                connection_runtime=SimpleNamespace(registry=SimpleNamespace(
                                    get=lambda _: current, get_socket=lambda _: socket)))

    async def ack(owner="owner", installation="origin", session="A"):
        identity.user_id = current.user_id = owner
        current.metadata["client_id"] = installation
        current.session_id = session
        current.connected_at += timedelta(seconds=1)
        attempts.clear()
        await _reconcile_client_ready_r6_orphans(
            identity, container, connection_id="socket", client_id=installation,
        )
        return attempts.copy()

    first = [row["invocation_id"] for row in rows[:16]]
    assert await ack() == first
    assert await ack(session="B") == first
    assert await ack(installation="second") == first
    assert await ack(owner="other") == first
    assert await ack() == ["inv-16"]
    assert await ack() == first
    # A targeted wake must not advance the ordinary ACK cursor.
    attempts.clear()
    await _reconcile_client_ready_r6_orphans(
        identity, container, connection_id="socket", client_id=client, task_id="fresh",
    )
    assert attempts == first + ["inv-16"]
    rows.pop()
    assert await ack() == first[:8]
    assert await ack() == first[8:]


@pytest.mark.asyncio
async def test_delegated_wait_subscription_scopes_and_disconnect_cleanup():
    import asyncio
    from se.src.runtimes.agent.persistence import DurableAgentStore
    from se.src.transport.gateway.api.v1.events_router import _watch_delegated_waits

    store = DurableAgentStore(None)
    scans = asyncio.Queue()

    async def page(**scope):
        scans.put_nowait((scope["child_session_id"], scope.get("task_id")))
        return []

    store.list_client_ready_marked_r6_orphan_observations = page
    original = SimpleNamespace(
        user_id="owner", session_id="session", connected_at=datetime.now(timezone.utc),
        is_usable=True, metadata={"client_id": "origin"},
    )
    socket = object()
    registry = SimpleNamespace(get=lambda _: original, get_socket=lambda _: socket)
    container = SimpleNamespace(agent_durable_store=store, capability_runtime=object(),
                                connection_runtime=SimpleNamespace(registry=registry))
    task = asyncio.create_task(_watch_delegated_waits(
        SimpleNamespace(user_id="owner"), container, connection_id="id", client_id="origin", wake=asyncio.Event(),
    ))
    try:
        assert await asyncio.wait_for(scans.get(), 2) == ("session", None)
        store.notify_delegated_wait("foreign", "origin", "session", "task")
        store.notify_delegated_wait("owner", "other", "session", "task")
        store.notify_delegated_wait("owner", "origin", "other", "task")
        await asyncio.sleep(0)
        assert scans.empty()
        for _ in range(3):
            store.notify_delegated_wait("owner", "origin", "session", "task")
        store.notify_delegated_wait("owner", "origin", "session", "second")
        assert await asyncio.wait_for(scans.get(), 2) == ("session", "task")
        assert await asyncio.wait_for(scans.get(), 2) == ("session", "second")
        assert scans.empty()
        socket = object()
        store.notify_delegated_wait("owner", "origin", "session", "task")
        await asyncio.wait_for(task, 2)
        assert scans.empty()
        assert not store._delegated_waiters
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
