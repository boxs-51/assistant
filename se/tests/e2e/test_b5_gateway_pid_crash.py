"""Real Gateway PID death after Desktop Tool effect but before R6 receipt."""
import asyncio
import sys
import threading
from pathlib import Path
import pytest
import psutil
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from cl.src.core.client_invocation_ledger import ClientInvocationLedger, ClientInvocationLedgerState
from se.src.infrastructure.storage.models.sql.capability.invocation import CapabilityInvocationRecord, CapabilityInvocationAttemptRecord
from se.src.infrastructure.storage.models.sql.agent.tool_call import AgentToolCallRecord
from se.src.infrastructure.storage.repositories.capability_invocations import SqlCapabilityInvocationStore
from se.src.runtimes.capability.invocation import CapabilityInvocationLifecycle
from se.src.runtimes.capability.contracts.invocation import CapabilityInvocationState, CapabilityWaitReason, RemoteOutcomeState
from se.tests.integration.test_uar01b3_lineage_activation import _Uow
from se.tests.e2e.test_r6_e_remote_reconciliation_faults import (
    _BlockingResultRealtime, _client_registry, _close_generation, _connect_client,
    _free_tcp_port, _ledger_record,
)
from se.src.runtimes.capability.contracts.definition import CapabilityIdempotency
INVOCATION = "b5-gateway-crash-r6"

async def gateway_child(database, port, trigger, mode, *, owner_user_id=None):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "se.tests.e2e._b5_gateway_crash_worker",
        str(database), str(port), str(trigger), mode,
        *([owner_user_id] if owner_user_id else []),
        cwd=str(Path(__file__).resolve().parents[3]),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    log = []
    try:
        for _ in range(40):
            line = await asyncio.wait_for(proc.stdout.readline(), timeout=16)
            if not line:
                raise AssertionError(f"Gateway exited before READY: {log[-12:]}")
            message = line.decode(errors="replace").strip()
            log.append(message)
            if "B5_GATEWAY_PID_READY" in message:
                reported_pid = int(message.split()[1])
                actual = psutil.Process(reported_pid)
                ancestors = [item.pid for item in actual.parents()]
                assert proc.pid == reported_pid or proc.pid in ancestors
                assert "se.tests.e2e._b5_gateway_crash_worker" in " ".join(actual.cmdline())
                return proc, reported_pid
        raise AssertionError(f"Gateway not ready: {log[-12:]}")
    except BaseException:
        if proc.returncode is None: proc.kill()
        await proc.wait()
        raise

async def finish_child(proc, verified_pid=None):
    if proc is None:
        return
    if verified_pid is not None:
        try:
            actual = psutil.Process(verified_pid)
            command = " ".join(actual.cmdline())
            parents = [item.pid for item in actual.parents()]
            if (
                "se.tests.e2e._b5_gateway_crash_worker" in command
                and (proc.pid == verified_pid or proc.pid in parents)
            ):
                actual.kill()
                await asyncio.to_thread(actual.wait, 8)
        except psutil.NoSuchProcess:
            pass
    if proc.returncode is None:
        proc.kill()
    await asyncio.wait_for(proc.wait(), timeout=10)


