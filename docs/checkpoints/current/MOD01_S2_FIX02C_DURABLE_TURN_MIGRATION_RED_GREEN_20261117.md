# MOD-01 S2-FIX-02C-DURABLE-TURN — Additive Schema Migration RED → GREEN

**Checkpoint version:** 0.1
**Date:** 2026-11-17, Asia/Ho_Chi_Minh
**Branch:** feature/mod01-s2-server-default-red-first
**Baseline HEAD:** 55b33d325b67d8a4ce71c710f90ad0adbfa0abbf
**Schema/source commit:** 5be4f7c65d9534355f633bc025f1dd48992294a7
**Test fixture/source SHA:** e012f2b6758448819a05d873b5d69ad3fcbcf412
**Disposition:** MIGRATION_SQLITE_GREEN / PG_LIVE_HOLD / DURABLE_WRITER_HOLD / ENFORCED_OFF

## Scope and authority

Owner requested implementation of the proposed S2-FIX-02C-DURABLE-TURN schema as a RED-first additive migration and preparation of an isolated PostgreSQL Test. Previous proposed ADR was read at docs/checkpoints/current/MOD01_S2_FIX02C_DURABLE_TURN_ADR_20261117.md; previous exact-SHA checkpoint and existing 6 RED race/replay oracles were reconciled. This slice implements only the **schema, ORM and test fixtures**, with no application writer adoption, production migration run, Main Host service installation/change, ENFORCED enablement, push or merge.

The user's existing unrelated dirty files CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md were preserved without staging, altering or resetting.

## 1. Verified architecture and migration owner

- Current Alembic head before changes: `31t_direct_terminal_permission`; new single linear child `32a_s2_durable_turn_receipts`. Prior terminal permission checks remain ancestor checks; no Alembic branch is introduced.
- Existing `messages` table has UNIQUE(session_id, sequence); `turn_id` is nonunique by design. The migration must not add UNIQUE(session_id, turn_id) on Message because a turn can have multiple legitimate messages.
- Existing Gateway -> Workflow admission -> SessionRuntime -> CanonicalMessageService -> SessionRepository / AssetRepository continues unchanged. Existing one-use RAM ticket is not a durable receipt.
- Existing provider response path `SessionRuntime._persist_assistant_message` calls `CanonicalMessageService.persist_message`, which still appends on replay until the next gated writer slice.

## 2. New production code (additive only)

1. `se/src/infrastructure/storage/models/sql/chat_data/turn_receipt.py`: `ChatTurnReceipt` primary key (session_id, turn_id), immutable owner binding, SHA-256 digest fields, state and positive count/version checks, owner/state index. `ChatTurnOutput` primary key (session_id, turn_id, output_slot), composite parent receipt FK, unique message_id and nullable message FK with ON DELETE SET NULL for deletion tombstones.
2. `se/src/infrastructure/storage/models/sql/chat_data/session.py`: register the new ORM tables alongside existing Session/Message metadata; no changes to existing Session/Message columns or behavior.
3. `se/src/infrastructure/storage/migrations/sql/versions/32a_s2_durable_turn_receipts.py`: additive Alembic upgrade with the two receipt tables, composite PK/FK, constraints and owner/state index. Downgrade checks both tables and raises RuntimeError if any receipt/output remains; it only drops **empty** tables, preserving Message data and preventing accidental erasure of durable acceptance evidence.
4. No edits to CanonicalMessageService, WorkflowRuntime, SessionRuntime request/response writer, authorization policy, Gateway, production configuration or existing message migrations.

**Operational distinction:** No Alembic migration was executed against any real Assistant/PostgreSQL database. All Alembic upgrades and downgrades in this slice used pytest-owned temporary SQLite databases.

## 3. RED-first and GREEN evidence

Initial new migration test `se/tests/integration/test_mod01_s2_durable_turn_migration.py` produced **5 FAILED** (ORM receipt tables absent, old Alembic head, revision missing). A seed fixture originally omitted the required `sessions.status`; this was corrected in the **test fixture**, then RED reconfirmed as **5 FAILED exclusively from missing migration/schema** before implementing the tables.

After implementation:
- **6/6 migration tests PASS** on temporary SQLite. Tests include linear Alembic revision, PostgreSQL DDL *offline compilation*, old Message survival through upgrade/empty downgrade, refusal to downgrade when receipt exists, and real SQLite FK, uniqueness, hash/state and retention/cascade checks with PRAGMA foreign_keys=ON.
- **4/4 existing terminal-permission/Alembic tests PASS** after making their old revision an immutable ancestor rather than assuming it is forever HEAD. No role permission logic is relaxed.
- **209/209 selected S2/Gateway/Session/CAS/Message/Asset and PG guard regression tests PASS** on exact schema/test HEAD `e012f2b6758448819a05d873b5d69ad3fcbcf412`, with one pre-existing Starlette HTTP_422 deprecation warning.
- `se/tests/architecture/test_mod01_s2_fix02c_pg_guard.py`: **10/10 PASS** including exact five base-table and two optional receipt-table fixture scope gate.
- Compileall for new schema, migration, tests and test fixture: PASS. `git diff --cached --check` for staged changes: PASS.

