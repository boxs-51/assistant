"""Isolated real Uvicorn Gateway PID worker for R6/B5 crash-window tests."""
import asyncio
import os
from pathlib import Path
import sys

import uvicorn
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import se.src.infrastructure.storage.core.unit_of_work  # noqa: F401
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.capability.contracts.error import CapabilityError
from se.src.runtimes.capability.contracts.error import REMOTE_RESULT_RECONCILIATION_REQUIRED
from se.tests.integration.test_uar01b3_lineage_activation import _Uow
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _build_gateway_app, _identity, _server_runtime, _wait_until_async,
)

INVOCATION = "b5-gateway-crash-r6"
SESSION = "r6e-session-1"


async def main(db_path, port, marker_file, mode):
    engine = create_async_engine("sqlite+aiosqlite:///" + db_path)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    runtime_store = SqlCapabilityInvocationStore(lambda: _Uow(sessions))
    app, catalog, connections = _build_gateway_app()
    capability, wire = _server_runtime(catalog, connections, store=runtime_store)
    config = uvicorn.Config(
        app, host="127.0.0.1", port=int(port), log_level="error",
        access_log=False, timeout_graceful_shutdown=2.0,
    )
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    try:
        await _wait_until_async(lambda: server.started or serving.done(), timeout=12)
        assert server.started and not serving.done()
        print("B5_GATEWAY_PID_READY", os.getpid(), mode, flush=True)
        trigger = Path(marker_file)
        await _wait_until_async(trigger.is_file, timeout=25)
        if mode == "dispatch":
            print("B5_GATEWAY_DISPATCH_BEGIN", os.getpid(), flush=True)
            result = await capability.execute_capability(
                CAPABILITY_ID, {"value": "crash-window"},
                _identity(), invocation_id=INVOCATION,
                session_id=SESSION, connection_id="b5-gateway-k1",
                metadata={"max_attempts": 2},
                timeout_seconds=25,
            )
            print("B5_GATEWAY_DISPATCH_RESULT", result, flush=True)
        elif mode in {"reconcile", "reconcile_verified"}:
            connection_id = "b5-gateway-k2" if mode == "reconcile" else "b5-gateway-k3"
            print("B5_GATEWAY_RECONCILE_BEGIN", os.getpid(), flush=True)
            try:
                outcome = await capability.reconcile_remote_invocation(
                    INVOCATION, connection_id, timeout=12.0,
                )
            except CapabilityError as error:
                if mode != "reconcile" or error.code != REMOTE_RESULT_RECONCILIATION_REQUIRED:
                    raise
                print("B5_GATEWAY_RECONCILE_HOLD", error.code, flush=True)
            else:
                print("B5_GATEWAY_RECONCILED", outcome.status.value, flush=True)
        else:
            raise ValueError("Invalid test worker mode")
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, timeout=7)
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
