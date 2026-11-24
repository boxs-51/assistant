"""P0-02 RED01: test the ACTUAL Gateway router's reply timing."""
import asyncio
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.session.runtime import SessionRuntime
from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy


RESPONSE = {
    "id":"direct-red01","model":"mock","object":"gateway_response",
    "choices":[{"index":0,"message":{"role":"assistant","content":"fixture"},
                "finish_reason":"stop"}],
    "usage":{},"metadata":{"provider":"mock"},
}


class Request:
    async def json(self):
        return {"model":"mock","messages":[{"role":"user","content":"hello"}],
                "agent_enabled":False,"config":{"stream":False}}
    async def is_disconnected(self):
        return False


def deps(bus):
    return dict(
        identity=Identity(auth_type="guest",user_id="red01-owner"),
        event_bus=bus,
        config=SimpleNamespace(provider=SimpleNamespace(timeout=2)),
        container=SimpleNamespace(connection_runtime=SimpleNamespace(registry=None)),
    )


class Bus:
    """Minimal async EventBus. Ingress publishes before provider handler completion."""
    def __init__(self, *, persistence_delay=False, persistence_fails=False):
        self.handlers = {}
        self.created_session_id = None
        self.tasks = []
        self.persistence_delay = persistence_delay
        self.persistence_fails = persistence_fails
        self.persist_entered = asyncio.Event()
        self.allow_commit = asyncio.Event()
        self.persist_finished = asyncio.Event()
        if persistence_delay:
            session = SessionRuntime()

            async def persistent_write(*args,**kwargs):
                self.persist_entered.set()
                await self.allow_commit.wait()
                self.persist_finished.set()
                result_name = "chat.output.failed" if persistence_fails else "chat.output.committed"
                payload = (
                    {"error":"Persistence unavailable","status_code":503}
                    if persistence_fails else {"response":RESPONSE}
                )
                await self._emit(BaseEvent(
                    event_name=result_name, session_id=self.created_session_id,
                    turn_id=self.turn_id,payload=payload,
                ))
                return not persistence_fails

            session._persist_assistant_message = persistent_write
            self.subscribe("provider.chat.responded",session._on_provider_responded)

    def subscribe(self,name,handler):
        self.handlers.setdefault(name,[]).append(handler)
    def unsubscribe(self,name,handler):
        self.handlers[name].remove(handler)
    async def _emit(self,event):
        await asyncio.gather(*(h(event) for h in list(self.handlers.get(event.event_name,[]))))

    def publish(self,event):
        loop = asyncio.get_running_loop()
        ack = loop.create_future()
        async def route_ingress():
            try:
                if event.event_name == "transport.event.request_received":
                    self.created_session_id = event.session_id
                    self.turn_id = event.turn_id
                    provider_event = BaseEvent(
                        event_name="provider.chat.responded",
                        session_id=event.session_id, turn_id=event.turn_id,
                        payload={"response":RESPONSE},
                    )
                    async def emit_mock_provider_and_committed_output():
                        await self._emit(provider_event)
                        if not self.persistence_delay:
                            # This fake has no SQL UoW; explicitly model the
                            # already-committed output after Provider completion.
                            await self._emit(BaseEvent(
                                event_name="chat.output.committed",
                                session_id=event.session_id,
                                turn_id=event.turn_id,
                                payload={"response": RESPONSE},
                            ))
                    self.tasks.append(asyncio.create_task(emit_mock_provider_and_committed_output()))
                else:
                    await self._emit(event)
                ack.set_result(True)
            except BaseException as error:
                ack.set_exception(error)
        self.tasks.append(asyncio.create_task(route_ingress()))
        return ack


@pytest.mark.asyncio
async def test_c17_gateway_router_cannot_success_before_commit():
    bus = Bus(persistence_delay=True)
    live_request = asyncio.create_task(chat_completions_proxy(Request(),**deps(bus)))
    await asyncio.wait_for(bus.persist_entered.wait(),timeout=3)
    try:
        try:
            premature = await asyncio.wait_for(asyncio.shield(live_request), timeout=0.25)
        except asyncio.TimeoutError:
            pass
        else:
            pytest.fail(f"Gateway replied before assistant SQL commit: {premature!r}")
    finally:
        bus.allow_commit.set()
        await asyncio.wait_for(live_request,timeout=3)
        await asyncio.gather(*bus.tasks,return_exceptions=True)


