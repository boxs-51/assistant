"""Shared one-shot Provider request/reply lifetime for HTTP adapters."""
import asyncio
import uuid
from typing import Any

from fastapi import HTTPException

from .....domain.schemas.event import BaseEvent
from .....infrastructure.event_bus.bus import EventBus


async def dispatch_provider_event(
    event_bus: EventBus, *, operation: str, payload: dict, timeout: float,
    result_key: str = "result", failure_message: str, timeout_message: str,
) -> Any:
    session_id = str(uuid.uuid4())
    future = asyncio.get_running_loop().create_future()
    response_name = f"provider.{operation}.responded"

    async def on_success(evt: BaseEvent):
        if evt.session_id == session_id and not future.done():
            future.set_result(evt.payload.get(result_key))

    async def on_failure(evt: BaseEvent):
        if evt.session_id == session_id and not future.done():
            future.set_exception(HTTPException(
                status_code=evt.payload.get("status_code", 500),
                detail=evt.payload.get("error", failure_message),
            ))

    subscribed = []
    try:
        for name, handler in ((response_name, on_success), ("provider.failed", on_failure)):
            event_bus.subscribe(name, handler)
            subscribed.append((name, handler))
        await event_bus.publish(BaseEvent(
            event_name=f"provider.{operation}.execute",
            session_id=session_id, payload=payload,
        ))
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=504, detail=timeout_message) from None
    finally:
        for name, handler in subscribed:
            event_bus.unsubscribe(name, handler)
        if not future.done():
            future.cancel()
        elif not future.cancelled():
            future.exception()  # Observe a reply failure even if publication failed.
