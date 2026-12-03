"""Expired transport must retire bindings and fail both pending domains."""
import asyncio
import pytest
from se.src.runtimes.connection.runtime import ConnectionRuntime
from se.src.runtimes.connection.protocol import RealtimeEnvelope
from se.src.runtimes.connection.multiplexer import RemoteConnectionLost
from se.src.runtimes.capability.catalog import CapabilityCatalog
from se.src.runtimes.capability.registration import ClientCapabilityRegistrationService
from se.tests.architecture.test_phase6_5_client_registration import make_request
from se.tests.architecture.test_phase6_3_realtime_multiplex import FakeSocket


@pytest.mark.asyncio
async def test_heartbeat_eviction_retires_transport_and_pending_waiters():
    runtime=ConnectionRuntime()
    catalog=CapabilityCatalog()
    service=ClientCapabilityRegistrationService(catalog,runtime.registry)
    runtime.registration_service=service
    now=[100.0]
    runtime.registry.lifecycle._clock=lambda:now[0]
    def connect(cid):
        socket=FakeSocket()
        runtime.registry.register("session","user-1",socket,connection_id=cid)
        runtime.registry.activate(cid)
        req=make_request(connection_id=cid)
        req.capabilities[0].implementation_id=cid+":echo"
        service.register(req)
        return socket
    old=connect("conn-1")
    def frame(kind,cid,inv):
        return RealtimeEnvelope(type=kind,message_id=kind+inv,connection_id=cid,
            invocation_id=inv,payload={"output":"late"} if kind=="capability.result" else {})
    execution=asyncio.create_task(runtime.realtime.invoke(frame("capability.invoke","conn-1","qa-exec"),timeout=30))
    reconcile=asyncio.create_task(runtime.realtime.reconcile(frame("capability.reconcile","conn-1","qa-reconcile"),timeout=30))
    try:
        await asyncio.sleep(0)
        assert len(old.messages)==2
        now[0]=190
        # Drive one real heartbeat monitor iteration without a wall-clock wait.
        from unittest.mock import patch
        async def tick(_):
            runtime._is_running=False
        runtime._is_running=True
        with patch("se.src.runtimes.connection.runtime.asyncio.sleep",tick):
            await runtime._monitor_heartbeats()
        assert runtime.registry.get("conn-1").state.value=="DISCONNECTED"
        assert catalog.list_implementations("desktop.echo",routable_only=True)==[]
        for task in (execution,reconcile):
            with pytest.raises(RemoteConnectionLost):
                await asyncio.wait_for(asyncio.shield(task),0.5)
        assert not await runtime.realtime.handle_inbound("conn-1",frame("capability.result","conn-1","qa-exec"))
        with pytest.raises(ValueError):
            await runtime.realtime.handle_inbound("conn-1",frame("connection.heartbeat","conn-1","qa-heartbeat"))
        new=connect("conn-2")
        assert runtime.registry.is_active("conn-2")
        assert len(catalog.list_implementations("desktop.echo",routable_only=True))==1
        await runtime.disconnect_connection("conn-1")
        assert runtime.registry.get_socket("session") is new
    finally:
        for task in (execution,reconcile):
            if not task.done(): task.cancel()
        await asyncio.gather(execution,reconcile,return_exceptions=True)


@pytest.mark.asyncio
async def test_expiry_closes_exact_bound_socket_after_retiring_authority():
    runtime=ConnectionRuntime()
    now=[100.]
    runtime.registry.lifecycle._clock=lambda:now[0]
    closed=[]
    class Socket(FakeSocket):
        async def close(self, *, code):
            assert not runtime.registry.is_active("expired")
            closed.append(code)
    runtime.registry.register("qa","user-1",Socket(),connection_id="expired")
    runtime.registry.activate("expired")
    now[0]=200.
    await runtime.evict_stale_connections()
    assert closed==[1001]
