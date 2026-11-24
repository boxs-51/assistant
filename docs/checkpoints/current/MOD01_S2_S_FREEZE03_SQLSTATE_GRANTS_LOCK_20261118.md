# MOD01 S2 — S-FREEZE-03 SQLSTATE / SQL grants / trigger locks

Artifact: MOD01-S2-S-FREEZE-03-RED-GREEN-20261118 v1
Date: 2026-11-18, Asia/Ho_Chi_Minh
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Parent: MOD01_S2_S_FREEZE02_RECOVERY_OWNERSHIP_20261118.md
Authority: source/testing only. NO live PostgreSQL DDL/GRANT, ENFORCED flip, Main Host change, stage, commit, push or merge.
Verdict: SOURCE_SCOPED_PASS / SQL_ROLES_REVIEW_ONLY / PG_MULTIWORKER_HOLD / RELEASE_HOLD.

## Discovery and root cause

Read migrations 32b (PZ201–PZ203), 32d (PZ204), 32f recovery witness, SQL UoW, SessionRuntime, ChatGrantEpochAuthority and R12 Agent lease. Existing SessionRuntime collapsed distinct PG origin/role/lock errors into one 503; raw SQLAlchemy exc_info could log SQL parameters. Existing 32d role/permission triggers issued unordered multi-member UPDATEs; SECURITY INVOKER needs explicit SQL role column permissions. No SQL role names or isolated PostgreSQL Test authorization were supplied.

## Source slices

1. application/messages/sql_failure.py: one immutable PublicSqlFailure classifier walks actual SQLAlchemy DBAPIError.orig.sqlstate/pgcode and nested driver causes, not arbitrary exception strings. PZ201 -> 409 DURABLE_MIXED_WRITER_CONFLICT, PZ202 -> 409 DURABLE_ORIGIN_INVALID, PZ203 -> 409 DURABLE_ORIGIN_IMMUTABLE, PZ204 -> 409 GRANT_REASSIGNMENT_BLOCKED, 42501 -> 503 SQL_ROLE_PRIVILEGE_UNAVAILABLE, 40001/40P01/55P03/57014 -> 503 SQL_TRANSACTION_CONFLICT; unknown -> generic 503. No automatic Agent/Tool retry, SQL/params/DSN in payload.
2. runtimes/session/runtime.py: reuses classifier in durable request SQL handler. SQLSTATE-derived public event only after failed UoW unwinds/rolls back. Backward compatibility: unknown/unmigrated SQL errors KEEP the existing wire code DURABLE_TURN_STORAGE_UNAVAILABLE, not a new generic code. Assistant output SQL error is logged by safe code/type and cannot publish fabricated postcommit terminal.
3. infrastructure/storage/core/unit_of_work.py: always rollback on UoW exceptions, logging only sanitized error_type; no exc_info with raw DBAPIError SQL/params.
4. application/policy/chat_grant_epoch.py: reads only User.status (not all User secrets) when validating canonical Auth membership.
5. infrastructure/storage/sql_contracts/chat_permissions.py: source-only deterministic, strict, exact-template GRANT plan with two explicit dedicated role identifiers (Chat runtime + Auth mutation); invalid names, PUBLIC and appended GRANT ALL/DELETE rejected. Runtime Chat plan includes required reads/inserts, row-lock column UPDATE privileges, outbox acknowledgment and R12 lease read. Auth mutator plan uses membership join-table INSERT/DELETE and Member epoch UPDATE, not join-table UPDATE forbidden by PZ204. Separate read-only PostgreSQL ACL queries use has_table_privilege, has_column_privilege, pg_catalog.pg_roles superuser/bypassrls checks; missing/duplicate/false results fail closed. Neither grant plan nor probe executes automatically.
6. migrations/sql/versions/32g_s_freeze03_sql_grant_contract.py: PostgreSQL source-only child of 32f. Adds SECURITY INVOKER BEFORE UPDATE trigger ensuring members.auth_grant_epoch increments exactly once (prevents privilege holder rolling epoch backward). Creates SECURITY INVOKER helper functions that lock affected Member rows in canonical organization_id,user_id order FOR UPDATE, then replace the 32d Role/Permission trigger functions to reuse helpers. Existing 32b, 32d and 32f files remain unchanged; SQLite upgrade no-op, automatic PostgreSQL downgrade refuses. NO DDL performed.
7. Five previously authored Alembic head tests updated narrowly to 32g, with explicit child relationship back to 32f and unchanged earlier lineage contracts.

