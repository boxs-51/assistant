"""Synthetic canonical media must survive the existing SQL message authority."""
from types import SimpleNamespace
import pytest
from se.src.domain.schemas.event import BaseEvent
from se.src.runtimes.session.runtime import SessionRuntime
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.src.runtimes.agent.contracts.inference import InferenceMessage,InferenceResponse
from se.src.application.messages import CanonicalMessageService
from se.tests.architecture.test_f4_message_asset_integration import _database,_Uow,_seed_asset,_image

class Bus:
    def __init__(self,session):
        self.session=session
        self.events=[]
    async def publish(self,event):
        self.events.append(event)
        handlers={"provider.stream.chunk_emitted":self.session._on_stream_chunk,
                  "provider.stream.completed":self.session._on_stream_completed,
                  "chat.command.persist_structured_direct":self.session._on_stream_completed,
                  "provider.chat.responded":self.session._on_provider_responded}
        if event.event_name in handlers:
            await handlers[event.event_name](event)

async def harness(owner="user-a"):
    engine,factory=await _database()
    await _seed_asset(factory,asset_id="asset-a",owner=owner,filename="real.png",mime_type="image/png")
    service=CanonicalMessageService(lambda:_Uow(factory))
    await service.persist_request_messages(session_id="s",owner_user_id="user-a",
        organization_id=None,turn_id="t",messages=[{"role":"user","content":"qa"}])
    runtime=SessionRuntime()
    runtime.message_service=service
    bus=Bus(runtime)
    runtime.event_bus=bus
    return engine,factory,bus

def event(name,**payload):
    return BaseEvent(event_name=name,session_id="s",turn_id="t",payload=payload)

def part():
    image=_image("asset-a")
    image["data"]["attachment"]["uri"]="asset://asset-a"
    return image

async def readback(factory):
    async with _Uow(factory) as uow:
        rows=await uow.sessions.get_messages_by_session_id("s")
        refs=await uow.assets.list_references_for_file("asset-a")
        return [r.content for r in rows if r.role=="assistant"],refs

@pytest.mark.asyncio
@pytest.mark.parametrize("text",["caption",None])
async def test_native_stream_persists_media_and_reference(text):
    engine,factory,bus=await harness()
    try:
        if text:
            await bus.publish(event("provider.stream.chunk_emitted",chunk={"choices":[{"delta":{"content":text}}]}))
        await bus.publish(event("provider.stream.chunk_emitted",chunk={"choices":[{"delta":{},"finish_reason":"stop"}],
            "metadata":{"content_parts":[part()]}}))
        await bus.publish(event("provider.stream.completed"))
        rows,refs=await readback(factory)
        assert len(rows)==len(refs)==1
        assert rows[0][-1]["data"]["attachment"]["uri"]=="asset://asset-a"
        assert refs[0].content_part_index==(1 if text else 0)
        assert bus.events[-1].event_name=="chat.output.committed"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream",[False,True])
