from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from se.src.domain.schemas.event import BaseEvent
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.resolver import (
    AgentResolutionError,
    AgentResolver,
)
from se.src.runtimes.workflow.runtime import WorkflowRuntime


def _event() -> BaseEvent:
    return BaseEvent(
        event_name="context.event.built",
        session_id="session-aos1",
        turn_id="turn-aos1",
        payload={
            "identity": Identity(
                user_id="user-aos1",
                auth_type="guest",
            )
        },
    )


def test_explicit_agent_id_wins_over_compatibility_default() -> None:
    explicit = SimpleNamespace(name="explicit-agent")
    default = SimpleNamespace(name="default-agent")
    agents = {
        "explicit-agent": explicit,
        "default-agent": default,
    }
    resolver = AgentResolver(
        SimpleNamespace(get=lambda agent_id: agents.get(agent_id))
    )

    selection = resolver.select(
        {
            "agent_id": " explicit-agent ",
            "metadata": {
                "routing": {
                    "default_agent_id": "default-agent",
                }
            },
        }
    )
    resolution = resolver.resolve(selection)

    assert selection.agent_id == "explicit-agent"
    assert selection.source == "EXPLICIT"
    assert resolution is not None
    assert resolution.agent is explicit
    assert resolution.source == "EXPLICIT"


def test_default_agent_id_resolves_when_explicit_id_is_absent() -> None:
    default = SimpleNamespace(name="default-agent")
    resolver = AgentResolver(
        SimpleNamespace(
            get=lambda agent_id: default
            if agent_id == "default-agent"
            else None
        )
    )

    selection = resolver.select(
        {
            "metadata": {
                "routing": {
                    "default_agent_id": " default-agent ",
                }
            }
        }
    )
    resolution = resolver.resolve(selection)

    assert selection.agent_id == "default-agent"
    assert selection.source == "DEFAULT"
    assert resolution is not None
    assert resolution.agent is default


def test_resolver_reports_unknown_selected_agent_deterministically() -> None:
    resolver = AgentResolver(SimpleNamespace(get=lambda _agent_id: None))
    selection = resolver.select({"agent_id": "missing-agent"})

    with pytest.raises(AgentResolutionError) as raised:
        resolver.resolve(selection)

    assert raised.value.code == "AGENT_NOT_FOUND"
    assert raised.value.agent_id == "missing-agent"
    assert raised.value.source == "EXPLICIT"


