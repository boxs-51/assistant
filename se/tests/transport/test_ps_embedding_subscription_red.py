"""PS-02.01: offline EventBus publication and subscriber cleanup."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from unittest.mock import AsyncMock
from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.event_bus.bus import EventBus
from se.src.infrastructure.event_bus.registry import EventRegistry
from se.src.transport.gateway.api.v1.embeddings_router import embeddings_proxy


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["publish_error", "publish_cancel", "success", "failure", "timeout"])
async def test_embedding_subscription_lifetime(outcome):
    registry = EventRegistry()
    bus = EventBus(registry, {})
    names = ("provider.embeddings.responded", "provider.failed")
    async def existing(event):
        pass
    for name in names:
        bus.subscribe(name, existing)
    call = asyncio.create_task(embeddings_proxy(
        SimpleNamespace(json=AsyncMock(return_value={"input": "qa", "model": "qa"})),
        Identity(user_id="qa", auth_type="jwt"), bus,
        SimpleNamespace(provider=SimpleNamespace(timeout=0.02)),
    ))
    try:
        _, _, event, publication = await asyncio.wait_for(bus.queue.get(), 2)
        bus.queue.task_done()
        assert event.event_name == "provider.embeddings.execute"
        if outcome == "publish_error":
            publication.set_exception(RuntimeError("synthetic publication failure"))
            with pytest.raises(RuntimeError, match="synthetic publication failure"):
                await call
        elif outcome == "publish_cancel":
            publication.cancel()
            with pytest.raises(asyncio.CancelledError):
                await call
        else:
            if outcome in ("success", "failure"):
                name = names[outcome == "failure"]
                payload = {"response": {"data": []}} if outcome == "success" else {"status_code": 503, "error": "qa"}
                reply = BaseEvent(event_name=name, session_id=event.session_id, payload=payload)
                for handler in registry.get_handlers(name):
                    await handler(reply)
            publication.set_result(True)
            if outcome == "success":
                assert (await call).status_code == 200
            else:
                with pytest.raises(HTTPException) as err:
                    await call
                assert err.value.status_code == (503 if outcome == "failure" else 504)
    finally:
        if not call.done():
            call.cancel()
            await asyncio.gather(call, return_exceptions=True)
    for name in names:
        assert registry.get_handlers(name) == [existing], name
