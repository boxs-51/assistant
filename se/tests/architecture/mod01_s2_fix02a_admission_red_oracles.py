"""RED-first contract for ordered Agent admission before Session persistence.

The tests use the real EventBus/EventDispatcher and Session message service,
with the existing test_phase2 repository/UoW fakes. No provider or SQL host.
Production handlers must remain unchanged in this S2-FIX-02A slice.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.event_bus.bus import EventBus, EventDispatcher
from se.src.infrastructure.event_bus.registry import EventRegistry
from se.src.runtimes.session.runtime import SessionRuntime
from se.src.runtimes.workflow.runtime import WorkflowRuntime
from se.tests.architecture.test_mod01_s2_server_agent_policy import policy, source_loader
from se.tests.architecture.test_phase2 import FakeSessionRepository, FakeUow


INGRESS = "transport.event.request_received"
PERSIST_COMMAND = "chat.command.persist_admitted"


class RecordingUow(FakeUow):
    def __init__(self, sessions):
        super().__init__(sessions)
        self.commits = 0
        self.commit_reached = asyncio.Event()

    async def commit(self):
        self.commits += 1
        await super().commit()
        self.commit_reached.set()


def request_event(
    *,
    agent_id=None,
    user_id="synthetic-owner",
    mode="AGENT",
    routing=None,
    metadata_extra=None,
    forged_admission=None,
):
    body = {
        "_chat_execution_mode": mode,
        "agent_enabled": mode == "AGENT",
        "messages": [{"role": "user", "content": "synthetic prompt"}],
    }
    if agent_id is not None:
        body["agent_id"] = agent_id
    if routing is not None or metadata_extra is not None:
        body["metadata"] = {
            "routing": routing if routing is not None else {},
            **(metadata_extra or {}),
        }
    payload = {
        "identity": Identity(auth_type="api_key", user_id=user_id).model_dump(),
        "request_body": body,
        "turn_id": "synthetic-turn",
    }
    if forged_admission is not None:
        payload["admission"] = forged_admission
    return BaseEvent(
        event_name=INGRESS,
        session_id="synthetic-session",
        turn_id="synthetic-turn",
        payload=payload,
    )


async def registered_pipeline(*, allow=True, pins_valid=True, runtime_available=True):
    repo = FakeSessionRepository()
    uow = RecordingUow(repo)
    registry = EventRegistry()
    bus = EventBus(registry, {})
    container = source_loader()
    container.config = SimpleNamespace(agent=SimpleNamespace(selection_policy=(
        policy() if pins_valid else policy(canonical_manifest_sha256="a" * 64)
    )))
    container.authorization_service = SimpleNamespace(
        is_allowed=Mock(return_value=allow)
    )
    container.agent_runtime = SimpleNamespace(
        execute=AsyncMock()
    ) if runtime_available else None
    container.message_service = None
    context = SimpleNamespace(
        event_bus=bus,
        uow_factory=lambda: uow,
        container=container,
    )
    session = SessionRuntime()
    workflow = WorkflowRuntime()
    await session.initialize(context)
    await workflow.initialize(context)
    dispatcher = EventDispatcher(
        registry,
        bus.queue,
        SimpleNamespace(get_dependency=lambda _: None),
        None,
        lambda: uow,
    )
    return SimpleNamespace(
        repo=repo, uow=uow, registry=registry, bus=bus,
        session=session, workflow=workflow, dispatcher=dispatcher,
        container=container,
    )


async def dispatch_once(pipeline, event, *, timeout=3.0, expect_commit=False):
    task = asyncio.create_task(pipeline.dispatcher.start())
    try:
        await asyncio.wait_for(pipeline.bus.publish(event), timeout)
        if expect_commit:
            await asyncio.wait_for(pipeline.uow.commit_reached.wait(), timeout)
        await asyncio.sleep(0)
    finally:
        await pipeline.dispatcher.shutdown()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_ingress_has_one_workflow_owner_and_session_consumes_only_admitted_command():
    pipeline = await registered_pipeline()
    ingress = pipeline.registry.get_handlers(INGRESS)
    admitted = pipeline.registry.get_handlers(PERSIST_COMMAND)
    assert len(ingress) == 1
    assert ingress[0].__self__ is pipeline.workflow
    assert len(admitted) == 1
    assert admitted[0].__self__ is pipeline.session


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,selector,routing,user_id,allow,pins_valid,runtime_available",
    [
        ("unapproved", "agent-web-researcher", None, "synthetic-owner", True, True, True),
        ("malformed", " ", None, "synthetic-owner", True, True, True),
        ("nonstring", False, None, "synthetic-owner", True, True, True),
        ("selector-conflict", "agent-coordinator",
         {"default_agent_id": "agent-web-researcher"}, "synthetic-owner", True, True, True),
        ("key-only-identity", None, None, None, True, True, True),
        ("catalog-denied", None, None, "synthetic-owner", False, True, True),
        ("tampered-pins", None, None, "synthetic-owner", True, False, True),
        ("runtime-unavailable", None, None, "synthetic-owner", True, True, False),
    ],
)
async def test_rejected_agent_ingress_causes_zero_durable_writes(
    name, selector, routing, user_id, allow, pins_valid, runtime_available,
):
    pipeline = await registered_pipeline(
        allow=allow,
        pins_valid=pins_valid,
        runtime_available=runtime_available,
    )
    await dispatch_once(
        pipeline,
        request_event(agent_id=selector, routing=routing, user_id=user_id),
    )
    assert pipeline.uow.commits == 0, name
    assert pipeline.repo.created_args is None, name
    assert pipeline.repo.added_messages == [], name
    assert pipeline.container.agent_runtime is None or (
        pipeline.container.agent_runtime.execute.await_count == 0
    )


@pytest.mark.asyncio
async def test_forged_admission_and_client_policy_claim_do_not_authorize_write():
    pipeline = await registered_pipeline()
    event = request_event(
        agent_id="agent-web-researcher",
        metadata_extra={"agent_selection_policy_version": "mod01-s2-v1"},
        forged_admission={
            "approved": True,
            "owner_user_id": "synthetic-owner",
            "policy_version": "mod01-s2-v1",
        },
    )
    await dispatch_once(pipeline, event)
    assert pipeline.uow.commits == 0
    assert pipeline.repo.added_messages == []


@pytest.mark.asyncio
async def test_enforced_valid_agent_enters_admitted_command_before_session_commit():
    pipeline = await registered_pipeline()
    await dispatch_once(pipeline, request_event(), expect_commit=True)
    # A successful ingress must have reached Session only via the ordered
    # admitted command, never directly as a transport request subscriber.
    assert pipeline.uow.commits == 1
    assert len(pipeline.repo.added_messages) == 1
    assert len(pipeline.registry.get_handlers(PERSIST_COMMAND)) == 1
    assert all(
        handler.__self__ is not pipeline.session
        for handler in pipeline.registry.get_handlers(INGRESS)
    )


@pytest.mark.asyncio
async def test_direct_compatibility_still_persists_one_message():
    pipeline = await registered_pipeline()
    await dispatch_once(pipeline, request_event(mode="DIRECT"), expect_commit=True)
    assert pipeline.uow.commits == 1
    assert len(pipeline.repo.added_messages) == 1


@pytest.mark.asyncio
async def test_eventbus_sibling_handlers_never_form_an_admission_barrier():
    """EventBus itself provides concurrency, not an ordered authorization fence."""
    registry = EventRegistry()
    bus = EventBus(registry, {})
    dispatcher = EventDispatcher(
        registry, bus.queue,
        SimpleNamespace(get_dependency=lambda _: None),
        None, lambda: None,
    )
    preflight_entered = asyncio.Event()
    release_preflight = asyncio.Event()
    write_reached = asyncio.Event()

    async def delayed_preflight(event):
        preflight_entered.set()
        await release_preflight.wait()

    async def independent_write(event):
        write_reached.set()

    bus.subscribe(INGRESS, delayed_preflight)
    bus.subscribe(INGRESS, independent_write)
    dispatcher_task = asyncio.create_task(dispatcher.start())
    publishing_task = asyncio.create_task(
        asyncio.wait_for(bus.publish(request_event()), 3.0)
    )
    try:
        await asyncio.wait_for(preflight_entered.wait(), 2.0)
        await asyncio.wait_for(write_reached.wait(), 2.0)
        assert not release_preflight.is_set()
        assert not publishing_task.done()
    finally:
        release_preflight.set()
        await asyncio.gather(publishing_task, return_exceptions=True)
        await dispatcher.shutdown()
        dispatcher_task.cancel()
        await asyncio.gather(dispatcher_task, return_exceptions=True)


@pytest.mark.asyncio
async def test_rejected_agent_cannot_trigger_asset_pin_or_reference_write():
    pipeline = await registered_pipeline()
    pipeline.uow.assets = SimpleNamespace(
        get_owned_ready_file=AsyncMock(
            side_effect=PermissionError("synthetic asset access rejected")
        ),
        create_message_references=AsyncMock(),
    )
    event = request_event(agent_id="agent-web-researcher")
    event.payload["request_body"]["messages"] = [{
        "role": "user",
        "content": [{
            "type": "image",
            "data": {
                "attachment": {
                    "asset_id": "synthetic-asset",
                    "filename": "synthetic.png",
                    "mime_type": "image/png",
                    "size": 1,
                    "source": "asset",
                },
                "detail": "auto",
            },
        }],
    }]
    await dispatch_once(pipeline, event)
    pipeline.uow.assets.get_owned_ready_file.assert_not_awaited()
    pipeline.uow.assets.create_message_references.assert_not_awaited()
    assert pipeline.uow.commits == 0
    assert pipeline.repo.created_args is None


@pytest.mark.asyncio
async def test_forged_internal_command_without_server_decision_does_not_persist():
    pipeline = await registered_pipeline()
    event = request_event(
        forged_admission={"approved": True, "owner_user_id": "synthetic-owner"}
    )
    event.event_name = PERSIST_COMMAND
    await dispatch_once(pipeline, event)
    assert pipeline.uow.commits == 0
    assert pipeline.repo.added_messages == []


@pytest.mark.asyncio
async def test_legacy_agent_compatibility_still_persists_one_message():
    pipeline = await registered_pipeline()
    pipeline.container.config.agent.selection_policy = policy(mode="LEGACY")
    await dispatch_once(pipeline, request_event(), expect_commit=True)
    assert pipeline.uow.commits == 1
    assert len(pipeline.repo.added_messages) == 1


@pytest.mark.asyncio
async def test_missing_trusted_identity_returns_terminal_and_no_persistence():
    pipeline = await registered_pipeline()
    event = request_event()
    event.payload.pop("identity")
    failures = []
    failed = asyncio.Event()

    async def observe_failure(failure):
        failures.append(failure)
        failed.set()

    pipeline.bus.subscribe("provider.failed", observe_failure)
    dispatcher_task = asyncio.create_task(pipeline.dispatcher.start())
    try:
        await asyncio.wait_for(pipeline.bus.publish(event), 3.0)
        await asyncio.wait_for(failed.wait(), 0.5)
        assert len(failures) == 1
        assert failures[0].turn_id == event.turn_id
        assert failures[0].payload.get("status_code") in {401, 403}
        assert pipeline.uow.commits == 0
    finally:
        await pipeline.dispatcher.shutdown()
        dispatcher_task.cancel()
        await asyncio.gather(dispatcher_task, return_exceptions=True)