@pytest.mark.asyncio
async def test_explicit_unknown_agent_fails_without_direct_fallback() -> None:
    runtime = WorkflowRuntime()
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    runtime.container = SimpleNamespace(
        capability_runtime=None,
        agent_registry=SimpleNamespace(get=lambda _agent_id: None),
    )
    runtime._execute_direct = AsyncMock()

    await runtime._execute_agent(
        _event(),
        {
            "agent_id": "missing-agent",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    runtime._execute_direct.assert_not_awaited()
    failure = runtime.event_bus.publish.await_args.args[0]
    assert failure.event_name == "provider.failed"
    assert failure.payload["error_code"] == "AGENT_NOT_FOUND"
    assert failure.payload["failure_domain"] == "AGENT_RESOLUTION"
    assert failure.payload["retryable"] is False
    assert failure.payload["status_code"] == 404
    assert failure.payload["requested_agent_id"] == "missing-agent"
    assert failure.payload["resolution_source"] == "EXPLICIT"


@pytest.mark.asyncio
async def test_invalid_default_agent_fails_without_direct_fallback() -> None:
    runtime = WorkflowRuntime()
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    runtime.container = SimpleNamespace(
        capability_runtime=None,
        agent_registry=SimpleNamespace(get=lambda _agent_id: None),
    )
    runtime._execute_direct = AsyncMock()

    await runtime._execute_agent(
        _event(),
        {
            "messages": [{"role": "user", "content": "hello"}],
            "metadata": {
                "routing": {
                    "default_agent_id": "missing-default",
                }
            },
        },
    )

    runtime._execute_direct.assert_not_awaited()
    failure = runtime.event_bus.publish.await_args.args[0]
    assert failure.event_name == "provider.failed"
    assert failure.payload["error_code"] == "AGENT_NOT_FOUND"
    assert failure.payload["requested_agent_id"] == "missing-default"
    assert failure.payload["resolution_source"] == "DEFAULT"


@pytest.mark.asyncio
async def test_no_explicit_or_default_agent_preserves_compatibility_fallback() -> None:
    runtime = WorkflowRuntime()
    runtime.container = SimpleNamespace(
        agent_registry=SimpleNamespace(get=lambda _agent_id: None),
    )
    runtime._execute_direct = AsyncMock()

    await runtime._execute_agent(
        _event(),
        {
            "messages": [{"role": "user", "content": "hello"}],
            "metadata": {"routing": {}},
        },
    )

    notice = runtime._execute_direct.await_args.kwargs["fallback_notice"]
    assert notice == {
        "status": "AGENT_FALLBACK",
        "reason": "AGENT_NOT_SPECIFIED",
        "message": (
            "No agent_id was specified; chat_direct handled this request."
        ),
        "fallback": "DIRECT",
    }


@pytest.mark.asyncio
async def test_existing_authorization_precedes_lazy_agent_resolution() -> None:
    registry_get = Mock(return_value=SimpleNamespace(name="private-agent"))
    definition = SimpleNamespace(id="private-agent")
    catalog = SimpleNamespace(
        contains_definition=lambda _agent_id: True,
        get_definition=lambda _agent_id: definition,
    )
    authorization = SimpleNamespace(is_allowed=Mock(return_value=False))

    runtime = WorkflowRuntime()
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    runtime.container = SimpleNamespace(
        capability_runtime=SimpleNamespace(catalog=catalog),
        authorization_service=authorization,
        agent_registry=SimpleNamespace(get=registry_get),
    )
    runtime._execute_direct = AsyncMock()

    await runtime._execute_agent(
        _event(),
        {
            "agent_id": "private-agent",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    authorization.is_allowed.assert_called_once()
    registry_get.assert_not_called()
    runtime._execute_direct.assert_not_awaited()
    failure = runtime.event_bus.publish.await_args.args[0]
    assert failure.event_name == "provider.failed"
    assert failure.payload["error_code"] == "PermissionError"
    assert failure.payload["status_code"] == 403


# MOD-01: explicitly malformed selectors must never silently change route.
@pytest.mark.parametrize(
    ("body", "source", "field"),
    [
        ({"agent_id": "  "}, "EXPLICIT", "agent_id"),
        ({"agent_id": 42}, "EXPLICIT", "agent_id"),
        ({"agent_id": False}, "EXPLICIT", "agent_id"),
        ({"metadata": {"routing": {"default_agent_id": " \t "}}},
         "DEFAULT", "metadata.routing.default_agent_id"),
        ({"metadata": {"routing": {"default_agent_id": 12}}},
         "DEFAULT", "metadata.routing.default_agent_id"),
        ({"metadata": {"routing": {"default_agent_id": []}}},
         "DEFAULT", "metadata.routing.default_agent_id"),
    ],
)
def test_mod01_malformed_selector_fails_closed_without_registry_access(
    body, source, field
) -> None:
    registry_get = Mock()
    resolver = AgentResolver(SimpleNamespace(get=registry_get))
    with pytest.raises(ValueError) as raised:
        resolver.select(body)
    assert raised.value.code == "AGENT_INVALID_SELECTOR"
    assert raised.value.source == source
    assert raised.value.field == field
    registry_get.assert_not_called()


def test_mod01_nullable_selector_is_still_unspecified_compatibility() -> None:
    resolver = AgentResolver(SimpleNamespace(get=Mock()))
    selection = resolver.select(
        {"agent_id": None, "metadata": {"routing": {"default_agent_id": None}}}
    )
    assert selection.agent_id is None
    assert selection.source == "UNSPECIFIED"


def test_mod01_valid_explicit_still_overrides_invalid_legacy_default() -> None:
    resolver = AgentResolver(SimpleNamespace(get=Mock()))
    selection = resolver.select({
        "agent_id": "  explicit-agent  ",
        "metadata": {"routing": {"default_agent_id": False}},
    })
    assert selection.agent_id == "explicit-agent"
    assert selection.source == "EXPLICIT"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "expected_source", "expected_field"),
    [
        ({"agent_id": " \t "}, "EXPLICIT", "agent_id"),
        ({"metadata": {"routing": {"default_agent_id": 100}}},
         "DEFAULT", "metadata.routing.default_agent_id"),
    ],
)
async def test_mod01_workflow_rejects_invalid_selector_before_any_dispatch(
    body, expected_source, expected_field
) -> None:
    registry_get = Mock()
    runtime = WorkflowRuntime()
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    runtime.container = SimpleNamespace(
        capability_runtime=None,
        agent_registry=SimpleNamespace(get=registry_get),
    )
    runtime._execute_direct = AsyncMock()
    request = {
        **body,
        "messages": [{"role": "user", "content": "test"}],
    }

    await runtime._execute_agent(_event(), request)

    runtime._execute_direct.assert_not_awaited()
    registry_get.assert_not_called()
    failure = runtime.event_bus.publish.await_args.args[0]
    assert failure.event_name == "provider.failed"
    assert failure.payload["error_code"] == "AGENT_INVALID_SELECTOR"
    assert failure.payload["failure_domain"] == "AGENT_SELECTION"
    assert failure.payload["status_code"] == 400
    assert failure.payload["retryable"] is False
    assert failure.payload["selection_source"] == expected_source
    assert failure.payload["selection_field"] == expected_field
    assert "test" not in failure.payload["error"]


@pytest.mark.asyncio
async def test_mod01_agent_mode_without_runtime_does_not_downgrade_to_provider() -> None:
    runtime = WorkflowRuntime()
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    runtime.container = SimpleNamespace(agent_runtime=None)
    runtime._execute_agent = AsyncMock()
    runtime._execute_direct = AsyncMock()
    event = _event()
    event.payload["request_body"] = {
        "_chat_execution_mode": "AGENT",
        "messages": [{"role": "user", "content": "do a task"}],
    }

    await runtime._handle_context_built(event)

    runtime._execute_agent.assert_not_awaited()
    runtime._execute_direct.assert_not_awaited()
    published = [c.args[0] for c in runtime.event_bus.publish.await_args_list]
    assert len(published) == 1
    failure = published[0]
    assert failure.event_name == "provider.failed"
    assert failure.payload["error_code"] == "AGENT_RUNTIME_UNAVAILABLE"
    assert failure.payload["failure_domain"] == "AGENT_ROUTING"
    assert failure.payload["retryable"] is True
    assert failure.payload["status_code"] == 503


@pytest.mark.asyncio
async def test_mod01_direct_mode_preserves_legacy_provider_route_when_direct_missing() -> None:
    runtime = WorkflowRuntime()
    runtime.event_bus = SimpleNamespace(publish=AsyncMock())
    runtime.container = SimpleNamespace(agent_runtime=None, direct_chat_runtime=None)
    runtime._execute_agent = AsyncMock()
    event = _event()
    event.payload["request_body"] = {
        "_chat_execution_mode": "DIRECT",
        "messages": [{"role": "user", "content": "hello"}],
    }

    await runtime._handle_context_built(event)

    runtime._execute_agent.assert_not_awaited()
    published = [c.args[0] for c in runtime.event_bus.publish.await_args_list]
    assert len(published) == 1
    assert published[0].event_name == "provider.chat.execute"


def test_mod01_gateway_request_null_selector_remains_compat_unspecified() -> None:
    from se.src.domain.schemas.request import GatewayChatRequest

    request = GatewayChatRequest(
        model="mock",
        messages=[{"role": "user", "content": "hello"}],
        agent_enabled=True,
        agent_id=None,
    )
    assert request.execution_mode.value == "AGENT"
    request_body = request.model_dump(exclude_none=True)
    assert "agent_id" not in request_body
    selection = AgentResolver(SimpleNamespace(get=Mock())).select(request_body)
    assert selection.agent_id is None
    assert selection.source == "UNSPECIFIED"


def test_mod01_gateway_metadata_does_not_coerce_malformed_default() -> None:
    from se.src.domain.schemas.request import GatewayChatRequest

    request = GatewayChatRequest(
        model="mock",
        messages=[{"role": "user", "content": "hello"}],
        agent_enabled=True,
        metadata={"routing": {"default_agent_id": False}},
    )
    request_body = request.model_dump(exclude_none=True)
    assert request_body["metadata"]["routing"]["default_agent_id"] is False
    with pytest.raises(ValueError, match="metadata.routing.default_agent_id"):
        AgentResolver(SimpleNamespace(get=Mock())).select(request_body)