async def test_direct_workflow_preserves_canonical_media(stream):
    engine,factory,bus=await harness()
    try:
        response=InferenceResponse(request_id="r",execution_id="e",iteration=1,provider="qa",model="qa",
            message=InferenceMessage(role="assistant",content=[{"type":"text","text":"caption"},part()]),finish_reason="stop")
        async def execute(**kwargs):return response
        workflow=WorkflowRuntime()
        workflow.container=SimpleNamespace(direct_chat_runtime=SimpleNamespace(execute=execute))
        workflow.event_bus=bus
        await workflow._execute_direct(event("context.event.built",identity={"auth_type":"guest","user_id":"user-a"}),
            {"model":"qa","config":{"stream":stream},"messages":[]})
        rows,refs=await readback(factory)
        assert len(rows)==len(refs)==1
        assert rows[0][1]["data"]["attachment"]["asset_id"]=="asset-a"
        assert bus.events[-1].event_name=="chat.output.committed"
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_foreign_stream_media_must_not_acknowledge_caption_alone():
    engine,factory,bus=await harness(owner="user-b")
    try:
        await bus.publish(event("provider.stream.chunk_emitted",chunk={"choices":[{"delta":{"content":"caption"}}],
            "metadata":{"content_parts":[part()]}}))
        await bus.publish(event("provider.stream.completed"))
        rows,refs=await readback(factory)
        assert not rows and not refs
        assert bus.events[-1].event_name=="chat.output.failed"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_direct_stream_keeps_order_and_does_not_duplicate_text():
    engine,factory,bus=await harness()
    try:
        content=[{"type":"text","text":"before"},part(),{"type":"text","text":"after"}]
        response=InferenceResponse(request_id="r",execution_id="e",iteration=1,provider="qa",model="qa",
            message=InferenceMessage(role="assistant",content=content),finish_reason="stop")
        async def execute(**kwargs):return response
        workflow=WorkflowRuntime()
        workflow.container=SimpleNamespace(direct_chat_runtime=SimpleNamespace(execute=execute))
        workflow.event_bus=bus
        await workflow._execute_direct(event("context.event.built",identity={"auth_type":"guest","user_id":"user-a"}),
            {"model":"qa","config":{"stream":True},"messages":[]})
        rows,refs=await readback(factory)
        assert len(rows)==len(refs)==1
        assert [p["type"] for p in rows[0]]==["text","image","text"]
        assert rows[0][0]["text"]=="before" and rows[0][2]["text"]=="after"
        assert refs[0].content_part_index==1
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_native_raw_media_must_not_acknowledge_caption_alone():
    engine,factory,bus=await harness()
    try:
        raw={"type":"image","data":{"attachment":{"source":"base64","base64_data":"cWE=","mime_type":"image/png"}}}
        await bus.publish(event("provider.stream.chunk_emitted",chunk={"choices":[{"delta":{"content":"caption"}}],
            "metadata":{"content_parts":[raw]}}))
        await bus.publish(event("provider.stream.completed"))
        rows,refs=await readback(factory)
        assert not rows and not refs
        assert bus.events[-1].event_name=="chat.output.failed"
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_stream_sql_failure_has_no_success_terminal():
    engine,factory,bus=await harness()
    try:
        async def fail(*args,**kwargs):return False
        bus.session._persist_assistant_message=fail
        await bus.publish(event("provider.stream.chunk_emitted",chunk={"choices":[{"delta":{"content":"caption"}}],
            "metadata":{"content_parts":[part()]}}))
        await bus.publish(event("provider.stream.completed"))
        rows,refs=await readback(factory)
        assert not rows and not refs
        assert bus.events[-1].event_name=="chat.output.failed"
        assert ("s","t") in bus.session._stream_buffers
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("owner",["user-a","user-b"])
async def test_direct_media_projection_requires_commit_and_canonical_metadata(owner):
    engine,factory,bus=await harness(owner=owner)
    try:
        response=InferenceResponse(request_id="r",execution_id="e",iteration=1,provider="qa",model="qa",
            message=InferenceMessage(role="assistant",content=[part()]),finish_reason="stop")
        async def execute(**kwargs):return response
        workflow=WorkflowRuntime()
        workflow.container=SimpleNamespace(direct_chat_runtime=SimpleNamespace(execute=execute))
        workflow.event_bus=bus
        original=bus.publish
        async def check(event):
            if event.event_name=="provider.stream.chunk_emitted":
                rows,refs=await readback(factory)
                assert len(rows)==len(refs)==1
                attachment=event.payload["chunk"]["metadata"]["content_parts"][0]["data"]["attachment"]
                assert attachment["filename"]=="real.png" and attachment["mime_type"]=="image/png"
            await original(event)
        bus.publish=check
        await workflow._execute_direct(event("context.event.built",identity={"auth_type":"guest","user_id":"user-a"}),
            {"model":"qa","config":{"stream":True},"messages":[]})
        chunks=[e for e in bus.events if e.event_name=="provider.stream.chunk_emitted"]
        assert len(chunks)==(1 if owner=="user-a" else 0)
        assert bus.events[-1].event_name==("chat.output.committed" if owner=="user-a" else "chat.output.failed")
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_native_mirrored_text_is_not_duplicated():
    engine,factory,bus=await harness()
    try:
        await bus.publish(event("provider.stream.chunk_emitted",chunk={
            "choices":[{"delta":{"content":"beforeafter"}}],
            "metadata":{"content_parts":[{"type":"text","text":"before"},part(),{"type":"text","text":"after"}]}}))
        await bus.publish(event("provider.stream.completed"))
        rows,refs=await readback(factory)
        assert [p["type"] for p in rows[0]]==["text","image","text"]
        assert [p["text"] for p in rows[0] if p["type"]=="text"]==["before","after"]
        assert len(refs)==1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("owner",["user-a","user-b"])
