"""LEGACY Agent final output through real Workflow and SQL message authority."""
from types import SimpleNamespace
import pytest
from sqlalchemy.exc import SQLAlchemyError
from se.src.domain.schemas.agent import AgentDefinition
from se.src.runtimes.agent.contracts.result import AgentExecutionResult
from se.src.runtimes.agent.contracts.loop import AgentLoopState
from se.src.runtimes.agent.contracts.inference import InferenceMessage
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.tests.transport.test_ps_p1_multimodal_persistence_red import harness,event,part,readback

async def execute_agent(bus,stream,content,variant="valid",ingress=None):
    agent=AgentDefinition(name="qa-agent",goal="qa",instruction="qa")
    async def execute(context):
        return AgentExecutionResult(execution_id=context.execution_id if variant!="stale" else "other",
            agent_id=context.agent_id,state=AgentLoopState.FAILED if variant=="failed" else AgentLoopState.COMPLETED,
            final_message=InferenceMessage(role="assistant",content=content))
    workflow=WorkflowRuntime()
    workflow.container=SimpleNamespace(agent_registry=SimpleNamespace(get=lambda _:agent),
        agent_runtime=SimpleNamespace(execute=execute))
    workflow.event_bus=bus
    await workflow._execute_agent(ingress or event("context.event.built",identity={"auth_type":"guest","user_id":"user-a"}),
        {"agent_id":agent.name,"model":"qa","config":{"stream":stream},"messages":[{"role":"user","content":"qa"}]})

@pytest.mark.asyncio
@pytest.mark.parametrize("stream",[True,False])
@pytest.mark.parametrize("mode",["valid","foreign","sql_error","stale","failed"])
async def test_agent_final_sql_and_transport_truth(stream,mode):
    engine,factory,bus=await harness(owner="user-b" if mode=="foreign" else "user-a")
    try:
        if mode=="sql_error":
            async def fail(*a,**k):raise SQLAlchemyError("synthetic-private")
            bus.session._persist_assistant_message=fail
        original=bus.publish
        public=[]
        async def publish(evt):
            if evt.event_name=="chat.command.persist_legacy_agent_final":
                bus.events.append(evt)
                await bus.session._on_stream_completed(evt)
                return
            if evt.event_name in {"provider.stream.chunk_emitted","provider.stream.completed","provider.chat.responded"}:
                rows,refs=await readback(factory)
                public.append((evt,len(rows),len(refs)))
            await original(evt)
        bus.publish=publish
        await execute_agent(bus,stream,[{"type":"text","text":"before"},part(),{"type":"text","text":"after"}],
            variant=mode)
        rows,refs=await readback(factory)
        if mode=="valid":
            assert len(rows)==len(refs)==1
            assert [p["type"] for p in rows[0]]==["text","image","text"]
            assert refs[0].content_part_index==1
            assert all((r,n)==(1,1) for _,r,n in public)
            if stream:
                assert [e.event_name for e,_,_ in public]==["provider.stream.chunk_emitted","provider.stream.completed"]
                content=public[0][0].payload["chunk"]["metadata"]["content_parts"]
            else:
                assert len(public)==1
                content=public[0][0].payload["response"]["choices"][0]["message"]["content"]
            assert content==rows[0]
        else:
            assert not rows and not refs and not public
            assert any(e.event_name=="provider.failed" for e in bus.events)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream",[True,False])
@pytest.mark.parametrize("foreign",[False,True])
async def test_actual_gateway_legacy_agent_final(stream,foreign):
    import asyncio,json
    from fastapi import HTTPException
    from se.src.infrastructure.event_bus.registry import EventRegistry
    from se.src.infrastructure.event_bus.bus import EventBus,EventDispatcher
    from se.src.runtimes.session.runtime import SessionRuntime
    from se.src.application.messages import CanonicalMessageService
    from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy
    from se.tests.transport.test_p0_02_direct_chat_terminal import deps
    from se.tests.architecture.test_f4_message_asset_integration import _database,_Uow,_seed_asset
    engine,factory=await _database()
    await _seed_asset(factory,asset_id="asset-a",owner="other" if foreign else "red01-owner",
        filename="real.png",mime_type="image/png")
    service=CanonicalMessageService(lambda:_Uow(factory))
    registry=EventRegistry()
    bus=EventBus(registry,{})
    dispatcher=EventDispatcher(registry,bus.queue,SimpleNamespace(get_dependency=lambda _:None,event_bus=bus),
        None,lambda:_Uow(factory),max_retries=1)
    session=SessionRuntime()
    await session.initialize(SimpleNamespace(event_bus=bus,uow_factory=lambda:_Uow(factory),
        container=SimpleNamespace(message_service=service)))
    ingress=[]
    async def admitted(evt):
        ingress.append(evt)
        await service.persist_request_messages(session_id=evt.session_id,owner_user_id="red01-owner",
            organization_id=None,turn_id=evt.turn_id,messages=evt.payload["request_body"]["messages"])
        await execute_agent(bus,stream,[{"type":"text","text":"caption"},part()],ingress=evt)
    bus.subscribe("transport.event.request_received",admitted)
    worker=asyncio.create_task(dispatcher.start())
    class Request:
        async def json(self):
            return {"model":"qa","agent_enabled":True,"agent_id":"qa-agent",
                "messages":[{"role":"user","content":"qa"}],"config":{"stream":stream}}
        async def is_disconnected(self):return False
    iterator=None
    try:
        if not stream and foreign:
            with pytest.raises(HTTPException) as err:
                await asyncio.wait_for(chat_completions_proxy(Request(),**deps(bus)),5)
            assert err.value.status_code==503
        else:
            reply=await asyncio.wait_for(chat_completions_proxy(Request(),**deps(bus)),5)
            if stream:
                iterator=reply.body_iterator
                assert await asyncio.wait_for(anext(iterator),5)==": ping\n\n"
                frame=await asyncio.wait_for(anext(iterator),5)
                raw=json.loads(frame.removeprefix("data: ").strip())
                if foreign:assert raw["error_code"]=="AGENT_OUTPUT_COMMIT_FAILED"
                else:
                    assert raw["turn_id"]==ingress[0].turn_id and raw["session_id"]==ingress[0].session_id
                    assert raw["metadata"]["content_parts"][1]["data"]["attachment"]["filename"]=="real.png"
                assert await asyncio.wait_for(anext(iterator),5)=="data: [DONE]\n\n"
            else:assert reply["choices"][0]["message"]["content"][1]["data"]["attachment"]["filename"]=="real.png"
        async with _Uow(factory) as uow:
            rows=await uow.sessions.get_messages_by_session_id(ingress[0].session_id)
            refs=await uow.assets.list_references_for_file("asset-a")
            assert len(rows)==(1 if foreign else 2)
            assert len(refs)==(0 if foreign else 1)
            if not foreign:assert refs[0].message_id==rows[-1].id
    finally:
        if iterator is not None:await iterator.aclose()
        await session.stop()
        await dispatcher.shutdown()
        worker.cancel()
        await asyncio.gather(worker,return_exceptions=True)
        await engine.dispose()
