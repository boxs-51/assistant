# B5 canonical orphan R6 — receipt-fenced arm CAS (2026-12-10)

Parent: c411016d9ee4e3a6b8258640e77513c02a5d5deb.
Branch: integration/personal-20261210. Worktree E:/assistant-sync-20261210.

## RED-first implementation scope
- Existing R12-E marked Task recovery receipt remains the only authority. AgentRepository.lock_marked_orphan_recovery_scope locks Task -> TaskBudget -> Branch -> Execution; revalidates the entire immutable R12-E checkpoint fingerprint, marked source lease, canonical RELEASE_EXECUTION reservation fingerprint and budget incarnation.
- Validates the exact checkpoint pending invocation, ToolCall, owner, session, client identity, capability, request fingerprint, invocation revision and complete attempt-number sequence.
- DurableAgentStore.arm_marked_recovery_r6_orphan uses one SQL UoW for exact RUNNING/IN_FLIGHT invocation CAS to WAITING(CONNECTION)/OUTCOME_UNKNOWN and current RUNNING attempt CAS to FAILED(R12_ORPHANED_GATEWAY), with R12-E fingerprint persisted on attempt. Revision advances only once; duplicate same-proof re-arm is idempotent.
- No terminal result is accepted at this stage; F1 continues RECOVERY_RECONCILIATION_REQUIRED until terminal and AgentToolResult have canonical authority.
- Stale Gateway attempt completion RED proved that SqlCapabilityInvocationStore.update_attempt previously wrote terminal blindly. Minimal fix now serializes invocation id and requires a live DISPATCHING/RUNNING attempt CAS before completion. Fenced FAILED attempt is immutable to late writers.
- Rollback fault injection during attempt CAS preserves original R6 invocation state and TaskBudget unchanged; other gates cover stale revision ABA and exact replay.

## Evidence
- RED: absent arm entrypoint; later stale attempt overwrite DID NOT RAISE.
- Original focused GREEN 1/1 and stale writer GREEN 1/1.
- Frozen source JUnit .test-runtime/b5-orphan-arm-final-a.xml: 3/3 PASS, replay/ABA/basic.
- Frozen source JUnit .test-runtime/b5-orphan-arm-final-b.xml: 2/2 PASS, rollback/stale writer, zero errors/skips.
- Existing R6 SQL lifecycle + pre-terminal Gateway PID test regression .test-runtime/b5-orphan-arm-r6-regression.xml: 2/2 PASS.
- No external DB/network, PostgreSQL parity NOT_RUN. No deploy, merge or push.

## Open dependency
The next slice must use originating-client network reconciliation through the EXISTING R6 identity validation, then atomically CAS WAITING invocation -> TERMINAL_COMMITTED and project AgentToolResult COMMITTED within a single SQL UoW tied to the same R12-E receipt and attempt marker. F1 must remain read-only and fail-closed before that.
B4 HOLD; ENFORCED OFF; RELEASE HOLD. Original E:/assistant dirty worktree preserved.
