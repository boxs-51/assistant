"""Composed signed HTTP Memory selection on actual isolated SQLiteDriver."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from se.tests.e2e.test_sbx3_direct_capability_real_jwt_auth import real_jwt_gateway,_MEMBER_ID
from se.tests.integration import test_ctx_f5_3i_b5_tool_response_payload_memory_promotion as lineage
from se.src.infrastructure.event_bus.bus import EventBus,EventDispatcher
from se.src.infrastructure.event_bus.registry import EventRegistry
from se.src.infrastructure.storage.services.personal_memory_read import PersonalMemorySelection
from se.src.kernel.base import RuntimeContext
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.src.runtimes.session.runtime import SessionRuntime
from se.src.runtimes.context.runtime import ContextRuntime
from se.src.runtimes.chat.direct import DirectChatRuntime
from se.src.runtimes.agent.contracts.inference import InferenceMessage,InferenceResponse
from se.src.transport.gateway.api.v1 import chat_router,session_router
from se.src.domain.schemas.message import decode_persisted_message_content


@pytest.mark.asyncio
async def test_signed_http_selected_turn_commits_only_original_question(real_jwt_gateway,monkeypatch):
    await _check_selected_turn(real_jwt_gateway,monkeypatch,correct=False)


@pytest.mark.asyncio
async def test_signed_http_corrected_revision_lifecycle(real_jwt_gateway,monkeypatch):
    await _check_selected_turn(real_jwt_gateway,monkeypatch,correct=True)


async def _check_selected_turn(real_jwt_gateway,monkeypatch,*,correct):
    g=real_jwt_gateway
    c=g.app.state.container
    monkeypatch.setattr(lineage,"OWNER",_MEMBER_ID)
    @asynccontextmanager
    async def sessions():
        async with g.uow_factory() as uow:
            yield uow.session
    await lineage._seed_lineage(sessions)
    record=await lineage._service(sessions,lambda:"qa-composed").promote(
        source_ref=lineage._source_ref(),owner_user_id=_MEMBER_ID)
    sid=lineage.SESSION_ID
    requests_seen=[]
    class Inference:
        async def complete(self,request):
            if request.recovery_pre_attempt_guard:
                await request.recovery_pre_attempt_guard()
            requests_seen.append(request)
            return InferenceResponse(request_id=request.request_id,execution_id=request.execution_id,
                iteration=request.iteration,message=InferenceMessage(role="assistant",content="qa answer"),
                provider="offline",model="qa",finish_reason="stop")
    c.uow_factory=g.uow_factory
    c.personal_agent_durability=True
    c.config.provider=SimpleNamespace(timeout=30)
    c.config.gateway=SimpleNamespace(response_hard_timeout_seconds=60,response_idle_timeout_seconds=60)
    c.direct_chat_runtime=DirectChatRuntime(inference=Inference(),capability_runtime=g.runtime)
    c.direct_chat_runtime.personal_memory_selection=PersonalMemorySelection(g.uow_factory)
    registry=EventRegistry()
    bus=EventBus(registry,{})
    c.event_bus=bus
    c.get_dependency=lambda _:None
    dispatcher=EventDispatcher(registry,bus.queue,c,None,g.uow_factory,max_retries=1)
    context=RuntimeContext(kernel=None,container=c,config=c.config,logger=None,
        event_bus=bus,storage=object(),uow_factory=g.uow_factory,http_client=None)
    runtimes=[WorkflowRuntime(),SessionRuntime(),ContextRuntime()]
    for runtime in runtimes: await runtime.initialize(context)
    worker=asyncio.create_task(dispatcher.start())
    g.app.include_router(chat_router.router)
    g.app.include_router(session_router.router)
    async def history():
        async with g.uow_factory() as uow:
            rows=await uow.sessions.get_messages_by_session_id(sid)
            return [(row.role,decode_persisted_message_content(row.content),row.turn_id) for row in rows]
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=g.app),base_url="http://testserver") as http:
            path="/v1/chat/completions"
            memory_path=f"/v1/sessions/{sid}/memory/{record.memory_id}"
            headers=g.headers("member")
            detail=await http.get(memory_path,headers=headers)
            assert detail.status_code==200
            assert detail.json()["revision"]==0
            assert (await http.get(memory_path,headers=g.headers("admin"))).status_code==404
            body={"model":"qa","session_id":sid,"messages":[{"role":"user","content":"qa question"}],
                  "config":{"stream":True},
                  "memory_selection":[{"memory_id":record.memory_id,"expected_revision":0}]}
            denied=await http.post(path,headers=g.headers("admin"),json={**body,"config":{"stream":False}})
            assert denied.status_code==403 and not requests_seen
            assert await history()==[]
            revision=0
            correction="Owner corrected QA reference"
            if correct:
                original_digest=detail.json()["original_content_digest"]
                corrected=await http.patch(memory_path,headers=headers,json={
                    "expected_revision":0,"action":"correct","content":correction})
                assert corrected.status_code==200 and corrected.json()["revision"]==1
                fresh=await http.get(memory_path,headers=headers)
                assert fresh.status_code==200
                assert fresh.json()["state"]=="CORRECTED" and fresh.json()["content"]==correction
                assert fresh.json()["original_content_digest"]==original_digest
                stale=await http.post(path,headers=headers,json={**body,"config":{"stream":False}})
                assert stale.status_code==403 and not requests_seen and await history()==[]
                revision=1
                body["memory_selection"][0]["expected_revision"]=revision
            accepted=await asyncio.wait_for(http.post(path,headers=headers,json=body),timeout=80)
            assert accepted.status_code==200 and "[DONE]" in accepted.text
            assert "qa answer" in accepted.text and "error_code" not in accepted.text,accepted.text
            assert len(requests_seen)==1
            assert record.memory_id in requests_seen[0].messages[-1].content
            if correct:
                assert correction in requests_seen[0].messages[-1].content
            assert not requests_seen[0].tools
            rows=await history()
            assert len(rows)==2
            assert rows[0][:2]==("user","qa question") and rows[1][:2]==("assistant","qa answer")
            assert rows[0][2]==rows[1][2] and rows[0][2]
            assert record.memory_id not in str(rows)
            if correct:
                assert correction not in str(rows)
            revoked=await http.patch(memory_path,headers=headers,json={"expected_revision":revision,"action":"revoke"})
            assert revoked.status_code==200 and revoked.json()["state"]=="REVOKED"
            assert revoked.json()["revision"]==revision+1
            assert (await http.get(memory_path,headers=headers)).status_code==404
            denied=await http.post(path,headers=headers,json={**body,"config":{"stream":False}})
            assert denied.status_code==403 and len(requests_seen)==1 and await history()==rows
            ordinary={k:v for k,v in body.items() if k!="memory_selection"}
            ordinary["messages"]=[{"role":"user","content":"ordinary question"}]
            response=await asyncio.wait_for(http.post(path,headers=headers,json=ordinary),timeout=80)
            assert "qa answer" in response.text and "error_code" not in response.text
            assert len(requests_seen)==2 and record.memory_id not in str(requests_seen[-1].messages)
    finally:
        worker.cancel()
        await asyncio.gather(worker,return_exceptions=True)
        await dispatcher.shutdown()
