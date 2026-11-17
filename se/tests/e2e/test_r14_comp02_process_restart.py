"""R14-COMP-02 Phase A: two real Python server PIDs, one durable PostgreSQL DB.

Not yet the composed HITL + K1/K2 end-to-end slice. Uses the PG01 isolated
schema fixture and R7-J real Gateway/Agent server bootstrap.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys

import httpx
import psutil
import pytest

from se.tests.e2e.r14_comp02_contract import TASK_ID, REQUEST_ID
from se.tests.e2e.r14_comp02_owned_process import OwnedWindowsProcess
from se.tests.integration.test_r14_pg01_postgres_races import _postgres_store
from se.tests.integration.test_r9_h_race_matrix import _E1_EXECUTION, _E1_CHECKPOINT


ROOT = Path(__file__).resolve().parents[3]
WORKER_MODULE = "se.tests.e2e.r14_comp02_server_worker"


def test_comp02_test_server_worker_module_available():
    assert importlib.util.find_spec(WORKER_MODULE), (
        "RED: missing true OS-process Gateway worker for R14-COMP-02"
    )


def _unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@dataclass(frozen=True)
class _SpawnedGateway:
    launcher: OwnedWindowsProcess
    server_pid: int
    server_create_time: float
    port: int
    url: str
    headers: dict[str, str]


def _confirm_server_lineage(owner: OwnedWindowsProcess, server_pid: int):
    """Job ownership remains valid even when the venv shim has exited."""
    assert server_pid != os.getpid(), "server PID equals pytest parent"
    assert owner.owns_pid(server_pid), "server PID not in the test-owned Job"
    process = psutil.Process(server_pid)
    return process.create_time()


async def _start_worker(mode, *, token, port, env, tmp_path):
    child_env = dict(env)
    child_env["R14_COMP02_TEST_TOKEN"] = token
    child = OwnedWindowsProcess.start(
        [sys.executable, "-B", "-m", WORKER_MODULE,
         "--mode", mode, "--port", str(port)],
        cwd=ROOT, env=child_env,
        stderr_path=tmp_path / f"comp02-{mode}.stderr.txt",
    )
    try:
        headers = {"X-Comp02-Test-Token": token}
        url = f"http://127.0.0.1:{port}/_comp02"
        async with httpx.AsyncClient(timeout=6.0) as client:
            for _ in range(200):
                # The venv launcher may exit while its interpreter is live.
                # The Job, not launcher.returncode, owns all descendants.
                if child.active_processes() == 0:
                    break
                try:
                    response = await client.get(url + "/ready", headers=headers)
                    if response.status_code == 200:
                        info = response.json()
                        assert info["mode"] == mode
                        server_pid = int(info["server_pid"])
                        birth = _confirm_server_lineage(child, server_pid)
                        return _SpawnedGateway(
                            launcher=child, server_pid=server_pid,
                            server_create_time=birth, port=port,
                            url=url, headers=headers,
                        )
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    pass
                await asyncio.sleep(0.15)
        raise AssertionError(
            f"{mode} Gateway Job did not become ready; "
            f"launcher_pid={child.pid}, rc={child.returncode}"
        )
    except BaseException as initial:
        try:
            await child.terminate()
        except BaseException as cleanup:
            raise BaseExceptionGroup(
                "COMP02 startup and Job cleanup both failed",
                [initial, cleanup],
            ) from None
        raise


def _is_same_process_alive(pid: int, create_time: float) -> bool:
    try:
        return psutil.Process(pid).create_time() == create_time
    except psutil.NoSuchProcess:
        return False


def _port_is_free(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.35)
        return sock.connect_ex(("127.0.0.1", port)) != 0


async def _stop_child(worker: _SpawnedGateway | None, *, hard: bool):
    if worker is None:
        return
    owner = worker.launcher
    soft_error = None
    try:
        if not hard and owner.owns_pid(worker.server_pid):
            # Best effort graceful shutdown, but never skip the Job finalizer.
            try:
                server = psutil.Process(worker.server_pid)
                assert server.create_time() == worker.server_create_time, (
                    "server PID was recycled"
                )
                server.terminate()
                await asyncio.to_thread(server.wait, timeout=12)
            except (psutil.NoSuchProcess, psutil.TimeoutExpired) as exc:
                if isinstance(exc, psutil.TimeoutExpired):
                    soft_error = exc
    finally:
        # Terminate and close the ENTIRE owned Job regardless of errors above.
        # This remains effective after the Windows venv launcher has exited.
        await owner.terminate()

    for _ in range(40):
        if (not _is_same_process_alive(
                worker.server_pid, worker.server_create_time)
                and _port_is_free(worker.port)):
            break
        await asyncio.sleep(0.1)
    assert not _is_same_process_alive(
        worker.server_pid, worker.server_create_time
    ), "owned Gateway server PID survived shutdown"
    assert _port_is_free(worker.port), "Gateway TCP listener survived cleanup"
    assert owner.returncode is not None, "owned launcher not reaped"
    if soft_error is not None:
        raise RuntimeError(
            "graceful Gateway shutdown timed out; Job fallback completed"
        ) from soft_error


async def _cleanup_workers(first, second, *, original_error=None):
    """Reclaim BOTH owned Jobs even if one cleanup fails.

    Preserve the original test failure alongside cleanup failures.
    """
    cleanup_errors = []
    for owned, force in ((second, False), (first, True)):
        try:
            await _stop_child(owned, hard=force)
        except BaseException as exc:
            cleanup_errors.append(exc)
    if cleanup_errors:
        raise BaseExceptionGroup(
            "COMP02 test and Job cleanup failures",
            ([original_error] if original_error is not None else [])
            + cleanup_errors,
        ) from None


@pytest.mark.e2e
@pytest.mark.skipif(sys.platform != "win32", reason="Windows Job process boundary")
@pytest.mark.asyncio
async def test_comp02_pg_restart_new_server_pid_retains_sql_claim_and_checkpoint(
    tmp_path,
):
    # _postgres_store rejects any shared, nonempty, non-loopback database.
    async with _postgres_store() as (sessions, factory, store):
        token = secrets.token_hex(24)
        first = second = None
        port_one, port_two = _unused_port(), _unused_port()
        assert port_one != port_two
        env = os.environ.copy()
        try:
            first = await _start_worker(
                "s1", token=token, port=port_one, env=env,
                tmp_path=tmp_path,
            )
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    first.url + "/seed", headers=first.headers,
                )
                response.raise_for_status()
                before = response.json()
            assert before["server_pid"] == first.server_pid
            assert before["task_state"] == "WAITING"
            assert before["execution_state"] == "WAITING"
            assert before["claim_state"] == "CREATED"
            assert before["checkpoint_id"] == _E1_CHECKPOINT
            assert before["execution_id"] == _E1_EXECUTION
            assert before["database_backend_pid"] > 0
            # An unauthenticated localhost caller must not use test endpoints.
            async with httpx.AsyncClient(timeout=6.0) as client:
                unauth = await client.get(first.url + "/ready")
                assert unauth.status_code == 403
            # The first OS process was alive until after SQL commit readback.
            assert first.launcher.returncode is None
            await _stop_child(first, hard=True)
            assert first.launcher.returncode is not None
            # Independent parent session witnesses committed state after
            # S1 PID is gone and before S2 has been spawned.
            async with factory() as uow:
                durable_task = await uow.agents.get_task(TASK_ID)
                durable_claim = await uow.agents.get_resume_claim_by_request_id(
                    REQUEST_ID
                )
                assert durable_task.status == "WAITING"
                assert durable_claim.state == "CREATED"
                await uow.commit()

            second = await _start_worker(
                "s2", token=token, port=port_two, env=env,
                tmp_path=tmp_path,
            )
            assert second.server_pid != first.server_pid
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.get(
                    second.url + "/snapshot", headers=second.headers,
                )
                response.raise_for_status()
                rehydrated = response.json()
                assert rehydrated["server_pid"] == second.server_pid
                for key in (
                    "task_state", "task_revision", "execution_state",
                    "execution_revision", "claim_state", "claim_revision",
                    "checkpoint_id", "checkpoint_execution_revision",
                    "execution_id", "claim_id",
                ):
                    assert rehydrated[key] == before[key], key
                response = await client.post(
                    second.url + "/terminalize", headers=second.headers,
                )
                response.raise_for_status()
                after = response.json()
                assert after["task_state"] == "COMPLETED"
                assert after["claim_state"] == "REJECTED"
                assert after["claim_rejection_code"] == "TASK_RESOLVED"
                assert after["claim_revision"] > before["claim_revision"]
                assert after["task_revision"] > before["task_revision"]
            # Parent itself reads SQL in a third process/session owner.
            async with factory() as uow:
                task = await uow.agents.get_task(TASK_ID)
                claim = await uow.agents.get_resume_claim_by_request_id(
                    REQUEST_ID,
                )
                assert task.status == "COMPLETED"
                assert claim.state == "REJECTED"
                await uow.commit()
            print("COMP02_PHASE_A_RECEIPT", json.dumps({
                "parent_pid": os.getpid(),
                "s1_launcher_pid": first.launcher.pid,
                "s1_server_pid": first.server_pid,
                "s2_launcher_pid": second.launcher.pid,
                "s2_server_pid": second.server_pid,
                "s1_postgres_backend_pid": before["database_backend_pid"],
                "s2_postgres_backend_pid": rehydrated["database_backend_pid"],
                "checkpoint_id": before["checkpoint_id"],
                "task_revision_before": before["task_revision"],
                "task_revision_after": after["task_revision"],
                "claim_state_before": before["claim_state"],
                "claim_state_after": after["claim_state"],
                "s1_forced_termination": True,
            }, sort_keys=True), flush=True)
        finally:
            await _cleanup_workers(
                first, second, original_error=sys.exc_info()[1]
            )
