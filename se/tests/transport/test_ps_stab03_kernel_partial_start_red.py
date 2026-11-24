"""Independent PS-STAB-03 fault tests for partial runtime start and Kernel teardown.

RED-only. Production remains unchanged; fake resources do not open ports or DB.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from se.src.kernel.base import BaseRuntime, LifecycleState, RuntimeManifest
from se.src.kernel.kernel import RuntimeKernel
from se.src.kernel.lifecycle import LifecycleManager
from se.src.kernel.registry import RuntimeRegistry


class PartiallyStartedRuntime(BaseRuntime):
    def __init__(self, events):
        super().__init__(RuntimeManifest(id="partial_child", name="Synthetic partial child"))
        self.events=events
        self.background_owned=False

    async def start(self):
        # I/O analogue: the runtime has acquired a background worker, but
        # raises before LifecycleManager can set state=RUNNING.
        self.background_owned=True
        self.events.append("child:start_owns_worker")
        raise RuntimeError("QA_PARTIAL_START_FAULT")

    async def stop(self):
        self.events.append("child:stop")
        self.background_owned=False

    async def dispose(self):
        self.events.append("child:dispose")
        await super().dispose()


@pytest.mark.asyncio
async def test_start_raises_after_acquiring_worker_must_cancel_and_dispose():
    events=[]
    child=PartiallyStartedRuntime(events)
    registry=RuntimeRegistry()
    registry.register(child)
    lifecycle=LifecycleManager(registry,kernel=None)

    await lifecycle.initialize_all(object())
    with pytest.raises(RuntimeError,match="QA_PARTIAL_START_FAULT"):
        await lifecycle.start_all()

    assert child.state==LifecycleState.INITIALIZED
    assert child.background_owned is True, "Fixture must model a real partial start"

    await lifecycle.stop_all()
    assert child.background_owned is False, "Partial worker still running"
    assert events[-2:]==["child:stop","child:dispose"]
    assert child.state==LifecycleState.DISPOSED


@pytest.mark.asyncio
async def test_kernel_shutdown_must_attempt_event_dispatcher_after_runtime_failure():
    # This isolates the actual Kernel.shutdown ordering rather than mocking
    # LifecycleManager itself. A failure in stop_all must not strand Eventing.
    events=[]

    async def health_stop():
        events.append("monitor:stop")

    async def runtime_stop():
        events.append("runtimes:stop")
        raise RuntimeError("QA_RUNTIME_STOP_FAULT")

    async def eventing_shutdown():
        events.append("eventing:shutdown")

    kernel=RuntimeKernel.__new__(RuntimeKernel)
    kernel.health_monitor=SimpleNamespace(stop=health_stop)
    kernel.lifecycle_manager=SimpleNamespace(stop_all=runtime_stop)
    kernel.eventing_manager=SimpleNamespace(shutdown=eventing_shutdown)

    with pytest.raises(RuntimeError,match="QA_RUNTIME_STOP_FAULT"):
        await kernel.shutdown()

    assert events[:2]==["monitor:stop","runtimes:stop"]
    assert events.count("eventing:shutdown")==1, "Dispatcher ownership stranded"
