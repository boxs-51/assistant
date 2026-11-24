"""PS-STAB-03 F-01 — RED-first Eventing ownership at failed startup.

Tests intentionally reproduce missing EventingManager.shutdown() in the
pre-Kernel path. No production code or active Owner database is modified.
"""
from __future__ import annotations

import pytest

from se.tests.transport.test_ps_stab03_lifespan_failure_matrix import _FailureRig
from se.src.infrastructure.event_bus.manager import EventingManager
from se.src.infrastructure.event_bus.ws_manager import WebSocketConnectionManager


class _EventingWitness:
    """Spy implementing the current EventingManager quiesce/shutdown contract."""

    def __init__(self, events):
        self.events = events
        self.ws = WebSocketConnectionManager()
        self.connections = []

    def register_synthetic_connection(self):
        class Connection:
            def __init__(self, events):
                self.events = events
            async def close(self, code=1001):
                self.events.append(("ws_close", code))
        conn = Connection(self.events)
        self.ws.active_connections[conn] = {"qa"}
        self.connections.append(conn)

    async def quiesce(self):
        self.events.append("eventing_quiesce")

    async def shutdown(self):
        self.events.append("eventing_shutdown")
        await self.quiesce()
        await self.ws.shutdown()


@pytest.mark.asyncio
async def test_f01_security_failure_closes_eventing_websocket_owner(monkeypatch):
    rig = _FailureRig(monkeypatch, "security")
    witness = _EventingWitness(rig.events)
    witness.register_synthetic_connection()
    monkeypatch.setattr(rig.main, "EventingManager", lambda **kw: witness)

    with pytest.raises(RuntimeError, match="PS03_FAULT_security"):
        async with rig.main.lifespan(rig.app):
            pytest.fail("Failed startup cannot serve the application")

    assert rig.events.count("eventing_shutdown") == 1, rig.events
    assert not witness.ws.active_connections
    assert rig.events.count(("ws_close", 1001)) == 1
    assert rig.events.count("http_close") == 1
    assert rig.events.count("storage_close") == 1
    assert not hasattr(rig.app.state, "container")


@pytest.mark.asyncio
async def test_f01_partial_container_pre_kernel_cleans_eventing_owner(monkeypatch):
    rig = _FailureRig(monkeypatch, "none")
    witness = _EventingWitness(rig.events)
    witness.register_synthetic_connection()
    monkeypatch.setattr(rig.main, "EventingManager", lambda **kw: witness)

    async def fail_before_kernel(*, on_container_created, **kwargs):
        rig.container.runtime_kernel = None
        on_container_created(rig.container)
        rig.events.append("container_handed_off_pre_kernel")
        raise RuntimeError("F01_PRE_KERNEL_FAULT")

    monkeypatch.setattr(rig.main, "bootstrap_runtime_kernel", fail_before_kernel)
    with pytest.raises(RuntimeError, match="F01_PRE_KERNEL_FAULT"):
        async with rig.main.lifespan(rig.app):
            pytest.fail("Failed kernel cannot publish ready state")

    assert rig.events.count("container_handed_off_pre_kernel") == 1
    assert rig.events.count("eventing_shutdown") == 1, rig.events
    assert not witness.ws.active_connections
    assert rig.events.count(("ws_close", 1001)) == 1
    assert rig.events.count("http_close") == 1
    assert rig.events.count("storage_close") == 1
    assert not hasattr(rig.app.state, "container")


@pytest.mark.asyncio
async def test_f01_failed_eventing_shutdown_preserves_primary_and_closes_storage(monkeypatch):
    rig = _FailureRig(monkeypatch, "security")
    witness = _EventingWitness(rig.events)

    async def fail_shutdown():
        rig.events.append("eventing_shutdown")
        raise RuntimeError("F01_EVENTING_SHUTDOWN_FAULT")
    witness.shutdown = fail_shutdown
    monkeypatch.setattr(rig.main, "EventingManager", lambda **kw: witness)

    with pytest.raises(BaseException) as received:
        async with rig.main.lifespan(rig.app):
            pytest.fail("Startup should fail")

    def leaf_errors(exc):
        if isinstance(exc, BaseExceptionGroup):
            for child in exc.exceptions:
                yield from leaf_errors(child)
        else:
            yield exc
            if exc.__context__ is not None:
                yield from leaf_errors(exc.__context__)

    messages = {str(e) for e in leaf_errors(received.value)}
    assert "PS03_FAULT_security" in messages, messages
    assert "F01_EVENTING_SHUTDOWN_FAULT" in messages, messages
    assert rig.events.count("eventing_shutdown") == 1, rig.events
    assert rig.events.count("http_close") == 1
    assert rig.events.count("storage_close") == 1


@pytest.mark.asyncio
async def test_f01_healthy_kernel_path_currently_calls_eventing_shutdown_once(monkeypatch):
    """Positive control: an existing Kernel owns the full Eventing shutdown."""
    rig = _FailureRig(monkeypatch, "none")
    witness = _EventingWitness(rig.events)
    witness.register_synthetic_connection()
    monkeypatch.setattr(rig.main, "EventingManager", lambda **kw: witness)

    class Kernel:
        async def shutdown(self):
            rig.events.append("kernel_shutdown")
            await witness.shutdown()

    rig.container.runtime_kernel = Kernel()
    async with rig.main.lifespan(rig.app):
        assert rig.app.state.container is rig.container

    assert rig.events.count("eventing_shutdown") == 1, rig.events
    assert rig.events.count("kernel_shutdown") == 1
    assert not witness.ws.active_connections
    assert rig.events.count(("ws_close", 1001)) == 1
    assert rig.events.count("http_close") == 1
    assert rig.events.count("storage_close") == 1


@pytest.mark.asyncio
async def test_f01_real_eventing_quiesce_does_not_close_websocket():
    """Contract control: confirms why quiesce != shutdown in real source."""
    class Dispatcher:
        def __init__(self):
            self.stops=0
        async def shutdown(self):
            self.stops+=1

    class WS:
        def __init__(self):
            self.closed=0
        async def shutdown(self):
            self.closed+=1

    eventing = EventingManager.__new__(EventingManager)
    eventing.dispatcher_task = None
    eventing.dispatcher = Dispatcher()
    eventing.ws_manager = WS()

    await eventing.quiesce()
    assert eventing.dispatcher.stops == 1
    assert eventing.ws_manager.closed == 0
    await eventing.shutdown()
    assert eventing.ws_manager.closed == 1