async def test_legacy_agent_fallback_never_receives_early_raw_terminal(owner):
    engine,factory,bus=await harness(owner=owner)
    try:
        response=InferenceResponse(request_id="r",execution_id="e",iteration=1,provider="qa",model="qa",
            message=InferenceMessage(role="assistant",content=[part()]),finish_reason="stop")
        async def execute(**kwargs):return response
        workflow=WorkflowRuntime()
        workflow.container=SimpleNamespace(direct_chat_runtime=SimpleNamespace(execute=execute))
        workflow.event_bus=bus
        original=bus.publish
        async def check(event):
            if event.event_name=="provider.stream.completed":
                rows,refs=await readback(factory)
                assert len(rows)==len(refs)==1
            await original(event)
        bus.publish=check
        await workflow._execute_direct(event("context.event.built",identity={"auth_type":"guest","user_id":"user-a"}),
            {"model":"qa","agent_enabled":True,"config":{"stream":True},"messages":[]},
            fallback_notice={"status":"AGENT_FALLBACK"})
        names=[e.event_name for e in bus.events]
        if owner=="user-a":
            assert names==["provider.stream.chunk_emitted","chat.command.persist_structured_direct",
                "provider.stream.chunk_emitted","provider.stream.completed","chat.output.committed"]
        else:
            assert names==["provider.stream.chunk_emitted","chat.command.persist_structured_direct",
                "provider.failed","chat.output.failed"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_real_gateway_sse_dispatcher_and_sql_commit_media():
    import asyncio
    import json
    from se.src.infrastructure.event_bus.registry import EventRegistry
    from se.src.infrastructure.event_bus.bus import EventBus,EventDispatcher
    from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy
    from se.tests.transport.test_p0_02_direct_chat_terminal import StreamRequest,deps
    engine,factory=await _database()
    await _seed_asset(factory,asset_id="asset-a",owner="red01-owner",filename="real.png",mime_type="image/png")
    service=CanonicalMessageService(lambda:_Uow(factory))
    registry=EventRegistry()
    bus=EventBus(registry,{})
    dispatcher=EventDispatcher(registry,bus.queue,
        SimpleNamespace(get_dependency=lambda _:None,event_bus=bus),
        None,lambda:_Uow(factory),max_retries=1)
    session=SessionRuntime()
    await session.initialize(SimpleNamespace(event_bus=bus,uow_factory=lambda:_Uow(factory),
        container=SimpleNamespace(message_service=service)))
    response=InferenceResponse(request_id="r",execution_id="e",iteration=1,provider="qa",model="qa",
        message=InferenceMessage(role="assistant",content=[{"type":"text","text":"caption"},part()]),finish_reason="stop")
    async def execute(**kwargs):return response
    workflow=WorkflowRuntime()
    workflow.container=SimpleNamespace(direct_chat_runtime=SimpleNamespace(execute=execute))
    workflow.event_bus=bus
    ingress=[]
    async def admitted(evt):
        ingress.append(evt)
        await service.persist_request_messages(session_id=evt.session_id,owner_user_id="red01-owner",
            organization_id=None,turn_id=evt.turn_id,messages=evt.payload["request_body"]["messages"])
        await workflow._execute_direct(evt,evt.payload["request_body"])
    bus.subscribe("transport.event.request_received",admitted)
    worker=asyncio.create_task(dispatcher.start())
    stream=None
    try:
        args=deps(bus)
        args["config"].provider.timeout=5
        reply=await chat_completions_proxy(StreamRequest(),**args)
        stream=reply.body_iterator
        assert await asyncio.wait_for(anext(stream),5)==": ping\n\n"
        frame=await asyncio.wait_for(anext(stream),5)
        raw=json.loads(frame.removeprefix("data: ").strip())
        assert raw["turn_id"]==ingress[0].turn_id and raw["session_id"]==ingress[0].session_id
        assert raw["metadata"]["content_parts"][1]["data"]["attachment"]["filename"]=="real.png"
        async with _Uow(factory) as uow:
            rows=await uow.sessions.get_messages_by_session_id(ingress[0].session_id)
            refs=await uow.assets.list_references_for_file("asset-a")
            assert len(rows)==2 and len(refs)==1
            assert refs[0].message_id==rows[-1].id
            assert rows[-1].turn_id==ingress[0].turn_id
        assert await asyncio.wait_for(anext(stream),5)=="data: [DONE]\n\n"
    finally:
        if stream is not None:await stream.aclose()
        await session.stop()
        await dispatcher.shutdown()
        worker.cancel()
        await asyncio.gather(worker,return_exceptions=True)
        await engine.dispose()
