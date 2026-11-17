"""RED-first Windows process ownership/cleanup contract for COMP02 Phase A."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys

import psutil
import pytest

from se.tests.e2e.r14_comp02_owned_process import OwnedWindowsProcess

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows Job Object requires Win32"
)


@pytest.mark.asyncio
async def test_owned_windows_job_early_launcher_exit_kills_surviving_child(tmp_path):
    """Launcher can exit while venv interpreter is alive; the child must die."""
    script = tmp_path / "launcher.py"
    pid_file = tmp_path / "child.pid"
    script.write_text(
        "import subprocess,sys\n"
        "p=subprocess.Popen([sys.executable,'-B','-c',"
        "'import time;time.sleep(45)'],"
        "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,"
        "stderr=subprocess.DEVNULL)\n"
        "open(sys.argv[1],'w').write(str(p.pid))\n",
        encoding="utf-8",
    )
    owned = OwnedWindowsProcess.start(
        [sys.executable, "-B", str(script), str(pid_file)],
        cwd=Path.cwd(), env=os.environ.copy(),
        stderr_path=tmp_path / "worker.err",
    )
    child_pid = None
    try:
        for _ in range(120):
            if pid_file.exists():
                child_pid = int(pid_file.read_text())
                break
            await asyncio.sleep(0.1)
        assert child_pid is not None, "launcher failed to spawn grandchild"
        # Prove the test actually exercises the reported early-exit branch.
        for _ in range(40):
            if owned.returncode is not None:
                break
            await asyncio.sleep(0.05)
        assert owned.returncode is not None, "launcher has not exited"
        assert owned.owns_pid(child_pid), "child escaped the owned Job"
        assert psutil.pid_exists(child_pid)
        await owned.terminate()
        assert not psutil.pid_exists(child_pid), "Job cleanup leaked child"
        assert not psutil.pid_exists(owned.launcher_pid), "launcher leaked"
    finally:
        await owned.terminate()


@pytest.mark.asyncio
async def test_owned_windows_job_cleanup_after_simulated_wait_timeout(tmp_path, monkeypatch):
    """Even if a wait times out, job closure must prevent an orphan."""
    owned = OwnedWindowsProcess.start(
        [sys.executable, "-B", "-c", "import time;time.sleep(45)"],
        cwd=Path.cwd(), env=os.environ.copy(),
        stderr_path=tmp_path / "timeout.err",
    )
    from se.tests.e2e import r14_comp02_owned_process as process_mod
    original = process_mod.win32event.WaitForSingleObject
    fired = False
    def one_timeout(handle, milliseconds):
        nonlocal fired
        if not fired:
            fired = True
            return process_mod.win32event.WAIT_TIMEOUT
        return original(handle, milliseconds)
    monkeypatch.setattr(process_mod.win32event, "WaitForSingleObject", one_timeout)
    try:
        with pytest.raises(TimeoutError):
            await owned.wait_launcher(timeout_seconds=0.1)
        await owned.terminate()
        assert not psutil.pid_exists(owned.launcher_pid)
    finally:
        await owned.terminate()
    assert fired

@pytest.mark.asyncio
async def test_stop_child_timeout_still_finalizes_owned_job(monkeypatch):
    from unittest.mock import AsyncMock
    from se.tests.e2e import test_r14_comp02_process_restart as e2e

    class Owned:
        returncode = 137
        terminated = False
        def owns_pid(self, pid):
            return True
        async def terminate(self):
            self.terminated = True

    class StuckServer:
        def create_time(self):
            return 12.0
        def terminate(self):
            pass
        def wait(self, timeout):
            raise psutil.TimeoutExpired(timeout, pid=123)

    owner = Owned()
    worker = e2e._SpawnedGateway(
        launcher=owner, server_pid=123, server_create_time=12.0,
        port=65515, url="http://127.0.0.1:65515", headers={},
    )
    monkeypatch.setattr(e2e.psutil, "Process", lambda _: StuckServer())
    monkeypatch.setattr(e2e, "_is_same_process_alive", lambda *a: False)
    monkeypatch.setattr(e2e, "_port_is_free", lambda *a: True)
    with pytest.raises(RuntimeError, match="Job fallback completed"):
        await e2e._stop_child(worker, hard=False)
    assert owner.terminated


@pytest.mark.asyncio
async def test_multiple_worker_cleanup_preserves_original_error(monkeypatch):
    from se.tests.e2e import test_r14_comp02_process_restart as e2e

    visited = []
    async def fake_stop(worker, *, hard):
        visited.append(worker)
        if worker == "s2":
            raise RuntimeError("second server cleanup failed")
    monkeypatch.setattr(e2e, "_stop_child", fake_stop)
    original = ValueError("initial test assertion failed")
    with pytest.raises(BaseExceptionGroup) as capture:
        await e2e._cleanup_workers("s1", "s2", original_error=original)
    assert visited == ["s2", "s1"]
    assert original in capture.value.exceptions
    assert any("second server cleanup failed" in str(exc)
               for exc in capture.value.exceptions)


@pytest.mark.asyncio
async def test_job_close_fallback_kills_child_when_win32_terminate_fails(
    tmp_path, monkeypatch,
):
    from se.tests.e2e import r14_comp02_owned_process as process_mod

    owned = OwnedWindowsProcess.start(
        [sys.executable, "-B", "-c", "import time;time.sleep(45)"],
        cwd=Path.cwd(), env=os.environ.copy(),
        stderr_path=tmp_path / "close-fallback.err",
    )
    pid = owned.launcher_pid

    def fail_terminate(_job, _code):
        raise OSError("synthetic TerminateJobObject failure")

    async def fail_wait(*, timeout_seconds):
        raise TimeoutError("synthetic process wait timeout")

    monkeypatch.setattr(
        process_mod.win32job, "TerminateJobObject", fail_terminate
    )
    monkeypatch.setattr(owned, "wait_launcher", fail_wait)
    with pytest.raises(ExceptionGroup, match="cleanup failed"):
        await owned.terminate()
    assert owned._closed
    for _ in range(40):
        if not psutil.pid_exists(pid):
            break
        await asyncio.sleep(0.1)
    assert not psutil.pid_exists(pid), "KILL_ON_JOB_CLOSE failed to reap launcher"


@pytest.mark.asyncio
async def test_suspended_launcher_assignment_failure_never_executes(
    tmp_path, monkeypatch,
):
    from se.tests.e2e import r14_comp02_owned_process as process_mod

    marker = tmp_path / "should-not-exist.txt"
    real_create = process_mod.win32process.CreateProcess
    captured = []

    def capture_process(*args, **kwargs):
        result = real_create(*args, **kwargs)
        captured.append(result[2])
        return result

    def reject_job(*args, **kwargs):
        raise OSError("synthetic Job assignment denied")

    monkeypatch.setattr(
        process_mod.win32process, "CreateProcess", capture_process
    )
    monkeypatch.setattr(
        process_mod.win32job, "AssignProcessToJobObject", reject_job
    )
    with pytest.raises(OSError, match="assignment denied"):
        OwnedWindowsProcess.start(
            [sys.executable, "-B", "-c",
             "from pathlib import Path;Path("
             + repr(str(marker)) + ").write_text('unexpected')"],
            cwd=Path.cwd(), env=os.environ.copy(),
            stderr_path=tmp_path / "assign.err",
        )
    assert len(captured) == 1
    for _ in range(40):
        if not psutil.pid_exists(captured[0]):
            break
        await asyncio.sleep(0.1)
    assert not psutil.pid_exists(captured[0])
    assert not marker.exists(), "suspended launcher executed before Job assign"


@pytest.mark.asyncio
async def test_gateway_startup_failure_reclaims_job_and_listener(tmp_path):
    """Real Windows failure path; worker never gets a PostgreSQL opt-in."""
    from se.tests.e2e import test_r14_comp02_process_restart as e2e

    port = e2e._unused_port()
    env = dict(os.environ)
    env.pop("R14_PG01_TEST_DSN", None)
    env["R14_PG01_TEST_ENABLED"] = "0"
    env["R14_PG01_REQUIRE_BACKEND"] = "1"
    with pytest.raises(AssertionError, match="did not become ready"):
        await asyncio.wait_for(
            e2e._start_worker(
                "s1", token="testonly_" + "x" * 48,
                port=port, env=env, tmp_path=tmp_path,
            ), timeout=22,
        )
    assert e2e._port_is_free(port), "failed worker left listener open"
