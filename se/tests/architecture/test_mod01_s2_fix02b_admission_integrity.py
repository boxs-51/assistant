"""S2-FIX-02B: one-use admission, replay, mutation and grant races."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import time

import pytest

from se.src.runtimes.agent.resolver import AgentPolicyError
from se.tests.architecture.mod01_s2_fix02a_admission_red_oracles import (
    PERSIST_COMMAND, registered_pipeline, request_event,
)
from se.tests.architecture.test_mod01_s2_server_agent_policy import policy


async def with_issued_admission(action):
    """Execute the Session operation while the Workflow receipt is live."""
    pipeline = await registered_pipeline()
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())
    calls = []

    async def deliver(command):
        assert command.event_name == PERSIST_COMMAND
        calls.append(command)
        await action(pipeline, command)

    pipeline.workflow.event_bus = SimpleNamespace(publish=deliver)
    await pipeline.workflow._on_chat_request_received(request_event())
    assert len(calls) == 1
    assert not pipeline.workflow._pending_chat_admissions
    return pipeline


@pytest.mark.asyncio
async def test_admission_ticket_consumed_once_no_duplicate_write():
    async def check(pipeline, command):
        await pipeline.session._on_admitted_request(command)
        assert pipeline.uow.commits == 1
        assert len(pipeline.repo.added_messages) == 1
        await pipeline.session._on_admitted_request(command)
        assert pipeline.uow.commits == 1
        assert len(pipeline.repo.added_messages) == 1
        failure = pipeline.session.event_bus.publish.await_args.args[0]
        assert failure.event_name == "provider.failed"
        assert failure.payload["error_code"] == "AGENT_ADMISSION_REQUIRED"

    await with_issued_admission(check)


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", ["session", "turn", "identity", "body", "ticket"])
async def test_receipt_rejects_mutated_admitted_command(changed):
    async def check(pipeline, command):
        tampered = command.model_copy(deep=True)
        if changed == "session":
            tampered.session_id = "other-session"
        elif changed == "turn":
            tampered.turn_id = "other-turn"
        elif changed == "identity":
            tampered.payload["identity"]["user_id"] = "other-owner"
        elif changed == "body":
            tampered.payload["request_body"]["messages"][0]["content"] = "changed"
        else:
            tampered.payload["_server_admission_ticket"] = "forged"
        await pipeline.session._on_admitted_request(tampered)
        assert pipeline.uow.commits == 0
        assert pipeline.repo.created_args is None
        assert pipeline.repo.added_messages == []

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_policy_switch_before_commit_denies_write():
    async def check(pipeline, command):
        pipeline.container.config.agent.selection_policy = policy(mode="LEGACY")
        await pipeline.session._on_admitted_request(command)
        assert pipeline.uow.commits == 0
        assert pipeline.repo.created_args is None

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_current_grant_revoked_before_commit_denies_write():
    async def check(pipeline, command):
        pipeline.container.authorization_service.is_allowed.return_value = False
        await pipeline.session._on_admitted_request(command)
        assert pipeline.uow.commits == 0

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_provenance_change_before_commit_denies_write():
    async def check(pipeline, command):
        pipeline.container.support_loader.verify_product_agent = Mock(
            side_effect=AgentPolicyError("AGENT_DEFAULT_UNAVAILABLE", 503)
        )
        await pipeline.session._on_admitted_request(command)
        assert pipeline.uow.commits == 0

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_expired_receipt_does_not_persist():
    async def check(pipeline, command):
        token = command.payload["_server_admission_ticket"]
        old = pipeline.workflow._pending_chat_admissions[token]
        pipeline.workflow._pending_chat_admissions[token] = replace(
            old, created_at=time.monotonic() - 120.0
        )
        await pipeline.session._on_admitted_request(command)
        assert pipeline.uow.commits == 0

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_post_commit_policy_switch_never_downgrades_to_direct():
    async def check(pipeline, command):
        await pipeline.session._on_admitted_request(command)
        accepted = pipeline.session.event_bus.publish.await_args.args[0]
        assert accepted.event_name == "session.event.loaded"
        assert accepted.payload["_server_route"]["enforced"]
        pipeline.container.config.agent.selection_policy = policy(mode="LEGACY")
        pipeline.workflow.event_bus = SimpleNamespace(publish=AsyncMock())
        pipeline.workflow._execute_direct = AsyncMock()
        pipeline.container.agent_runtime.execute = AsyncMock()
        await pipeline.workflow._execute_agent(
            accepted, dict(accepted.payload["request_body"])
        )
        pipeline.workflow._execute_direct.assert_not_awaited()
        pipeline.container.agent_runtime.execute.assert_not_awaited()
        failed = pipeline.workflow.event_bus.publish.await_args.args[0]
        assert failed.event_name == "provider.failed"
        assert failed.payload["error_code"] == "AGENT_DEFAULT_UNAVAILABLE"
        assert pipeline.uow.commits == 1

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_approved_route_is_server_derived_and_has_no_bearer_ticket():
    async def check(pipeline, command):
        await pipeline.session._on_admitted_request(command)
        loaded = pipeline.session.event_bus.publish.await_args.args[0]
        route = loaded.payload["_server_route"]
        assert route["agent_id"] == "agent-coordinator"
        assert route["source"] == "SERVER_DEFAULT"
        assert route["version"] == "mod01-s2-v1"
        assert route["policy_fingerprint"] == pipeline.workflow._policy_fingerprint(
            pipeline.container.config.agent.selection_policy
        )
        assert "_server_admission_ticket" not in loaded.payload
        assert pipeline.uow.commits == 1

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_enforced_turn_cannot_switch_to_direct_after_session_commit():
    async def check(pipeline, command):
        await pipeline.session._on_admitted_request(command)
        loaded = pipeline.session.event_bus.publish.await_args.args[0]
        loaded.payload["request_body"]["_chat_execution_mode"] = "DIRECT"
        pipeline.workflow.event_bus = SimpleNamespace(publish=AsyncMock())
        pipeline.workflow._execute_direct = AsyncMock()
        await pipeline.workflow._handle_context_built(loaded)
        pipeline.workflow._execute_direct.assert_not_awaited()
        pipeline.container.agent_runtime.execute.assert_not_awaited()
        denied = pipeline.workflow.event_bus.publish.await_args.args[0]
        assert denied.event_name == "provider.failed"
        assert denied.payload["error_code"] == "AGENT_DEFAULT_UNAVAILABLE"

    await with_issued_admission(check)


@pytest.mark.asyncio
async def test_post_commit_policy_fingerprint_change_fails_even_same_version():
    async def check(pipeline, command):
        await pipeline.session._on_admitted_request(command)
        loaded = pipeline.session.event_bus.publish.await_args.args[0]
        pipeline.container.config.agent.selection_policy = policy(
            canonical_manifest_sha256="a" * 64
        )
        # Prove the receipt's fingerprint check independently of loader I/O.
        pipeline.container.support_loader.verify_product_agent = Mock()
        pipeline.workflow.event_bus = SimpleNamespace(publish=AsyncMock())
        pipeline.workflow._execute_direct = AsyncMock()
        await pipeline.workflow._execute_agent(
            loaded, dict(loaded.payload["request_body"])
        )
        pipeline.workflow._execute_direct.assert_not_awaited()
        pipeline.container.agent_runtime.execute.assert_not_awaited()
        denied = pipeline.workflow.event_bus.publish.await_args.args[0]
        assert denied.event_name == "provider.failed"
        assert denied.payload["error_code"] == "AGENT_DEFAULT_UNAVAILABLE"

    await with_issued_admission(check)