@pytest.mark.asyncio
async def test_c17_gateway_router_rejects_failed_assistant_persistence():
    bus = Bus(persistence_delay=True,persistence_fails=True)
    live_request = asyncio.create_task(chat_completions_proxy(Request(),**deps(bus)))
    await asyncio.wait_for(bus.persist_entered.wait(),timeout=3)
    bus.allow_commit.set()
    await asyncio.wait_for(bus.persist_finished.wait(),timeout=3)
    try:
        reply = await asyncio.wait_for(live_request,timeout=3)
    except HTTPException as error:
        assert error.status_code >= 400
    else:
        assert False, f"Gateway returned success after SQL failure: {reply!r}"
    finally:
        await asyncio.gather(*bus.tasks,return_exceptions=True)


@pytest.mark.asyncio
async def test_c19_server_created_session_id_is_visible_to_client():
    bus = Bus()
    response = await chat_completions_proxy(Request(),**deps(bus))
    await asyncio.gather(*bus.tasks,return_exceptions=True)
    assert bus.created_session_id
    assert response.get("session_id") == bus.created_session_id, (
        "DIRECT reply did not expose a newly generated canonical Session ID"
    )



class StreamRequest(Request):
    async def json(self):
        data = await super().json()
        data["config"]["stream"] = True
        return data


class ManualStreamBus:
    def __init__(self):
        self.handlers = {}
        self.ingress = []
    def subscribe(self, name, handler):
        self.handlers.setdefault(name,[]).append(handler)
    def unsubscribe(self, name, handler):
        self.handlers[name].remove(handler)
    def publish(self, event):
        self.ingress.append(event)
        ready = asyncio.get_running_loop().create_future()
        ready.set_result(True)
        return ready
    async def emit(self, name, *, session_id, turn_id, payload):
        event = BaseEvent(
            event_name=name, session_id=session_id,
            turn_id=turn_id,payload=payload,
        )
        await asyncio.gather(*(handle(event) for handle in list(self.handlers.get(name,[]))))


@pytest.mark.asyncio
async def test_c17_direct_sse_done_waits_for_persisted_terminal():
    bus = ManualStreamBus()
    response = await chat_completions_proxy(StreamRequest(), **deps(bus))
    stream = response.body_iterator
    assert await asyncio.wait_for(anext(stream), timeout=2) == ": ping\n\n"

    read_chunk = asyncio.create_task(anext(stream))
    await asyncio.sleep(0.02)
    assert bus.ingress, "SSE generator must initiate the request"
    request = bus.ingress[0]
    await bus.emit("provider.stream.chunk_emitted",session_id=request.session_id,
                   turn_id=request.turn_id,payload={
                       "chunk":{"id":"c","model":"mock",
                                "choices":[{"index":0,"delta":{"content":"ok"}}]},
                   })
    chunk = await asyncio.wait_for(read_chunk,timeout=2)
    assert "ok" in chunk

    read_terminal = asyncio.create_task(anext(stream))
    await asyncio.sleep(0.02)
    await bus.emit("provider.stream.completed",session_id=request.session_id,
                   turn_id=request.turn_id,payload={})
    await asyncio.sleep(0.10)
    try:
        assert not read_terminal.done(), (
            "Raw provider.stream.completed must not emit successful [DONE] before SQL commit"
        )
    finally:
        await bus.emit("chat.output.committed",session_id=request.session_id,
                       turn_id=request.turn_id,payload={})
        if not read_terminal.done():
            await asyncio.wait_for(read_terminal,timeout=2)
    assert read_terminal.result() == "data: [DONE]\n\n"



@pytest.mark.asyncio
async def test_c17_direct_sse_failed_commit_emits_error_not_success():
    bus = ManualStreamBus()
    response = await chat_completions_proxy(StreamRequest(), **deps(bus))
    stream = response.body_iterator
    assert await asyncio.wait_for(anext(stream),timeout=2) == ": ping\n\n"

    next_frame = asyncio.create_task(anext(stream))
    await asyncio.sleep(0.02)
    request = bus.ingress[0]
    await bus.emit("provider.stream.completed",
        session_id=request.session_id,turn_id=request.turn_id,payload={})
    await asyncio.sleep(0.08)
    assert not next_frame.done(), "Provider completion is not a committed terminal"

    await bus.emit("chat.output.failed",
        session_id=request.session_id,turn_id=request.turn_id,
        payload={
            "error":"Assistant result could not be committed.",
            "error_code":"DIRECT_OUTPUT_COMMIT_FAILED",
            "status_code":503,"failure_domain":"MESSAGE_PERSISTENCE",
            "retryable":False,
        })
    error_frame = await asyncio.wait_for(next_frame,timeout=2)
    assert "DIRECT_OUTPUT_COMMIT_FAILED" in error_frame
    assert await asyncio.wait_for(anext(stream),timeout=2) == "data: [DONE]\n\n"
