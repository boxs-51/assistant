"""Internal Agent Memory using real revision authority and isolated SQLite."""
import pytest

from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.storage.models.sql.memory import PersonalMemoryStateRow
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.services.personal_memory_read import (
    PersonalMemorySelection,
    update_session_memory,
)
from se.src.provider.exceptions import ProviderRecoveryAuthorityLostError
from se.src.runtimes.agent.contracts import AgentExecutionContext, AgentLoopState
from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.runtimes.context.memory_projection import AgentMemoryBinding
from se.tests.architecture.test_r2_1_stabilization_v2 import _context, _CountingInference
from se.tests.integration.test_ctx_f5_3i_b5_tool_response_payload_memory_promotion import (
    _database, _seed_lineage, _service, _source_ref, OWNER, SESSION_ID,
)
from se.tests.integration.test_r12_c_execution_lease_authority import _Uow
from se.tests.integration.test_uar01b2_runtime_lease import runtime


@pytest.mark.asyncio
async def test_agent_memory_sql_revision_and_canonical_checkpoint(tmp_path):
    engine, sessions = await _database(tmp_path / "agent-memory.sqlite")
    try:
        async with sessions() as db:
            db.add(User(id=OWNER, email="agent-memory@qa.invalid",
                        password_hash="disabled", status="active"))
            await db.commit()
        await _seed_lineage(sessions)
        record = await _service(sessions, lambda: "qa-agent-memory").promote(
            source_ref=_source_ref(), owner_user_id=OWNER)
        marker = "QA_SQL_CORRECTED_REFERENCE"
        async with sessions() as db:
            await update_session_memory(db, owner_user_id=OWNER, session_id=SESSION_ID,
                memory_id=record.memory_id, expected_revision=0, action="correct", content=marker)

        factory = lambda: _Uow(sessions)
        store = DurableAgentStore(factory)
        authority = PersonalMemorySelection(factory)

        def context(label, revision):
            ctx = _context(label)
            ctx.identity = Identity(user_id=OWNER, auth_type="jwt")
            ctx.session_id = SESSION_ID
            ctx.request_id = ctx.chat_turn_id = label + "-turn"
            ctx.input["_server_memory_binding"] = AgentMemoryBinding(
                owner_user_id=OWNER, session_id=SESSION_ID, execution_id=label,
                turn_id=ctx.chat_turn_id,
                refs=[{"memory_id": record.memory_id, "expected_revision": revision}],
            ).model_dump(mode="json")
            return ctx

        class Inference(_CountingInference):
            revoke = False
            revoke_guard_reason = None
            revocation_committed = False

            async def complete(self, request):
                assert marker in request.messages[-1].content
                assert not request.tools
                await request.context_pre_attempt_guard()
                await request.recovery_pre_attempt_guard()
                if self.revoke:
                    async with sessions() as db:
                        await update_session_memory(db, owner_user_id=OWNER, session_id=SESSION_ID,
                            memory_id=record.memory_id, expected_revision=1, action="revoke", content=None)
                    self.revocation_committed = True
                    try:
                        await request.recovery_pre_attempt_guard()
                    except ProviderRecoveryAuthorityLostError as exc:
                        self.revoke_guard_reason = exc.reason_code
                        raise
                return await super().complete(request)

        inference = Inference()
        agent = runtime(store, inference=inference)
        agent.personal_memory_selection = authority
        stale = context("qa-agent-memory-stale", 0)
        with pytest.raises(PermissionError):
            await agent.execute(stale)
        assert await store.load_execution(stale.execution_id) is None
        assert inference.calls == 0

        accepted = context("qa-agent-memory-accepted", 1)
        result = await agent.execute(accepted)
        assert result.state is AgentLoopState.COMPLETED
        assert inference.calls == 1
        # Read independently through a new durable store and session.
        row = await DurableAgentStore(factory).load_execution(accepted.execution_id)
        assert row.request["_server_memory_binding"] == accepted.input["_server_memory_binding"]
        assert AgentExecutionContext.read_chat_turn_id(row.context_state, row.id) == accepted.chat_turn_id
        assert row.inference_request["messages"][-1]["content"] == "hello"
        assert row.inference_request["tools"] == []
        for field in (row.request, row.transcript, row.inference_request, row.context_state):
            assert marker not in str(field)

        inference.revoke = True
        revoked = context("qa-agent-memory-revoked", 1)
        result = await agent.execute(revoked)
        assert inference.revocation_committed
        assert inference.revoke_guard_reason == "MEMORY_SELECTION_CHANGED"
        assert result.state is AgentLoopState.FAILED
        assert result.error_code == ProviderRecoveryAuthorityLostError.code
        assert not result.retryable
        assert inference.calls == 1
        async with sessions() as db:
            state = await db.get(PersonalMemoryStateRow, record.memory_id)
            assert state is not None
            assert state.revision == 2 and state.state == "REVOKED"
            assert state.correction_text is None and state.correction_digest is None
        row = await DurableAgentStore(factory).load_execution(revoked.execution_id)
        assert row.state == AgentLoopState.FAILED.value
        assert row.result["error_code"] == ProviderRecoveryAuthorityLostError.code
        assert row.result["retryable"] is False
        assert row.inference_response is None
        for field in (row.request, row.transcript, row.inference_request, row.context_state):
            assert marker not in str(field)

        after = context("qa-agent-memory-after-revoke", 1)
        with pytest.raises(PermissionError):
            await agent.execute(after)
        assert await store.load_execution(after.execution_id) is None
        assert inference.calls == 1
    finally:
        await engine.dispose()
