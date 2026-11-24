# PS-01.01 — transactional cancellation authority and focused compatibility
2026-11-25 (+07) | DEVELOPMENT / SINGLE DEVELOPER | R03, R08
Baseline a508346abb7dba1e6ecd13071c973c201d6d8aca; source/test commit e5fc9752aa395b7efd040296d2bccaf176985d9d.
Authority: PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md. No canonical Issue prerequisite for development.

## RED and cause
Corrected existing revoke fixture at baseline, job 48126000c4d108a9a0a6d9f8690dca84 exit 1, 1 failed/1 passed in 43.50s. Owner deactivated after scoped preflight; unauthorized cancellation changed durable Task ASSIGNED rev0 to CANCELLED rev1, no PermissionError. Actual SQLite TaskBudgetService, synthetic identity, no live DB. Root cause: separate writer UoW did not revalidate current Owner/Session/User.
Baseline architecture/transport job adc7b3c9c8160bd6f5a4f72425f57853 exit 1, 4 failed/14 passed/1 warning in 4.50s. R8-F cold branch read and fork, R9-G explicit dispatch, R8-G cold cancel all rejected API-key fixture by new JWT gate.

## Fix
Repository get_owned_task_for_update reuses scoped Owner predicate, FOR UPDATE on joined rows, called after canonical Task writer fence (SQLite no-op UPDATE, row-lock dialects FOR UPDATE). TaskBudgetService.cancel_task revalidates owner_user_id inside each writer UoW before budget/state changes. Coordinator passes authenticated Owner; cache sync after successful writer only. Optional owner argument retains existing trusted internal service contract; no HTTP binding directly to service. Existing cancellation values and lock order otherwise unchanged.
Five legacy test files updated to supply JWT and scoped store protocol or real SQL User/Session rows for public Owner calls. Existing assertions retained. Added same-Owner API-key denial; foreign identity checks now use JWT. No legacy API-key bypass, no schema change.

## GREEN
All commands use venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider --tb=short followed by selectors below.
Job 96ddd53a021da49ad162dbc72573e54d exit 0 output_complete true, 39 passed/1 warning in 127.79s (host 128953ms).
- se/tests/integration/test_ps_task_cancel_revoke_red.py
- se/tests/architecture/test_r8_f_branch_control_plane.py
- se/tests/architecture/test_r9_g_control_plane.py
- se/tests/transport/test_r8_g_control_plane.py
- se/tests/transport/test_ps_p1_08c_task_authority_red.py
- se/tests/transport/test_ps_p1_08_task_history_red.py
Job 6a4efd33bd777b143a9df984cbaa34cb exit 0 output_complete true, 3 passed in 119.65s (host 120750ms).
- se/tests/integration/test_r5_e_task_cancellation_cas.py::test_r5_e_coordinator_cancels_durably_before_local_drain
- se/tests/integration/test_r8_g_exit_gate.py::test_r8_g_g2_root_compat_runner_does_not_block_fork_ownership
- se/tests/integration/test_r8_g_exit_gate.py::test_r8_g_g4_restart_safe_cancel_settles_dormant_fork
42 distinct selected PASS; no final failures. Warning Starlette/anyio deprecation. AST compile all 8 changed Python files and git diff --check PASS. Source/test commit matches scoped diff; previous signed HTTP and embedding 58 PASS are historical, not new runs.

## Remaining and next
PS-01.01 cancellation revoke between preflight and SQL writer verified (SQLite). Do not imply full Task authority: start/execute uses process-local get_task (coordinator.py:610-689), transition_task has no Owner predicate; service-less cancellation, fork/retry/adopt/discard/aggregate mutation-side revoke and stale preflight output handling remain to inspect/test. PostgreSQL lock ordering and concurrent revoke unverified; full legacy suites and independent review NOT_RUN. Next prioritize public start/execute admission with RED-first and existing TaskBudget transition boundary, then branch mutation/Agent lifecycle/versioning. No push/merge/deploy, live DB, external Provider or ENFORCED activation.
