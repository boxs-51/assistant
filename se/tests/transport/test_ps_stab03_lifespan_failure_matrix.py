"""PS-STAB-03 FIX-MAIN-LIFESPAN — *RED-only* startup/shutdown matrix.

Production main.py is a protected dirty file. These tests assert the target
cleanup contract; they intentionally FAIL until its owner authorizes a patch.
Never acquire live storage, serve TCP or load an external Provider.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest


class _FailureRig:
    def __init__(self, monkeypatch, stage: str):
        import se.src.main as main
        self.main = main
        self.stage = stage
        self.events: list[str] = []
        self.app = SimpleNamespace(
            state=SimpleNamespace(
                bootstrap_config=SimpleNamespace(
                    circuit_breaker=object(),
                    provider=SimpleNamespace(timeout=3.0),
                )
            )
        )
        events = self.events

        def hit(event: str) -> None:
            events.append(event)
            if stage == event:
                raise RuntimeError(f"PS03_FAULT_{event}")

        async def hit_async(event: str) -> None:
            hit(event)

        self.http_options = []
        http_options = self.http_options

        class Http:
            def __init__(self, **kwargs):
                http_options.append(kwargs)
                events.append("http_open")
            async def aclose(self):
                events.append("http_close")

        class Storage:
            async def disconnect(self):
                events.append("storage_close")

        class Eventing:
            def __init__(self, **kwargs):
                hit("eventing_create")
            async def quiesce(self):
                await hit_async("eventing_quiesce")

        class Skill:
            async def dispose(self):
                events.append("skill_dispose")

        class Generic:
            def __init__(self, key):
                self.key=key
            async def quiesce(self):
                await hit_async(self.key + "_quiesce")
            async def shutdown(self):
                await hit_async(self.key + "_shutdown")
            async def stop(self):
                await hit_async(self.key + "_stop")
            async def quiesce_f7t_publication(self):
                await hit_async(self.key + "_publication_quiesce")

        class Container:
            agent_durable_store = object()
            task_budget_service = object()
            agent_execution_supervisor = Generic("supervisor")
            agent_runtime = Generic("agent_runtime")
            multi_agent_coordinator = Generic("coordinator")
            runtime_kernel = Generic("kernel")
            mcp_manager = Generic("mcp")
        self.container = Container()

        class Recovery:
            def __init__(self, *args):
                events.append("recovery_create")
            async def start(self):
                await hit_async("recovery_start")
            async def quiesce(self):
                await hit_async("recovery_quiesce")

        async def storage_boot(config):
            hit("storage_boot")
            events.append("storage_open")
            return Storage(), lambda: object()

        async def probe(uow):
            await hit_async("residue_probe")

        def security(**kwargs):
            hit("security")
            return object()

        async def skill():
            await hit_async("skill_boot")
            return Skill(), object()

        async def runtime(**kwargs):
            await hit_async("runtime_boot")
            return self.container

        monkeypatch.setattr(main, "bootstrap_observability",lambda config: config)
        monkeypatch.setattr(main.FastAPIInstrumentor,"instrument_app",lambda *a,**k:None)
        monkeypatch.setattr(main,"CircuitBreakerManager",lambda **kwargs:object())
        monkeypatch.setattr(main.httpx,"AsyncClient",Http)
        monkeypatch.setattr(main,"bootstrap_storage",storage_boot)
        monkeypatch.setattr(main,"_observe_legacy_waiting_residue",probe)
        monkeypatch.setattr(main,"EventingManager",Eventing)
        monkeypatch.setattr(main,"bootstrap_security",security)
        monkeypatch.setattr(main,"bootstrap_skill_publication_authority",skill)
        monkeypatch.setattr(main,"bootstrap_runtime_kernel",runtime)
        monkeypatch.setattr(main,"StaleLeaseScanCoordinator",lambda store:object())
        monkeypatch.setattr(main,"H1ARecoveryControlPlane",Recovery)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure,storage_ready,eventing_ready,skill_ready",
    [
        ("storage_boot",False,False,False),
        ("residue_probe",True,False,False),
        ("eventing_create",True,False,False),
        ("security",True,True,False),
        ("skill_boot",True,True,False),
        ("runtime_boot",True,True,True),
        ("recovery_start",True,True,True),
    ],
)
async def test_startup_failure_releases_each_acquired_resource(
    monkeypatch, failure, storage_ready, eventing_ready, skill_ready
):
    rig=_FailureRig(monkeypatch,failure)
    with pytest.raises(RuntimeError,match="PS03_FAULT_"+failure):
        async with rig.main.lifespan(rig.app):
            pytest.fail("The unhealthy app must never be marked ready")
    assert rig.events.count("http_close")==1,rig.events
    assert rig.events.count("storage_close")==(1 if storage_ready else 0),rig.events
    assert rig.events.count("eventing_quiesce")==(1 if eventing_ready else 0),rig.events
    assert rig.events.count("skill_dispose")==(1 if skill_ready else 0),rig.events
    assert not hasattr(rig.app.state,"container"),"No partially bootstrapped container"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure",["recovery_quiesce","eventing_quiesce","supervisor_quiesce"])
async def test_shutdown_failure_still_disposes_independent_resources(monkeypatch,failure):
    rig=_FailureRig(monkeypatch,failure)
    with pytest.raises(RuntimeError,match="PS03_FAULT_"+failure):
        async with rig.main.lifespan(rig.app):
            assert rig.app.state.container is rig.container
    assert rig.events.count("http_close")==1,rig.events
    assert rig.events.count("storage_close")==1,rig.events
    assert rig.events.count("skill_dispose")==1,rig.events
    assert rig.events.count("kernel_shutdown")==1,rig.events


@pytest.mark.asyncio
async def test_body_error_shutdown_releases_every_resource_once(monkeypatch):
    rig=_FailureRig(monkeypatch,"none")
    with pytest.raises(RuntimeError,match="PS03_REQUEST_SCOPE_FAULT"):
        async with rig.main.lifespan(rig.app):
            raise RuntimeError("PS03_REQUEST_SCOPE_FAULT")
    for event in ("recovery_quiesce","supervisor_quiesce",
                  "eventing_quiesce","skill_dispose",
                  "http_close","storage_close"):
        assert rig.events.count(event)==1,(event,rig.events)


@pytest.mark.asyncio
async def test_runtime_cancellation_does_not_leak_async_resources(monkeypatch):
    rig=_FailureRig(monkeypatch,"none")

    async def cancelled(**kwargs):
        rig.events.append("runtime_cancelled")
        raise asyncio.CancelledError()

    monkeypatch.setattr(rig.main,"bootstrap_runtime_kernel",cancelled)
    with pytest.raises(asyncio.CancelledError):
        async with rig.main.lifespan(rig.app):
            pytest.fail("Cancelled bootstrap may not serve a request")
    for event in ("skill_dispose","eventing_quiesce","http_close","storage_close"):
        assert rig.events.count(event)==1,(event,rig.events)
    assert not hasattr(rig.app.state,"container")


@pytest.mark.asyncio
async def test_recovery_start_partial_h1a_must_quiesce_owned_workers(monkeypatch):
    rig=_FailureRig(monkeypatch,"recovery_start")
    with pytest.raises(RuntimeError,match="PS03_FAULT_recovery_start"):
        async with rig.main.lifespan(rig.app):
            pytest.fail("H1-A startup failure must not serve requests")
    # start() may already have activated a worker before it raises.
    for event in ("recovery_quiesce","supervisor_quiesce",
                  "agent_runtime_publication_quiesce","eventing_quiesce",
                  "coordinator_shutdown","supervisor_shutdown","kernel_shutdown",
                  "mcp_stop","skill_dispose","http_close","storage_close"):
        assert rig.events.count(event)==1,(event,rig.events)


@pytest.mark.asyncio
async def test_successful_shutdown_retains_canonical_dependency_order(monkeypatch):
    rig=_FailureRig(monkeypatch,"none")
    async with rig.main.lifespan(rig.app):
        assert rig.app.state.container is rig.container
    ordered=(
        "recovery_quiesce","supervisor_quiesce",
        "agent_runtime_publication_quiesce","eventing_quiesce",
        "coordinator_shutdown","supervisor_shutdown",
        "kernel_shutdown","mcp_stop","skill_dispose",
        "http_close","storage_close",
    )
    pos=[rig.events.index(item) for item in ordered]
    assert pos==sorted(pos),(ordered,rig.events)
    assert len(pos)==len(set(pos))


@pytest.mark.asyncio
async def test_startup_primary_and_cleanup_failures_both_remain_visible(monkeypatch):
    """A teardown error must not erase the original failed startup stage."""
    rig=_FailureRig(monkeypatch,"security")

    class FailingStorage:
        async def disconnect(self):
            rig.events.append("storage_close")
            raise RuntimeError("PS03_FAULT_storage_cleanup")

    async def open_storage(config):
        rig.events.append("storage_open")
        return FailingStorage(),lambda:object()

    monkeypatch.setattr(rig.main,"bootstrap_storage",open_storage)
    with pytest.raises(BaseException) as caught:
        async with rig.main.lifespan(rig.app):
            pytest.fail("Startup failed; it must not yield")

    def leaf_errors(error):
        if isinstance(error,BaseExceptionGroup):
            for child in error.exceptions:
                yield from leaf_errors(child)
        else:
            yield error
            if error.__context__ is not None:
                yield from leaf_errors(error.__context__)

    leaf_texts={str(exc) for exc in leaf_errors(caught.value)}
    assert "PS03_FAULT_security" in leaf_texts,leaf_texts
    assert "PS03_FAULT_storage_cleanup" in leaf_texts,leaf_texts
    assert rig.events.count("http_close")==1,rig.events


@pytest.mark.asyncio
@pytest.mark.parametrize("personal", [True, False])
async def test_personal_http_client_does_not_inherit_environment_proxy(monkeypatch, personal):
    # Fail before storage acquisition: no real HTTP client, storage or Provider.
    rig = _FailureRig(monkeypatch, "storage_boot")
    rig.app.state.personal_agent_durability = personal
    with pytest.raises(RuntimeError, match="PS03_FAULT_storage_boot"):
        async with rig.main.lifespan(rig.app):
            pytest.fail("Unhealthy app must not serve requests")
    assert len(rig.http_options) == 1
    options = rig.http_options[0]
    assert options["timeout"] == 3.0
    if personal:
        assert options.get("trust_env") is False
        assert options.get("follow_redirects") is False
    else:
        assert options.get("trust_env", True) is True
    assert rig.events.count("http_close") == 1
