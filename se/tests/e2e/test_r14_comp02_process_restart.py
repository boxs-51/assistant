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
    launcher: asyncio.subprocess.Process
    server_pid: int
    server_create_time: float
    url: str
    headers: dict[str, str]


def _confirm_server_lineage(launcher_pid: int, server_pid: int) -> float:
    """A Windows venv launcher may spawn the actual interpreter."""
    assert server_pid != os.getpid(), "server PID equals pytest parent"
    process = psutil.Process(server_pid)
    if server_pid != launcher_pid:
        assert launcher_pid in {parent.pid for parent in process.parents()}, (
            "server PID not a descendant of the owned launcher"
        )
    return process.create_time()


async def _start_worker(mode, *, token, port, env, tmp_path):
    log = (tmp_path / f"comp02-{mode}.stderr.txt").open(
        "wb", buffering=0
    )
    child = None
    try:
        child_env = dict(env)
        child_env["R14_COMP02_TEST_TOKEN"] = token
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-B", "-m", WORKER_MODULE,
            "--mode", mode, "--port", str(port),
            cwd=str(ROOT), env=child_env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=log,
        )
        assert child.pid != os.getpid()
        headers = {"X-Comp02-Test-Token": token}
        url = f"http://127.0.0.1:{port}/_comp02"
        async with httpx.AsyncClient(timeout=6.0) as client:
            for _ in range(200):
                if child.returncode is not None:
                    break
                try:
                    response = await client.get(url + "/ready", headers=headers)
                    if response.status_code == 200:
                        info = response.json()
                        assert info["mode"] == mode
                        server_pid = int(info["server_pid"])
                        birth = _confirm_server_lineage(child.pid, server_pid)
                        return _SpawnedGateway(
                            launcher=child, server_pid=server_pid,
                            server_create_time=birth, url=url, headers=headers,
                        )
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    pass
                await asyncio.sleep(0.15)
        raise AssertionError(
            f"{mode} Gateway worker did not become ready; "
            f"pid={child.pid}, rc={child.returncode}"
        )
    except BaseException:
        if child is not None and child.returncode is None:
            try:
                descendants = psutil.Process(child.pid).children(recursive=True)
            except psutil.NoSuchProcess:
                descendants = []
            for descendant in reversed(descendants):
                try:
                    descendant.kill()
                except psutil.NoSuchProcess:
                    pass
            child.kill()
            await asyncio.wait_for(child.wait(), timeout=15)
        raise
    finally:
        log.close()


async def _stop_child(worker: _SpawnedGateway | None, *, hard: bool):
    if worker is None:
        return
    launcher = worker.launcher
    try:
        server = psutil.Process(worker.server_pid)
    except psutil.NoSuchProcess:
        server = None
    if server is not None:
        assert server.create_time() == worker.server_create_time, (
            "refusing to signal a recycled PID"
        )
        if worker.server_pid != launcher.pid and launcher.returncode is None:
            _confirm_server_lineage(launcher.pid, worker.server_pid)
        try:
            if hard:
                server.kill()
            else:
                server.terminate()
            await asyncio.to_thread(server.wait, timeout=15)
        except psutil.NoSuchProcess:
            pass
    if launcher.returncode is None:
        try:
            await asyncio.wait_for(launcher.wait(), timeout=12)
        except asyncio.TimeoutError:
            launcher.kill()
            await asyncio.wait_for(launcher.wait(), timeout=12)
    assert launcher.returncode is not None
    if server is not None:
        assert not server.is_running(), "server PID survived cleanup"


@pytest.mark.e2e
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
            await _stop_child(second, hard=False)
            await _stop_child(first, hard=True)
