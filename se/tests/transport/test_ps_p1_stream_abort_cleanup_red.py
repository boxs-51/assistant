"""Discard genuinely aborted legacy streams; retain SQL retry data."""
from types import SimpleNamespace
import pytest
from se.src.domain.schemas.event import BaseEvent
from se.src.runtimes.session.runtime import SessionRuntime
from se.src.runtimes.provider.runtime import ProviderRuntime
from se.src.provider.exceptions import ResponseValidationError
from se.tests.providers.test_cas_f7_s_streaming_generated_media import _chunk

class Bus:
    def __init__(self):
        self.handlers={}
        self.events=[]
        self.fail_completion=False
    def subscribe(self,name,handler):
        self.handlers.setdefault(name,[]).append(handler)
    def unsubscribe(self,name,handler):
        self.handlers[name].remove(handler)
    async def publish(self,event):
        self.events.append(event)
        for handler in list(self.handlers.get(event.event_name,[])):
            await handler(event)
        if self.fail_completion and event.event_name=="provider.stream.completed":
            raise RuntimeError("synthetic dispatch failure")

def event(name,session="s",turn="t",**payload):
    return BaseEvent(event_name=name,session_id=session,turn_id=turn,payload=payload)

async def harness():
    bus=Bus()
    session=SessionRuntime()
    await session.initialize(SimpleNamespace(event_bus=bus,uow_factory=lambda:None,
        container=SimpleNamespace(message_service=object())))
    provider=ProviderRuntime(circuit_breaker_manager=object())
    provider.event_bus=bus
    provider._http_client=object()
    return bus,session,provider

async def seed(bus,session="s",turn="t",**marker):
    await bus.publish(event("provider.stream.chunk_emitted",session,turn,
        chunk={"choices":[{"delta":{"content":"qa"}}]},**marker))

@pytest.mark.asyncio
async def test_real_runtime_abort_cleans_only_matching_legacy_turn():
    bus,session,provider=await harness()
    writes=[]
    async def persist(*args,**kwargs):
        writes.append(args)
        return True
    session._persist_assistant_message=persist
    await seed(bus,turn="other")
    await seed(bus,_server_execution_epoch=2)
    class Handler:
        async def stream_with_fallback(self,*args,**kwargs):
            yield _chunk(content="partial")
            raise ResponseValidationError("synthetic truncated stream")
    provider.chat_handler=Handler()
    await provider._handle_execute_chat(event("provider.chat.execute",
        request_body={"config":{"stream":True}}))
    assert ("s","t") not in session._stream_buffers
    assert ("s","other") in session._stream_buffers
    assert ("s","t",2) in session._stream_buffers
    assert not writes
    assert not any(e.event_name=="provider.stream.completed" for e in bus.events)


@pytest.mark.asyncio
async def test_unmarked_and_advanced_failures_do_not_clear_legacy_buffer():
    bus,session,_=await harness()
    await seed(bus)
    await bus.publish(event("provider.failed",error_code="TURN_ALREADY_ADMITTED"))
    await bus.publish(event("provider.failed",_server_stream_aborted=True,_server_execution_epoch=1))
    assert ("s","t") in session._stream_buffers

@pytest.mark.asyncio
async def test_sql_retry_buffer_survives_completion_dispatch_failure():
    bus,session,provider=await harness()
    async def persist(*args,**kwargs):return False
    session._persist_assistant_message=persist
    bus.fail_completion=True
    class Handler:
        async def stream_with_fallback(self,*args,**kwargs):
            yield _chunk(content="full",finish_reason="stop")
    provider.chat_handler=Handler()
    await provider._handle_execute_chat(event("provider.chat.execute",
        request_body={"config":{"stream":True}}))
    assert session._stream_buffers[("s","t")]["chunks"]==["full"]
    assert not any(e.payload.get("_server_stream_aborted") for e in bus.events)

@pytest.mark.asyncio
async def test_abort_subscription_removed_on_stop():
    bus,session,_=await harness()
    assert len(bus.handlers.get("provider.failed",[]))==1
    await session.stop()
    assert bus.handlers["provider.failed"]==[]


@pytest.mark.asyncio
async def test_late_abort_never_erases_completed_sql_retry_buffer():
    bus,session,_=await harness()
    await seed(bus)
    async def persist(*args,**kwargs):return False
    session._persist_assistant_message=persist
    await bus.publish(event("provider.stream.completed"))
    await bus.publish(event("provider.failed",_server_stream_aborted=True))
    assert session._stream_buffers[("s","t")]["chunks"]==["qa"]

@pytest.mark.asyncio
async def test_abort_marker_requires_exact_boolean_and_correlated_turn():
    bus,session,_=await harness()
    await seed(bus)
    for payload in [{"_server_stream_aborted":1},
                    {"_server_stream_aborted":True,"attempt_id":"foreign"},
                    {"_server_stream_aborted":True,"_server_durable_turn":True}]:
        await bus.publish(event("provider.failed",**payload))
    await bus.publish(event("provider.failed",turn="other",_server_stream_aborted=True))
    assert ("s","t") in session._stream_buffers
    await bus.publish(event("provider.failed",_server_stream_aborted=True))
    await bus.publish(event("provider.failed",_server_stream_aborted=True))
    assert not session._stream_buffers
