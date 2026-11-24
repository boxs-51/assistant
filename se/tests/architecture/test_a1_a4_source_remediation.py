"""A1-A4 source-only independent RED oracles; no PostgreSQL or external tool."""
from __future__ import annotations

import pytest
from se.src.application.messages import MessageStaleExecutionError
from se.tests.architecture.test_s_freeze01_durable_terminal import _setup, ATTEMPT
from se.tests.architecture.test_s_freeze02_recovery_binding import seed_activation

@pytest.mark.asyncio
async def test_a1_stale_same_execution_cannot_obtain_recovery_epoch():
    engine, factory, svc, req, grant = await _setup()
    try:
        activation = await seed_activation(factory, req)
        epoch = await svc.attach_recovered_execution(
            session_id=req["session_id"], turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"], organization_id="synthetic-org",
            agent_id=req["agent_id"], expected_chat_execution_epoch=1,
            activation=activation, require_grant_epoch=True,
        )
        assert epoch == 2
        with pytest.raises(MessageStaleExecutionError):
            await svc.claim_execution(
                session_id=req["session_id"], turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"], organization_id="synthetic-org",
                agent_id=req["agent_id"], execution_id="exec-A",
                require_grant_epoch=True,
            )
        with pytest.raises(MessageStaleExecutionError):
            await svc.persist_message(
                session_id=req["session_id"], turn_id=req["turn_id"],
                role="assistant", content="stale same ID", durable_output=True,
                execution_id="exec-A", execution_epoch=2, attempt_id=ATTEMPT,
                require_grant_epoch=True,
            )
        with pytest.raises(MessageStaleExecutionError):
            await svc.persist_execution_terminal(
                session_id=req["session_id"], turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],
                execution_id="exec-A", execution_epoch=2,
                terminal_state="FAILED", failure_code="AGENT_TASK_TIMEOUT",
                failure_status_code=504, attempt_id=ATTEMPT,
                require_grant_epoch=True,
            )
        # The R12 owner can commit only with the explicit caller witness.
        result = await svc.persist_message(
            session_id=req["session_id"], turn_id=req["turn_id"],
            role="assistant", content="authorized recovery",
            durable_output=True, execution_id="exec-A", execution_epoch=2,
            attempt_id=ATTEMPT, require_grant_epoch=True,
            recovery_claim_id=activation.claim_id,
            recovery_lease_generation=activation.lease_generation,
            recovery_owner_instance_id=activation.activation_owner_instance_id,
        )
        assert result is not None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("state,status,code",[
    ("42501",503,"SQL_ROLE_PRIVILEGE_UNAVAILABLE"),
    ("40P01",503,"SQL_TRANSACTION_CONFLICT"),
    ("PZ204",409,"GRANT_REASSIGNMENT_BLOCKED"),
])
async def test_a2_gateway_status_and_preflight_sql_errors_are_sanitized(
    monkeypatch,state,status,code,
):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from se.src.domain.schemas.request import GatewayChatRequest
    from se.src.domain.schemas.identity import Identity
    from se.src.transport.gateway.api.v1 import chat_router
    from se.tests.architecture.test_s_freeze03_sql_contract import pg_error
    async def fail(self,**kwargs):raise pg_error(state)
    monkeypatch.setattr(chat_router.ChatTurnStatusService,"find",fail)
    payload=GatewayChatRequest(model="synthetic",messages=[
        {"role":"user","content":"probe"}
    ],agent_enabled=True)
    identity=Identity(auth_type="jwt",user_id="synthetic",
                      organization_id="synthetic-org")
    req=SimpleNamespace(headers=SimpleNamespace(
        getlist=lambda name:["A"*24
        ] if name=="Idempotency-Key" else []))
    settings=SimpleNamespace(
        selection_policy=SimpleNamespace(mode="ENFORCED"),
        durable_turn_writer_enabled=True,
        post_audit_lifecycle_enabled=True,
    )
    config=SimpleNamespace(agent=settings)
    container=SimpleNamespace(
        chat_grant_epoch_authority=object(),
        uow_factory=lambda:pytest.fail("No Agent/Tool/SQL write during lookup"),
    )
    for fn in (
        lambda:chat_router._durable_http_idempotency_preflight(
            req,payload,identity,config,container),
        lambda:chat_router.durable_chat_turn_status(
            req,identity,config,container),
    ):
        with pytest.raises(HTTPException) as caught:
            await fn()
        assert caught.value.status_code==status
        assert caught.value.detail["error_code"]==code
        assert "SENSITIVE" not in str(caught.value.detail)


