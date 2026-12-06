"""Renewable fresh execution lease: owned cooperative runner, no recovery authority."""
from __future__ import annotations

import asyncio
import math

from .persistence import LeaseAuthorityConflictError


async def drain_owned_task(task: asyncio.Task):
    """Retain ownership of an already-started SQL write across cancellation."""
    outcome = asyncio.gather(task, return_exceptions=True)
    while not outcome.done():
        try:
            await asyncio.shield(outcome)
        except asyncio.CancelledError:
            # Concurrent Supervisor cancellation must not cancel the write.
            continue
    return outcome.result()[0]


class FreshExecutionLeaseHeartbeat:
    """Maintain one existing lease while an active runner is alive.

    The caller owns durable start and fenced terminal/WAITING publication.
    This scope never releases a RUNNING lease, claims recovery, or retries
    an external effect. Dispatch must independently recheck authority.
    """

    def __init__(self, store, execution_id: str, *, owner_instance_id: str,
                 lease_generation: int, lease_seconds: float,
                 interval_seconds: float, task_projection_fence=None):
        if (not isinstance(execution_id, str) or not execution_id.strip()
                or not isinstance(owner_instance_id, str) or not owner_instance_id.strip()
                or type(lease_generation) is not int or lease_generation <= 0):
            raise ValueError("Invalid execution lease identity.")
        for duration in (lease_seconds, interval_seconds):
            if (isinstance(duration, bool) or not isinstance(duration, (int, float))
                    or not math.isfinite(duration) or duration <= 0):
                raise ValueError("Lease durations must be finite and positive.")
        if interval_seconds >= lease_seconds:
            raise ValueError("Heartbeat interval must be shorter than lease duration.")
        self._store = store
        self._execution_id = execution_id
        self._fence = {"owner_instance_id": owner_instance_id,
                       "lease_generation": lease_generation}
        if task_projection_fence is not None:
            self._fence["task_projection_fence"] = task_projection_fence
        self._lease_seconds = lease_seconds
        self._interval_seconds = interval_seconds
        self._io_timeout = lease_seconds - interval_seconds
        self._used = False

    async def require_active(self):
        """Read-only fresh owner/generation fence; not a dispatch transaction."""
        try:
            active = await asyncio.wait_for(
                self._store.has_active_fresh_execution_lease(
                    self._execution_id, **self._fence),
                timeout=self._io_timeout)
        except Exception as exc:
            raise LeaseAuthorityConflictError(
                "LEASE_CHECK_UNAVAILABLE", "Execution lease could not be verified."
            ) from exc
        if not active:
            raise LeaseAuthorityConflictError(
                "LEASE_FENCE_LOST", "Execution lease is no longer active.")

    async def _renew_forever(self, stop: asyncio.Event):
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._interval_seconds)
                return
            except asyncio.TimeoutError:
                pass
            if stop.is_set():
                return
            try:
                await asyncio.wait_for(
                    self._store.renew_fresh_execution_lease(
                        self._execution_id, **self._fence,
                        lease_seconds=self._lease_seconds),
                    timeout=self._io_timeout)
            except LeaseAuthorityConflictError:
                raise
            except Exception as exc:
                raise LeaseAuthorityConflictError(
                    "LEASE_RENEW_UNAVAILABLE", "Execution lease renewal failed."
                ) from exc
    async def run(self, runner, *, cancellation_event: asyncio.Event):
        """Run a single cooperative active loop, cancelling on lease loss.

        All spawned tasks are drained. Non-cooperative driver cancellation is
        outside this scope; it must be bounded at the driver boundary.
        """
        if self._used:
            raise RuntimeError("Execution heartbeat scope is single-use.")
        self._used = True
        worker = ticker = None
        stop = asyncio.Event()
        try:
            await self.require_active()
            if cancellation_event.is_set():
                raise asyncio.CancelledError()
            worker = asyncio.create_task(runner(), name=f"agent-lease-runner:{self._execution_id}")
            ticker = asyncio.create_task(
                self._renew_forever(stop), name=f"agent-lease-heartbeat:{self._execution_id}")
            done, _ = await asyncio.wait(
                {worker, ticker}, return_when=asyncio.FIRST_COMPLETED)
            if ticker in done:
                await ticker
                raise LeaseAuthorityConflictError("LEASE_FENCE_LOST", "Heartbeat stopped.")
            result = await worker
            # A successful loop must not cancel a renewal in mid-SQL commit.
            # Wake the interval wait and drain any in-flight bounded renewal.
            stop.set()
            outcome = (await asyncio.shield(asyncio.gather(ticker, return_exceptions=True)))[0]
            if isinstance(outcome, BaseException) and not isinstance(outcome, asyncio.CancelledError):
                raise outcome
            await self.require_active()
            return result
        except (LeaseAuthorityConflictError, asyncio.CancelledError):
            cancellation_event.set()
            raise
        finally:
            # Stop new renewal attempts, but do not interrupt a bounded SQL
            # renewal already inside its transaction. Compensation must not
            # race an abandoned driver write, even after repeated cancellation.
            stop.set()
            caller = asyncio.current_task()
            cancellations = caller.cancelling()
            if worker is not None:
                if not worker.done():
                    worker.cancel()
                await drain_owned_task(worker)
            if ticker is not None:
                await drain_owned_task(ticker)
            if caller.cancelling() > cancellations:
                cancellation_event.set()
                raise asyncio.CancelledError()
