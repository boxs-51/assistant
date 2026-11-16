# AE-R14-PG-01 — PostgreSQL Task/ResumeClaim RED-first candidate

**Date / timezone:** 2026-11-16 / Asia/Ho_Chi_Minh (date only)
**Branch:** audit/r14-pg01-red-first
**Source baseline:** 426e3627aaa98d070ecb2cd7e255538a92b682fe
**Status (updated 2026-11-17):** REAL_POSTGRESQL_SCOPED_PASS / COMPOSED_RESTART_HOLD / RUNTIME_UNCHANGED
**Authorization:** User-approved R14-PG-01 test development on candidate. Main merge, deployment, release and any production database access are outside the granted scope.

## 1. Root-cause trace and reuse

The gateway events_router invokes DurableAgentStore.get_or_create_resume_claim. Its locator UoW determines Task lineage; an authoritative writer UoW locks the Task and checks durable claim state. MultiAgentCoordinator uses terminalize_legacy_task_and_reject_resume_claims for production DurableAgentStore. That method CAS-terminalizes Task and CAS-rejects CREATED claims within one UoW. AgentRepository uses with_for_update on row locks, whose SQL semantics differ between PostgreSQL and SQLite. ADOPT is owned by TaskBudgetService.

The new test file, se/tests/integration/test_r14_pg01_postgres_races.py, reuses R7, R8, R9-H fixtures and existing production repositories/services without adding a duplicate persistence implementation or production fault hook.

## 2. Strict isolated-backend gate

- The inspected Windows Host has no PostgreSQL service/CLI, Docker/Podman, Python asyncpg driver or explicitly configured test DSN.
- Test opt-in requires R14_PG01_TEST_ENABLED=1 plus R14_PG01_TEST_DSN for the PostgreSQL asyncpg dialect.
- Only localhost, 127.0.0.1 and ::1 are permitted; database name must start with r14_pg01_ and have a nontrivial suffix; URL query parameters are refused.
- Before creating test tables, the test checks that the public schema contains zero existing tables. It drops test-created metadata at cleanup. Never provide a production/shared DB, even if its name passes the guard.
- No credentials were exposed in audit logs. Missing PostgreSQL yields an explicit test skip, not a SQLite substitute.

## 3. RED-first and local evidence

| Gate | Evidence | Result | Limits |
|---|---|---|---|
| Test safety RED | First guard test invoked missing URL validator | FAIL: NameError | Harness RED only; not a runtime defect |
| Test safety GREEN | Implemented URL admission and dialect assertions | 10 PASS | Local static/backend safety checks |
| PostgreSQL oracles | Same test module | 5 SKIP / NOT_RUN | No isolated backend or asyncpg |
| SQLite R9-H comparison | Existing CREATE-vs-terminal and adopt_scans_first selectors | 2 PASS in 24.13s | Real SQLite, not PostgreSQL |
| SQL dialect evidence | Compiled with_for_update | SQLite emits no FOR UPDATE; PostgreSQL emits FOR UPDATE | Compilation is not a PostgreSQL transaction execution |
| Production code modifications | se/src, cl, tools | NONE | No bug proven |

Run command for new tests (project venv): python -B -m pytest -q -p no:cacheprovider se/tests/integration/test_r14_pg01_postgres_races.py.
Result: 10 passed, 5 skipped in 1.41s (exit 0, skip reason: no explicit isolated PG).
SQLite comparison: 2 passed in 24.13s (exit 0).

## 4. PostgreSQL gate matrix

| Scenario | State | Required proof |
|---|---|---|
| CREATED replay and late claim after terminal | NOT_RUN | REJECTED, no actionable CREATED |
| Concurrent CREATE vs terminal | NOT_RUN | Task terminal and claim absent/rejected |
| Forced claim CAS conflict rollback | NOT_RUN | Task remains WAITING and claim CREATED if whole transaction rolls back |
| CONSUME after terminal | NOT_RUN | TASK_RESOLVED rejection, no resurrection |
| ADOPT vs CREATE | NOT_RUN | One terminal winner; no orphan CREATED |
| Real multiworker SQL lock/restart + HITL/K1/K2 | NOT_RUN | Separate composed test evidence |
| Full CI, independent R14 exit | NOT_RUN | Exact SHA/job receipts and reviewer |

**Decision:** Real PostgreSQL parity is HOLD. No runtime fix is justified yet. Next action: provide a dedicated empty local PostgreSQL test DB and asyncpg in an explicitly authorized test environment; rerun all five tests, then diagnose RED at repository/UoW/caller level before changing production source. Do not merge candidate to main while these gates are HOLD.

## 5. Related artifacts

- [Repository priority audit](REPO_AUDIT_PRIORITIES_6A542F45.md)
- [R14 current reconciliation](AE_R14_HEAD_RECONCILIATION_858004FA.md)
- [Root work ledger](../../../CHECK_POINT_ACTION.md)

## 6. Postcommit readback (test-only candidate)

- Candidate commit: 46ebe86fcca32987185d60c4d9745c67b7d4cd44.
- Candidate vs main diff: new PG01 integration test and checkpoint; root ledger update, plus the earlier audit report from parent audit branch. Main remains 6a542f45138df0ecf3fe74f6619d7ed4c8b23955.
- Git working tree: CLEAN after commit.
- Re-run test: 10 passed, 5 skipped in 1.38s; all five SKIP specify isolated PG not enabled.
- Documentation link validation: 417 paths checked, zero broken.
- Full checkpoint verifier: INTENTIONALLY RED / HOLD, because runtime_or_test_drift_since_inventory detects the new test file relative to historical source 858004fa. Historical phase records remain pinned rather than being silently promoted to this commit. A fresh exact-HEAD phase review is needed for certification.
- No Main merge, no push, no production code modifications and no real PostgreSQL parity claim.

