"""Deterministic timer/monotonic quantization regression, no real provider."""
import asyncio
from types import SimpleNamespace
import pytest
import se.src.provider.executor as executor_module
from se.src.provider.executor import ProviderExecutor
from se.src.provider.retry_contracts import ProviderCallBudget
from se.src.provider.exceptions import ProviderDeadlineExceededError
from se.tests.providers.test_ubq5b_provider_timeouts import _BreakerManager

@pytest.mark.asyncio
@pytest.mark.parametrize("scope",[None,2.0])
async def test_selected_hard_timer_wins_even_if_clock_has_not_advanced(monkeypatch,scope):
    class Chat:
        async def chat_stream(self,**kwargs):
            await asyncio.Event().wait()
            yield "unreachable"
    async def early_timer(tasks,*,timeout,return_when):
        assert timeout==pytest.approx(1.0)
        return set(),set(tasks)
    monkeypatch.setattr(executor_module,"time",SimpleNamespace(monotonic=lambda:100.0))
    monkeypatch.setattr(executor_module.asyncio,"wait",early_timer)
    manager=_BreakerManager()
    executor=ProviderExecutor(manager,max_retries=0)
    budget=ProviderCallBudget.from_timeout(now_monotonic=100.0,timeout_seconds=1.0,max_retries=0)
    with pytest.raises(ProviderDeadlineExceededError):
        async for _ in executor.execute_stream(provider=SimpleNamespace(name="p1",chat=Chat()),
                call_budget=budget,first_response_timeout=scope):
            pass
    assert manager.breaker.failures==1
    assert manager.breaker.successes==0
