# R14-COMP-02 — RED-first composed SQL restart / Agent HITL / K1-K2 plan

**Artifact ID:** AE-R14-COMP02-PLAN-01 / v1.0
**Date / timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Development branch:** audit/r14-comp02-red-first, based on 2f43e0f39e7232d4971facc3619f3f68ad3d8bcb
**Review status:** DESIGNED / NOT_IMPLEMENTED / NOT_CERTIFIED
**Author role:** development audit and test planning
**Scope:** current development repository E:\assistant, project Python venv and local disposable PostgreSQL only. Main remains unchanged.

## Current evidence and RED target

Reusable foundations:

- [PG01 six-case PostgreSQL tests](../../../se/tests/integration/test_r14_pg01_postgres_races.py) and [PG01 preflight](../../../tools/r14_pg01_preflight.py): backend admission, Task/claim atomicity and rollback; not process-exit proof.
- [R7-J real TCP restart test](../../../se/tests/e2e/test_r7_j_real_network_exit_gate.py): teardown and recreation of Gateway runtime with persisted SQLite, but in the SAME OS Python PID. One fresh run PASS in 106.73s.
- [R14-C HITL APPROVE/DENY](../../../se/tests/e2e/test_phase6_10_true_websocket_agent_client_loop.py): real WebSocket user-approval behavior, separate from server SQL restart.
- [R14-D K1/K2 E2E](../../../se/tests/e2e/test_r14_d_composed_critical_p0_fault_matrix.py): actual lost K1 response, K2 reconcile, late-K1 rejection with client ledger; separate from Agent/HITL and server restart.
- [R12-G recovery race tests](../../../se/tests/integration/test_r12_g_recovery_resume_race_matrix.py): reusable recovery lease/CAS service fixtures; SQLite-only in existing owner.

**Existing cross-layer composition gate: RED / NOT IMPLEMENTED.** No current test demonstrates two distinct server OS PIDs sharing the same durable PostgreSQL execution/checkpoint and taking K1→K2 through Agent/HITL after an actual server process termination. Three separate E2E PASS are not a substitute.

## Phase A — true server OS process boundary (first RED-first implementation slice)

Proposed new executable E2E selector (not yet created): test_r14_comp02_postgres_real_server_process_restart_preserves_waiting_resume_claim.

1. Run a **parent-owned** temporary PostgreSQL 18.7 cluster (same admission, role, port and 24-table test scope as PG01), isolated in Git-ignored local directory. Parent creates/drops schema and holds exclusive advisory lock.
2. Launch server S1 as a distinct Python subprocess in the project venv, record PID and PostgreSQL backend PID; S1 may *attach* but never initialize/drop schema. Reuse R7-J Gateway/AgentRuntime constructs rather than implementing a second fake gateway.
3. Create a durable WAITING execution + checkpoint + pending invocation + Task and ResumeClaim. Verify readback in a separate SQL transaction before the fault.
4. Deliver a deterministic crash/termination to S1 after the durable commit witness (not arbitrary sleeps). Parent waits for S1 exit and verifies PID absence and durable database still running.
5. Launch server S2 with a different OS PID and fresh SQL engine/runtime, same PostgreSQL state. Rehydrate execution and checkpoint, enforce monotonic revision and one authoritative resume claimant.
6. Assert no duplicate remote tool side effect, no created orphan claim, no stale owner lease and no duplicated TaskBudget charges. Distinguish real OS restart from reinstantiating objects in a single interpreter.
7. A failure is RED; trace gateway/router -> AgentRuntime/Supervisor -> DurableAgentStore -> repository row locks/CAS -> transaction commit before any source fix.

## Phase B — compose HITL + K1/K2 in one witness

Proposed executable E2E selectors (not yet created):

- test_r14_comp02_hitl_approve_k1_lost_result_k2_reconcile_after_sql_restart
- test_r14_comp02_hitl_deny_no_side_effect_after_sql_restart
- test_r14_comp02_k1_late_frame_cannot_change_k2_terminal_sql_truth

