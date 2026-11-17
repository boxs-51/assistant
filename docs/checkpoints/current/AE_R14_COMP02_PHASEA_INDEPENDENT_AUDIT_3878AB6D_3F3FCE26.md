# Independent audit — R14-COMP-02 Phase A PID / SQL / cleanup

**Audit ID:** AE-R14-COMP02-IA-01 / v1.0
**Date:** 2026-11-17 (Asia/Ho_Chi_Minh)
**Audit branch:** audit/r14-comp02-phasea-independent-20261117
**Audited implementation SHA:** 3878ab6d674fff38126cedbda250374997da6a73
**Audited evidence SHA:** 3f3fce263f5cf27ada3119f92f40aea2f53949ea
**Scope:** development repo E:\assistant, read-only review of application/test code and replay of the existing disposable PostgreSQL test. No runtime source fix and no A2 implementation.
**Review role:** independent assistant verification of source and receipts; not a signed third-party security certification.
**Decision:** A1_SQL_AND_NORMAL_PID_PATH_SCOPED_PASS / P1_CLEANUP_EXCEPTION_CONFIRMED / BLOCK_A2_PENDING_TEST_HARNESS_REPAIR

## Sources and reproducibility boundary

- [Phase A E2E test](../../../se/tests/e2e/test_r14_comp02_process_restart.py): source of PID ownership, setup, forced stop, SQL and finally assertions
- [Gateway test-only subprocess worker](../../../se/tests/e2e/r14_comp02_server_worker.py): R7-J FastAPI/Gateway construction and SQL attach, test endpoints and backend PID
- [R7-J reusable builder](../../../se/tests/e2e/test_r7_j_real_network_exit_gate.py): optional PostgreSQL URL, historical SQLite default preserved
- [PG01 PostgreSQL admission / DDL owner fixture](../../../se/tests/integration/test_r14_pg01_postgres_races.py): dedicated loopback PG, 24-table schema scope, admission and advisory exclusivity
- [Task + claim atomic terminalization](../../../se/src/runtimes/agent/persistence.py): Task row lock, no-TaskBudget guard, CAS Task and CREATED claims in one UoW
- [Repository SQL claim lock/CAS](../../../se/src/infrastructure/storage/repositories/agent.py)
- [Phase A earlier receipt](AE_R14_COMP02_PHASEA_REAL_OS_PG_20261117.md)
- [Root work ledger](../../../CHECK_POINT_ACTION.md)

The local PostgreSQL bootstrap runner and redacted test output are in ignored .test-runtime and are not part of tracked Git source. The archived earlier receipt at 3f3fce26 had SHA-256 52c750730a713167b836bdcd94214aa3a2ad9933a88ba1b0de42ac1e0265f4d7 (423 bytes), matching its pinned checkpoint.

## Results at the audited SHA

| Gate | Observed evidence | Status |
|---|---|---|
| Commit / scope | Head 3f3fce26 was clean at audit start; implementation 3878ab6d plus docs-only checkpoint 3f3fce26 | VERIFIED |
| Windows process identity, positive path | Parent, launcher and actual Python server are distinct. psutil ancestors and process birth time are validated; server is killed and waited before S2 | SCOPED PASS |
| SQL durable recovery | S1 writes Task WAITING + execution/checkpoint + CREATED claim; parent reads Task/claim after S1 death; S2 re-reads and commits Task COMPLETED + claim REJECTED; parent independently verifies SQL | SCOPED PASS |
| PostgreSQL independent rerun | Fresh disposable PostgreSQL 18.7 cluster, repo venv; 2/2 PASS in 36.63s, job exit 0, zero skipped | PASS |
| PostgreSQL normal cleanup | PG fast shutdown and independent status readback; status exit 3, port 55432 free; isolated DB directory (48.64 MiB) removed after verified stop | PASS |
| Stop failure path / launcher reclamation | Synthetic psutil.TimeoutExpired on server.wait causes _stop_child to exit before launcher.wait or launcher.kill | P1 CONFIRMED |
| Startup failed launcher path | Synthetic already-exited launcher triggers _start_worker failure but neither waits for nor kills launcher/descendant (the latter may survive Windows venv shim) | P1 BRANCH GAP |
| A2 CONSUME / TaskBudget / lease | This E2E calls only legacy terminalize and claim rejection; no authority consume, lease or resumed inference is executed | NOT_RUN |

**Independent fresh replay receipt:** Git-ignored .test-runtime/r14_pg01/comp02_pytest_sanitized.txt, raw SHA-256 2b06c9fd980abe869fbd7410114c502b4c33540d1bafbd2fa2d80488eaad4f92, length 422 bytes. Test output: 2 passed in 36.63s, plus PostgreSQL stop readback. Parent PID 20148, S1 launcher/server 6524/6276, S2 launcher/server 14468/8996. PostgreSQL backend PIDs S1 22900, S2 22868; Task revision 0 to 1; claim CREATED to REJECTED. No DSN or test-token name markers in the redacted receipt.

