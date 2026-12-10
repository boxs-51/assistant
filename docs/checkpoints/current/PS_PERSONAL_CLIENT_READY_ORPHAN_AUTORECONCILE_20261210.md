# Personal-server-first: Desktop-ready orphan R6 automatic reconciliation (2026-12-10)

Parent: 4dc02ae63ca7445f61000406435fdc9b7d29af99
Branch: integration/personal-20261210
Worktree: E:/assistant-sync-20261210

## Goal/priority
Do not open multi-channel. Close a personal Desktop -> Gateway -> Agent -> R6 Tool -> SQL durability gap: after Gateway PID loss and H1-A/R12-E startup takeover + orphan R6 arm, registered Desktop may already have a durable terminal ledger entry, while Server is stranded WAITING(RECOVERY). No raw terminal injection or re-dispatch is permitted.

## RED-first execution trace
- Physical Gateway A PID is killed after client Tool effect + ClientInvocationLedger terminal but before Server R6 terminal receipt.
- Existing H1-A startup recovers marked Task, CASes exact R6 orphan under R12-E receipt; no ToolResult/runner created.
- On Gateway B, client.register and capability.register complete authenticated owner/client and durable namespace handshake. Existing waiting tickets are replayed before scheduling one detached post-ACK reconciliation task per WebSocket.
- SQL read-only query traverses WAITING/RECOVERY marked Task, current checkpoint pending R6 invocation WAITING(CONNECTION)/OUTCOME_UNKNOWN, FAILED fenced attempt, matching owner and original client installation. Ordered cursor and at most 16 candidates per registration; no second periodic worker.
- Before each probe, check live connection owner, client installation, socket identity, session and connected_at. Reuse canonical CapabilityRuntime.probe_remote_invocation and DurableAgentStore.reconcile_marked_orphan_terminal, which performs one R12-E/attempt/terminal+AgentToolResult SQL transaction. F1/F2/F3 read COMMITTED result without dispatch again.
- NOT_FOUND ledger and replaced socket both fail closed: R6 OUTCOME_UNKNOWN and F1 RECOVERY_RECONCILIATION_REQUIRED. Duplicate capability.register cannot start simultaneous reconciliation tasks on same socket; task is cancelled and drained at disconnect.
- Windows worker test mode sets UTF-8 stdout/stderr because cp1252 logging raised a UnicodeEncodeError during the E2E diagnostic; test-only, not a production logging configuration claim.

## Evidence / bounds
- Original RED: physical client-ready registration left orphan uncommitted, no auto R6 reconciliation.
- Real full E2E after changes: Gateway PID crash, H1-A startup, client registration after restart, R6 terminal CAS + COMMITTED ToolResult and F1/F2/F3 replay; Tool exactly once and TaskBudget preserved.
- Real negative E2E: Client with empty ledger receives read-only R6 probe but cannot commit result or trigger Tool.
- ABA RED-first: re-used connection ID with new socket/session cannot authorize stale registration callback.
- Frozen JUnit .test-runtime/b5-client-ready-auto-e2e-final.xml: **3/3 PASS**, zero FAIL/ERROR/SKIP. Physical PID restart full B5/H1-A/R6/F1/F2/F3, missing-ledger fail-closed and manual R6 regression.
- Frozen JUnit .test-runtime/b5-client-ready-registration-sql.xml: **3/3 PASS**, owner/client isolation, socket-generation ABA and WebSocket registration; one non-failing warning.
- Frozen JUnit .test-runtime/b5-client-ready-r6-owner-guard.xml: **3/3 PASS**, foreign-client/Owner R6 refusal and duplicate connection registration; one non-failing warning.
- .test-runtime/b5-client-ready-r7j-restart-regression.xml: **1/1 PASS** — existing R7-J physical TCP server restart/auto-resume unaffected.
- Frozen-source scoped total **10/10 PASS**, zero FAIL/ERROR/SKIP. This is targeted coverage, not full-project acceptance.

## Release boundaries
This is single-user Desktop/Gateway/Tool stability. Not yet general crash recovery for all chat paths, does not prove full server or automatic F2/F3 activation in live main (the scenario activates in E2E), and does not mean multi-channel readiness. PG01 multi-PID parity, grant revoke/regrant ABA (CR-02), broad B3/B4 matrix, provider live/owner UAT are NOT_RUN/HOLD. B4 HOLD, ENFORCED OFF, RELEASE HOLD. No push/merge/deploy. Main E:/assistant dirty worktree must remain unchanged.
