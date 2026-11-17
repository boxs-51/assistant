# R14-COMP-02 Phase A — real Windows process restart on PostgreSQL

Artifact: AE-R14-COMP02-A-01 v1.0
Date: 2026-11-17, Asia/Ho_Chi_Minh
Branch: audit/r14-comp02-red-first
Baseline: 38c0e9c0f8ce1c749e68911bd704d26a4510ef90
Disposition: REAL_OS_PROCESS_SQL_REHYDRATE_PASS / AGENT_CONTINUATION_HOLD
Project: E:\assistant (development only; Main unchanged)

## Scope

Actual Gateway S1 is spawned in an independent Windows Python OS process, writes durable SQL state to dedicated PostgreSQL, then is forcibly terminated. Fresh Gateway S2 uses a different OS process and SQL session, recovers the same Task, AgentExecution, checkpoint and CREATED ResumeClaim, then atomically terminalizes Task and rejects its claim. Parent separately checks SQL after S1 exit and after S2 modification.

This is NOT a full AgentRuntime inference continuation or HITL + K1/K2 recovery and does NOT establish multiworker authority election, real remote side-effect uniqueness or a complete R14 exit.

## Source reuse

- [New Phase A E2E](../../../se/tests/e2e/test_r14_comp02_process_restart.py): launches S1/S2, validates actual Windows interpreter PID lineage and SQL state
- [New test-only worker](../../../se/tests/e2e/r14_comp02_server_worker.py): reuses R7-J actual Gateway builder, mounts events_router, attaches to PostgreSQL without creating tables
- [Shared test identities](../../../se/tests/e2e/r14_comp02_contract.py)
- [R7-J Gateway test builder](../../../se/tests/e2e/test_r7_j_real_network_exit_gate.py): optional database_url; existing default SQLite path unchanged
- [PG01 isolated PostgreSQL owner fixture](../../../se/tests/integration/test_r14_pg01_postgres_races.py): 24-table schema, exclusive advisory lock and dedicated database admission

No changes to runtime se/src or client cl/src.

## RED-first history

1. RED unit gate: the missing independent OS server module produced 1 FAIL; worker implementation turned that case green.
2. RED on actual PostgreSQL: 1 PASS / 1 FAIL. Windows venv launcher PID did not equal the Python interpreter serving Gateway HTTP. This was a harness ownership assumption, NOT a proven persistence bug.
3. FIX: use existing project psutil to verify launcher ancestry, capture actual server process PID plus birth time, and terminate only proven test-owned processes. No unrestricted process-name cleanup.
4. First PostgreSQL GREEN: 2 PASS in 46.85s; PG server stop/readback PASS.
5. HARDEN: unauthenticated test endpoint returns 403; parent confirms durable WAITING + CREATED after S1 has died and before S2 starts. No secret/token printed in the post-fix pytest trace.
6. Fresh PostgreSQL GREEN with stronger assertions: 2 PASS in 16.58s; job exit 0 and POSTGRES_STOP_READBACK_PASS.

## Evidence from fresh process and database

| Witness | Value |
|---|---|
| Parent pytest PID | 10356 |
| S1 launcher / actual server PID | 22532 / 16768 |
| S2 launcher / actual server PID | 24308 / 25776 |
| S1 / S2 PostgreSQL backend PID | 17572 / 15780 |
| Checkpoint ID | cp-r7f |
| Task revision | 0 to 1 |
| ResumeClaim state | CREATED to REJECTED |
| S1 exit | Forced after a committed SQL readback |
| S2 SQL state | Fresh process rehydrates exact original fields then terminalizes Task and rejects claim |
| Independent parent session | Before S2: WAITING / CREATED; after S2: COMPLETED / REJECTED |

Development environment: project venv Python 3.12, asyncpg 0.31.0, PostgreSQL 18.7 portable on loopback 127.0.0.1:55432, dedicated non-admin test role. Credentials exist only in ephemeral local test process environment. Ignored local receipt: .test-runtime/r14_pg01/comp02_pytest_sanitized.txt.

## Regression and limitations

- Existing R7-J SQLite server-recreation E2E: 1 PASS in 29.07s after helper signature change. No change to its original behavior.
- Phase A test module: 2 collected, 2 PASS, 0 SKIP in real PostgreSQL mode. Only ONE of the two tests performs the OS process restart; the other checks worker availability.
- A2 actual TaskBudget/ResumeClaim CONSUME and lease handoff across server PIDs: NOT_RUN. Current legacy Task has no TaskBudget and is terminalized deliberately.
- B composed HITL APPROVE/DENY, lost K1 result, K2 reconciliation, late K1 and remote effect uniqueness: NOT_RUN.
- C multiworker two-PID CAS competition/crash-point matrix: NOT_RUN.
- Full R14 source-reconciliation and CI gate: HOLD. Historical records must remain immutable.

**Decision:** OS-process restart with PostgreSQL durable SQL rehydration is PASS within the listed scope. Do not claim complete Agent resume, HITL composition or full R14 exit.

[COMP02 plan](AE_R14_COMP02_RED_FIRST_PLAN_2F43E0F3.md) | [PG01 audit](AE_R14_PG01_INDEPENDENT_AUDIT_2F43E0F3.md) | [Root ledger](../../../CHECK_POINT_ACTION.md).


## Post-commit verification (source commit 3878ab6d)

After committing Phase A test/helper code at full SHA 3878ab6d674fff38126cedbda250374997da6a73, a brand-new local PostgreSQL 18.7 cluster was initialized in the ignored repo test directory and the E2E rerun with E:\assistant\venv\Scripts\python.exe.

- Result: 2 passed in 13.90s; runner exit code 0; no PostgreSQL SKIP
- Parent PID 19524; S1 launcher PID 19932 and actual server PID 22484; S2 launcher PID 26356 and actual server PID 9232
- PostgreSQL backend PIDs: S1 26432, S2 5008; Task revision 0 to 1; claim CREATED to REJECTED; checkpoint cp-r7f
- pg_ctl fast stop and independent status readback PASS (status exit 3); loopback port 55432 free
- Removed exactly the stopped ephemeral PostgreSQL data directory (48.6 MiB). Kept only ignored portable PostgreSQL binaries and sanitized local receipt.
- Sanitized receipt path: .test-runtime/r14_pg01/comp02_pytest_sanitized.txt
- Receipt raw SHA-256: 52c750730a713167b836bdcd94214aa3a2ad9933a88ba1b0de42ac1e0265f4d7 (423 bytes). Credential/DSN marker scan clean.
- This run validates the exact source commit; docs-only follow-up commits do not alter the executable test implementation.

**Post-commit disposition:** PHASE_A1_REAL_OS_PROCESS_POSTGRES_PASS / A2_B_C_HOLD. Historical R14 overall remains HOLD.