@pytest.mark.asyncio
@pytest.mark.parametrize("status,semantic",[
    (200,"committed"),(202,"pending"),(504,"failed"),
])
async def test_a3_streaming_replay_preserves_sse_transport_no_agent(
    monkeypatch,status,semantic,
):
    from types import SimpleNamespace
    from fastapi.responses import StreamingResponse
    from se.src.domain.schemas.request import GatewayChatRequest
    from se.src.domain.schemas.identity import Identity
    from se.src.transport.gateway.api.v1 import chat_router
    from se.src.application.messages.status import DurableTurnStatus
    from se.src.application.messages.response import failed_detail
    prior=DurableTurnStatus(status,({
        "status":"OUTPUT_COMMITTED",
        "session_id":"s","turn_id":"t",
        "response":{
            "object":"gateway_response","id":"message-123",
            "choices":[{"index":0,"message":{"role":"assistant",
                        "content":"replayed"},"finish_reason":"stop"}],
        },
    } if status==200 else {
        "status":("PENDING_OR_RECOVERABLE" if status==202 else "FAILED"),
        "session_id":"s","turn_id":"t",
        **({"detail":failed_detail("AGENT_TASK_TIMEOUT","exec-A")}
           if status==504 else {}),
    }))
    async def find(self,**kwargs):return prior
    monkeypatch.setattr(chat_router.ChatTurnStatusService,"find",find)
    payload=GatewayChatRequest.model_validate({
        "model":"synthetic","messages":[{"role":"user","content":"test"}],
        "agent_enabled":True,"config":{"stream":True}
    })
    identity=Identity(auth_type="jwt",user_id="synthetic",
                      organization_id="synthetic-org")
    req=SimpleNamespace(headers=SimpleNamespace(getlist=lambda n:["A"*24]))
    conf=SimpleNamespace(agent=SimpleNamespace(
        selection_policy=SimpleNamespace(mode="ENFORCED"),
        durable_turn_writer_enabled=True,post_audit_lifecycle_enabled=True,
    ))
    container=SimpleNamespace(chat_grant_epoch_authority=object(),
                              uow_factory=lambda:pytest.fail("No re-execute"))
    replay,proof=await chat_router._durable_http_idempotency_preflight(
        req,payload,identity,conf,container)
    assert proof is None
    assert isinstance(replay,StreamingResponse)
    assert replay.media_type=="text/event-stream"
    frames=[frame async for frame in replay.body_iterator]
    assert frames and all(frame.endswith("\n\n") for frame in frames)
    output="".join(frames)
    assert "data: " in output
    assert (("data: [DONE]" in output) == (status != 202))
    if semantic=="committed":assert "replayed" in output
    if semantic=="failed":assert "AGENT_TASK_TIMEOUT" in output


@pytest.mark.asyncio
@pytest.mark.parametrize("turn_state",["RUNNING","WAITING_FOR_CONNECTION"])
async def test_a4_long_lived_execution_remains_pollable_without_re_admission(
    turn_state,
):
    from datetime import datetime,timedelta,timezone
    from sqlalchemy import select,update
    from se.src.application.messages.status import ChatTurnStatusService
    from se.src.application.messages.retention import ChatIdempotencyRetention
    from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
        ChatRequestIdempotency, ChatTurnReceipt,
    )
    from se.tests.architecture.test_f4_message_asset_integration import _Uow
    engine,factory,svc,req,grant=await _setup()
    try:
        if turn_state=="WAITING_FOR_CONNECTION":
            await svc.persist_execution_terminal(
                session_id=req["session_id"],turn_id=req["turn_id"],
                owner_user_id=req["owner_user_id"],execution_id="exec-A",
                execution_epoch=1,terminal_state=turn_state,
                attempt_id=ATTEMPT,require_grant_epoch=True)
        async with _Uow(factory) as uow:
            await uow.session.execute(
                update(ChatRequestIdempotency).values(
                    expires_at=datetime.now(timezone.utc)-timedelta(days=9)
                ))
            await uow.commit()
        read=lambda:ChatTurnStatusService(
            lambda:_Uow(factory),grant).find(
                owner_user_id=req["owner_user_id"],
                organization_id="synthetic-org",
                key_digest=req["idempotency_key_digest"])
        current=await read()
        assert current.status_code==202
        assert current.body["status"] in {
            "PENDING_OR_RECOVERABLE","WAITING_FOR_CONNECTION",
        }
        gc=ChatIdempotencyRetention(lambda:_Uow(factory))
        assert await gc.tombstone_expired(limit=10)==0
        async with _Uow(factory) as uow:
            assert (await uow.session.execute(
                select(ChatRequestIdempotency))).scalar_one().tombstoned_at is None
        await svc.persist_execution_terminal(
            session_id=req["session_id"],turn_id=req["turn_id"],
            owner_user_id=req["owner_user_id"],execution_id="exec-A",
            execution_epoch=1,terminal_state="FAILED",
            failure_code="AGENT_TASK_TIMEOUT",failure_status_code=504,
            attempt_id=ATTEMPT,require_grant_epoch=True)
        assert (await read()).status_code==410
        assert await gc.tombstone_expired(limit=10)==1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_a2_dispatcher_dlq_redacts_event_payload_and_exception(
    monkeypatch,
):
    import asyncio, json
    from types import SimpleNamespace
    from se.src.domain.schemas.event import BaseEvent
    from se.src.infrastructure.event_bus import bus as busmod
    logs = []
    class Log:
        def error(self,message,**kwargs): logs.append((message,kwargs))
        def critical(self,message,**kwargs): logs.append((message,kwargs))
        def info(self,*args,**kwargs): pass
        def warning(self,*args,**kwargs): pass
    monkeypatch.setattr(busmod,"logger",Log())
    published=[]
    def publish(event):
        published.append(event)
        future=asyncio.get_running_loop().create_future()
        future.set_result(True)
        return future
    deps=SimpleNamespace(get_dependency=lambda _:None,
        event_bus=SimpleNamespace(publish=publish))
    dispatcher=busmod.EventDispatcher(SimpleNamespace(),
        asyncio.PriorityQueue(),deps,None,None,max_retries=1)
    evt=BaseEvent(event_name="transport.event.request_received",
        session_id="s",payload={"context":"PRIVATE_MARKER"})
    async def handler(_event):
        raise RuntimeError("PRIVATE_EXCEPTION_MARKER")
    with pytest.raises(RuntimeError):
        await dispatcher._execute_handler(handler,evt)
    assert len(published)==1
    assert published[0].event_name=="system.event.failed"
    assert "PRIVATE_MARKER" not in json.dumps(published[0].payload)
    assert "PRIVATE_EXCEPTION_MARKER" not in str(logs)
    assert all(not kw.get("exc_info") for _,kw in logs)
