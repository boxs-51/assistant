# src/kernel/lifecycle.py
import asyncio
from typing import Any, Optional

import structlog

from .registry import RuntimeRegistry, DependencyResolver
from .base import LifecycleState, HealthStatus, RuntimeContext

logger = structlog.get_logger(__name__)


def raise_cleanup_failures(errors: list[BaseException]) -> None:
    """Keep the original fault observable after attempting every teardown."""
    if len(errors) == 1:
        raise errors[0]
    if errors:
        raise BaseExceptionGroup("Runtime cleanup failures", errors)


class LifecycleManager:
    """Quản lý lifecycle của toàn bộ runtime bằng một RuntimeContext duy nhất."""

    def __init__(self, registry: RuntimeRegistry, kernel: Any):
        self.registry = registry
        self.kernel = kernel
        # Ownership is recorded before invoking hooks: either hook may acquire
        # an external handle and then fail without advancing public state.
        self._init_attempted: set[str] = set()
        self._start_attempted: set[str] = set()

    async def initialize_all(self, context: RuntimeContext) -> None:
        runtimes = self.registry.list_all()
        init_order = DependencyResolver.resolve_order(runtimes)

        logger.info(
            "Runtime initialization order",
            order=init_order,
        )

        for r_id in init_order:
            runtime = self.registry.get(r_id)
            if runtime is None:
                continue

            self._init_attempted.add(r_id)
            await runtime.initialize(context)
            if runtime.state != LifecycleState.INITIALIZED:
                runtime.state = LifecycleState.INITIALIZED

            logger.info(
                "Runtime initialized",
                runtime_id=r_id,
                state=runtime.state.value,
            )

    async def start_all(self) -> None:
        runtimes = self.registry.list_all()
        start_order = DependencyResolver.resolve_order(runtimes)

        for r_id in start_order:
            runtime = self.registry.get(r_id)
            if runtime and runtime.state == LifecycleState.INITIALIZED:
                self._start_attempted.add(r_id)
                await runtime.start()
                runtime.state = LifecycleState.RUNNING
                logger.info(
                    "Runtime started",
                    runtime_id=r_id,
                    state=runtime.state.value,
                )

    async def stop_all(self) -> None:
        runtimes = self.registry.list_all()
        stop_order = list(reversed(DependencyResolver.resolve_order(runtimes)))
        errors: list[BaseException] = []

        for r_id in stop_order:
            runtime = self.registry.get(r_id)
            if runtime is None or runtime.state == LifecycleState.DISPOSED:
                continue

            running = runtime.state in (
                LifecycleState.RUNNING, LifecycleState.STARTED,
                LifecycleState.PAUSED, LifecycleState.STOPPING,
            )
            started = running or r_id in self._start_attempted
            acquired = (
                started or r_id in self._init_attempted
                or runtime.state in (
                    LifecycleState.INITIALIZED, LifecycleState.FAILED,
                    LifecycleState.STOPPED,
                )
            )
            if not acquired:
                continue

            if started:
                runtime.state = LifecycleState.STOPPING
                try:
                    await runtime.stop()
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    runtime.state = LifecycleState.STOPPED

            try:
                await runtime.dispose()
            except BaseException as exc:
                errors.append(exc)
            else:
                logger.info(
                    "Runtime disposed", runtime_id=r_id,
                    state=runtime.state.value,
                )

        raise_cleanup_failures(errors)


class HealthMonitor:
    """Định kỳ kiểm tra sức khỏe runtime và kích hoạt recovery."""

    def __init__(
        self,
        registry: RuntimeRegistry,
        kernel: Any,
        interval_sec: int = 5,
    ):
        self.registry = registry
        self.kernel = kernel
        self.interval_sec = interval_sec
        self._monitor_task: Optional[asyncio.Task] = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._monitor_task = asyncio.create_task(self._check_loop())
        logger.info("Health Monitor started")

    async def stop(self) -> None:
        self._running = False

        task = self._monitor_task
        self._monitor_task = None

        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _check_loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(self.interval_sec)

                for runtime in self.registry.list_all():
                    if runtime.state != LifecycleState.RUNNING:
                        continue

                    try:
                        health = await runtime.check_health()
                        if health == HealthStatus.FAILED:
                            logger.error(
                                "Runtime health check failed",
                                runtime_id=runtime.manifest.id,
                            )
                            await self.kernel.recover_runtime(
                                runtime.manifest.id
                            )
                    except Exception as exc:
                        logger.exception(
                            "Runtime health check raised",
                            runtime_id=runtime.manifest.id,
                            error=str(exc),
                        )
                        runtime.state = LifecycleState.FAILED
                        await self.kernel.recover_runtime(
                            runtime.manifest.id
                        )
            except asyncio.CancelledError:
                break