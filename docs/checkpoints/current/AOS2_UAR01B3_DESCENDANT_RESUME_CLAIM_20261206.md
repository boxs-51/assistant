# UAR-01B3 — Lineage-aware ResumeClaim
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: 2bc3d59f2f95cf7d5d2315ce0244ca949a7088c1
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [descendant WAITING](AOS2_UAR01B3_DESCENDANT_WAITING_20261206.md).

## Scope
- Reuse R7 ResumeClaim transaction and capacity stage for descendant lineage. Preserve previous lease identity except owner and exact next generation, original activation kind, source/parent/checkpoint/admission and TaskBudget incarnation. Root shape unchanged.
- Revalidate released source, branch head, claim, checkpoint and reservations; increment active_executions and delegated active_parallel_agents once, no new execution or branch charge. Execution CAS, claim CAS, activity reconciliation and active lease validation stay in one transaction. Consumed claim replay returns no lease. Retry identity replay recognizes released WAITING.
- No runtime handoff, projection writer expansion or Main route activation.

## Evidence
- RED eb646a00b05f0691f6eddadcbb9c98a0: 3 FAIL in 73.96s, exit 1 (root-only resume gate).
- GREEN 6c692325466094f4e51c9567a22f4eba: 3 PASS in 38.46s, exit 0; Retry, delegated Fork, Aggregate, lineage equality, generation 2, stale generation denial, replay and release.
- Controls/regression 7bb74a7cedacba210b9d078264073706: 6 PASS in 57.18s, exit 0; delegated claim CAS rollback after execution CAS, single winner, second resume generation 3, stale authority denial and final release, 4 root regression tests. 5 new + 4 regression PASS. Previous WAITING: 5 new + 8 regression PASS.
- SQLite isolated SQL only. git diff --check PASS.

## Open gates
- Resume primitive validates incarnation-bound RESUME_EXECUTION receipt existence but does not independently rehash full payload at CAS. Add receipt tampering RED and exact binding in raw writer authority slice.
- WAIT TTL expiry, delegated Retry/Aggregate, nondelegated Fork resume, real pending invocation continuation, Retry identity replay after WAITING/resume not separately tested here. PostgreSQL, full legacy regression, physical runtime and owned handoff remain open.
- Next: Task projection/writer fencing and exact receipt binding, then owned runtime handoff, B4/B5. ENFORCED OFF; no push, merge, deploy, live migration or external provider.
