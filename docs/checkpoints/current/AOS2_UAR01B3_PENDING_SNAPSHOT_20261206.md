# UAR-01B3 — Pending checkpoint snapshot fencing
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: cf0c5b8bbc4a2811cb63bf394721dbfbfc98ae78
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [raw R6](AOS2_UAR01B3_RAW_R6_OUTCOME_20261206.md).

## Scope
- Marked Task checkpoints must be REF_BACKED, materializable, exact next revision and current parent; track staging within the SQL transaction. Pending inserts and WAITING CAS require same-transaction staging. Historical or precommitted orphan checkpoint cannot be appended or selected by finish.
- Share existing frozen R6 snapshot shape between stage and raw repository. Lock invocation identity, refresh R6 row, require one matching ToolCall and compare full frozen snapshot (revision, remote outcome, version, fingerprint, idempotency and origin bindings). Recheck lease before writes; rollback belongs to existing caller UoW.
- Keep legacy batch path; deny legacy transcript binding for marked Task. No schema change or runtime activation.

## Evidence
- RED c220a586b8931a85f11d7133e6855f0e: 5 FAIL in 203.78s, exit 1; 3 pending cases (foreign invocation, wrong revision, historical append), 2 released receipt cases held for next slice.
- GREEN/regression 5aba45306cc3497a17c8435201e2e590: 6 PASS in 159.45s, exit 0, output complete. 3 behavioral RED to GREEN; tests use real REF_BACKED staging proof for the first two controls so denial is at snapshot gate; 1 positive pending stage/replay + orphan denial; 2 root/delegated WAITING regressions.
- SQLite isolated SQL; git diff --check PASS.

## Open gates
- No complete immutable digest for historical frozen snapshot content under out-of-band database corruption; legacy backfill and full PostgreSQL lock-order regression not independently tested. Raw orphan insert can exist, but cannot be used by later pending writer or WAITING CAS. No physical dispatch or runtime handoff.
- Next: latest released resume receipt reproof, then remaining runtime handoff/B4/B5. No push, merge, deploy, live migration, external Provider or ENFORCED change.