## Findings and impact

### IA-COMP02-P1-01 — _stop_child does not close launcher on server-wait timeout (CONFIRMED)

Path: pytest finally or S1 forced kill -> _stop_child(worker) -> psutil.Process(server_pid) -> kill/terminate -> await asyncio.to_thread(server.wait, timeout=15). The awaited wait can raise psutil.TimeoutExpired. Without an outer finally, the function exits immediately, bypassing launcher.wait / launcher.kill and final is_running assertion.

**Reproduced using a test-only fake psutil Process, no real process signaled:**

server_kill_called=True; server_wait_called=True; launcher_wait_called=False; launcher_killed=False; launcher_still_live=True. Synthetic test exited 0 after confirming the defect. This establishes an uncovered cleanup path, not an observed orphan on the Host.

Risk: unfinished owned launcher or interpreter lifetime, occupied Gateway port, interference with next test and PostgreSQL schema teardown, misleading test runner state. **Severity P1 for advancing A2.**

### IA-COMP02-P1-02 — early launcher exit bypasses subtree cleanup (CONFIRMED BRANCH, ORPHAN UNPROVEN)

Path: _start_worker loop sees child.returncode set and stops polling, raises AssertionError. The except clause cleans descendants only when child.returncode is None. Windows venv launcher and actual Python worker may be distinct processes (previous RED proof). A launcher that exits while descendant survives therefore has no guaranteed cleanup.

**Synthetic test:** launcher returncode=0; cleanup_wait_called=False; cleanup_kill_called=False; _start_worker raised as expected. It does NOT prove a real descendant was orphaned. Severity P1 test-harness robustness; require an OS process-owned job or verified birth-time/ancestry ledger before changing A2.

### IA-COMP02-P2-03 — SQL evidence is correct but narrower than an authority handoff

S2 runs DurableAgentStore.terminalize_legacy_task_and_reject_resume_claims on a legacy Task with no TaskBudget. The atomic Task and claim CAS is performed within the same UnitOfWork. Parent and S2 snapshots establish durable rehydration. But the emitted database_backend_pid is queried in a separate SQL session from Task/claim reads and is not a transaction-specific writer lock witness. No ResumeClaim CONSUME, TaskBudget lease acquisition or AgentRuntime resumption is exercised.

For A2, require distinct worker/backend PID and SQL transaction/lease/claim CAS witness from the same authority transaction, plus one durable winner and no created orphan.

### IA-COMP02-P2-04 — cleanup and reproducibility coverage

On the successful path, real PostgreSQL shutdown and port readback are proven. The source E2E does not assert both Gateway TCP ports are free after failure nor guarantee all nested finally cleanup calls run if the first cleanup throws. Startup uses a port obtained from a released ephemeral socket, leaving a bind TOCTOU window. Worker stderr is written under pytest tmp_path (often outside the repo) without test-specific redaction/retention policy; no actual secret leak was demonstrated.

The PostgreSQL cluster launcher is Git-ignored. Audit can replay using the current machine, but an independent clean clone cannot provision the exact cluster from tracked sources alone.

## Recommended RED-first remediation before opening A2

1. Test negative cleanup paths first: psutil server.wait timeout, server kill permission failure, already-exited venv launcher with surviving interpreter, S2 startup failure, and both finally cleanup operations throwing. Assert no test-owned PIDs/ports remain and original failure is retained.
2. Use a single bounded test-owned process lifecycle abstraction with Windows Job Object where available, or a verified immutable PID/create-time/ancestry roster. Always attempt launcher and descendants cleanup in finally even after server.wait error. No blind process-name killing.
3. Require bounded Gateway port closure readback and independent PostgreSQL server/port readback on BOTH PASS and FAIL paths. Never call cleanup success before readback; preserve exact failure codes and redacted logs.
4. Make local PostgreSQL startup and teardown reproducible from tracked test tooling or document/verify a complete setup receipt; no credentials in repo or logs.
5. Rerun Phase A on real PostgreSQL including intentional fault cases and existing R7-J SQLite regression. Obtain exact-SHA receipts with zero unexplained skips. Review independently before A2 begins.
6. Only then develop A2: real claim CONSUME / TaskBudget lease transfer and Agent continuity. Do not claim those from A1.

## Final gate

**A1 positive SQL/PID route:** PASS, retained as historical scoped evidence.
**PID + cleanup under failure:** P1 HOLD (two branch findings, one simulated timeout demonstrated).
**A2 authority and combined HITL/K1/K2:** NOT OPENED, NOT_RUN.
**Runtime source:** no defect established; keep se/src unchanged.
**Main:** unchanged.
**Overall decision:** PASS_WITH_PINNED_P1_EXCEPTIONS / BLOCK_A2_UNTIL_CLEANUP_GATES.

This report does not rewrite the historical R14 exit HOLD.
