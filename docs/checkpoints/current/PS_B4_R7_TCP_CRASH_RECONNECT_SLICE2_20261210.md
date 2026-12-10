# B4/R7 real-TCP disconnect/reconnect gate (2026-12-10)

Parent: 8b4a2ad14e4417d12cc359256328e8789ec75724.
Worktree/branch: E:/assistant-sync-20261210 / integration/personal-20261210.

## Evidence

- Parametrized E2E tests share the real Uvicorn localhost TCP/WebSocket Gateway, ClientInvocationLedger SQLite, SQL R6 lifecycle, and durable Task lease/ResumeClaim.
- Direct: Tool once; R6 TERMINAL_COMMITTED; persisted checkpoint before ACK; no second Task tool charge.
- Client generation restart before dispatch: K1 closes, independent K2 reopens same ClientInvocationLedger; Tool once.
- Post-effect transport loss: close socket before sending result; client ledger has durable TERMINAL result; Server does not ACK, transitions Task to WAITING(RECOVERY). New K3 reconciles R6 to TERMINAL without a second Tool effect.
- Exact architectural hold: R7 connection planner rejects WAITING(RECOVERY); R12-F1 rejects R7-G cooperative recovery cut with RECOVERY_FINGERPRINT_MISSING. Do NOT forge R12-E expired-lease receipts or relax the R7 trigger gate.
- JUnit: .test-runtime/b4-r7-tcp-slice2.xml -> 4/4 PASS including existing R6-E process-generation restart.

## Remaining

- Hard process-crash and lease-expiry takeover path to R12-E/F1/F2/F3 not yet proven for this resumed Task. Existing graceful R7-G -> R12 handoff lacks canonical receipt and stays HOLD.
- B4 HOLD, ENFORCED OFF, RELEASE HOLD. No merge/push/deploy.
- Main E:/assistant working tree preserved and independently SHA-256 checked.
