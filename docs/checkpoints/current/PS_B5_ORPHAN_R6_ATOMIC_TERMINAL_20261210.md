# B5 canonical orphan R6 terminal + committed ToolResult (2026-12-10)

Parent: 75b0f5f87daa120368bfa624da9b1595c2c1abec
Branch: integration/personal-20261210, isolated E:/assistant-sync-20261210.

## Canonical two-stage recovery
1. Receipt-fenced R12-E orphan arm is already committed in parent. It CASes the original remote invocation/attempt RUNNING -> WAITING(CONNECTION)/OUTCOME_UNKNOWN and FAILED(R12_ORPHANED_GATEWAY).
2. CapabilityRuntime.probe_remote_invocation uses the **existing RemoteInvocationReconciliationService**, with commit_terminal=False; its originating-client stable identity, owner, session connection and request fingerprint checks are unchanged. The probe only queries the actual client ledger over TCP/WebSocket; it does not write SQL or dispatch Tool.
3. DurableAgentStore.reconcile_marked_orphan_terminal requires a real CapabilityRuntime, probes *before* opening SQL UoW, then AgentRepository.cas_marked_recovery_r6_terminal locks Task -> Budget -> Branch -> Execution -> Invocation/attempt, revalidates immutable R12-E receipt, RELEASE_EXECUTION reservation fingerprint and incarnation, checkpoint pending slot and exact R6 session, identity, request, implementation and attempt sequence.
4. ONE SQL transaction changes the orphan invocation from WAITING to terminal/TERMINAL_COMMITTED and inserts COMMITTED AgentToolResult using the existing terminal_tool_projection. The final R6 CAS and ToolResult write rollback together on failure. F1 remains read-only; it only sees canonical REUSE_COMMITTED afterwards.
5. Ordinary R6 reconciliation cannot terminalize orphan-marked attempts alone. Its normal _commit_terminal checks attempt metadata and returns REMOTE_RESULT_RECONCILIATION_REQUIRED, while the read-only probe remains available. No fake receipt, raw ToolResult insertion, or ignored R6 WAITING gate.

## RED-first and race safety
- RED: missing canonical terminal CAS entrypoint.
- RED: normal R6 reconcile could terminalize orphan without ToolResult.
- RED: mutation of R6 session identity with unchanged revision was not fenced.
- GREEN: exact terminal & result; duplicate idempotency and concurrent two-recoverer race; attempt marker/session ABA, rollback on forced ToolResult failure, old default R6 fail-closed.
- Real Gateway-A PID is killed **after Desktop ledger terminal** but **before R6 terminal receipt**. Gateway-B independent PID connects to the same installation/ledger and uses the canonical read-only probe + SQL terminal transaction; R12-E/F1/F2/F3 completes without second Tool dispatch or Task quota drift. Existing pre-terminal F1 HOLD without arm and post-terminal E2E remain regression controls.

## Acceptance evidence

Frozen-source JUnit readback, **14/14 PASS**, zero failures/errors/skips:
- .test-runtime/b5-orphan-gateway-frozen-20261210.xml — 3/3 PASS: real pre-terminal Gateway PID death and full R12-E/R6/F1/F2/F3 recovery; unarmed F1 fail-closed; prior post-terminal positive.
- .test-runtime/b5-orphan-terminal-final-a.xml — 3/3 PASS: canonical terminal positive, two concurrent recoverers, ToolResult insert rollback.
- .test-runtime/b5-orphan-terminal-final-b.xml — 3/3 PASS: attempt marker ABA, same-revision session ABA, ordinary R6 terminal bypass denied.
- .test-runtime/b5-orphan-r6-final-regression.xml — 3/3 PASS: R6 lifecycle SQL and existing physical Gateway/client restart cases.
- .test-runtime/b5-orphan-arm-post-terminal-regression.xml — 2/2 PASS: arm replay and stale Gateway attempt writer.
- Independent Windows process inventory with exact argv matching the Gateway test worker confirmed **zero orphan test Gateway workers**.

## Boundaries / HOLD
- This proves the explicit canonical two-stage recovery operation when an authorized coordinator calls arm and reconcile; it does not prove automatic startup scanning/orchestration for all orphaned invocations.
- SQLite is isolated for this slice. Dedicated PostgreSQL PG01 parity, cross-process race/ABA with actual PG row locks and CR-02 grant revoke/regrant epoch reproof remain **NOT_RUN / HOLD**.
- Full B3/B4 regression, B4 enforcement and release gates are not accepted.

No merge/push/deploy; B4 HOLD, ENFORCED OFF, RELEASE HOLD.
Original dirty E:/assistant worktree remains untouched; staging/commit are confined to integration worktree.
