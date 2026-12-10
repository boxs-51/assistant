# B5-F3 marked recovery continuation — 2026-12-10

Parent: 4652c7b7. Branch integration/personal-20261210.

## RED-first and safe behavior

- Confirmed behavioral RED: marked runner _uar_fresh_lease generation tampered while SQL owner/generation/expiry unchanged; old F3 active-fence accepted it.
- GREEN: DurableAgentStore.has_active_execution_lease_fence now rechecks R12-E source receipt and the live, full renewable Task projection lease (Task/Budget/Branch/Execution, consumed claim and RESUME_EXECUTION receipt) for B5 recovered marked executions. Legacy R12-C and unmarked R12-F3 keep their previous path.
- F3 recovered projection and promotion reuse the same existing Task tool-result writer with full renewable projection fence, in addition to the exact R12 recovery owner/generation/expiry proof. No raw SQL ToolResult write or legacy downgrade for marked Task.
- Tested R6 REUSE_COMMITTED result ordering, no Tool rerun; stale marker ABA fails before any result use or send.
- Additional RED: modifying an irrelevant field in the persisted R12-E receipt after F2 activation was previously accepted by F3. GREEN: the shared AgentRepository receipt validator now rehashes the entire R12-E receipt at F1/F2/F3 readback and rejects any post-activation change.
- Concurrent duplicate R12-E recoverers with the same captured lease identity release TaskBudget only once. Sequential idempotent replay and CAS-loss rollback remain proven.
- Regression: R12-F1 read-only synthetic unit UoWs intentionally omit the new repository source validator. Legacy receipts keep this test-only path, but any marked receipt fails closed when the canonical validator is unavailable.
- Physical localhost TCP/WebSocket E2E: R12-E marked takeover, R12-F1 plan for NOT_DISPATCHED, R12-F2 reactivation, R12-F3 Tool continuation to real ClientCapabilityRuntime, SQL TERMINAL_COMMITTED output and AgentToolResult COMMITTED. One physical Tool effect, no second TaskBudget TOOL_CALL charge.

## Pending

- Two independent PID death/restart and concurrent takeover sweep have separate acceptance gates; all production release gates remain HOLD.
- Grant-epoch-bound recovery still explicitly rejects with RECOVERY_GRANT_REPROOF_REQUIRED until canonical epoch reproof.
- PostgreSQL parity / full suite matrix not yet run on this slice.

B4 HOLD, ENFORCED OFF, RELEASE HOLD. No merge, push, deploy. E:/assistant original WIP preserved.


## Final source verdict before commit

- .test-runtime/b5-f3-final-scope-a2.xml: 3/3 PASS, 0 fail/error/skip (committed reuse, ABA, post-activation receipt tampering).
- .test-runtime/b5-f3-final-scope-b.xml: 4/4 PASS, 0 fail/error/skip (real TCP continuation, two canonical legacy R12-F3 cases, R12-F1 legacy fixture).
- Total F3 gate: 7/7 PASS on final frozen source, with full physical TCP output provenance and unchanged Tool budget.