Reuse R14-C approval callback and R14-D K1/K2 client invocation ledger, with the same execution ID and invocation ID as Phase A, on the SAME PostgreSQL database. S1 waits on explicit pre/post dispatch barriers, K1 result is lost after the target commits, S1 is terminated, and S2 handles K2 reconciliation. APPROVE must execute target exactly once; DENY must execute zero times, with explicit HITL_DENIED and no fallback/retry. Release late K1 only after K2 durable COMMIT; verify server invocation revision, result and attempt count remain unchanged.

## Phase C — multiworker lease/CAS and crash-point matrix

Proposed executable E2E selectors (not yet created):

- test_r14_comp02_two_recovery_worker_pids_have_one_sql_authority_winner
- test_r14_comp02_crash_before_after_remote_side_effect_and_sql_commit

Launch two independent S2/S3 worker PIDs with separate database sessions against a common persisted Task/ResumeClaim. Use bounded synchronization barriers and SQL row-lock/lease witnesses, not wall-clock sleeps. Require exactly one successful CAS ownership transition, exactly one target effect and no leaked reservations on failed contender. Exercise crash before and after dispatch/side effect, before result send, before and after SQL commit, and before/after HITL decision, with explicitly separated expected outcomes and rollback.

## Test safety, performance and data policy

- Use exactly E:\assistant\venv\Scripts\python.exe; no global packages or service-wide PostgreSQL changes.
- Test-only portable PostgreSQL binaries in ignored .test-runtime, dedicated unprivileged role, loopback port in 55000–55999, no shared/system instance.
- Parent harness sole DDL owner; child workers attach-only, cannot drop/init DB. A failure to cleanly end any child PID/port/cluster must FAIL the test job, not yield green.
- Kill only PIDs created and recorded by this test; no blind process-name cleanup. Preserve redacted evidence, never credentials or signed URLs.
- Previously R7-J targeted E2E took 106.73s on this Host; use event-bounded timeouts and report actual per-stage latency, but do not infer a performance regression from one run.
- Record process PID lineage, DB SQL version/backend PID, SQL transaction/row-lock witness, Task/ResumeClaim revisions, K1/K2 frame IDs, HITL decisions, unique side effect count, and cleanup receipts.
- Require test isolation, explicit mandatory-backend flag and zero SKIP for real-backend acceptance. A static architecture test passing does not certify live composition.

## Stop conditions and next handoff

**Current state: DESIGN ONLY.** None of the five proposed composed E2E selectors exists or has been executed. No production runtime code change is justified, and current R14 full exit remains HOLD. Implement Phase A first with a RED-first test and real PostgreSQL process-boundary witness, audit that result, then proceed to B and C. Do not merge to Main until independent review of actual composed test receipts.

[Independent PG01 audit](AE_R14_PG01_INDEPENDENT_AUDIT_2F43E0F3.md) | [Root checkpoint ledger](../../../CHECK_POINT_ACTION.md).


## Execution update — Phase A (2026-11-17)

The earlier DESIGN_ONLY state describes this plan at creation time. Subsequent Phase A implementation has demonstrated a true Windows OS process boundary with fresh PostgreSQL server sessions: S1 committed SQL state, was forcibly killed, and S2 rehydrated Task/Execution/checkpoint/CREATED claim before atomic Task completion and claim rejection. The worker uses R7-J Gateway construction and parent-owned PG01 schema; runtime application code remains unchanged.

- RED: missing process worker, then Windows venv launcher PID mismatch under real PostgreSQL
- GREEN: 2 PASS in 46.85s; hardened rerun 2 PASS in 16.58s; PostgreSQL stop readback PASS
- R7-J original SQLite regression: 1 PASS in 29.07s
- Scope: A1 process boundary plus SQL rehydration PASS; A2 TaskBudget/claim consumption and full Agent continuation NOT_RUN; B/C HITL/K1/K2/multiworker NOT_RUN

[Exact Phase A execution receipt](AE_R14_COMP02_PHASEA_REAL_OS_PG_20261117.md).

**Updated status:** A1_SCOPED_PASS / A2_B_C_HOLD; no full R14 certification.
