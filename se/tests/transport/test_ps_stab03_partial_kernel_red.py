"""PS-STAB-03 partial Kernel lifecycle RED oracles (no production edits).

Exercises real LifecycleManager, RuntimeRegistry, DependencyResolver and
BaseRuntime state machine. No database, network, Main Host or external Provider.
"""
from __future__ import annotations

import pytest

from se.src.kernel.base import BaseRuntime, LifecycleState, RuntimeManifest
from se.src.kernel.lifecycle import LifecycleManager
from se.src.kernel.registry import RuntimeRegistry


class _TrackingRuntime(BaseRuntime):
    def __init__(self, runtime_id, events, *, dependencies=(), fail_init=False, fail_stop=False):
        super().__init__(
            RuntimeManifest(
                id=runtime_id,
                name="PS-STAB-03 Synthetic " + runtime_id,
                dependencies=list(dependencies),
            )
        )
        self.events = events
        self.fail_init = fail_init
        self.fail_stop = fail_stop

    async def initialize(self, context):
        await super().initialize(context)
        self.events.append(self.manifest.id + ":initialize")
        if self.fail_init:
            raise RuntimeError("PS_STAB03_INIT_FAULT")

    async def start(self):
        self.events.append(self.manifest.id + ":start")
        self.state = LifecycleState.RUNNING

    async def stop(self):
        self.events.append(self.manifest.id + ":stop")
        if self.fail_stop:
            raise RuntimeError("PS_STAB03_STOP_FAULT")

    async def dispose(self):
        self.events.append(self.manifest.id + ":dispose")
        await super().dispose()


def _manager(*runtimes):
    registry = RuntimeRegistry()
    for runtime in runtimes:
        registry.register(runtime)
    return LifecycleManager(registry, kernel=None)


@pytest.mark.asyncio
async def test_partial_initialize_failure_can_dispose_every_acquired_runtime():
    events = []
    parent = _TrackingRuntime("storage_owner", events)
    child = _TrackingRuntime(
        "capability_owner",
        events,
        dependencies=("storage_owner",),
        fail_init=True,
    )
    not_acquired = _TrackingRuntime(
        "never_acquired",
        events,
        dependencies=("capability_owner",),
    )
    lifecycle = _manager(parent, child, not_acquired)

    with pytest.raises(RuntimeError, match="PS_STAB03_INIT_FAULT"):
        await lifecycle.initialize_all(object())

    assert parent.state == LifecycleState.INITIALIZED
    assert child.state == LifecycleState.INITIALIZED
    assert not_acquired.state == LifecycleState.CREATED

    await lifecycle.stop_all()

    # Reverse dependency teardown; every initialized owner releases resources.
    assert events[-2:] == ["capability_owner:dispose", "storage_owner:dispose"]
    assert events.count("capability_owner:dispose") == 1
    assert events.count("storage_owner:dispose") == 1
    assert "never_acquired:dispose" not in events
    assert parent.state == child.state == LifecycleState.DISPOSED


@pytest.mark.asyncio
async def test_stop_failure_does_not_block_independent_runtime_disposal():
    events = []
    parent = _TrackingRuntime("storage_owner", events)
    child = _TrackingRuntime(
        "capability_owner", events,
        dependencies=("storage_owner",), fail_stop=True,
    )
    lifecycle = _manager(parent, child)
    await lifecycle.initialize_all(object())
    await lifecycle.start_all()

    with pytest.raises(RuntimeError, match="PS_STAB03_STOP_FAULT"):
        await lifecycle.stop_all()

    # Preserve the failure, but continue independent teardown in reverse order.
    assert events[-4:] == [
        "capability_owner:stop",
        "capability_owner:dispose",
        "storage_owner:stop",
        "storage_owner:dispose",
    ]
    assert parent.state == child.state == LifecycleState.DISPOSED


@pytest.mark.asyncio
async def test_cancelled_stop_does_not_leave_another_runtime_running():
    import asyncio

    events = []
    parent = _TrackingRuntime("storage_owner", events)
    child = _TrackingRuntime("capability_owner", events, dependencies=("storage_owner",))

    async def cancelled_stop():
        events.append("capability_owner:stop")
        raise asyncio.CancelledError()

    child.stop = cancelled_stop
    lifecycle = _manager(parent, child)
    await lifecycle.initialize_all(object())
    await lifecycle.start_all()

    with pytest.raises(asyncio.CancelledError):
        await lifecycle.stop_all()

    assert "capability_owner:dispose" in events
    assert "storage_owner:stop" in events
    assert "storage_owner:dispose" in events
    assert parent.state == child.state == LifecycleState.DISPOSED


@pytest.mark.asyncio
async def test_healthy_runtime_shutdown_keeps_reverse_dependency_order_once():
    events = []
    parent = _TrackingRuntime("storage_owner", events)
    child = _TrackingRuntime("capability_owner", events, dependencies=("storage_owner",))
    lifecycle = _manager(parent, child)

    await lifecycle.initialize_all(object())
    await lifecycle.start_all()
    await lifecycle.stop_all()
    await lifecycle.stop_all()

    assert events[-4:] == [
        "capability_owner:stop",
        "capability_owner:dispose",
        "storage_owner:stop",
        "storage_owner:dispose",
    ]
    assert events.count("storage_owner:dispose") == 1
    assert events.count("capability_owner:dispose") == 1
