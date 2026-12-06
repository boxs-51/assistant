"""Resume seed must remain unchanged across awaited preparation boundaries."""
from unittest.mock import AsyncMock
import pytest
from se.src.runtimes.agent.persistence import LeaseAuthorityConflictError
from se.src.runtimes.agent.contracts import AgentExecutionResult, AgentLoopState
from se.src.runtimes.agent.supervisor import AgentExecutionSupervisor
from se.tests.integration.test_uar01b3_resume_preack import graph, prepare
from se.tests.integration.test_uar01b3_owned_runtime_handoff import runtime

@pytest.mark.asyncio
@pytest.mark.parametrize("boundary",["read","checkpoint","checkpoint_alias"])
async def test_awaited_preparation_drift_never_acknowledged(graph,boundary):
    svc,store,ctx,spec=await prepare(graph)
    rt=runtime(svc,store)
    sup=AgentExecutionSupervisor()
    ack=AsyncMock()
    rt._execute_loop=AsyncMock(return_value=AgentExecutionResult(execution_id=ctx.execution_id,agent_id=ctx.agent_id,state=AgentLoopState.COMPLETED))
    if boundary=="read":
        original=store.load_execution
        async def load(*args,**kwargs):
            result=await original(*args,**kwargs)
            if any(proof[4]=="prepare" for proof in rt._owned_resume_operations.values()):
                ctx.metadata["model"]="forged"
            return result
        store.load_execution=load
    else:
        original=store.update_checkpoint
        async def checkpoint(*args,**kwargs):
            if boundary=="checkpoint_alias":
                ctx.metadata["model"]="forged"
            result=await original(*args,**kwargs)
            ctx.input={"prompt":"forged"}
            return result
        store.update_checkpoint=checkpoint
    try:
        with pytest.raises(LeaseAuthorityConflictError):
            await rt.run_owned_task_resume(sup,ctx,spec,on_ready=ack)
        ack.assert_not_awaited()
        rt._execute_loop.assert_not_awaited()
        assert not rt._owned_resume_operations and not rt._owned_task_handoffs
        row=await store.load_execution(ctx.execution_id)
        assert row.context_state.get("metadata",{}).get("model")!="forged"
    finally:
        await sup.shutdown()
