# B5 PostgreSQL parity — prepared only (2026-12-10)

**Base:** ba551121bb2f0376b44f3c0fc89a3736bde41363 on integration/personal-20261210.
**Safety:** B4 HOLD, ENFORCED OFF, RELEASE HOLD; no merge, push or deploy.

## Test-only slice
- Added se/tests/integration/test_b5_marked_postgres_parity.py.
- Reuses the canonical R14-PG01 isolated PostgreSQL fixture (_postgres_store) and eight existing B5 behavioral assertions: R12-E takeover/replay/rollback/ABA/duplicate, F1 planning, F2 renewal, F3 committed-result reuse.
- Only explicit opt-in R14_PG01_TEST_ENABLED=1 and a dedicated valid loopback R14_PG01_TEST_DSN can run these PostgreSQL cases. PG01 checks isolated empty DB, role privilege and exclusive advisory lock before any DDL; no SQLite fallback.
- Read-only PostgreSQL readiness checked using tools/r14_pg01_preflight.py: HOLD. asyncpg present; dedicated PG DSN, opt-in flags and local PostgreSQL server binaries absent. No DB contact or DDL during this check.
- Fresh pytest JUnit: .test-runtime/b5-pg-preflight-gated.xml; 13 collected, **5 environment-guard PASS, 8 PostgreSQL SKIP**, zero failures/errors. These 8 are **NOT_RUN for PostgreSQL parity**, NOT 8 PASS.
- Source under se/src and cl/src unchanged; original dirty main E:/assistant worktree preserved.

## Dependency to resume
Provide a dedicated, EMPTY local PostgreSQL database and restricted owner role satisfying PG01 fixture policy; set opt-in test environment explicitly. Run the eight parity cases in bounded serial batches, evaluate any real behavioral RED, then commit minimal fixes and checkpoint. Never use production/shared DB or relax isolation for test convenience.
