# B4/R7 TCP leased Resume — hard-crash takeover blocker (2026-12-10)

Parent: 3a6b9a41; branch integration/personal-20261210; worktree E:/assistant-sync-20261210.

## Fault-injection and observed safety behavior

- Real localhost Uvicorn/WebSocket + Desktop capability and durable SQLite R6 ledger; Tool effect occurs once and terminal send is intentionally lost.
- Simulated server-runtime crash during pre-ACK compensation (in-process fault injection, NOT an OS process kill) leaves a marked renewable Task execution RUNNING with original owner, revision and generation pinned. No ACK.
- R12-E TaskBudgetService.recover_task_scoped_execution receives the exact lease identity and a simulated takeover instant after expiration; it fails FRESH_LEASE_FENCE_REQUIRED while staging normalized checkpoint.
- Source trace: task_budget.py:recover_task_scoped_execution -> waiting_checkpoint.py:stage_waiting_checkpoint -> AgentRepository.save_execution_checkpoint -> _guard_projection_write -> _guard_execution_write. Marked fresh rows intentionally prohibit raw writers.
- Independent gate: AgentRepository.compare_and_set_recovery_waiting_execution rejects fresh-marked rows; R12-F2 _lock_recovery_projection_fence_in_uow rejects them and documents a B5 obligation.
- Failure remains atomic: no partial checkpoint, no RELEASE_EXECUTION receipt; RUNNING execution owner/lease/revision and TaskBudget unchanged. Test asserts fail-closed, not successful takeover.

## Engineering dependency for complete crash/restart

B4 TCP dispatch is covered by 8b4a2ad1 and 3a6b9a41. Hard-crash takeover remains NOT IMPLEMENTED.
A future B5 slice must establish explicit expired-lease takeover proof within one SQL transaction before writing REF_BACKED checkpoint/R6 snapshots, CAS lease generation and budget release. Extend R12-F1/F2/F3 only with coherent authority; test actual clock, lost lease, duplicate recoverers, ABA, rollback, PostgreSQL and separate-PID death. Do not bypass the raw-writer guard.
R7-G cooperative compensation returns WAITING(RECOVERY) without R12-E receipt; R12-F1 rejects RECOVERY_FINGERPRINT_MISSING. Do not forge receipts or accept RECOVERY through R7 CONNECTION planner.

B4 HOLD, ENFORCED OFF, RELEASE HOLD; no merge/push/deploy. Original E:/assistant tree preserved.


## Fixed-source isolated verdicts

- .test-runtime/b4-r7-tcp-slice3-a.xml — 3/3 PASS (direct, client restart, post-effect transport loss and reconcile).
- .test-runtime/b4-r7-tcp-slice3-b.xml — 2/2 PASS (simulated server crash/fail-closed takeover; R6-E process-generation restart).
- .test-runtime/b4-r7-tcp-slice3-r12e-baseline.xml — 2/2 PASS (historical R12-E budget release and CAS-loss rollback). When run alone these tests require importing se.src.infrastructure.storage.core.unit_of_work to register SQL model metadata before pytest; without it they fail at test schema setup NoReferencedTableError users, not at recovery logic.
- Total 7/7 PASS on this source with 0 failures/errors/skips. No production files modified in this slice.
