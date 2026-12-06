# UAR-01B3 — Exact publication payload proof
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 196f0f2b.
## Contract
Bind the existing single-use SQL transaction proof to operation and exact normalized writer payload, including typed top-level SQL timestamps. Compute fingerprint before awaited grant check and verify at repository writer. Checkpoint uses merged context_state; terminal guard runs after WAITING staging so the final payload is covered. No new ledger or schema.
## Evidence
- Behavioral RED 527435bef7de80bb43058c9c5bceb3a2: 2 FAIL, 45.11s; changed response/result accepted after grant authorization.
- GREEN 49081b3083970f42e96fea6789e91b3d: 2 PASS, 46.38s, exit 0.
- Proof controls 93377d6c0e0d4c2ad6fc14d3f8c12181: 3 PASS, 62.65s, exit 0.
- Root runtime 04eb1a7d393e46b6b177a2dc69f15682: 5 PASS, 105.09s, exit 0.
- Catalog grant fd742f9dba0a892e9a3fe2c12cb19be3: 4 PASS, 93.50s, exit 0.
## Remaining
14 distinct cases verified on this source, 181 expected (179 prior cases + 2 new; collection rerun pending). Unclaimed runtime-capable admission, raw SQL-only classification, post-commit revocation/transport publication and remaining regression open. No activation, external provider, live migration, push/merge/deploy.
