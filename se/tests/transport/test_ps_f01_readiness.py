"""PS-F01 RED-first: authenticated startup readiness without diagnostics leakage."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from se.src.transport.gateway.api.v1.health_router import (
    health_check, readiness_check,
)


class DBSession:
    def __init__(self, failure=None):
        self.failure = failure
        self.probed = 0

    async def execute(self, statement):
        self.probed += 1
        if self.failure:
            raise self.failure
        assert "SELECT 1" in str(statement)


class Uow:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


def container(*, failure=None, cache=None, providers=None, handler=object()):
    session = DBSession(failure)
    storage = SimpleNamespace(get_cache_driver=lambda: cache)
    runtime = SimpleNamespace(
        providers={"mock": object()} if providers is None else providers,
        chat_handler=handler,
    )
    return SimpleNamespace(
        storage=storage, provider_runtime=runtime,
        uow_factory=lambda: Uow(session),
    ), session


@pytest.mark.asyncio
async def test_f09_liveness_is_independent_of_storage():
    assert await health_check() == {"status": "ok"}


@pytest.mark.asyncio
async def test_f10_ready_checks_real_sql_connection():
    context, session = container()
    assert await readiness_check(container=context) == {"status": "ready"}
    assert session.probed == 1, "A provider dictionary is not a DB readiness probe"


@pytest.mark.asyncio
async def test_f11_ready_fails_closed_if_db_unavailable_with_no_secret_echo():
    context, session = container(failure=RuntimeError("postgres://owner:PRIVATE-PASSWORD@127.0.0.1"))
    with pytest.raises(HTTPException) as error:
        await readiness_check(container=context)
    assert error.value.status_code == 503
    assert "PRIVATE-PASSWORD" not in str(error.value.detail)
    assert "postgres://" not in str(error.value.detail)
    assert session.probed == 1


@pytest.mark.asyncio
async def test_f12_ready_rejects_missing_usable_inference_handler():
    context, _ = container(handler=None)
    with pytest.raises(HTTPException) as error:
        await readiness_check(container=context)
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_f13_ready_rejects_provider_registry_unavailable():
    context, _ = container(providers={})
    with pytest.raises(HTTPException) as error:
        await readiness_check(container=context)
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_f14_ready_sanitizes_redis_probe_failure():
    class Cache:
        async def ping(self):
            raise RuntimeError("redis://private-SECRET@localhost:6379")
    context, _ = container(cache=Cache())
    with pytest.raises(HTTPException) as error:
        await readiness_check(container=context)
    assert error.value.status_code == 503
    assert "private-SECRET" not in str(error.value.detail)


@pytest.mark.asyncio
async def test_f15_ready_rejects_connected_database_with_no_session_schema():
    class NoSchemaSession(DBSession):
        async def execute(self, statement):
            self.probed += 1
            if "FROM sessions" in str(statement):
                raise RuntimeError("no such table: sessions")
            return None
    session = NoSchemaSession()
    context, _ = container()
    context.uow_factory = lambda: Uow(session)
    with pytest.raises(HTTPException) as error:
        await readiness_check(container=context)
    assert error.value.status_code == 503
    assert "sessions" not in str(error.value.detail)


@pytest.mark.asyncio
async def test_f19_ready_rejects_connected_database_without_message_table():
    class NoMessageSchema(DBSession):
        async def execute(self, statement):
            self.probed += 1
            if "messages" in str(statement):
                raise RuntimeError("no such table: messages")
    session = NoMessageSchema()
    context, _ = container()
    context.uow_factory = lambda: Uow(session)
    with pytest.raises(HTTPException) as error:
        await readiness_check(container=context)
    assert error.value.status_code == 503
    assert "messages" not in str(error.value.detail)
