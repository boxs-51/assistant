"""Expiry must close real transport and allow fresh capability registration."""
import asyncio
import pytest
from cl.src.core.realtime_client import GatewayRealtimeClient
from cl.src.core.capability_runtime import CapabilityRuntime
from cl.src.core.capability_dispatcher import CapabilityDispatcher
from se.tests.e2e.test_phase6_10_true_websocket_agent_client_loop import (
    _build_gateway_app,_build_client_registry,_start_uvicorn,_stop_uvicorn,
    _wait_until_async,OWNER_ID,CAPABILITY_ID,
)
from se.src.runtimes.connection.protocol import RealtimeEnvelope

@pytest.mark.asyncio
async def test_expiry_closes_real_socket_and_reconnects():
    app,catalog,server,_=_build_gateway_app()
    clock=[100.0]
    server.registry.lifecycle._clock=lambda:clock[0]
    uvicorn,worker,port=await _start_uvicorn(app)
    registry,effects=_build_client_registry()
    dispatcher=CapabilityDispatcher(registry,None)
    clients=[]
    async def connect(cid):
        client=GatewayRealtimeClient(f"http://127.0.0.1:{port}",
            {"Authorization":"Bearer synthetic-qa"},connection_id=cid,
            client_id="qa-desktop",timeout=5,heartbeat_interval=60,
            on_message=lambda message: caps.handle_message(message))
        clients.append(client)
        caps=CapabilityRuntime(registry,client,client_id="qa-desktop",
                               owner_id=OWNER_ID,dispatcher=dispatcher)
        dispatcher.set_realtime(client)
        await asyncio.to_thread(client.connect,wait_timeout=5)
        await asyncio.to_thread(caps.register,timeout=5)
        return client
    try:
        old=await connect("qa-old")
        clock[0]=200.0
        await server.evict_stale_connections()
        await _wait_until_async(lambda:not old.is_connected,timeout=3)
        assert server.registry.get("qa-old").state.value=="DISCONNECTED"
        assert catalog.get_implementation("qa-old:"+CAPABILITY_ID).state.value=="REMOVED"
        new=await connect("qa-new")
        assert new.is_connected and server.registry.is_active("qa-new")
        assert [i.connection_id for i in catalog.list_implementations(CAPABILITY_ID,routable_only=True)]==["qa-new"]
        result=await server.send_realtime(RealtimeEnvelope(type="capability.invoke",
            message_id="qa-invoke",invocation_id="qa-invoke",connection_id="qa-new",
            payload={"capability_id":CAPABILITY_ID,"arguments":{"value":"after reconnect"}}),timeout=5)
        assert result["echo"]=="after reconnect" and len(effects)==1
    finally:
        for client in clients:
            await asyncio.to_thread(client.close)
        dispatcher.shutdown()
        await _stop_uvicorn(uvicorn,worker)
