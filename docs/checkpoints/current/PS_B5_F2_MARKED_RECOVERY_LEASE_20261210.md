# B5-F2 marked Task recovery activation — 2026-12-10

Parent: c98bbb2d; branch integration/personal-20261210; isolated worktree E:/assistant-sync-20261210.

## RED -> GREEN

- RED: R12-F2 SERVER_RECOVERY activation after marked R12-E returned a RUNNING execution without _uar_fresh_lease (silent legacy downgrade).
- The R12-E receipt now hashes the original canonical RenewableTaskLease marker. Exact uncertain-commit replay re-proves that same receipt and the saved _uar_recovery_source. The staged recovery CAS compares the receipt's marked source lease to its exact expired-UoW proof.
- R12-F1 read-only planner uses the existing AgentRepository validator to verify old owner/generation, task/branch/lineage, source revision and fingerprint before producing RecoveryPlan. Tampered source is rejected.
- R12-F2 re-proves the same source inside its atomic claim transaction. Marked recoveries compute RESUME_EXECUTION capacity fingerprint from the newly minted RenewableTaskLease and exact recovery claim ID, not a legacy capacity receipt.
- After activating the exact owner/generation, booking capacity and CONSUMING the claim in the same UoW, AgentRepository binds a new _uar_fresh_lease and SQL_ONLY _uar_runner_seed. A mint failure rolls back claim, budget, lease and checkpoint transitions.
- Source leases bound to a Chat grant epoch are held with RECOVERY_GRANT_REPROOF_REQUIRED until a canonical grant catalog/epoch authority can be revalidated; never silently inherit an unchecked grant.

## Evidence and hold gates

- Positive marked activation, R12-F1 provenance tampering, F2 mint-failure rollback and idempotent F2 replay have isolated SQLite test coverage.
- Existing legacy R12-F2 must continue to pass; receipt changes preserve the unmarked path.
- B5-F3 new Tool continuation projection, dual-process crash/restart, concurrent recoverers, grant-revocation ABA, PostgreSQL parity not yet accepted at this checkpoint.

B4 HOLD, ENFORCED OFF, RELEASE HOLD. No merge/push/deploy; original E:/assistant dirty tree unchanged.
