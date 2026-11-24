"""G1 RED-only: actual Gateway DIRECT SSE bridge, deterministic fake EventBus."""
import asyncio
import json

import pytest

from se.src.domain.schemas.event import BaseEvent
from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy
from se.tests.transport.test_p0_02_direct_chat_terminal import (
    StreamRequest, ManualStreamBus, deps,
)

async def wait_ingress(bus, count):
    """Bounded scheduler barrier: the first SSE ping precedes ingress publish."""
    for _ in range(50):
        if len(bus.ingress) >= count:
            return
        await asyncio.sleep(0.01)
    pytest.fail(f"SSE ingress never registered {count} requests")


@pytest.mark.asyncio
async def test_sr_r12_same_prompt_twice_has_distinct_server_turns():
    """Comparator: session/text do not identify the original lost POST."""
    class OneSession(StreamRequest):
        async def json(self):
            wire = await super().json()
            wire["session_id"] = "same-session"
            return wire

    bus = ManualStreamBus()
    first = await chat_completions_proxy(OneSession(), **deps(bus))
    second = await chat_completions_proxy(OneSession(), **deps(bus))
    first_stream, second_stream = first.body_iterator, second.body_iterator
    waiters = []
    try:
        assert await asyncio.wait_for(anext(first_stream), timeout=2) == ": ping\n\n"
        assert await asyncio.wait_for(anext(second_stream), timeout=2) == ": ping\n\n"
        waiters = [asyncio.create_task(anext(first_stream)),
                   asyncio.create_task(anext(second_stream))]
        await wait_ingress(bus, 2)
        assert bus.ingress[0].session_id == bus.ingress[1].session_id
        assert bus.ingress[0].turn_id != bus.ingress[1].turn_id
    finally:
        for waiter in waiters:
            waiter.cancel()
        await asyncio.gather(*waiters, return_exceptions=True)
        await first_stream.aclose()
        await second_stream.aclose()


@pytest.mark.asyncio
async def test_sr_r12_client_sse_frame_exposes_authoritative_server_turn():
    """Intentional RED: DIRECT chunks expose session_id but not turn_id."""
    bus = ManualStreamBus()
    reply = await chat_completions_proxy(StreamRequest(), **deps(bus))
    stream = reply.body_iterator
    waiter = None
    try:
        assert await asyncio.wait_for(anext(stream), timeout=2) == ": ping\n\n"
        waiter = asyncio.create_task(anext(stream))
        await wait_ingress(bus, 1)
        ingress = bus.ingress[0]
        await bus.emit(
            "provider.stream.chunk_emitted",
            session_id=ingress.session_id,
            turn_id=ingress.turn_id,
            payload={"chunk": {"id": "c", "model": "mock",
                     "choices":[{"index":0,"delta":{"content":"partial"}}]}},
        )
        frame = await asyncio.wait_for(waiter, timeout=3)
        assert frame.startswith("data: ")
        wire = json.loads(frame[6:])
        assert wire.get("session_id") == ingress.session_id
        assert wire.get("turn_id") == ingress.turn_id, (
            "SR-R12: SSE must correlate to canonical server turn, "
            "session_id and matching text are insufficient"
        )
    finally:
        if waiter is not None and not waiter.done():
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
        await stream.aclose()


@pytest.mark.asyncio
async def test_sr_r13_disconnect_unsubscribes_stream_transport_without_success():
    """Comparator: cleanup is not a successful [DONE] or SQL rollback."""
    class DisconnectAfterFirst(StreamRequest):
        disconnected = False

        async def is_disconnected(self):
            return self.disconnected

    req = DisconnectAfterFirst()
    bus = ManualStreamBus()
    reply = await chat_completions_proxy(req, **deps(bus))
    stream = reply.body_iterator
    assert await asyncio.wait_for(anext(stream), timeout=2) == ": ping\n\n"
    waiter = asyncio.create_task(anext(stream))
    await wait_ingress(bus, 1)
    req.disconnected = True
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(waiter, timeout=3)
    assert all(not handlers for handlers in bus.handlers.values())
