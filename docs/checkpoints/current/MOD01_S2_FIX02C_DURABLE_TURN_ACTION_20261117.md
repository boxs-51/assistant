# MOD-01 S2-FIX-02C-DURABLE-TURN — Design and PostgreSQL RED action checkpoint

**Date:** 2026-11-17 / Asia/Ho_Chi_Minh
**Checkpoint version:** 0.1
**Starting exact code/document HEAD:** 7fe1980632b9ebfe3fa6b94a9019005718e5135e
**Branch:** feature/mod01-s2-server-default-red-first
**Status:** DESIGN_COMPLETE_PROPOSED / PG_TESTS_AUTHORED_BUT_NOT_EXECUTED / MIGRATION_HOLD / ENFORCED_OFF
**Scope:** design and test-only artifacts; no runtime or Alembic changes, Main Host, push, merge or release.

## Task goal and source reconciliation

User requested the DURABLE-TURN design from 7fe19806, including schema, transaction, rollback and PostgreSQL RED-first tests. Pre-existing source checkpoints were inspected: MOD01_S2_FIX02C_RACE_REPLAY_REVOKE_RED_BENCH_20261117.md, MOD01_S2_FIX02B_ORDERED_ADMISSION_RED_GREEN_20261117.md and MOD01_S2_FIX03_FOREIGN_SESSION_TERMINAL_RED_GREEN_20261117.md.

Source tracing verified Gateway event -> Workflow admission one-shot -> SessionRuntime -> CanonicalMessageService -> SessionRepository.add_message / SQL UoW; Agent response SessionRuntime -> CanonicalMessageService.persist_message also appends duplicates. SQL Message uniqueness is (session_id, sequence), not turn_id; a turn can legitimately have multiple Messages.

The proposed solution is documented in MOD01_S2_FIX02C_DURABLE_TURN_ADR_20261117.md:
- chat_turn_receipts: single request claim per (session_id, turn_id), canonical request digest, trusted owner, policy fingerprint and state.
- chat_turn_outputs: one output per (session_id, turn_id, stable output_slot), canonical response digest and Message FK (retention tombstones do not re-create content).
- DML and typed 409 conflict behavior under the existing CanonicalMessageService UoW owner, with PostgreSQL unique constraint, row locks and transaction rollback. No UNIQUE(session_id, turn_id) directly on messages.
- Concurrent new Session creation must use a conflict-safe insert + owner lock, with an exact error retry contract; output insertion is serialized by locking its parent receipt.
- After-commit provider/tool replay and event publication requires a separately reviewed outbox/lease, not a false exactly-once claim from SQL receipt alone.
- CR-02 grant revocation during SQL commit remains a separate unresolved policy/transaction dependency; a durable receipt alone does not solve it.

## Artifacts introduced

1. docs/checkpoints/current/MOD01_S2_FIX02C_DURABLE_TURN_ADR_20261117.md — ADR v0.1 with illustrative PostgreSQL schema, alternatives, owner boundaries, rollback and migration plan. **No DDL executed.**
2. tools/s2_fix02c_pg_preflight.py — read-only DSN safety preflight; no secret logs or DB network contact.
3. se/tests/architecture/test_mod01_s2_fix02c_pg_guard.py — nine DSN/opt-in non-destructive tests.
4. se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py — seven explicitly invoked integration oracles; contains isolated empty-DB, dedicated-role, privilege, loopback, catalog-occupancy, exclusive-lock and FK-closed-table checks.
5. This action checkpoint.

The PostgreSQL suite uses a non-test_ filename so default pytest/CI cannot accidentally create or drop test-only tables. It is **not** an assertion that PostgreSQL is ready or that the proposed contract is implemented.

## Recorded test evidence

**No isolated PostgreSQL backend is configured.** Windows venv check: asyncpg installed; dedicated S2 test DSN missing, test enable/require flags unset. Preflight strict returned **HOLD**, with database_contacted=false, ddl_executed=false, pg_tests_executed=false. Never print credentials or actual environment values.

- 9/9 isolated DSN/PG guard unit tests PASS.
- 7/7 opt-in PostgreSQL integration cases SKIPPED (zero database connections / zero DDL).
- Python compileall on preflight, guards, PG oracle PASS.
- Existing 199 selected S2-FIX-01/02A/02B/02C/03, Gateway, Session and Message/Asset regressions plus 9 new guards: **208 PASSED, 0 FAILED, 1 existing Starlette HTTP_422 warning, 14.11 s**.
- Prior committed 02C SQLite/real EventBus RED oracles remain six **expected FAIL** on unmodified production source. They are not a PostgreSQL witness. The regression suite above deliberately excludes the RED oracle file.
- No `se/src` or Client diff. No PostgreSQL engine, service, credentials, database, migration or external provider was created or modified.

