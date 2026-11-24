"""P0 Context/Memory RED-only: session summary event must leave log-only state.

Do not use an actual LLM, Owner identity or SQL writes in this oracle.
Full owner-scoped summary admission and model routing require separate design.
"""
from types import SimpleNamespace

import pytest

from se.src.infrastructure.event_bus.subscribers import handle_session_summary_needed


@pytest.mark.asyncio
async def test_session_summary_event_is_not_just_a_log_message():
    class FakeContextEngine:
        def __init__(self):
            self.calls = []

        async def summarize_session(self, session_id, *args, **kwargs):
            self.calls.append(session_id)

    context_engine = FakeContextEngine()
    event = SimpleNamespace(payload={"session_id": "synthetic-session-red-01"})
    await handle_session_summary_needed(event, context_engine)

    assert context_engine.calls == ["synthetic-session-red-01"], (
        "session.summary.needed is currently log-only; no summary is scheduled"
    )