**Important regression HOLD:** The independent `se/tests/architecture/mod01_s2_fix02c_red_oracles.py` was rerun on exact `e012f2b6`: **6 FAILED intentionally**, matching prior baseline. Cases are repeated identical/changed request, independent ticket replay, concurrent duplicate, revoked grant during blocked writer, and repeated Assistant reply. A schema alone does NOT resolve the writer. These are still high-priority acceptance REDs; do NOT silently mark them GREEN or exclude them from the future feature acceptance gate.

## 4. PostgreSQL Test readiness and gated test suite

Existing `tools/s2_fix02c_pg_preflight.py` and the dedicated DSN guard were reused. The Windows test environment has a Python virtual environment with asyncpg, but **no preapproved S2 test database/DSN or opt-in**, and no registered local PostgreSQL server binaries (`psql`, `pg_ctl`, `initdb`) or Docker/Podman. Computer Bridge Test Host tunnel was also unreachable when checked; no host startup, installation or credentials exchange occurred.

Prepared tests:

- `se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py`: 7 existing request/response/owner/rollback race acceptance oracles, updated so the fixture can create just the 5 FK-closed base tables for migration checks or all 7 explicitly reviewed models. Cleanup drops only fixture-owned tables after verifying an **EMPTY dedicated database**, exact loopback address/port, role ownership, nonprivileged PostgreSQL role and exclusive advisory lock.
- `se/tests/integration/mod01_s2_durable_pg_migration_oracles.py`: 2 new real migration-operation PostgreSQL tests: additive upgrade preserving prior Message, empty downgrade, and denied downgrade with retained receipt. Both invoke actual migration `upgrade`/`downgrade` via Alembic Operations on an isolated verified PostgreSQL connection; not an unrestricted `alembic upgrade head` on a production DB.
- `se/tests/architecture/test_mod01_s2_fix02c_pg_guard.py`: new CI assertion pins fixture DDL allowlist to users/organizations/projects/sessions/messages plus optional chat_turn_receipts/chat_turn_outputs; guards PASS.

**Actual PostgreSQL test outcome:** 7/7 existing PG oracles and 2/2 new migration PG oracles **SKIPPED** due missing dedicated test backend. ZERO live PG schema, concurrency, rollback or SQL performance claims are made. The seven old oracles are RED acceptance once a valid PostgreSQL fixture is available; two new migration oracles are unexecuted, not proven PASS.

**Safe runbook when an approved PostgreSQL Test is available:**

```powershell
.\venv\Scripts\python.exe -B -m tools.s2_fix02c_pg_preflight --strict
.\venv\Scripts\python.exe -B -m pytest -q se/tests/integration/mod01_s2_durable_pg_migration_oracles.py
.\venv\Scripts\python.exe -B -m pytest -q se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py
```

The operator must explicitly provision a new EMPTY isolated PostgreSQL DB, owner role named `s2_fix02c_...`, loopback port 55000–55999, and set `S2_FIX02C_PG_TEST_ENABLED=1`, `S2_FIX02C_PG_REQUIRE_BACKEND=1`, `S2_FIX02C_PG_TEST_DSN` securely outside the repo. The tests refuse to connect or run DDL without all gates; an actual DB name/role/privilege/empty-catalog attestation and exclusive advisory lock occur before any fixture DDL. The tests do NOT provision or wipe an arbitrary database.

## 5. Risk and HOLD matrix

| Contract / issue | State | Reason |
|---|---|---|
| Additive ORM and SQLite migration upgrade | PASS | 6 migration tests |
| SQLite nonempty downgrade refusal | PASS | live receipt remains, version unchanged |
| FK/PK/unique constraints, old messages intact | PASS (SQLite) | real SQLite fixture |
| PostgreSQL DDL syntax | COMPILE PASS only | no server execution |
| Real PostgreSQL migration, concurrency and rollback | HOLD | no isolated backend |
| Concurrent independent turn writes, identical/conflicting payloads | RED | writer has not adopted receipts |
| Replayed provider output idempotency | RED | writer has not adopted output slots |
| Strict CR-02 entitlement revoke vs SQL commit | HOLD | canonical grant epoch and owner decision required |
| Crash after SQL commit before event dispatch | HOLD | transactional outbox/recovery contract needed |
| Authorization/Gateway/legacy behavior | PASS selected regressions | no semantic changes |
| Production migration, ENFORCED, push, merge | NOT PERFORMED | explicitly out of scope |

## 6. Next slice / action

**S2-FIX-02C-DURABLE-WRITER (RED-first, separate gate):**
1. Introduce canonical deterministic request/response fingerprints and typed request/outcome conflicts.
2. Claim the (session_id, turn_id) receipt in the SAME CanonicalMessageService transaction as Session/Message/Asset via unique SQL insert; return CREATED/REPLAY_SAME/CONFLICT, dispatch Agent only for CREATED. Never restart Tool effects based solely on an in-memory ticket.
3. For output, lock the parent receipt row and persist one output-slot/Message pair in a single SQL transaction; make changed output a conflict.
4. Verify tests on isolated PostgreSQL with 2+ connections, crash/restart, owner changes, asset references, fail-closed rollback and existing 6 RED oracle transition. Keep default LEGACY and ENFORCED OFF until gates.
5. Decide CR-02 revoke ordering and delivery outbox separately; no claim of exactly-once Agent/Tool external effects from schema uniqueness alone.

**Exit:** RED-first schema/migration achieved scoped SQLite GREEN. PostgreSQL live acceptance and full transaction durability remain explicitly HOLD. No Main Host change or merge occurred.
