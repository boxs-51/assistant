# UAR-01B3 — Marked-source admission provenance
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: dda81f83179f98f0f640c1556d76a05cea8b3ad5
Owner direction: implement marked-source Retry/Fork/Aggregate RED-first, regression, local commits.
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [lineage baseline](AOS2_UAR01B3_LINEAGE_ACTIVATION_20261206.md).

## Scope
- Actual renewable root FAILED -> RETRY and WAITING -> FORK; renewable aggregate COMPLETED -> subsequent AGGREGATE. Existing R8/R9 planners and CAS reused.
- Require released durable Task lease marker identity, lineage, owner/expiry cleared, Task/Branch/budget incarnation, NEW_EXECUTION/BRANCH/RELEASE_EXECUTION receipts and descendant admission receipt. Source need not still be branch head.
- Retry consumes full source-context plan fingerprint; derives new seed only after revalidation, removes only old marker. Bootstrap/activation re-prove derived seed. Aggregate snapshots bind full marked-source context fingerprint; prepare/activate revalidate. Fork existing explicit runtime seed retained and released-source check added.
- Generic request marker rejection unchanged. No schema changes. Old unmarked receipts unaffected; older marked aggregate source receipts lacking the new proof fail closed at preparation, migration/reconciliation not tested. No runtime enablement.

## Evidence
- RED cb12250a862de556510e6d00b7aed7c5: 2 FAIL (Retry/Aggregate copied marker rejected by normalizer), 1 Fork PASS, 63.02s, exit 1.
- GREEN 76ce804eba546c341b8de62d7185656a: 3 PASS, 44.07s, exit 0; source unchanged, fresh child unowned until own CAS, old owner cannot renew, exact admission replay and neutral activation.
- Negative f54001f361c130807770d043978a6096: 2 PASS, 32.29s, exit 0; missing release and changed marker after planning deny admission with budget unchanged.
- Regression bc731e44c9d9eb4592a692b2c07dd90b: 9 PASS, 103.40s, exit 0 (4 lineage + 5 root admission). R7/R8/R9 architecture contracts: 10 PASS in 10.12s, exit 0. 24 distinct scoped PASS including 5 marked-source cases. All completed jobs above output complete.
- Commands: venv/Scripts/python.exe -B -m pytest -vv -p no:cacheprovider se/tests/integration/test_uar01b3_marked_source.py --tb=short (negative rerun -k denied); regression test_uar01b3_lineage_activation.py and test_uar01b3_renewable_task_budget.py; architecture test_r8_c_fork_contracts.py, test_r9_a_retry_contracts.py, test_r7_f_resume_claim_contracts.py.

## Remaining
- Marker-only renewable Fork terminal retry seed fallback and Retry control-plane identity replay after activation are separate next RED-first slice; no runner authority in replay. Descendant WAITING/ResumeClaim, Task projection/writer fencing, owned runtime handoff, B4/B5, PostgreSQL, physical Provider/transport, full legacy regression and independent review remain HOLD.
- No push, merge, deploy, live migration, external provider or ENFORCED activation.