@pytest.mark.asyncio
async def test_b5_real_gateway_pid_killed_after_tool_effect_before_terminal_receipt(tmp_path):
    database = tmp_path / "gateway-invocations.sqlite3"
    ledger_path = tmp_path / "client-ledger.sqlite3"
    engine = create_async_engine("sqlite+aiosqlite:///" + database.as_posix())
    async with engine.begin() as conn:
        await conn.run_sync(CapabilityInvocationRecord.__table__.create)
        await conn.run_sync(CapabilityInvocationAttemptRecord.__table__.create)
        await conn.run_sync(AgentToolCallRecord.__table__.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    wire = SqlCapabilityInvocationStore(lambda: _Uow(sessions))
    calls = []
    def tool(value, **kwargs):
        calls.append(value)
        return {"value": value, "count": len(calls)}
    registry = _client_registry(tool, idempotency=CapabilityIdempotency.IDEMPOTENT)
    result_ready, allow_send = threading.Event(), threading.Event()
    first = second = third = first_client = next_client = third_client = None
    first_pid = second_pid = third_pid = None
    try:
        port1 = _free_tcp_port()
        trigger1 = tmp_path / "dispatch.signal"
        first, first_pid = await gateway_child(database, port1, trigger1, "dispatch")
        first_client = await _connect_client(
            port=port1, registry=registry,
            ledger=ClientInvocationLedger(ledger_path),
            connection_id="b5-gateway-k1",
            realtime_cls=_BlockingResultRealtime,
            realtime_kwargs={"result_ready_event": result_ready, "allow_send_event": allow_send},
        )
        trigger1.touch()
        if not await asyncio.to_thread(result_ready.wait, 12.0):
            if first.returncode is None and psutil.pid_exists(first_pid):
                process = psutil.Process(first_pid)
                if "se.tests.e2e._b5_gateway_crash_worker" in " ".join(process.cmdline()):
                    process.kill()
            data, _ = await asyncio.wait_for(first.communicate(), timeout=8)
            raise AssertionError("Gateway never reached persisted client result; stdout=" +
                                 data.decode(errors="replace")[-4500:])
        receipt = _ledger_record(first_client.ledger, INVOCATION)
        assert receipt is not None and receipt.state is ClientInvocationLedgerState.TERMINAL
        assert calls == ["crash-window"]
        assert first.returncode is None
        process = psutil.Process(first_pid)
        assert "se.tests.e2e._b5_gateway_crash_worker" in " ".join(process.cmdline())
        process.kill()
        await asyncio.wait_for(asyncio.to_thread(process.wait, 8), timeout=10)
        await asyncio.wait_for(first.wait(), timeout=10)
        assert first.returncode != 0
        assert not process.is_running()
        allow_send.set()
        await _close_generation(first_client, shutdown_dispatcher=True)
        first_client = None
        pending = await wire.get(INVOCATION)
        assert pending is not None
        assert pending.state is CapabilityInvocationState.RUNNING
        assert pending.remote_outcome_state is RemoteOutcomeState.IN_FLIGHT
        assert pending.origin_client_id == "r6e-client-1"

        port2 = _free_tcp_port()
        trigger2 = tmp_path / "reconcile.signal"
        second, second_pid = await gateway_child(database, port2, trigger2, "reconcile")
        assert second_pid != first_pid
        next_client = await _connect_client(
            port=port2, registry=registry,
            ledger=ClientInvocationLedger(ledger_path),
            connection_id="b5-gateway-k2",
        )
        trigger2.touch()
        output, _ = await asyncio.wait_for(second.communicate(), timeout=18)
        assert second.returncode == 0, output.decode(errors="replace")[-3500:]
        assert "B5_GATEWAY_RECONCILE_HOLD REMOTE_RESULT_RECONCILIATION_REQUIRED" in output.decode(errors="replace")
        blocked = await wire.get(INVOCATION)
        assert blocked is not None
        assert blocked.state is CapabilityInvocationState.RUNNING
        assert blocked.remote_outcome_state is not RemoteOutcomeState.TERMINAL_COMMITTED
        assert calls == ["crash-window"]
        # Test-only transition after verified OS PID death; NOT production auto-recovery.
        assert first_pid != second_pid and first.returncode != 0
        await CapabilityInvocationLifecycle(wire).transition(
            blocked, CapabilityInvocationState.WAITING,
            wait_reason=CapabilityWaitReason.CONNECTION,
            remote_outcome_state=RemoteOutcomeState.OUTCOME_UNKNOWN,
        )
        await _close_generation(next_client, shutdown_dispatcher=True)
        next_client = None
        port3 = _free_tcp_port()
        trigger3 = tmp_path / "verified-reconcile.signal"
        third, third_pid = await gateway_child(database, port3, trigger3, "reconcile_verified")
        assert third_pid not in (first_pid, second_pid)
        third_client = await _connect_client(
            port=port3, registry=registry,
            ledger=ClientInvocationLedger(ledger_path),
            connection_id="b5-gateway-k3",
        )
        trigger3.touch()
        terminal_output, _ = await asyncio.wait_for(third.communicate(), timeout=18)
        assert third.returncode == 0, terminal_output.decode(errors="replace")[-2500:]
        assert "B5_GATEWAY_RECONCILED TERMINAL" in terminal_output.decode(errors="replace")
        current = await wire.get(INVOCATION)
        assert current is not None
        assert current.state is CapabilityInvocationState.COMPLETED
        assert current.remote_outcome_state is RemoteOutcomeState.TERMINAL_COMMITTED
        assert current.output == {"value": "crash-window", "count": 1}
        assert calls == ["crash-window"]
        print("B5_GATEWAY_PID_CRASH_PROOF", first_pid, second_pid, third_pid, flush=True)

    finally:
        allow_send.set()
        await _close_generation(third_client, shutdown_dispatcher=True)
        await _close_generation(next_client, shutdown_dispatcher=True)
        await _close_generation(first_client, shutdown_dispatcher=True)
        await finish_child(first, first_pid)
        await finish_child(second, second_pid)
        await finish_child(third, third_pid)
        await engine.dispose()
