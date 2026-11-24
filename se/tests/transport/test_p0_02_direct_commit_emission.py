"""P0-02 FIX-C: actual SessionRuntime terminal event comes only after output write."""
from datetime import datetime, timezone
import asyncio
import pytest
from sqlalchemy.exc import SQLAlchemyError
from se.src.domain.schemas.event import BaseEvent
from se.src.runtimes.session.runtime import SessionRuntime


class RecordingBus:
    def __init__(self):
        self.events = []
    async def publish(self, event):
        self.events.append(event)
        return True


def provider_event():
    return BaseEvent(
        event_name="provider.chat.responded", session_id="s1", turn_id="t1",
        payload={"response": {"choices": [{
            "index": 0, "message": {"role": "assistant", "content": "answer"}
        }]}}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("committed", [True, False])
async def test_direct_nonstream_terminal_owns_actual_write_outcome(committed):
    runtime = SessionRuntime()
    bus = RecordingBus()
    runtime.event_bus = bus
    writes = []
    async def persist(*args, **kwargs):
        writes.append((args,kwargs))
        return committed
    runtime._persist_assistant_message = persist
    await runtime._on_provider_responded(provider_event())
    assert len(writes)==1
    assert len(bus.events)==1
    expected="chat.output.committed" if committed else "chat.output.failed"
    assert bus.events[0].event_name == expected
    if committed:
        assert bus.events[0].payload["response"]["choices"][0]["message"]["content"]=="answer"
    else:
        assert bus.events[0].payload["error_code"]=="DIRECT_OUTPUT_COMMIT_FAILED"


@pytest.mark.asyncio
@pytest.mark.parametrize("committed", [True, False])
async def test_direct_stream_terminal_follows_actual_write(committed):
    runtime=SessionRuntime()
    bus=RecordingBus()
    runtime.event_bus=bus
    key=("s2","t2")
    runtime._stream_buffers[key]={"chunks":["partial"," answer"],"created_at":datetime.now(timezone.utc)}
    async def persist(*args,**kw):
        assert args[:3] == ("s2","assistant","partial answer")
        return committed
    runtime._persist_assistant_message=persist
    event=BaseEvent(event_name="provider.stream.completed",session_id="s2",turn_id="t2",payload={})
    await runtime._on_stream_completed(event)
    assert len(bus.events)==1
    assert bus.events[0].event_name == ("chat.output.committed" if committed else "chat.output.failed")
    assert (key not in runtime._stream_buffers) is committed


@pytest.mark.asyncio
async def test_direct_sql_exception_never_becomes_success():
    runtime=SessionRuntime()
    bus=RecordingBus()
    runtime.event_bus=bus
    async def persist(*args,**kw):
        raise SQLAlchemyError("synthetic-db-failure")
    runtime._persist_assistant_message=persist
    await runtime._on_provider_responded(provider_event())
    assert len(bus.events)==1
    assert bus.events[0].event_name=="chat.output.failed"
    assert "synthetic-db-failure" not in str(bus.events[0].payload)
