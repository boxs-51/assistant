"""Provider request/reply subscriptions must be released on every exit."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from se.src.domain.schemas.event import BaseEvent
from se.src.infrastructure.event_bus.bus import EventBus
from se.src.infrastructure.event_bus.registry import EventRegistry
from se.src.transport.gateway.api.v1.models_router import _dispatch_model_event
from se.src.transport.gateway.api.v1.files_router import _dispatch_file_event


@pytest.mark.asyncio
@pytest.mark.parametrize("surface,dispatch",[("model",_dispatch_model_event),("file",_dispatch_file_event)])
@pytest.mark.parametrize("outcome",["success","failure","timeout","publish_error","publish_cancel","reply_then_publish_error","caller_cancel"])
async def test_provider_dispatch_cleanup(surface,dispatch,outcome):
    registry=EventRegistry()
    bus=EventBus(registry,{})
    names=(f"provider.{surface}.responded","provider.failed")
    async def existing(event): pass
    for name in names: bus.subscribe(name,existing)
    config=SimpleNamespace(provider=SimpleNamespace(timeout=0.02))
    call=asyncio.create_task(dispatch(bus,config,{"provider_name":"qa"}))
    try:
        _,_,event,publication=await asyncio.wait_for(bus.queue.get(),2)
        bus.queue.task_done()
        assert event.event_name==f"provider.{surface}.execute"
        if outcome in ("success","failure","reply_then_publish_error"):
            name=names[outcome!="success"]
            payload={"result":{"qa":True}} if outcome=="success" else {"status_code":503,"error":"qa unavailable"}
            # Unrelated replies cannot settle this call.
            for handler in registry.get_handlers(name):
                await handler(BaseEvent(event_name=name,session_id="foreign",payload=payload))
            assert not call.done()
            for handler in registry.get_handlers(name):
                await handler(BaseEvent(event_name=name,session_id=event.session_id,payload=payload))
        if outcome in ("publish_error","reply_then_publish_error"):
            publication.set_exception(RuntimeError("synthetic publication failure"))
            with pytest.raises(RuntimeError,match="synthetic publication failure"): await call
        elif outcome=="publish_cancel":
            publication.cancel()
            with pytest.raises(asyncio.CancelledError): await call
        elif outcome=="caller_cancel":
            call.cancel()
            with pytest.raises(asyncio.CancelledError): await call
        else:
            publication.set_result(True)
            if outcome=="success": assert await call=={"qa":True}
            else:
                with pytest.raises(HTTPException) as denied: await call
                assert denied.value.status_code==(503 if outcome=="failure" else 504)
    finally:
        if not call.done():
            call.cancel()
            await asyncio.gather(call,return_exceptions=True)
    for name in names: assert registry.get_handlers(name)==[existing]
