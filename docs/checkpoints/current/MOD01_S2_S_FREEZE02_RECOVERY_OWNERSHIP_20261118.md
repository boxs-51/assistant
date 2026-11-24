# MOD01 S2 — S-FREEZE-02 recovery ownership

Date: 2026-11-18 (Asia/Ho_Chi_Minh)
Baseline HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Parent: MOD01_S2_S_FREEZE01_TERMINAL_RED_GREEN_20261118.md
Status: SOURCE_SCOPED_PASS / R12_LARGE_REGRESSION_HOLD / PG_MULTIWORKER_HOLD / ENFORCED_OFF / RELEASE_HOLD.

## 1. Authority and reused architecture

Current R12 Agent execution source already owns owner_instance_id, lease_expires_at, lease_generation, revision and current_checkpoint_id. R12-F2 consumes AgentResumeClaimRecord in its Agent UoW, publishing a durable RecoveryActivationResult and its version-1 r12_f2_activation_handoff metadata. R12-F3 remains the only owner of any Tool continuation or re-execution decision. S-FREEZE-02 MUST NOT create a separate lease, re-run AgentRuntime, or replay a Tool.

Current S2 ChatTurnReceipt previously had only active_execution_id/active_execution_epoch and could not use R12-F2 takeover proof. A revived Agent using the same execution_id but a different R12 lease generation needed a new Chat epoch CAS fence.

## 2. Implemented source and invariants

- application/messages/recovery.py: validates live R12 AgentExecutionRecord lease by SQL row lock and DB NOW, verifies current execution state, owner, revision, checkpoint, consumed SERVER_RECOVERY claim, tenant, plan fingerprint, versioned handoff, expiry and generation. Pure verification; no R12 lease mutations.
- application/messages/service.py: attach_recovered_execution obtains CR-02 grant, R12 Agent row, Session and Receipt locks in that order; checks owner, grant epoch, same logical Agent execution, valid R12 claim, expected old Chat epoch. Atomic SQL CAS increases Chat epoch by 1 and records R12 claim/generation/owner comparison witnesses. Repeated exact consumed activation is idempotent; stale expected epoch or generation, changed owner/grant, FAILED or OUTPUT_PERSISTED receipt are denied.
- application/messages/service.py: recovered persist_message and persist_execution_terminal take the same R12 Agent lease lock before Session/Receipt, verify lease is still active, generation/owner unchanged and receipt witness unchanged; stale callbacks and replaced lease cannot write.
- application/messages/recovery_bridge.py: optional discovery and handoff from R12 RecoveryPlan + committed RecoveryActivationResult to canonical Chat receipt. Unlocked discovery is NEVER authoritative; service revalidates under transaction locks.
- runtimes/agent/recovery_activation.py: optional keyword-only chat_recovery_binding defaults None (full legacy backward compatibility). If enabled, call binding only AFTER R12-F2 claim commit and BEFORE returning activation to a caller that may proceed to R12-F3. Failures propagate; never start Agent/Tool in this bridge.
- chat_data/turn_receipt.py: three nullable R12 witness fields only, not new lease or timer authority, with SQL CHECK.
- 32f_s_freeze02_recovery_binding.py: additive source-only migration, linear child of 32e, SQLite downgrade refuses while witnesses exist; PostgreSQL downgrade always fails closed pending drained worker review. NO PostgreSQL DDL executed.
- Existing migration head assertions updated narrowly from 32e to 32f with parent lineage retained.

Important: the optional R12 Chat bridge is NOT automatically wired into a production composition root. It must remain off while ENFORCED is off; this slice does not claim a live recovery workflow.

## 3. RED-first and GREEN evidence

- Baseline RED: new test_s_freeze02_recovery_binding.py emitted 3 FAIL with missing canonical attach_recovered_execution, explicit file receipt .test-runtime/s_freeze02_20261118/red_recovery.txt; source HEAD dc123e92 with 49 preexisting dirty paths.
- First GREEN: 6 PASS after source; an intermediate 1 FAIL reflected expected stale zero epoch error classification, corrected without relaxing CAS.
- Follow-up: 7 PASS after optional R12-F2 hook; 10 PASS after expired lease, foreign consumed claim and grant revoke negative cases; 1 inherited Alembic warning, receipt negative_lease_final.txt, EXIT 0.
- S2 source regression: 29 PASS, three inherited Alembic config warnings, EXIT 0 (s02_verification.txt).
- Alembic offline source migration: 14 PASS, nine inherited warnings, EXIT 0 (migration_verification.txt). No live DDL.
- First R12 regression was invoked with incorrect architecture paths: EXIT 4, NO TESTS. Corrected integration selection made 11 observable progress dots then TIMEOUT_165S (r12_corrected.txt); INCONCLUSIVE, NOT PASS. No false GREEN or claim of real R12 regression.
- Two focused R12 compatibility smoke tests were then run by exact integration test selectors: test_r12_f2_atomic_activation_and_consumed_replay_do_not_remint_lease and test_r12_c_competing_acquire_has_exactly_one_winner: **2 PASS, exit 0 in 29.57s** (r12_smoke_exact.txt). These do not close the large R12 regression timeout.
- Durable S2 legacy regression after the S-FREEZE-02 source changes: selected Durable Writer, SessionRuntime, and Session/Receipt lock-order modules: **38 PASS, exit 0 in 61.51s** (s2_durable_legacy_regression.txt). Tests do not attest PostgreSQL row-lock semantics.
- Proof tier: synthetic SQLite UoW and source-coupled R12 handoff, not PostgreSQL row-lock or genuine process crash.

## 4. Known HOLD and implementation risk

P1: PostgreSQL two-transaction R12-F2/F3 vs CR-02 Chat output lease lock ordering, grant revocation, generation replacement, source migration 32f and least-privilege SQL role gates remain to be tested in a dedicated PostgreSQL Test. R12-F2 task/Agent lock order could conflict with Chat Auth->Agent->Session->Receipt; not proven here.

P1: Existing R12-F2 commits its consumed activation before optional Chat binding commits a new epoch. A crash in between creates a recovery gap; repeated identical consumed claim safely reattaches, but no cross-subsystem atomic commit is claimed. F3 must not proceed on binding failure.

P1: Actual multiworker, Tool external-effect deduplication, crash/restart, lease renewal, stale generation provenance and HTTP/SSE reassociation remain consolidated E2E HOLD. No tool execution occurred for this slice.

P1: Optional hook is not automatically activated in main; deliberate because ENFORCED and post_audit_lifecycle default OFF. Source provides explicit opt-in boundary, not a deployed feature.

P2: S-FREEZE-03 SQLSTATE and trigger/security privileges, S-FREEZE-04 response parity/TTL/tombstone remain separate planned source work.

## 5. Worktree and authority

Starting 49 dirty paths SHA256 pinned under ignored .test-runtime/s_freeze02_20261118/baseline.json, receipt SHA 10b01190585db3406e751278ecf014732f01b74da0916aa036d7584d3640379. Interim check: 43/49 unchanged; six originally dirty paths changed only for this slice (canonical service, Chat receipt ORM, 4 migration-head test files). The tracked-clean R12 recovery_activation.py changed only by opt-in keyword hook. New source, tests, migration and this checkpoint are untracked. No stage, commit, push, merge, Main Host change, ENFORCED or real PostgreSQL DDL.

Exit: S_FREEZE02_SCOPED_SOURCE_READY / R12_REGRESSION_INCONCLUSIVE_TIMEOUT / PG_E2E_DEFERRED / RELEASE_HOLD.
