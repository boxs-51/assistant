"""Source-level Gateway attempt+epoch terminal correlation (no HTTP server)."""
from __future__ import annotations

from collections import defaultdict
from types import SimpleNamespace

import pytest

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.transport.gateway.api.v1 import chat_router


class _BodyRequest:
    async def json(self):
        return {
            "model": "synthetic-model",
            "messages": [{"role": "user", "content": "synthetic"}],
            "agent_enabled": True,
            "config": {"stream": False},
        }


@pytest.mark.asyncio
async def test_gateway_requires_same_attempt_and_monotonic_epoch_for_success(
    monkeypatch,
):
    attempt = "11111111-1111-4111-8111-111111111111"

    async def preflight(*args):
        return None, {"attempt_id": attempt}

    monkeypatch.setattr(
        chat_router, "_durable_http_idempotency_preflight", preflight,
    )

    async def delivery(*args, terminal=False):
        assert args[-2:] == ("exec-new", 2) and terminal
        return SimpleNamespace(body={"response": {"status": "canonical-committed"}})
    monkeypatch.setattr(chat_router, "_require_durable_delivery", delivery)

    class _Bus:
        def __init__(self):
            self.handlers = defaultdict(list)
            self.seen = []

        def subscribe(self, name, callback):
            self.handlers[name].append(callback)

        def unsubscribe(self, name, callback):
            self.handlers[name].remove(callback)

        async def send(self, name, inbound, payload):
            event = BaseEvent(
                event_name=name,
                session_id=inbound.session_id, turn_id=inbound.turn_id,
                payload=payload,
            )
            for callback in tuple(self.handlers[name]):
                await callback(event)

        async def publish(self, event):
            assert event.event_name == "transport.event.request_received"
            # Raw provider success is never durable SQL success.
            await self.send("provider.chat.responded", event, {
                "response": {"status": "raw-not-committed"}
            })
            await self.send("chat.execution.claimed", event, {
                "attempt_id": attempt, "execution_id": "exec-new",
                "execution_epoch": 2,
            })
            # A delayed older claim must not move the high-water backwards.
            await self.send("chat.execution.claimed", event, {
                "attempt_id": attempt, "execution_id": "exec-old",
                "execution_epoch": 1,
            })
            for name, payload in (
                ("chat.output.committed", {
                    "attempt_id": "other-attempt",
                    "execution_id": "exec-new", "execution_epoch": 2,
                    "response": {"status": "foreign-attempt"},
                }),
                ("chat.output.committed", {
                    "attempt_id": attempt,
                    "execution_id": "exec-old", "execution_epoch": 1,
                    "response": {"status": "stale-epoch"},
                }),
                ("chat.output.failed", {
                    "attempt_id": attempt,
                    "execution_id": "exec-old", "execution_epoch": 1,
                    "status_code": 503,
                    "error": "stale-failure",
                }),
                ("chat.output.committed", {
                    "attempt_id": attempt,
                    "execution_id": "exec-new", "execution_epoch": 2,
                    "response": {"status": "canonical-committed"},
                }),
            ):
                await self.send(name, event, payload)
            return True

    bus = _Bus()
    response = await chat_router.chat_completions_proxy(
        _BodyRequest(),
        identity=Identity(
            auth_type="jwt", user_id="synthetic-owner",
            organization_id="synthetic-org",
        ),
        event_bus=bus,
        config=SimpleNamespace(provider=SimpleNamespace(timeout=2)),
        container=SimpleNamespace(
            connection_runtime=SimpleNamespace(registry=None),
        ),
    )
    assert response == {"status": "canonical-committed"}
    assert not bus.handlers["chat.output.committed"]
    assert not bus.handlers["chat.execution.claimed"]
