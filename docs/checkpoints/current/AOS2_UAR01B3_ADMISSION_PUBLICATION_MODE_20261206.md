# UAR-01B3 — Durable admission publication mode
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: b44150f2 (source 62ffe0a6).
## Contract
Generation-bound seed receipt fingerprints explicit RUNTIME versus SQL_ONLY publication mode. Prepared-principal admissions are RUNTIME and must consume a normal claim before publication. Principal-free internal root/resume contracts are SQL_ONLY and cannot consume a runner claim. Default descendant activation is RUNTIME; explicit sql_only_publication opt-in requires the existing SQLite fixture-enabled store and no active-owner admission. Unknown/missing mode denies unclaimed publication. Runtime WAITING retains its historical seed (not active claim), preventing principal-free resume downgrade; terminal and SQL-only releases retire seed. No new schema.
## Evidence
- Behavioral RED a5f26b40036f76372da375ae7e6338bd: 4 FAIL, 52.61s; preclaim Retry/Fork/Aggregate/Resume accepted transcript writes.
- GREEN 39589871bdaf1773a0d982787f1621ac: 4 PASS, 98.86s, exit 0.
- Explicit SQL-only and runtime WAITING downgrade controls d254c4570f390bc6f2b7d5f0d74d196b: 2 PASS, 63.98s, exit 0.
- Descendant WAITING initial 4940bda1c4e3e474fb234b3130316e05: 4 FAIL, 92.77s; stale assertion expected released seed to remain. Test now checks exact ordinary-state preservation and SQL-only seed retirement, no production change.
- Descendant WAITING 1ce64c63f6ac524346df450a2646ea99: 4 PASS, 166.67s, exit 0.
- Immutable seed c260ee2444f28bfb13a864399cc96322: 5 PASS, 189.57s, exit 0; direct preclaim write denied, trusted SQL corruption still rejected at claim.
## Remaining
15 scoped PASS on this source. Freeze source for B3 regression; no full-suite claim. Trusted internal principal-free root/resume APIs are not a sandbox; historical WAITING rows with retired/missing mode cannot establish prior runtime mode. No migration or repair of historical rows. Post-commit transport/revocation, PostgreSQL and B5 remain open. No Main/Gateway activation, external provider, push/merge/deploy.
