# B5/H1-A WAITING orphan R6 discovery and admission (2026-12-10)

Parent: 91b27e560c9071af336bd6b24621295a5502c573
Integration branch/worktree: integration/personal-20261210 / E:/assistant-sync-20261210.

## Why
H1-A previously scanned only expired owned RUNNING executions. After an R12-E takeover had committed WAITING(RECOVERY), a Gateway crash before orphan R6 arm would leave the Task outside the D1 scan forever. A second startup worker would duplicate H1-A control-plane ownership. This slice reuses the existing H1-A start and periodic loop (no new worker).

## Implementation / authority
- Added bounded read-only SQL observations of WAITING/RECOVERY Task executions with an active checkpoint-pending R6 invocation RUNNING/IN_FLIGHT and its current RUNNING attempt, joined to current execution checkpoint. Scanned by (execution_id, invocation_id) ordered cursor, page size 16, with explicit wrap. All returned SQL observations advance the cursor, even non-marked rows, so ineligible rows cannot indefinitely pin the prefix.
- On H1-A start after the D1 sweep, and serially after periodic sweeps, run one bounded orphan-admission batch under an asyncio lock in the SAME H1-A worker.
- For marked candidates, call ONLY the already-committed DurableAgentStore.arm_marked_recovery_r6_orphan. The existing transaction independently locks/reproves R12-E checkpoint fingerprint, marked Task lineage/incarnation, pending snapshot, invocation/attempt CAS and current identity. SQL observations, process PID, and client data grant no takeover authority.
- Duplicate starters may see the same observation. CAS allows only one revision advancement or an idempotent exact-proof replay. ABA/races return deferred and never grant Tool dispatch, terminal result, Task runner, or quota.
- At this stage there is no client-online reconciliation on restart. The same originating client must reconnect and be reconciled through the explicit read-only probe + terminal transaction from 9e3c1e3b. F1 remains HOLD while R6 is OUTCOME_UNKNOWN and ToolResult is absent. No production auto-send.

## RED-first evidence / test bounds
- Initial RED: startup left the eligible WAITING R6 RUNNING/IN_FLIGHT.
- After adding SQL observation + H1-A admission: initial startup GREEN.
- Two H1-A starters and stale observation ABA tests GREEN.
- Final frozen-source JUnit .test-runtime/b5-h1a-waiting-orphan-final.xml: **4/4 PASS**, 0 FAIL/ERROR/SKIP: preexisting WAITING after restart, concurrent startup, stale observation ABA, and single H1-A start end-to-end R12-E -> R6 arm.
- .test-runtime/b5-h1a-after-orphan-admission.xml: **3/3 PASS** B5/H1-A startup/legacy boundaries.
- .test-runtime/b5-h1a-waiting-gateway-regression.xml: **3/3 PASS** physical Gateway PID crash R12-E/R6/F1/F2/F3 and legacy H1-A root/taskless.
- .test-runtime/b5-h1a-one-worker-architecture.xml: **1/1 PASS**, retains exactly one H1-A control-plane worker.
- Thus **11/11 scoped tests PASS** with no FAIL/ERROR/SKIP. All SQL tests use isolated SQLite; no PostgreSQL parity claim.

## Release gates
PostgreSQL parity and cross-PID worker races, CR-02 revoke/regrant, automatic client-ready reconciliation, full B3/B4 suite remain NOT_RUN/HOLD. B4 HOLD, ENFORCED OFF, RELEASE HOLD. No merge/push/deploy. Original E:/assistant working tree untouched.