## Mandatory PostgreSQL RED admission and runbook

1. Owner/operator must supply a **separate empty PostgreSQL S2 test database**, a dedicated nonprivileged role with ownership, loopback socket and port 55000–55999; do not use Main, default postgres, R14 PG01 or a shared DB. Grant exact test-only access.
2. Set S2_FIX02C_PG_TEST_ENABLED=1, S2_FIX02C_PG_REQUIRE_BACKEND=1 and S2_FIX02C_PG_TEST_DSN securely (do not write DSN to repo/checkpoint). Run `.\venv\Scripts\python.exe -B -m tools.s2_fix02c_pg_preflight --strict`. Status READY_FOR_DB_ATTESTATION is NOT PG acceptance; live fixture must next attest actual DB/user/owner/privileges/empty catalog and exclusive advisory lock.
3. Run `.\venv\Scripts\python.exe -B -m pytest -q se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py --tb=short`. With approved backend, expected RED against current schema includes missing receipt/output tables, request replay, parallel SQL replay, response replay and changed-input conflict; rollback/foreign-owner controls are expected to pass. No live result has been obtained yet.
4. Review emitted receipts and empty-state cleanup; never leave modified test DB objects on failure. The fixture creates only users/organizations/projects/sessions/messages and the two explicitly reviewed optional receipt tables when the models exist. If a test fails or cleanup is uncertain, mark HOLD and investigate directly; do not delete user data.
5. Only after separate Owner approval: implement additive Alembic migration against the THEN-CURRENT head, canonical request/output hashing and repository transaction flow RED-first. Test migration upgrade/downgrade separately, verify rollback/crash barriers on real PostgreSQL. Do not enable ENFORCED or merge without evidence.
6. CR-02 revoke/commit linearization semantics require explicit Owner decision; the blocked-writer RED case remains open pending this choice.

## Version and risk/status ledger

| Gate | Status | Evidence or blocker |
|---|---|---|
| Source ownership traced and ADR v0.1 | DESIGN_PROPOSED | Git source/head and inspection |
| Immutable request/output receipt schema | DESIGN_PROPOSED | illustrative SQL in ADR, not migrated |
| Safe PostgreSQL DSN and no-secret guard | PASS | 9 unit tests |
| PostgreSQL live isolation attestation | HOLD | no S2 DB/role/DSN opt-in |
| PostgreSQL concurrent duplicate/rollback tests | NOT_EXECUTED | 7 SKIP, no PG contact |
| Existing 02C duplicate/revocation RED | HOLD | 6 known RED cases on SQLite/fake UoW |
| Existing base regressions | PASS | 208/208 including PG guards |
| Migration, SQL transaction/rollback implemented | NOT_STARTED | needs Owner approval |
| CR-02 grant revoke-vs-commit | HOLD | canonical grant epoch/linearization undecided |
| Production switch, Main Host, push/merge | NOT_TOUCHED | explicitly out of scope |

**Final disposition for this design-only slice:** ADR and gated RED test suite delivered, runtime unchanged. PostgreSQL acceptance and production readiness remain HOLD, not GREEN. Preserve pre-existing dirty CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md without touching, staging or resetting either.


## Post-commit exact-SHA test receipt (design artifacts)

- **Design/test source SHA checked:** `821d74e396ee9a8d33139f4e81ab64bf8412aaed` (five scoped artifacts only).
- **Selected regression replay at exact SHA:** 208 PASSED, 0 FAILED, 0 SKIPPED, 1 pre-existing Starlette HTTP_422 deprecation warning; 66.18 seconds wall reported by pytest. This is regression latency, NOT an admission benchmark or SLO.
- **PostgreSQL opt-in suite replay at exact SHA:** 7 SKIPPED in 7.54 seconds, no database connected. This is **HOLD**, not PostgreSQL PASS/RED execution evidence.
- **Guard unit tests:** 9 PASSED (included in 208); preflight strict status HOLD with missing dedicated loopback DB/role and explicit test flags. No actual PostgreSQL or Alembic DDL run.
- **Git safety readback:** HEAD `821d74e3` at verification; only pre-existing two R14 dirty files remain, and no uncommitted `se/src` or Client changes.
- This checkpoint receipt was added after the exact-SHA tests; its docs-only commit does not modify the verified runtime/tests.
