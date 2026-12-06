# UAR-01B3 — Owned root Task runtime admission
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: c2e4b7dc.
## Contract
Development-only run_owned_root_task reserves Supervisor before atomic root admission. Reuses existing admission values, personal catalog checks, canonical active Owner/Session query and renewable lifecycle compensation. Root branch identity comes only from winning receipt. No unfenced ordinary Task execute when renewable runtime explicitly configured. Legacy configuration unchanged.
## Evidence
- Contract RED 3035d4146673c2a4d8a88b5d105124c4: 3 FAIL (missing owned root entrypoint), 34.02s.
- GREEN d8405115cf9bbad67840553230a18c07: 3 PASS, 45.47s, exit 0.
- Final scoped regression 5beea7a082ffadc62bd9594522dba402: 15 PASS, 275.61s, exit 0, complete (5 new + 5 root SQL + 5 pre-start regression). Real isolated SQLite, synthetic inference. Completion, post-commit cancellation, foreign Owner/unowned entry, rollback and duplicate winner isolation.
- Initial oversized test-write tool request rejected; subsequent scoped write succeeded. No production activation.
## Remaining
Exact seed binding (4 behavioral RED), direct preparation (3 behavioral RED), full B3 regression, PostgreSQL, actual transport and provider integration. No Main/Gateway wiring, push/merge/deploy, migration, external provider or ENFORCED activation.
