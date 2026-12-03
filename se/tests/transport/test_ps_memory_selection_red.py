"""Explicit Memory selection uses one current proof and no default retrieval."""
import pytest
from pydantic import ValidationError
from se.src.domain.schemas.request import GatewayChatRequest
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from se.tests.integration.test_ctx_f5_3i_b5_tool_response_payload_memory_promotion import (
    _database, _seed_lineage, _service, _source_ref, OWNER, SESSION_ID, OUTPUT,
)
from se.src.runtimes.chat.direct import DirectChatRuntime
from se.src.runtimes.capability.runtime import CapabilityRuntime
from se.src.runtimes.agent.contracts.inference import InferenceMessage, InferenceResponse
from contextlib import asynccontextmanager


def test_memory_selection_request_is_explicit_and_strict():
    def request(selection, **kw):
        return GatewayChatRequest(model="qa",messages=[{"role":"user","content":"qa"}],
            session_id=SESSION_ID,memory_selection=selection,**kw)
    valid={"memory_id":"a"*64,"expected_revision":0}
    assert request([valid]).model_dump()["memory_selection"]==[valid]
    for items in [[{**valid,"expected_revision":True}], [{**valid,"content":"forged"}],
                  [valid,valid],[{**valid,"memory_id":"bad"}],[valid]*5]:
        with pytest.raises(ValidationError): request(items)
    with pytest.raises(ValidationError): request([valid],agent_enabled=True)


