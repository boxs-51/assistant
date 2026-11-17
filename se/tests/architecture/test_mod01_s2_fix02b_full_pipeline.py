"""In-process Gateway -> EventDispatcher -> Session -> Context -> Agent smoke."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from se.src.domain.schemas.identity import Identity
from se.src.runtimes.context.runtime import ContextRuntime
from se.src.runtimes.agent.contracts import (
    AgentExecutionResult, AgentLoopState, InferenceMessage,
)
from se.src.transport.gateway.api.v1.chat_router import chat_completions_proxy
from se.tests.transport.test_r2_1_failure_transport import _Request
from se.tests.architecture.mod01_s2_fix02a_admission_red_oracles import (
    registered_pipeline,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("invalid", [False, True])
async def test_real_ordered_gateway_event_chain_emits_single_terminal(stream, invalid):
    pipeline = await registered_pipeline()
    message = SimpleNamespace(
        model_dump=lambda exclude_none=True: {
            "role": "user", "content": "verified synthetic input",
        }
    )
    context = SimpleNamespace(
        model_dump=lambda: {"session": {"messages": []}},
        session=SimpleNamespace(messages=[message]),
    )
    context_runtime = ContextRuntime()
    await context_runtime.initialize(SimpleNamespace(
        event_bus=pipeline.bus,
        storage=object(),
        uow_factory=lambda: pipeline.uow,
        container=pipeline.container,
    ))
    context_runtime.context_engine = SimpleNamespace(
        load_context=AsyncMock(return_value=context)
    )
    response = AgentExecutionResult(
        execution_id="ordered-gateway-synthetic",
        agent_id="agent-coordinator",
        state=AgentLoopState.COMPLETED,
        final_message=InferenceMessage(role="assistant", content="ordered result"),
    )
    pipeline.container.agent_runtime.execute = AsyncMock(return_value=response)
    pipeline.workflow._execute_direct = AsyncMock()
    body = {
        "model": "mock",
        "messages": [{"role": "user", "content": "verified synthetic input"}],
        "agent_enabled": True,
        "config": {"stream": stream},
    }
    if invalid:
        body["agent_id"] = "agent-web-researcher"

    task = asyncio.create_task(pipeline.dispatcher.start())
    try:
        req = _Request(body)
        call = chat_completions_proxy(
            req,
            identity=Identity(auth_type="guest", user_id="synthetic-owner"),
            event_bus=pipeline.bus,
            config=SimpleNamespace(provider=SimpleNamespace(timeout=5)),
            container=pipeline.container,
        )
        if stream:
            streaming = await asyncio.wait_for(call, 8.0)
            frames = [item async for item in streaming.body_iterator]
            assert frames[-1] == "data: [DONE]\n\n"
            if invalid:
                assert sum("AGENT_SELECTOR_NOT_APPROVED" in f for f in frames) == 1
            else:
                assert sum("ordered result" in f for f in frames) == 1
        elif invalid:
            with pytest.raises(HTTPException) as caught:
                await asyncio.wait_for(call, 8.0)
            assert caught.value.status_code == 403
            assert caught.value.detail["error_code"] == "AGENT_SELECTOR_NOT_APPROVED"
        else:
            nonstream = await asyncio.wait_for(call, 8.0)
            assert nonstream["metadata"]["agent_id"] == "agent-coordinator"
            assert nonstream["choices"][0]["message"]["content"] == "ordered result"

        if invalid:
            assert pipeline.uow.commits == 0
            assert pipeline.repo.created_args is None
            pipeline.container.agent_runtime.execute.assert_not_awaited()
            context_runtime.context_engine.load_context.assert_not_awaited()
        else:
            pipeline.container.agent_runtime.execute.assert_awaited_once()
            assert pipeline.uow.commits >= 1
            assert len(pipeline.repo.added_messages) >= 1
            context_runtime.context_engine.load_context.assert_awaited_once()
        pipeline.workflow._execute_direct.assert_not_awaited()
    finally:
        await context_runtime.stop()
        await pipeline.dispatcher.shutdown()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
