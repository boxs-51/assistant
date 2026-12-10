"""Isolated real Uvicorn Gateway PID worker for R6/B5 crash-window tests."""
import asyncio
import os
from pathlib import Path
import sys

import uvicorn
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import se.src.infrastructure.storage.core.unit_of_work  # noqa: F401
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.runtimes.capability.contracts.invocation import ExistingInvocationContinuationMode
from se.tests.integration.test_r7_f_resume_claim_atomicity import (
    CAPABILITY as B5_CAPABILITY, USER as B5_USER, INVOCATION as B5_INVOCATION,
    K2 as B5_CONNECTION,
)
from se.src.runtimes.capability.contracts.error import CapabilityError
from se.src.runtimes.capability.contracts.error import REMOTE_RESULT_RECONCILIATION_REQUIRED
from se.tests.integration.test_uar01b3_lineage_activation import _Uow
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    CAPABILITY_ID, _build_gateway_app, _identity, _server_runtime, _wait_until_async,
)

INVOCATION = "b5-gateway-crash-r6"
SESSION = "r6e-session-1"


async def main(db_path, port, marker_file, mode, owner_user_id=None):
    if mode in {"b5_orphan_auto", "b5_orphan_auto_notfound"}:
        # Windows terminal cp1252 must not mask the underlying boot/runtime error.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    engine = create_async_engine("sqlite+aiosqlite:///" + db_path)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    runtime_store = SqlCapabilityInvocationStore(lambda: _Uow(sessions))
    app, catalog, connections = _build_gateway_app(
        websocket_user_id=(owner_user_id or B5_USER)
        if mode in {"b5_dispatch", "b5_dispatch_hold", "b5_orphan_reconcile", "b5_orphan_auto", "b5_orphan_auto_notfound"} else "r6e-user-1",
    )
    capability, wire = _server_runtime(catalog, connections, store=runtime_store)
    if mode in {"b5_orphan_auto", "b5_orphan_auto_notfound"}:
        app.state.container.agent_durable_store = DurableAgentStore(lambda: _Uow(sessions))
        app.state.container.capability_runtime = capability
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
        if mode in {"b5_dispatch", "b5_dispatch_hold"}:
            observed = await wire.get(B5_INVOCATION)
            assert observed is not None
            assert observed.capability_id == B5_CAPABILITY
            print("B5_GATEWAY_MARKED_DISPATCH_BEGIN", os.getpid(), observed.revision, flush=True)
            result = await capability.continue_invocation(
                B5_INVOCATION, target_connection_id=B5_CONNECTION,
                mode=ExistingInvocationContinuationMode.DISPATCH_NOT_DISPATCHED,
                expected_revision=observed.revision,
                expected_request_fingerprint=observed.request_fingerprint,
            )
            print("B5_GATEWAY_MARKED_DISPATCH_RESULT", result, flush=True)
            if mode == "b5_dispatch_hold":
                print("B5_GATEWAY_R6_COMMITTED_WAITING_FOR_PID_CRASH", os.getpid(), flush=True)
                await asyncio.Event().wait()
        elif mode == "dispatch":
            print("B5_GATEWAY_DISPATCH_BEGIN", os.getpid(), flush=True)
            result = await capability.execute_capability(
                CAPABILITY_ID, {"value": "crash-window"},
                _identity(), invocation_id=INVOCATION,
                session_id=SESSION, connection_id="b5-gateway-k1",
                metadata={"max_attempts": 2},
                timeout_seconds=25,
            )
            print("B5_GATEWAY_DISPATCH_RESULT", result, flush=True)
        elif mode == "b5_orphan_auto":
            for _ in range(220):
                state = await wire.get(B5_INVOCATION)
                if state is not None and state.remote_outcome_state.value == "TERMINAL_COMMITTED":
                    print("B5_CLIENT_REGISTER_AUTO_TERMINAL_COMMITTED", os.getpid(), flush=True)
                    break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("Registered Client did not auto-reconcile orphan R6")
        elif mode == "b5_orphan_auto_notfound":
            for _ in range(30):
                state = await wire.get(B5_INVOCATION)
                assert state is not None
                assert state.remote_outcome_state.value == "OUTCOME_UNKNOWN"
                await asyncio.sleep(0.05)
            print("B5_CLIENT_LEDGER_NOT_FOUND_F1_HOLD", os.getpid(), flush=True)
        elif mode == "b5_orphan_reconcile":
            current = await runtime_store.get(B5_INVOCATION)
            attempts = await runtime_store.list_attempts(B5_INVOCATION)
            assert current is not None and attempts
            result = await DurableAgentStore(lambda: _Uow(sessions)).reconcile_marked_orphan_terminal(
                execution_id=current.execution_id,
                invocation_id=B5_INVOCATION,
                expected_invocation_revision=current.revision,
                expected_attempt_id=attempts[-1].attempt_id,
                capability_runtime=capability,
                target_connection_id=B5_CONNECTION,
            )
            assert result is True
            print("B5_ORPHAN_CLIENT_VERIFIED_TERMINAL_COMMITTED", os.getpid(), flush=True)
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
