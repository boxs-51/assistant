"""P0-03 RED-first: HTTP Agent 201 requires durable, Owner-owned SQL admission.

The synthetic fixture intentionally has no usable persistence. A working
personal server must fail closed rather than present a process-only Agent
as registered. No production DB or actual credentials are used.
"""
import pytest
from fastapi import HTTPException

from se.tests.transport.test_ps_f03_caller_agent_owner_authority_red import (
    harness, agent, ident,
)
from se.src.transport.gateway.api.v1.capability_router import register_agent_capability


@pytest.mark.asyncio
async def test_p003_missing_durable_uow_fails_closed_before_any_agent_visible():
    container, _coordinator = harness()
    import asyncio
    container.personal_agent_durability = True
    container.personal_agent_lock = asyncio.Lock()
    container.uow_factory = None
    with pytest.raises((HTTPException, RuntimeError)) as failure:
        await register_agent_capability(agent(), ident("qa-owner-A"), container)
    if isinstance(failure.value, HTTPException):
        assert failure.value.status_code in (503, 500)
    assert not container.capability_runtime.catalog.contains_definition(agent().name)
    assert container.agent_registry.get_loaded(agent().name) is None


@pytest.mark.asyncio
async def test_p003_sql_admission_exception_cannot_yield_http_201_or_ghost_agent():
    container, _coordinator = harness()
    import asyncio
    container.personal_agent_durability = True
    container.personal_agent_lock = asyncio.Lock()
    attempts = []
    def failed_uow_factory():
        attempts.append("open")
        raise OSError("SYNTHETIC_DATABASE_UNAVAILABLE_DO_NOT_LOG")
    container.uow_factory = failed_uow_factory
    with pytest.raises((HTTPException, RuntimeError, OSError)):
        await register_agent_capability(agent(), ident("qa-owner-A"), container)
    assert attempts == ["open"], "Durable SQL admission must be attempted before 201"
    assert not container.capability_runtime.catalog.contains_definition(agent().name)
    assert container.agent_registry.get_loaded(agent().name) is None
