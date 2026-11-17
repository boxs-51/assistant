"""Test-owned Windows Job Object for R14-COMP-02 process cleanup.

Never attach unrelated PIDs: the suspended launcher is assigned to this new
Job before its first instruction; its children inherit the same Job.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import subprocess
import sys

if sys.platform == "win32":
    import msvcrt
    import win32api
    import win32con
    import win32event
    import win32job
    import win32process
else:
    # The rest of the test suite must remain importable on Linux CI.
    # Attempting to spawn this Windows-only fixture fails explicitly.
    win32api = win32con = win32event = win32job = win32process = None


class OwnedWindowsProcess:
    def __init__(self, job, process, launcher_pid: int):
        self._job = job
        self._process = process
        self.launcher_pid = launcher_pid
        self.pid = launcher_pid
        self._closed = False
        self._exit_code = None

    @classmethod
    def start(cls, argv, *, cwd: Path, env: dict, stderr_path: Path):
        if sys.platform != "win32":
            raise RuntimeError("COMP02 Windows Job ownership only")
        stderr_path.parent.mkdir(parents=True, exist_ok=True)
        handles = []
        job = None
        hp = ht = None
        assigned = False
        try:
            fd_stdin = os.open(os.devnull, os.O_RDONLY)
            handles.append(fd_stdin)
            fd_stdout = os.open(os.devnull, os.O_WRONLY)
            handles.append(fd_stdout)
            fd_stderr = os.open(str(stderr_path),
                                os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            handles.append(fd_stderr)
            for fd in handles:
                os.set_inheritable(fd, True)
            startup = win32process.STARTUPINFO()
            startup.dwFlags = win32con.STARTF_USESTDHANDLES
            startup.hStdInput = msvcrt.get_osfhandle(fd_stdin)
            startup.hStdOutput = msvcrt.get_osfhandle(fd_stdout)
            startup.hStdError = msvcrt.get_osfhandle(fd_stderr)

            job = win32job.CreateJobObject(None, "")
            limits = win32job.QueryInformationJobObject(
                job, win32job.JobObjectExtendedLimitInformation
            )
            limits["BasicLimitInformation"]["LimitFlags"] |= (
                win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            )
            win32job.SetInformationJobObject(
                job, win32job.JobObjectExtendedLimitInformation, limits
            )
            hp, ht, pid, _ = win32process.CreateProcess(
                None, subprocess.list2cmdline(list(argv)), None, None, True,
                win32process.CREATE_SUSPENDED | win32process.CREATE_NO_WINDOW,
                dict(env), str(cwd), startup,
            )
            # Assignment occurs before a possibly short-lived venv shim runs.
            win32job.AssignProcessToJobObject(job, hp)
            assigned = True
            win32process.ResumeThread(ht)
            return cls(job, hp, pid)
        except BaseException:
            if hp is not None:
                try:
                    if assigned:
                        win32job.TerminateJobObject(job, 137)
                    else:
                        win32process.TerminateProcess(hp, 137)
                except Exception:
                    pass
            if job is not None:
                job.Close()
            if hp is not None:
                hp.Close()
            raise
        finally:
            if ht is not None:
                ht.Close()
            for fd in handles:
                os.close(fd)

    @property
    def returncode(self):
        if self._closed:
            return self._exit_code
        code = win32process.GetExitCodeProcess(self._process)
        return None if code == win32con.STILL_ACTIVE else code

    def owns_pid(self, pid: int) -> bool:
        if self._closed:
            return False
        handle = None
        try:
            handle = win32api.OpenProcess(
                win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
            )
            return bool(win32job.IsProcessInJob(handle, self._job))
        except Exception:
            return False
        finally:
            if handle is not None:
                handle.Close()

    def active_processes(self) -> int:
        if self._closed:
            return 0
        info = win32job.QueryInformationJobObject(
            self._job, win32job.JobObjectBasicAccountingInformation
        )
        return int(info["ActiveProcesses"])

    async def wait_launcher(self, *, timeout_seconds: float):
        if self._closed:
            return self._exit_code
        status = await asyncio.to_thread(
            win32event.WaitForSingleObject, self._process,
            max(1, int(timeout_seconds * 1000)),
        )
        if status == win32event.WAIT_TIMEOUT:
            raise TimeoutError("test launcher wait exceeded bounded deadline")
        if status != win32event.WAIT_OBJECT_0:
            raise RuntimeError(f"test launcher wait returned {status}")
        return self.returncode

    async def terminate(self):
        if self._closed:
            return
        errors = []
        try:
            # Terminate the entire owned Job, including a surviving venv child
            # whose launcher already exited and can no longer be its parent.
            try:
                win32job.TerminateJobObject(self._job, 137)
            except Exception as exc:
                errors.append(exc)
            try:
                await self.wait_launcher(timeout_seconds=12)
            except Exception as exc:
                errors.append(exc)
        finally:
            # KILL_ON_JOB_CLOSE is the last-resort cleanup even if wait fails.
            try:
                self._job.Close()
            finally:
                try:
                    self._exit_code = win32process.GetExitCodeProcess(
                        self._process
                    )
                finally:
                    self._process.Close()
                    self._closed = True
        if errors:
            raise ExceptionGroup("test-owned Windows Job cleanup failed", errors)
