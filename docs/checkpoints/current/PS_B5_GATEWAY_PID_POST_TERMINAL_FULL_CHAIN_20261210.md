# B5 Gateway PID crash after R6 terminal: full R12-E/F1/F2/F3 path (2026-12-10)

**Parent:** c5fbed95c286f213afbc55eabf31d5ed02dc9f12.
**Branch/worktree:** integration/personal-20261210 / E:/assistant-sync-20261210.
**Release:** B4 HOLD, ENFORCED OFF, RELEASE HOLD. No merge/push/deploy.

## RED-first and GREEN

- Reuses the same marked renewable Task/R7 ToolCall and real Gateway Uvicorn OS-PID harness from c5fbed95. Optional b5_dispatch_hold mode preserves the Gateway PID after a real TCP/WebSocket continuation completes.
- Original runner and Task lease are STILL LIVE when R6 records TERMINAL_COMMITTED. The existing DurableAgentStore.save_tool_result is called with the existing RenewableTaskLease.projection_fence. SQL therefore establishes COMMITTED AgentToolResult using R6 terminal authority, before any PID kill.
- Parent test then kills and reaps the actual owned Gateway OS PID, reconnects no extra Tool, expires the isolated Task lease using the existing R12-E fixture, and performs atomic marked Task takeover.
- R12-E emits verified recovery fingerprint/receipt and releases one capacity slot; F1 builds a safe-point recovery plan containing both already committed ToolCalls, with **zero pending invocation actions**. The initial RED was the test's incorrect expectation of one REUSE_COMMITTED action; no production behavior change was needed.
- R12-F2 issues a new renewable runner generation and R12-F3 reads the two COMMITTED results in original order. AsyncMock continuation driver proves zero additional sends. Desktop Tool executes once; used_tool_calls does not increase.
- Unlike the earlier pre-terminal crash test, this is an actual single Task + R6 invocation + Gateway PID **successful full E/F1/F2/F3 path**. Its terminal proof exists before crash.

## Distinct pre-terminal window remains HOLD

The c5fbed95 test also kills Gateway AFTER Desktop ledger commit but BEFORE the R6 terminal receipt reaches Server. R6 remains RUNNING/IN_FLIGHT. R12-E works, but F1 deliberately raises RECOVERY_RECONCILIATION_REQUIRED and prevents F2/F3. No canonical orphan R6 takeover or COMMITTED ToolResult exists in production for that window.
DO NOT promote a test-only R6 CAS or bypass F1. Separate SQL-authorized orphan reconciliation and PostgreSQL ABA/rollback/parity are required.

## Tests

Fresh frozen-source .test-runtime/b5-gateway-pid-two-windows-final.xml: **3/3 PASS**, 0 failures/errors/skips:
1. Post-terminal full R12-E/F1/F2/F3 with killed Gateway worker PID 21928, new generation 4 and no second send.
2. Pre-terminal missing-receipt physical Gateway PID 23052, R12-E receipt issued but F1 safely defers RECOVERY_RECONCILIATION_REQUIRED.
3. Existing R6 physical PID kill/reconcile control, three independent PIDs 20736/27032/25336.

The process cleanup check matched an initial false positive (search text inside the diagnostic command itself); strict argv pair -m se.tests.e2e._b5_gateway_crash_worker confirmed **0** remaining owned workers. No unrelated process touched.
No production source modified. Original dirty E:/assistant main worktree preserved.
