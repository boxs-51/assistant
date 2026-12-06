# UAR-01B3 - Post-commit result handoff grant
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base checkpoint 116ca8c3; frozen regression 191/191 at 6d88ea44. Source 8a3f88b8.

## Contract
Renewable COMPLETED result: terminal commit -> lock existing released Task/budget/branch/execution scope -> exact terminal revision/result/lease receipt and captured runner principal -> canonical current Owner/Session/Agent grant -> event adapter and result return. Reuse lock_renewable_task_finish, require_released_task_source and existing live grant check. No reacquisition, no terminal rollback/second release, no schema or dispatch change. Explicit SQL fixture authority remains restricted.

## Evidence
- RED 9a0f2e8249d99d13dc77465aae95a75f: 2 failed, 1 passed, 65.09s, exit 1. Owner and Session revoked after original finish returned; runtime still returned result (DID NOT RAISE).
- GREEN 7189575da7257f4fdfa94699147927ce: 4 passed, 184.98s, exit 0. Two revocations denied, legitimate control, completion event ordering. Durable COMPLETED revision 2 and released capacity remain, no completion event on revocation.
- Regression 5b1158259d3a29cf36fa535ad6a30e6a: 5 passed, 206.82s, exit 0. Real loop Retry/Fork/Aggregate, successful Resume pre-ACK and root runtime.
- Windows isolated SQLite, EventBusAgentEventPublisher with existing recording bus; 3 new + 6 baseline PASS on 8a3f88b8. 191/191 belongs to frozen 6d88ea44, not new source. Git diff --check PASS.

## Limits and dependency
This is a pre-handoff revalidation, not atomic with network send. EXECUTION_COMPLETED is internal and not in public SSE projection; real transport queue/delivery revocation, other terminal states, PostgreSQL locks/epoch and full 194-case SQLite rerun remain OPEN. No Main/Gateway activation, external provider, live migration, push/merge/deploy. B4 HOLD.
