# R14-COMP-02 Phase A — RED-first Windows PID cleanup P1 remediation

Artifact: AE-R14-COMP02-CLEANUP-P1 v1.0
Date/timezone: 2026-11-17 / Asia/Ho_Chi_Minh
Source baseline: 4620c52bee3bccdf6d7e4c12f2bcbeb13ee6e8ca
Branch: fix/r14-comp02-phasea-pid-cleanup
Scope: test harness only; existing E:\assistant project venv and disposable PostgreSQL
Disposition: P1_REMEDIATED_SCOPED / EXACT_COMMIT_RECEIPT_PENDING / A2_NOT_OPENED

## Findings and root cause

[Prior independent audit](AE_R14_COMP02_PHASEA_INDEPENDENT_AUDIT_3878AB6D_3F3FCE26.md) identified:

- P1-01: psutil server.wait timeout escaped _stop_child before launcher cleanup or final assertions.
- P1-02: _start_worker stopped handling process cleanup when launcher returncode was already set, although Windows venv child may survive launcher exit.

The root issue was reliance on after-the-fact process ancestry. Once launcher exits, parent ancestry can disappear and fail to establish test ownership.

## Test-only implementation and reuse

- [Windows Job owner](../../../se/tests/e2e/r14_comp02_owned_process.py): uses existing pywin32==312 from requirements.txt. CreateProcess suspended, assign to a new Job Object with KILL_ON_JOB_CLOSE, then resume. A child inherits the Job, so ownership survives launcher exit without killing unrelated processes by name.
- [Phase A integration](../../../se/tests/e2e/test_r14_comp02_process_restart.py): checks actual server PID belongs to test-owned Job. Never equates Windows shim PID with actual Python worker. On startup failure, Job closes and descendants are reclaimed.
- _stop_child always finalizes the Job even after a graceful wait failure and verifies server birth time, launcher exit and TCP listener closure. _cleanup_workers attempts BOTH S2 and S1 cleanup even when one fails, preserving any original error.
- [RED-first fault matrix](../../../se/tests/e2e/test_r14_comp02_cleanup_contract.py): actual early launcher exit with live grandchild; forced wait timeout; graceful server wait timeout; two-worker cleanup failure; Job-close fallback; suspended assignment failure; real failed Gateway startup.
- Linux pytest collection is supported by making Win32 imports conditional and marking Windows-only execution SKIP. Existing application source se/src and cl/src remains unchanged.

## RED to GREEN evidence

1. RED: cleanup test collection failed because the new Job-owner module was absent.
2. GREEN: first two Windows job negative tests passed.
3. RED real PostgreSQL: 1 PASS / 1 FAIL because initial CRT fd redirection called the Win32 HANDLE inheritance setter. A standalone probe reproduced this. Replaced it with os.set_inheritable(fd, True), after which the Job owned both launcher and interpreter.
4. GREEN actual PostgreSQL 18.7 in repo venv: 2 PASS / 0 SKIP in 15.74s, runner exit 0, PostgreSQL stop and readback PASS.
5. RED multi-cleanup unit: the extracted _cleanup_workers helper did not yet exist; GREEN after implementing guaranteed S2 then S1 cleanup and original-exception retention.
6. Final Windows fault injection: 7 PASS / 0 FAIL in 7.72s.
7. Existing R7-J SQLite restart regression: 1 PASS in 51.95s. Offline PG01 + Phase A: 30 PASS / 7 expected PostgreSQL SKIP (database intentionally offline).

## Live SQL / PID receipt

- Python: E:\assistant\venv\Scripts\python.exe, asyncpg 0.31.0. PostgreSQL 18.7 portable, unprivileged dedicated role/database, loopback 127.0.0.1:55432
- Pytest parent PID 20640; S1 launcher/server 12708/6392, backend 22400; S2 launcher/server 22844/19752, backend 2232
- SQL Task revision 0 to 1; ResumeClaim CREATED to REJECTED; checkpoint cp-r7f
- Local ignored receipt SHA-256 f03f6d443a21664361b62afca0b8b5e9c1fc97a64f6f9ca2811f6a9701716598 (423 bytes). No credentials, full DSN or secret-token names were found in the redacted output.
- PostgreSQL pg_ctl status exit 3: no server running. Port 55432 free. Deleted only the verified local test DB data (48.6 MiB), retaining ignored portable binaries and redacted receipt.

## Risk / HOLD

- Scope PASS applies only to documented Win32 and PostgreSQL scenarios, not every possible OS crash, forced parent termination, global Host shutdown, or composed Agent recovery.
- P2: Win32 CreateProcess currently sets bInheritHandles=True for controlled test stdin/stdout/stderr; not every other potentially inheritable handle has been enumerated. No leak observed, but a narrow handle allowlist warrants a separate security hardening slice.
- Local PostgreSQL bootstrap/receipt is Git-ignored; exact clean-clone CI has not run.
- R14-COMP-02 A2 TaskBudget CONSUME/lease handoff, B HITL/K1/K2, and C multiworker CAS remain NOT_RUN.
- Require exact-commit acceptance and independent follow-up review before closing historical P1 pins. Overall R14 remains HOLD.

Current status: IMPLEMENTED_AND_EXACT_SHA_TESTED / INDEPENDENT_REVIEW_PENDING / A2_NOT_OPENED.

[Original audit](AE_R14_COMP02_PHASEA_INDEPENDENT_AUDIT_3878AB6D_3F3FCE26.md) | [Phase A receipt](AE_R14_COMP02_PHASEA_REAL_OS_PG_20261117.md) | [Ledger](../../../CHECK_POINT_ACTION.md).


## Exact committed-source acceptance — 2026-11-17

- Test and Win32 Job helper implementation commit: f3a0fee5d6dd25b4de6a78aa1248a2d0b2148cf9
- Rerun with exact commit, repo project venv: seven Windows cleanup/crash fault tests PASS in 10.41s
- Fresh PostgreSQL 18.7 isolated cluster: Phase A two selectors PASS in 13.00s, zero SKIP. Parent runner exit code 0, POSTGRES_STOP_READBACK_PASS.
- Parent PID 28292; S1 launcher/server PID 20336/15108; S2 launcher/server PID 28536/17120; PostgreSQL backend PIDs 5720/23968
- Task revision 0 to 1; ResumeClaim CREATED to REJECTED; checkpoint cp-r7f
- Independent pg_ctl status exit 3 and loopback port 55432 free. Verified test-only PostgreSQL data directory 48.6 MiB removed after stop; portable binaries retained ignored.
- Sanitized ignored receipt: .test-runtime/r14_pg01/comp02_pytest_sanitized.txt, SHA-256 f0370e5e99391d696195e168b2dd9d73e8deb72a4bdedc45ff9fc59266da6f4f (424 bytes). Synthetic credential markers absent.
- Historical aggregate checkpoint validator still HOLD on source/test drift from 858004fa; never bypass the frozen inventory. Main branch remains unchanged.

**Updated decision:** TWO_P1_CLEANUP_FINDINGS_TEST_GREEN_WITH_EXACT_SHA / INDEPENDENT_REVIEW_PENDING / A2_NOT_OPENED.