**Final candidate disposition:** TEST_SCAFFOLD_COMMITTED / PG_REAL_E2E_NOT_RUN / SNAPSHOT_REVALIDATION_HOLD.

## 7. Independent test-harness audit — 2026-11-16

Audit baseline: audit/r14-pg01-red-first @ 28b093920471c66853aeaa30ec90d013407c35b0. No PostgreSQL backend was available; this is test-only hardening.

| ID | Finding | RED evidence | Mitigation |
|---|---|---|---|
| PG01-TA1 (P1) | Shared Base.metadata could silently enlarge create_all/drop_all beyond the R14 fixture | New metadata-scope test failed because _pg01_tables was missing | Fixed allowlist of 24 tables, scope on both create/drop, FK closure validation |
| PG01-TA2 (P1) | asyncio.gather alone does not enforce a real race interleaving | Source-level falsification | adopt_scan_first uses a real repository scan barrier and observes CREATE's Task-lock attempt before releasing ADOPT |
| PG01-TA3 (P1) | No backend previously gave SKIP, potentially misleading required CI | New negative test failed: Skipped rather than Failed | R14_PG01_REQUIRE_BACKEND=1 fails if opt-in missing |
| PG01-TA4 (P1) | Checking pg_tables alone misses existing views, sequences, functions, types or custom schemas | Source-level review | Reject preexisting user objects/extensions, nonloopback server, superuser role and mismatched database identity before any DDL |

PostgreSQL DDL syntax: **24/24** whitelisted CREATE TABLE statements compiled. This is not live database execution.

**Revalidated locally:** 12 PASS / 6 SKIP (explicit no PostgreSQL backend). The six gated cases include two ADOPT orderings. No production source modified, no PostgreSQL parity certified.

**Next gate:** Explicit dedicated empty LOCAL PostgreSQL database, non-superuser role and asyncpg, then run R14_PG01_REQUIRE_BACKEND=1 plus R14_PG01_TEST_ENABLED=1, capture complete transaction and lock receipts, verify zero skips, then audit before any production fix. R14 final exit remains HOLD.


## 8. Local PostgreSQL readiness, exclusive fixture and bounded-host gate

**Preparation base:** e1b56223f19f443f751b255484267eccb24c88f3. This extension does not modify production runtime, Main, system packages or a real database.

- Fresh Host inventory: PostgreSQL pg_ctl/initdb/psql, service, Docker/Podman, asyncpg and opted-in test DSN are unavailable. No usable WSL distribution was identified. Winget is available but no package or driver installation was authorized or performed.
- New read-only tool: [r14_pg01_preflight.py](../../../tools/r14_pg01_preflight.py). It reports only gate booleans and names; it does NOT print DSN/passwords, connect or execute DDL. Report-only returned HOLD (exit 0); --strict returned HOLD (exit 2), by design.
- Added test-runner isolation: PostgreSQL DSN must use a dedicated explicit loopback TCP port 55000–55999; default/unspecified port rejected. A session-level PG advisory lock excludes concurrent runners using the same named DB throughout the test and cleanup, without changing production code.
- Added database role gate: current role must own the exact dedicated test DB and have no superuser, createdb, createrole, replication or bypassrls privileges. These SQL authority checks have not been exercised against a live server.
- Continued bounded table scope (24 models), empty DB inspection and deterministic ADOPT scan-first barrier.
- New offline negative tests RED first for unsafe default port and missing advisory-key implementation; GREEN after repairs. Additional role/lock lifecycle and preflight tests passed.
- Local test receipt: project-venv pytest on the PG01 integration plus preflight architecture modules = **28 passed, 6 skipped** (PostgreSQL cases NOT_RUN). No PostgreSQL PASS claimed.
- [Windows isolated PostgreSQL runbook](AE_R14_PG01_LOCAL_POSTGRES_RUNBOOK.md) lists the authority, isolated cluster/role/secret requirements, exact selectors, evidence and rollback.

**Status:** LOCAL_PREFLIGHT_PASS / REAL_POSTGRESQL_NOT_AVAILABLE / SIX_E2E_HOLD. A newly installed service, package modification, secret injection, database creation or real PG run requires explicitly authorized scope and a verified temporary local backend. Main and R14 production exit remain HOLD.

## 9. Real PostgreSQL execution — 2026-11-17

The previous six NOT_RUN items in sections 3-8 are **historical**. After the user's explicit direction to test directly in this development repo, PostgreSQL 18.7 was staged under ignored .test-runtime and asyncpg 0.31.0 installed only in E:\assistant\venv. No Windows service or Main change.

- Real-backend RED: four foreign-key errors from an unordered inherited SQLite seed fixture, plus one local skip expectation under REQUIRED_BACKEND. Fixed only test setup with parent-first flush and scoped environment monkeypatch.
- Green: first real PG run 30/30 PASS, 0 SKIP; independent fresh PG cluster rerun 30/30 PASS, 0 SKIP; three impacted SQLite R9-H selectors PASS.
- Cleanup: 90-second stop threshold, independent pg_ctl status confirms stopped, port free, test database folder and original ZIP removed. Portable binaries kept ignored for future development.
- **Current PG01 gate:** PASS_SCOPED_REAL_PG; no runtime source fix. Full SQL restart + HITL + K1/K2 composition still NOT_RUN, separate R14 exit HOLD.
- [Detailed redacted evidence and exact versions](AE_R14_PG01_REAL_PG_20261117.md).
