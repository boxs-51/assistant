"""Run the startup and R6 orphan contracts unchanged on isolated PG01."""

import pytest

from se.tests.integration import test_b5_h1a_orphan_admission as admission
from se.tests.integration import test_b5_h1a_orphan_discovery as discovery
from se.tests.integration import test_b5_orphan_r6_takeover as r6
from se.tests.integration.test_b5_marked_postgres_parity import b5_pg_graph  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    discovery.test_b5_h1a_startup_sweep_promotes_expired_marked_task_to_r12e_waiting,
    discovery.test_b5_h1a_two_startup_sweeps_only_one_r12e_receipt,
    admission.test_b5_h1a_startup_auto_arms_existing_waiting_orphan_without_client,
    admission.test_b5_h1a_duplicate_startup_orphan_admission_no_second_fence,
    admission.test_b5_h1a_startup_atomically_takes_over_marked_task_then_arms_r6,
    admission.test_b5_client_ready_scan_finds_only_origin_client_orphan,
    r6.test_b5_orphan_stage_exact_r12e_receipt_fences_running_r6_attempt,
    r6.test_b5_orphan_duplicate_recoverer_replays_without_revision_or_budget_drift,
    r6.test_b5_orphan_stale_invocation_generation_aba_is_rejected,
    r6.test_b5_orphan_stale_gateway_cannot_rewrite_fenced_attempt,
    r6.test_b5_orphan_terminal_sql_commits_r6_and_tool_result_before_f1,
    r6.test_b5_orphan_terminal_duplicate_sql_winner_one_result_no_quota_drift,
    r6.test_b5_orphan_terminal_attempt_marker_aba_blocks_promotion,
    r6.test_b5_orphan_default_r6_reconcile_must_not_commit_without_tool_result,
    r6.test_b5_orphan_terminal_rejects_session_identity_aba_even_if_revision_matches,
    r6.test_b5_orphan_two_terminal_recoverers_one_committed_projection,
])
async def test_b5_orphan_postgres_parity(b5_pg_graph, case):
    await case(b5_pg_graph)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    discovery.test_b5_h1a_failed_r12e_cas_leaves_renewed_task_running,
    admission.test_b5_h1a_stale_orphan_observation_aba_fails_closed,
    r6.test_b5_orphan_attempt_cas_loss_rolls_back_invocation_and_budget,
    r6.test_b5_orphan_terminal_tool_projection_failure_rolls_back_r6,
])
async def test_b5_orphan_postgres_rollback(b5_pg_graph, monkeypatch, case):
    await case(b5_pg_graph, monkeypatch)