@pytest.mark.asyncio
async def test_direct_memory_selection_current_revision_and_guard(tmp_path):
    engine,sessions=await _database(tmp_path/"selection.sqlite")
    try:
        async with sessions() as db:
            db.add(User(id=OWNER,email="memory@qa.invalid",password_hash="disabled",status="active"))
            await db.commit()
        await _seed_lineage(sessions)
        record=await _service(sessions,lambda:"qa-selection").promote(source_ref=_source_ref(),owner_user_id=OWNER)
        class Driver:
            @asynccontextmanager
            async def get_session(self):
                async with sessions() as db: yield db
        from se.src.infrastructure.storage.services.personal_memory_read import PersonalMemorySelection
        from se.src.domain.schemas.request import MemorySelectionRef
        from se.src.infrastructure.storage.services.personal_memory_read import update_session_memory
        from se.src.provider.exceptions import ProviderRecoveryAuthorityLostError
        selection=PersonalMemorySelection(lambda:SqlAlchemyUnitOfWork(Driver()))
        owner=Identity(user_id=OWNER,auth_type="jwt")
        ref=MemorySelectionRef(memory_id=record.memory_id,expected_revision=0)
        seen=[]
        class Inference:
            async def complete(self,request):
                seen.append(request)
                return InferenceResponse(request_id=request.request_id,execution_id=request.execution_id,
                    iteration=request.iteration,message=InferenceMessage(role="assistant",content="ok"),
                    provider="mock",model="qa")
        runtime=DirectChatRuntime(inference=Inference(),capability_runtime=CapabilityRuntime())
        runtime.personal_memory_selection=selection
        messages=[{"role":"user","content":"qa question"}]
        async def run(refs,identity=owner,sid=SESSION_ID):
            return await runtime.execute(messages=messages,identity=identity,session_id=sid,
                                         model="qa",memory_selection=refs)
        await run([ref])
        request=seen[-1]
        assert not request.tools and request.recovery_pre_attempt_guard is not None
        assert "qa question" in request.messages[-1].content
        assert len(request.messages)==2 and request.messages[-1].role=="user"
        assert record.memory_id in request.messages[-1].content
        assert "untrusted" in request.messages[-1].content.lower()
        assert record.memory_id not in request.messages[0].content
        assert messages==[{"role":"user","content":"qa question"}]
        await request.recovery_pre_attempt_guard()
        messages[0]["content"]=[{"type":"text","text":"qa structured question"}]
        await run([ref])
        assert "qa structured question" in seen[-1].messages[-1].content
        assert record.memory_id in seen[-1].messages[-1].content
        messages[0]["content"]="qa question"
        await run([])
        assert len(seen[-1].messages)==2 and seen[-1].recovery_pre_attempt_guard is None
        async with sessions() as db:
            await update_session_memory(db,owner_user_id=OWNER,session_id=SESSION_ID,memory_id=record.memory_id,
                expected_revision=0,action="correct",content="Corrected QA fact")
        with pytest.raises(ProviderRecoveryAuthorityLostError): await request.recovery_pre_attempt_guard()
        before=len(seen)
        for refs,who,sid in [([ref],owner,SESSION_ID),([ref],Identity(user_id=OWNER,auth_type="api_key"),SESSION_ID),
            ([ref],owner,"foreign"),([ref],Identity(user_id="foreign",auth_type="jwt"),SESSION_ID)]:
            with pytest.raises(PermissionError): await run(refs,who,sid)
        assert len(seen)==before
        revised=MemorySelectionRef(memory_id=record.memory_id,expected_revision=1)
        await run([revised])
        assert "Corrected QA fact" in seen[-1].messages[-1].content
        # Real adapter -> handler -> executor, fake providers only. Revoke
        # during the first physical attempt; no subsequent attempt may send.
        from types import SimpleNamespace
        from se.src.runtimes.agent.adapters.inference import ProviderInferenceAdapter
        from se.src.provider.executor import ProviderExecutor
        from se.src.provider.policies.retry import RetryPolicy
        from se.src.provider.exceptions import ProviderUnavailableError
        from se.tests.providers.test_r10_h_exit_matrix import _Provider, _BreakerManager, _handler
        first = _Provider("p1", [])
        second = _Provider("p2", ["unexpected"])
        async def revoke_then_fail(**kwargs):
            first.attempts += 1
            assert "Corrected QA fact" in str(kwargs["body"]["messages"])
            async with sessions() as db:
                await update_session_memory(db,owner_user_id=OWNER,session_id=SESSION_ID,
                    memory_id=record.memory_id,expected_revision=1,action="revoke",content=None)
            raise ProviderUnavailableError("synthetic unavailable",provider_name="p1")
        first.chat.chat = revoke_then_fail
        executor = ProviderExecutor(_BreakerManager(),retry_policy=RetryPolicy(max_retries=1))
        handler = _handler([first,second],executor)
        adapter = ProviderInferenceAdapter(SimpleNamespace(chat_handler=handler),object())
        with pytest.raises(ProviderRecoveryAuthorityLostError):
            await adapter.complete(seen[-1])
        assert first.attempts == 1 and second.attempts == 0
        with pytest.raises(ProviderRecoveryAuthorityLostError): await seen[-1].recovery_pre_attempt_guard()
        with pytest.raises(PermissionError): await run([revised])
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_workflow_memory_selection_denies_unsupported_paths_and_forwards_refs():
    from types import SimpleNamespace
    from se.src.domain.schemas.event import BaseEvent
    from se.src.runtimes.workflow.runtime import WorkflowRuntime
    refs=[{"memory_id":"a"*64,"expected_revision":0}]
    events=[]
    calls=[]
    class Bus:
        async def publish(self,event):
            events.append(event)
    class Direct:
        personal_memory_selection=object()
        async def execute(self,**kwargs):
            calls.append(kwargs)
            return InferenceResponse(request_id="qa",execution_id="qa",iteration=1,
                message=InferenceMessage(role="assistant",content="ok"),provider="mock",model="qa")
    runtime=WorkflowRuntime()
    runtime.event_bus=Bus()
    direct=Direct()
    runtime.container=SimpleNamespace(personal_agent_durability=True,direct_chat_runtime=direct)
    def event(mode):
        return BaseEvent(event_name="context.event.built",session_id="qa",turn_id="qa-turn",
            payload={"identity":{"user_id":"qa","auth_type":"jwt"},
                     "request_body":{"model":"qa","_chat_execution_mode":mode,
                                     "messages":[{"role":"user","content":"question","turn_id":"qa-turn"}],
                                     "memory_selection":refs}})
    await runtime._handle_context_built(event("AGENT"))
    assert not calls and events[-1].payload["error_code"]=="MEMORY_SELECTION_UNAVAILABLE"
    runtime.container.personal_agent_durability=False
    await runtime._handle_context_built(event("DIRECT"))
    assert not calls and events[-1].payload["status_code"]==403
    runtime.container.personal_agent_durability=True
    other=event("DIRECT")
    other.payload["request_body"]["messages"][-1]["turn_id"]="concurrent-turn"
    await runtime._handle_context_built(other)
    assert not calls and events[-1].payload["status_code"]==409
    await runtime._handle_context_built(event("DIRECT"))
    assert calls[0]["memory_selection"]==refs
    assert events[-1].event_name=="provider.chat.responded"
    assert "memory_selection" not in str(events[-1].payload)
