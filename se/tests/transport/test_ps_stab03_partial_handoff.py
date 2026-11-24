"""Supplemental PS-STAB-03 ownership tests, after the original 18 RED oracles.

Synthetic partial state only; no OS/DB writes.
"""
import pytest

from se.src.kernel.base import BaseRuntime, LifecycleState, RuntimeManifest
from se.src.kernel.lifecycle import LifecycleManager
from se.src.kernel.registry import RuntimeRegistry
from se.tests.transport.test_ps_stab03_lifespan_failure_matrix import _FailureRig


@pytest.mark.asyncio
async def test_partial_container_handoff_cleanup_before_kernel_return(monkeypatch):
    rig=_FailureRig(monkeypatch,"none")

    async def partially_booted(*, on_container_created, **kwargs):
        on_container_created(rig.container)
        rig.events.append("partial_container_owned")
        raise RuntimeError("QA_PARTIAL_KERNEL_FAILURE")

    monkeypatch.setattr(rig.main,"bootstrap_runtime_kernel",partially_booted)
    with pytest.raises(RuntimeError, match="QA_PARTIAL_KERNEL_FAILURE"):
        async with rig.main.lifespan(rig.app):
            pytest.fail("Startup may not yield after partial kernel failure")

    for event in (
        "partial_container_owned", "supervisor_quiesce",
        "agent_runtime_publication_quiesce", "eventing_quiesce",
        "coordinator_shutdown", "supervisor_shutdown", "kernel_shutdown",
        "mcp_stop", "skill_dispose", "http_close", "storage_close"
    ):
        assert rig.events.count(event)==1,(event,rig.events)
    assert not hasattr(rig.app.state,"container")


class InitBeforeStateRuntime(BaseRuntime):
    def __init__(self):
        super().__init__(RuntimeManifest(id="pre_state",name="Pre-state fixture"))
        self.owned=False
        self.stopped=False

    async def initialize(self, context):
        self.owned=True
        raise RuntimeError("QA_PRE_STATE_INITIALIZE_FAILURE")

    async def start(self):
        raise AssertionError("Never started")

    async def stop(self):
        self.stopped=True

    async def dispose(self):
        self.owned=False
        await super().dispose()


@pytest.mark.asyncio
async def test_initialize_fails_before_setting_state_still_disposes_owner():
    runtime=InitBeforeStateRuntime()
    registry=RuntimeRegistry()
    registry.register(runtime)
    lifecycle=LifecycleManager(registry,None)
    with pytest.raises(RuntimeError,match="QA_PRE_STATE_INITIALIZE_FAILURE"):
        await lifecycle.initialize_all(object())
    assert runtime.state==LifecycleState.CREATED and runtime.owned
    await lifecycle.stop_all()
    assert not runtime.owned and not runtime.stopped
    assert runtime.state==LifecycleState.DISPOSED
    await lifecycle.stop_all()
    assert runtime.state==LifecycleState.DISPOSED
