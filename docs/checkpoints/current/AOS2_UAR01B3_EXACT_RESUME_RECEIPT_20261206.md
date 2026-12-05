# UAR-01B3 — Exact Resume Receipt fingerprint binding
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: bc39bd9f
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [lineage ResumeClaim](AOS2_UAR01B3_DESCENDANT_RESUME_CLAIM_20261206.md).

## Scope
- Move the existing reservation SHA-256 canonical serializer unchanged to the domain TaskBudget schema; keep original runtime private alias for existing consumers. Share the exact renewable resume fingerprint across capacity staging and repository CAS.
- Fingerprint binds execution id, source revision, delegated flag, complete lease marker (lineage, generation, incarnation) and claim id. Preserve on-disk legacy fingerprint shape. Recheck at CAS before execution or claim mutation.
- Active resumed leases require exactly one matching CONSUMED claim at the consumed execution revision, checkpoint, principal and client/connection binding; recompute receipt. Corrupted receipt fails closed for active check, renew and finish.
- No database migration or runtime dispatch.

## Evidence
- RED 8e9bf83fa6c86cb7ea29c357090ed94d: 2 FAIL, 30.81s, exit 1; corrupted staged receipt accepted and corrupted committed receipt still active.
- GREEN/regression f20991ba5c1fe3759a536230daf494c0: 11 PASS in 193.34s, exit 0, output complete (2 new + 9 regression). Tests use isolated SQLite, actual delegated Fork and Retry admission, fail injection at receipt insert. One intermediate rerun 6bc582283378598f171187a1ab0bb38e canceled before result, excluded.
- Command: venv/Scripts/python.exe -B -m pytest -vv -p no:cacheprovider se/tests/integration/test_uar01b3_resume_receipt_binding.py se/tests/integration/test_uar01b3_descendant_resume_claim.py se/tests/integration/test_uar01b3_descendant_resume_controls.py se/tests/integration/test_uar01b3_renewable_resume_claim.py --tb=short.

## Remaining
- Released historical resume receipt reproof, missing/duplicate consumed claim corruption matrix, PostgreSQL parity, full legacy regression and physical runtime remain unverified. Scope here is CAS and active authority only.
- Next: execution-bound Task projection fence and raw writer gate. Keep lifecycle CAS separate; no bypass of TaskBudget finish. Owned runtime handoff, B4/B5 remain HOLD.
- No push, merge, deploy, live migration, external provider or ENFORCED change.
