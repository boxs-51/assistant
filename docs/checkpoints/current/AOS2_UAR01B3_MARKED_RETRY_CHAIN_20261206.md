# UAR-01B3 — Renewable Fork retry seed and identity replay
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: 2fc109e5f5f44d6781adf09d3e40716e9d86ef0b
Inputs: [marked-source admission](AOS2_UAR01B3_MARKED_SOURCE_20261206.md), [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md).

## Scope
- Marker-only renewable Fork terminal source previously bypassed the legacy non-mapping context fallback and lacked limits. Recover only this exact shape from immutable ForkAdmission runtime seed, check its fingerprint; merge original marker for full Retry planning/revalidation proof. Existing unmarked fallback retained. Shared resolver reused during bootstrap/readback, no generic marker stripping.
- Retry replay after activation validates the child's own marker, receipt, lineage, incarnation and lifecycle. Compare derived seed excluding validated new marker; replay identity only, never renew or return runner authority. Released child rechecks release provenance. Running replay does not require a live unexpired lease, since it grants no execution authority. Explicit expiry case remains untested.
- Reuse single marker identity check for active and released Task lease. Active fencing retains owner, generation, RUNNING and expiry checks. No changes to runtime handoff or external routes.

## Evidence
- RED job 248d91f361993ca3232a59a34adc2f5a: 2 FAIL in 44.42s, exit 1; active Retry replay RETRY_ADMISSION_CORRUPT; marked Fork retry plan no durable limits. Source of first slice committed as base; only second-slice test untracked.
- Initial GREEN job 4c1538df40c1a1c21a3ca96b768740be: 2 PASS in 33.80s, exit 0.
- Added terminal replay/no expiry or budget mutation and corrupted Fork seed fingerprint rejection controls within the same two tests; final regression 38abd8ba029f5b15bb0a630a551fc968: 12 PASS in 125.93s, exit 0, output complete (2 chain tests with added controls, 5 marked-source tests, 1 root lease scope and 4 R9 contracts). Command: venv/Scripts/python.exe -B -m pytest -vv -p no:cacheprovider se/tests/integration/test_uar01b3_marked_retry_chain.py se/tests/integration/test_uar01b3_marked_source.py se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_renewable_lease_scope_and_no_raw_finish se/tests/architecture/test_r9_a_retry_contracts.py --tb=short. 2 new + 10 regression PASS. AST 4/4 and git diff check PASS.

## Next dependency slice (RED-first)
1. Before enabling descendant WAITING, exercise delegated and nondelegated Retry/Fork/Aggregate with valid staged normalized checkpoints, release replay and rollback. Prove active_executions and active_parallel_agents each return exactly once.
2. Extend ResumeClaim generation and immutable descendant lineage without weakening the root-only guard until tests exist. Bind continuation reservation to the original activation kind and incarnation; old owner/generation denied, concurrent claim one winner, replay identity only.
3. Reuse existing TaskBudgetService, repository CAS and checkpoint fixtures; add real SQL rollback/expiry/race controls. Keep Gateway/runtime activation HOLD until owned handoff and writer fences are proven.

## Remaining
- Full legacy/physical route/restart/PostgreSQL and expiry replay verification; marked-source Aggregate from marker-only Fork and historical receipt compatibility not independently exercised in this slice.
- Descendant WAITING/ResumeClaim, Task projection/raw writer parity, owned runtime handoff, B4 dispatch fencing and B5 stale recovery. UAR-01B3 remains PARTIAL; no Main activation or ENFORCED change.
- No push, merge, deploy, live migration or external provider.
