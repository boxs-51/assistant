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
