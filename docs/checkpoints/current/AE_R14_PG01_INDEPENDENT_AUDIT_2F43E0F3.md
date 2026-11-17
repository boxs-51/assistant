# Independent audit — R14-PG-01 commit 2f43e0f3

**Artifact ID:** AE-R14-PG01-IA-01 / v1.0
**Date:** 2026-11-17 (Asia/Ho_Chi_Minh)
**Audited Git SHA:** 2f43e0f39e7232d4971facc3619f3f68ad3d8bcb
**Review branch:** audit/r14-comp02-red-first (forked from the audited SHA)
**Reviewer role:** independent source and evidence inspection for development
**Disposition:** SCOPED_PG01_PASS_WITH_EVIDENCE_LIMITS / COMPOSED_RECOVERY_HOLD
**Production runtime files:** unchanged. Main not altered.

## Evidence inventory (observed)

| Source ID | Evidence | Boundary |
|---|---|---|
| P01 | [PG01 real SQL receipt](AE_R14_PG01_REAL_PG_20261117.md) | Two PostgreSQL 18.7 runs: 30/30 PASS and zero SKIP. |
| P02 | .test-runtime/r14_pg01/pg01_pytest_sanitized.txt; raw SHA-256 d19a5a33a3476d8451b22e24145a6a30e87977b925e3c9e69fc087dd90fe6614 | Local ignored receipt independently read: all six SQL selectors PASSED; 30 passed in 8.79s. Not a portable CI artifact. |
| P03 | [PostgreSQL fixture and integration cases](../../../se/tests/integration/test_r14_pg01_postgres_races.py) | Test admission, DDL scope, advisory lock and assertions audited. |
| P04 | [R9-H shared seed fixture](../../../se/tests/integration/test_r9_h_race_matrix.py) | Optional parent-first flush for PostgreSQL, SQLite default path retained. |
| P05 | [R14-C HITL real TCP](../../../se/tests/e2e/test_phase6_10_true_websocket_agent_client_loop.py) | Separate APPROVE and DENY WebSocket cases. |
| P06 | [R14-D real TCP K1/K2](../../../se/tests/e2e/test_r14_d_composed_critical_p0_fault_matrix.py) | Separate client ledger reconcile and late-K1 case. |
| P07 | [R7-J server restart E2E](../../../se/tests/e2e/test_r7_j_real_network_exit_gate.py) | In-process teardown/recreate over SQLite disk persistence. |
| P08 | [Historical final R14-E evidence](../../../docs/agent_execution_r14/R14_E_FINAL_PRODUCTION_EXIT_EVIDENCE_9D9A6F20.md) | Historical HOLD remains immutable. |

## Audit findings

**IA-P1-01 — PASS only for six PG01 SQL scenarios.** The code and archived receipt agree: terminal replay, CREATE versus terminal, claim CAS rollback, CONSUME after terminal, concurrent ADOPT versus CREATE, and adopt_scan_first. The scan-first barrier witnesses CREATE *attempting* the Task lock while ADOPT has passed the CREATED-claim scan; it does not capture an independent PostgreSQL lock-grant timestamp. This is not a multi-process contention test.

**IA-P1-02 — Evidence reproducibility gap.** The saved redacted pytest output is local/ignored, and earlier PostgreSQL executions happened before the final commit. The receipt does not record a cryptographic hash of the executable test module during the run. Exact-committed-SHA PostgreSQL CI replay remains desirable. No source correctness defect is inferred from this gap.

**IA-P1-03 — Missing actual composed process restart.** R7-J reinitializes server runtime objects in the same Python interpreter on SQLite. R14-C proves real WebSocket HITL separately. R14-D proves K1/K2 reconciliation with client SQLite ledger separately. None proves one SQL-backed Agent/HITL/K1/K2 sequence across a killed and independently re-spawned server OS process.

**IA-P1-04 — Multiworker process race not established.** PG01 concurrent coroutines and R7-J competing connections are meaningful, but neither proves two distinct worker PIDs racing for the same recovered SQL lease/ResumeClaim after a server crash.

**IA-P2-01 — Safety scope observed.** The fixed 24-table allowlist, dedicated database/role/port and clean teardown reduce accidental collisions. The Windows Computer Bridge Host uses an inherited user token without OS sandbox: test conventions are not an OS-enforced trust boundary.

**IA-P2-02 — Separate dependency warning.** Prior whole-venv uv pip check reported missing pygetwindow for pyautogui. Not attributable to PG01; leave for a distinct dependency audit.

## Fresh independent local test receipts

- R14-C real WebSocket APPROVE and DENY + R14-D K1/K2 real TCP: **3 passed in 16.32s**, project venv, exit 0.
- R7-J restart-over-SQLite real TCP E2E: **1 passed in 106.73s**, exit 0. SLOW_TEST, not OS-process restart; timeout budget must account for it.
- Archived PG01 real PostgreSQL test selectors: six PASSED; archived complete run 30/30 PASS, 0 SKIP; receipt SHA pinned above.

## Independent conclusion

PG01 remains **SCOPED_REAL_POSTGRESQL_PASS**. The next gap is the composed test under actual process termination, SQL durability, Agent HITL and K1/K2 client reconciliation. R14 overall **HOLD**; do not replace historical evidence or certify full recovery.

The next design-only handoff is [R14-COMP-02 RED-first execution plan](AE_R14_COMP02_RED_FIRST_PLAN_2F43E0F3.md). No runtime production implementation change from this review.
