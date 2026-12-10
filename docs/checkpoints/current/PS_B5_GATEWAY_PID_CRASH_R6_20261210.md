# B5 / R6 actual Gateway PID crash boundary (2026-12-10)

Base: 3fd59e12b2dab26e3cee2d4c3139e569446aa78a.
Branch: integration/personal-20261210. B4 HOLD / ENFORCED OFF / RELEASE HOLD.

## RED-first physical TCP evidence

- Two new test-only files: se/tests/e2e/test_b5_gateway_pid_crash.py and se/tests/e2e/_b5_gateway_crash_worker.py.
- Real independent Uvicorn Gateway PID dispatches Tool over localhost TCP/WebSocket. ClientInvocationLedger SQLite commits terminal result after one real Tool effect while a controlled test barrier holds the terminal frame.
- Windows virtualenv launcher PID differs from real worker PID. The harness verifies the reported worker PID, its module commandline and process ancestry, kills only that owned worker, and waits for actual OS exit.
- New Gateway PID receives TERMINAL reconciliation from same client ledger but R6 correctly fails closed: orphaned SQL invocation remains RUNNING/IN_FLIGHT, so terminal commit requires WAITING (REMOTE_RESULT_RECONCILIATION_REQUIRED). This is the behavioral RED, not a reason to loosen R6.
- Only after independently verifying old PID death, the TEST explicitly uses existing CapabilityInvocationLifecycle CAS to transition RUNNING to WAITING(CONNECTION)/OUTCOME_UNKNOWN. A third independent Gateway PID then reconciles COMPLETED/TERMINAL_COMMITTED; no second Tool execution.
- The test-side CAS is NOT production automatic orphan takeover authority.

## Frozen test results

JUnit .test-runtime/b5-gateway-pid-r6-crash-final.xml: 3/3 PASS; 0 FAIL/ERROR/SKIP. Tests: real Gateway PID crash and test-authorized reconcile; existing R6-E client generation restart; B5-F3 physical TCP continuation no double charge.
Ephemeral PID witness from this run: killed 31380, fail-closed 6668, reconciled 2328. Never use these as future cleanup targets.

## Still HOLD

Production needs an authoritative SQL proof binding orphan R6 invocation/attempt/revision to B5 R12-E expired Task lease receipt; then race/ABA/rollback, grant epoch, quota and PostgreSQL reproof. Reboot alone cannot authorize RUNNING -> WAITING. This is a physical R6 boundary test, not a fully integrated B5 Task/Gateway crash with automatic R12 recovery.
No source production changes, merge, push or deploy. Original E:/assistant working tree preserved.