## RED-first proof

- Import RED on missing SQL classifier module (collection error, not a behavioral assertion).
- Behavioral RED: 10 target failures when known PZ/PG codes fell back to generic 503 or unsafe SQL role names were accepted. After implementation GREEN.
- SessionRuntime integration RED: 6 target failures: all SQLSTATE errors incorrectly returned generic durable storage code. After mapping GREEN.
- Grant manifest RED: extra DELETE privilege accepted. Fixed strict exact-template validation; role readback invalid/missing/duplicate/non-bool rows fail closed.
- Legacy compatibility RED: full legacy regression 55 PASS / 1 FAIL, unmigrated database expected DURABLE_TURN_STORAGE_UNAVAILABLE but received changed generic code. Fixed the wire fallback; subsequent full rerun 56 PASS.

## Scoped acceptance

- SQLSTATE / SQL grants / rollback contract: 24 PASS, exit 0, final focused suite.
- S2+CR02+S-FREEZE-01+02 post-audit regression: 63 PASS, 3 inherited Alembic config warnings, exit 0. Captured in .test-runtime/s_freeze03_20261118/source_regression.txt (before final two-role ACL extension).
- Alembic migration/offline SQLite: 14 PASS, 9 inherited Alembic warnings, exit 0; .test-runtime/s_freeze03_20261118/migration_offline.txt. No PostgreSQL contact.
- Durable Writer, SessionRuntime, lock-order, Gateway SSE legacy after compatibility fix: 56 PASS, exit 0 in 47.20s; .test-runtime/s_freeze03_20261118/legacy_regression_final.txt.
- All suites overlap; do NOT sum their counts as unique test coverage.

## Explicit risks and HOLD

P1 SQL role authority: actual dedicated PostgreSQL role names are unknown; source grants NOT applied. Real PostgreSQL must verify role inheritance, ownership, ACL, column UPDATE requirements for SELECT FOR UPDATE, least privilege, SECURITY INVOKER, absence of superuser/BYPASSRLS, and 32b/32d/32f/32g migration privilege/trigger availability.
P1 epoch monotonic guard: current runtime role with UPDATE(auth_grant_epoch) can still increment repeatedly (potential denial of service) even though 32g blocks epoch rollback. Requires independent SQL security review.
P1 concurrency: canonical ordering reduces unordered Member lock acquisition, but Auth DML may already hold Role/Permission tuple locks. Prove role-revoke vs Chat commit, two mutators, R12-F2/F3 lease locks, lock timeout/40P01/cancellation and rollback on live isolated PostgreSQL 2+ worker Test. Do not claim deadlock freedom yet.
P1 migration cutover: older workers MUST be drained before new ORM and SQL schema activation. No production DDL/GRANT/REVOKE or ENFORCED activation occurred in this slice.
P2 backlog: S-FREEZE-04 response parity, Idempotency-Key TTL, GC and tombstone contract remains OPEN.
Live E2E, PG multiworker, crash/restart, performance, direct SQL role verification, Main Host replacement are NOT_RUN/HOLD.

## Working tree

Initial 55 dirty paths SHA-256 pinned in ignored .test-runtime/s_freeze03_20261118/baseline.json (SHA-256 f1e3b9d654570101cde369dfd1ad1838a0ca2363c34c10bd8b92c05450ac78e7). Only related SQL boundaries, grant source, migration 32g and migration-head tests were intended for modification. No stage/commit/merge/push, no live PostgreSQL DDL, no Host replacement and ENFORCED remains OFF.

Exit: S_FREEZE03_SOURCE_SCOPED_PASS / PG_SQL_ROLE_AND_LOCK_HOLD / RELEASE_HOLD.
