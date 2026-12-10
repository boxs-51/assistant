# B5/H1-A startup marked-Task recovery (2026-12-10)

Parent: 9e3c1e3ba1813a38f85d0a7bd7fc91999f3e6307.
Integration worktree: E:/assistant-sync-20261210, branch integration/personal-20261210.

## Discovery/authority decision

Before this slice, Gateway main.py already starts exactly one H1ARecoveryControlPlane plus StaleLeaseScanCoordinator at lifespan startup and it periodically scans expired RUNNING leases. H1-A terminalized ALL renewable Tasks as FAILED, preventing the already-tested B5 R12-E marked Task takeover from startup. Creating another startup scheduler would duplicate ownership.

This slice reuses the existing bounded scanner and H1-A control plane. A previously-resumed marked Task with lease generation > 1 is first offered to existing TaskBudgetService.recover_task_scoped_execution, with exact stale lease owner/generation/expiry/revision. Canonical R12-E independently validates the consumed ResumeClaim, full marked Task lineage, current TaskBudget incarnation, checkpoint and RELEASE_EXECUTION reservation before publishing WAITING(RECOVERY). H1-A does not issue a runner, dispatch a Tool, or write R6 terminal/result.

Fresh taskless execution and initial Task admission (generation 1) retain historical terminal safety, since they lack renewed ResumeClaim authority. Known terminal-safe-point corruption retains existing fail-closed H1-A behavior. Transient conflicts are deferred; lost D1 observation returns NOOP. Scanner stays bounded; quiesce unchanged.

## RED-first and regression

Initial RED from B5 marked Task startup: H1-A terminalized instead of creating R12-E checkpoint.
Initial broad fix failed the H1-A baseline for initial renewable admission. Narrowed to renewed marked runners, protected by R12-E SQL proof.

Evidence:
- .test-runtime/b5-h1a-startup-boundary.xml: 3/3 PASS — B5 renewed marked runner, initial renewable root, fresh taskless chat.
- .test-runtime/b5-h1a-concurrent-rollback.xml: 2/2 PASS — two-recoverer winner and failed-CAS rollback; zero failures/errors/skips.

## Follow-on gate

This slice automates only R12-E Task takeover during the existing H1-A sweep. Orphan R6 attempt admission and Desktop terminal reconciliation in WAITING(RECOVERY) are still explicit B5 APIs. A bounded WAITING recovery scan plus client-ready event coordination is required before claiming completely unattended end-to-end recovery. No auto physical Tool dispatch was added.
PG01 parity, grant-revoke epoch ABA, full B3/B4 and release remain HOLD. ENFORCED OFF. No merge, push or deploy.
