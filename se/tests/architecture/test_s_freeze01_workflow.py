"""S-FREEZE-01 Workflow unit oracles; no PostgreSQL/Agent execution."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import pytest

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.resolver import AgentSelection
from se.src.runtimes.workflow import runtime as workflow_module
from se.src.runtimes.workflow.runtime import WorkflowRuntime

ATTEMPT="11111111-1111-4111-8111-111111111111"

async def _invoke(
    monkeypatch, *, waiting: bool, claim_error=None, registry_error=None,
    selection_error=None,
):
    steps=[]
    runtime=WorkflowRuntime()
    identity=Identity(auth_type="jwt",user_id="synthetic",organization_id="synthetic-org")
    selection=AgentSelection(agent_id="agent-coordinator",source="SERVER_DEFAULT")
    def select(*_args):
        if selection_error is not None:
            raise selection_error
        return selection, identity, True
    runtime._select_authorized_agent=select
    runtime._selection_policy=lambda: SimpleNamespace(mode="ENFORCED", version="mod01-s2-v1")
    runtime._policy_fingerprint=lambda _: "pinned"
    async def publish(event):
        steps.append(("event",event.event_name,event.payload))
        return True
    runtime.event_bus=SimpleNamespace(publish=AsyncMock(side_effect=publish))
    async def claimed(**kw):
        steps.append(("SQL_claim",kw["execution_id"]))
        if claim_error is not None:
            raise claim_error
        return 1
    async def persist(**kw):
        steps.append(("SQL_terminal",kw["terminal_state"]))
    class Dispatcher:
        def __init__(self,*args,**kwargs): pass
        async def drain_once(self,**kwargs):
            steps.append(("outbox_drain",kwargs["limit"]))
            return 1
    monkeypatch.setattr(workflow_module,"ChatOutputOutboxDispatcher",Dispatcher)
    monkeypatch.setattr(workflow_module,"build_waiting_ticket_payload",
                        lambda execution,checkpoint,pending:{"auto_resume_allowed":False})
    async def execute(context):
        return SimpleNamespace(
            execution_id=context.execution_id,
            error_code="WAITING_FOR_CONNECTION" if waiting else "AGENT_TASK_TIMEOUT",
            final_message=None,error_message="synthetic",
            failure_domain="AGENT",retryable=True)
    service=SimpleNamespace(
        claim_execution=AsyncMock(side_effect=claimed),
        persist_execution_terminal=AsyncMock(side_effect=persist))
    store=SimpleNamespace(
        load_current_checkpoint=AsyncMock(return_value=SimpleNamespace(checkpoint_id="cp")),
        load_checkpoint_pending_invocations=AsyncMock(return_value=[]),
        load_execution=AsyncMock(return_value=SimpleNamespace()))
    runtime.container=SimpleNamespace(
        config=SimpleNamespace(agent=SimpleNamespace(post_audit_lifecycle_enabled=True)),
        agent_registry=SimpleNamespace(get=Mock(
            return_value=SimpleNamespace(name="agent-coordinator"),
            side_effect=registry_error,
        )),
        message_service=service,agent_runtime=SimpleNamespace(execute=AsyncMock(side_effect=execute)),
        agent_execution_supervisor=None,agent_durable_store=store,
        uow_factory=Mock(),chat_grant_epoch_authority=Mock())
    event=BaseEvent(event_name="context.event.built",session_id="session",
        turn_id="turn",payload={
            "identity":identity.model_dump(),
            "_server_route":{"enforced":True,"agent_id":"agent-coordinator",
                             "source":"SERVER_DEFAULT","policy_fingerprint":"pinned"},
            "_server_durable_turn":True,
            "_server_idempotency":{"attempt_id":ATTEMPT},
        })
    await runtime._execute_agent(event,{
        "messages":[{"role":"user","content":"synthetic"}],
        "config":{"stream":False},"model":"synthetic",
    })
    return steps,service

@pytest.mark.asyncio
async def test_waiting_sql_commit_precedes_correlated_202_not_raw_provider(monkeypatch):
    steps,service=await _invoke(monkeypatch,waiting=True)
    assert [s[0] for s in steps].count("SQL_terminal")==1
    assert steps.index(("SQL_terminal","WAITING_FOR_CONNECTION")) < next(
        i for i,s in enumerate(steps) if s[:2]==("event","chat.request.pending"))
    events=[s for s in steps if s[0]=="event"]
    assert events[-1][2]["attempt_id"]==ATTEMPT
    assert events[-1][2]["status"]=="WAITING_FOR_CONNECTION"
    assert not any(s[1] in {"provider.chat.responded","provider.failed"} for s in events)

@pytest.mark.asyncio
async def test_claimed_failure_commits_sql_then_outbox_no_raw_failure(monkeypatch):
    steps,service=await _invoke(monkeypatch,waiting=False)
    assert steps.index(("SQL_terminal","FAILED")) < steps.index(("outbox_drain",25))
    assert not any(s[0]=="event" and s[1]=="provider.failed" for s in steps)
    args=service.persist_execution_terminal.await_args.kwargs
    assert args["attempt_id"]==ATTEMPT
    assert args["failure_code"]=="AGENT_TASK_TIMEOUT"
    assert args["failure_status_code"]==504


@pytest.mark.asyncio
async def test_session_cannot_publish_failed_terminal_without_sql_commit():
    from se.src.runtimes.session.runtime import SessionRuntime
    runtime=SessionRuntime()
    runtime._post_audit_lifecycle_enabled=lambda: True
    service=SimpleNamespace(persist_execution_terminal=AsyncMock(
        side_effect=RuntimeError("synthetic SQL rollback")))
    runtime._message_authority=lambda: service
    runtime.event_bus=SimpleNamespace(publish=AsyncMock())
    runtime._outbox_dispatcher=SimpleNamespace(drain_once=AsyncMock())
    class _Uow:
        sessions=SimpleNamespace(get_by_id=AsyncMock(
            return_value=SimpleNamespace(user_id="synthetic")))
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return False
    runtime.uow_factory=lambda:_Uow()
    event=BaseEvent(event_name="provider.chat.responded",
        session_id="s",turn_id="t",payload={
            "_server_attempt_id":ATTEMPT,
            "_server_execution_id":"exec-A",
            "_server_execution_epoch":1,
        })
    await runtime._publish_durable_terminal(event,committed=False)
    service.persist_execution_terminal.assert_awaited_once()
    runtime.event_bus.publish.assert_not_awaited()
    runtime._outbox_dispatcher.drain_once.assert_not_awaited()


@pytest.mark.asyncio
async def test_session_failed_terminal_drains_only_after_sql_commit():
    from se.src.runtimes.session.runtime import SessionRuntime
    steps=[]
    async def persist(**kwargs):
        assert kwargs["terminal_state"]=="FAILED"
        steps.append("SQL_COMMIT")
    async def drain(**kwargs):
        steps.append("OUTBOX_DRAIN")
        return 1
    runtime=SessionRuntime()
    runtime._post_audit_lifecycle_enabled=lambda: True
    runtime._message_authority=lambda: SimpleNamespace(
        persist_execution_terminal=AsyncMock(side_effect=persist))
    runtime._outbox_dispatcher=SimpleNamespace(
        drain_once=AsyncMock(side_effect=drain))
    runtime.event_bus=SimpleNamespace(publish=AsyncMock())
    class _Uow:
        sessions=SimpleNamespace(get_by_id=AsyncMock(
            return_value=SimpleNamespace(user_id="synthetic")))
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return False
    runtime.uow_factory=lambda:_Uow()
    event=BaseEvent(event_name="provider.chat.responded",
        session_id="s",turn_id="t",payload={
            "_server_attempt_id":ATTEMPT,
            "_server_execution_id":"exec-A",
            "_server_execution_epoch":1,
        })
    await runtime._publish_durable_terminal(event,committed=False)
    assert steps==["SQL_COMMIT","OUTBOX_DRAIN"]
    runtime.event_bus.publish.assert_not_awaited()


@pytest.mark.asyncio
async def test_a2_durable_preclaim_sql_exception_never_reaches_provider_payload(
    monkeypatch,
):
    steps,service = await _invoke(
        monkeypatch, waiting=False,
        claim_error=RuntimeError("SENSITIVE_SQL_SECRET_IN_EXCEPTION"),
    )
    service.claim_execution.assert_awaited_once()
    failures = [item[2] for item in steps
                if len(item) == 3 and item[:2] == ("event", "provider.failed")]
    assert len(failures) == 1
    assert "SENSITIVE" not in str(failures[0])
    assert failures[0]["_server_attempt_id"] == ATTEMPT
    assert failures[0]["retryable"] is False


@pytest.mark.asyncio
async def test_a2_durable_registry_failure_message_is_not_leaked(
    monkeypatch,
):
    steps,_ = await _invoke(
        monkeypatch, waiting=False,
        registry_error=RuntimeError("PRIVATE_RUNTIME_MARKER"),
    )
    failures=[item[2] for item in steps
              if len(item)==3 and item[:2]==("event","provider.failed")]
    assert len(failures)==1
    assert failures[0]["_server_attempt_id"]==ATTEMPT
    assert "PRIVATE_RUNTIME_MARKER" not in str(failures[0])


@pytest.mark.asyncio
async def test_a2_durable_selection_failure_is_sanitized_before_admission(
    monkeypatch,
):
    steps,_ = await _invoke(
        monkeypatch, waiting=False,
        selection_error=RuntimeError("PRIVATE_SELECTION_MARKER"),
    )
    failures=[item[2] for item in steps
              if len(item)==3 and item[:2]==("event","provider.failed")]
    assert len(failures)==1
    assert "PRIVATE_SELECTION_MARKER" not in str(failures[0])
    assert failures[0]["_server_attempt_id"]==ATTEMPT
