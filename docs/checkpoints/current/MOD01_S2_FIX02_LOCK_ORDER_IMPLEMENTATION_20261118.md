# MOD-01 S2 FIX-02 — Durable Assistant Session-first lock order implementation

**Artifact:** MOD01-S2-FIX02-LOCKORDER-IMPLEMENTATION-20261118 / v1.0
**Baseline HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**Date:** 2026-11-18 / Asia/Ho_Chi_Minh
**Authority:** Owner approved implementing technical source before further live verification. Scope limited to Session->Receipt lock-order correction; no 32b schema/trigger implementation, migration application, ENFORCED, Main Host or production release.
**Status:** SOURCE_IMPLEMENTED / TARGETED_SQLITE_REGRESSION_PASS / POSTGRES_LIVE_HOLD / ENFORCED_OFF / NOT_STAGED_NOT_MERGED

## 1. Root cause and narrow source change

Reverse call chain: SessionRuntime._persist_assistant_message -> CanonicalMessageService.persist_message -> TurnReceiptRepository.lock_request_for_output -> SessionRepository.add_message -> SQL Session UPDATE. Previously, Assistant locks ChatTurnReceipt via UPDATE/FOR UPDATE before taking a Session row lock via sequence update. Durable request obtains Session lock first in ensure_owned_session, then locks ChatTurnReceipt in claim_request. The two paths can deadlock under PostgreSQL interleaving; this was a source-supported concern, not a previously observed live 40P01.

Changed exactly two tracked source files:
1. se/src/infrastructure/storage/repositories/chat_data/sessions.py: extend existing get_by_id(session_id, options=None, *, for_update=False). SQL SELECT...FOR UPDATE only for the opt-in call; old callers and options retain default behavior. PostgreSQL implements row lock; SQLite ignores FOR UPDATE.
2. se/src/application/messages/service.py: in persist_message, for durable_output OR durable_output_if_present require SQL UoW and call get_by_id(session_id, for_update=True) BEFORE verifying owner and BEFORE lock_request_for_output. Other LEGACY calls use the old get_by_id(session_id). Existing receipt/output slot, replay/conflict, canonical asset, single-UoW COMMIT logic remains untouched.

Resulting PostgreSQL order: Session SELECT FOR UPDATE -> verify owner -> Receipt lock -> Output slot lock -> Message sequence/insert -> AssetRefs -> COMMIT. This corrects the identified ordering inversion without creating a second writer, duplicate Session repository, or new persistence store.

## 2. New architecture regression test

New untracked file: se/tests/architecture/test_mod01_s2_fix02_lock_order_implementation.py
Six tests:
- PostgreSQL dialect compilation: repository default SELECT has no FOR UPDATE; opt-in has FOR UPDATE
- strict durable Assistant: Session lock request before Receipt
- if_present Assistant: Session lock request before Receipt
- LEGACY Assistant: default unlocked Session SELECT remains
- foreign Session owner denied before receipt read/lock
- Durable SQL UoW missing: fail closed without Session read

Test uses existing _database/_Uow/Input_request fixture and narrow repository method spies. No live PostgreSQL connection; spy order by itself is NOT real lock-contention evidence.

## 3. Fresh evidence (exact working-tree source based on HEAD above)

| Selector | Result | Evidence | Limitations |
|---|---|---|---|
| venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02_lock_order_implementation.py | 6 passed in 32.36s; exit 0 | Live Windows Test stdout in this session | SQLite execution + offline PG dialect SQL compilation |
| venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02c_durable_writer.py se/tests/architecture/test_mod01_s2_fix02c_durable_runtime.py | 32 passed in 92.82s; exit 0 | Live Windows Test stdout in this session | SQLite application/runtime regression; not PG multiworker |
| git diff --check | PASS, exit 0 | live Git result | CRLF conversion warnings for existing Windows working copy; no whitespace error |
| python ast.parse for both source files and new test | PASS | live static validation | syntax only |
| tools/s2_fix02c_pg_preflight.py | HOLD, asyncpg present; opt-ins and dedicated Test DSN missing | live sanitized preflight | db_contacted=false, ddl_executed=false, no live PG proof |

Previous test-only PostgreSQL lock-order oracles are preserved unchanged: se/tests/integration/mod01_s2_fix02_lock_order_pg_oracles.py. Its two tests last SKIPPED due to lack of verified dedicated Test PG; no current PostgreSQL deadlock/red/green claim.

## 4. Protected dirty files

All eleven original files preserved byte-for-byte, including:
- CHECK_POINT_ACTION.md
- docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md
- docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ACTION_20261118.md
- docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ADR_20261118.md
- docs/checkpoints/current/MOD01_S2_D0_FROZEN_CONTRACT_20261118.md
- docs/checkpoints/current/MOD01_S2_FIX02_MIXED_WRITER_RED_FIRST_PLAN_20261118.md
- docs/checkpoints/current/MOD01_S2_FIX02_P1_RED_BASELINE_20261118.md
- docs/checkpoints/current/MOD01_S2_FIX02_P2_32B_MIGRATION_DESIGN_20261118.md
- docs/checkpoints/current/MOD01_S2_FIX02_LOCK_ORDER_RED_FIRST_DESIGN_20261118.md
- se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py
- se/tests/integration/mod01_s2_fix02_lock_order_pg_oracles.py

Only two tracked production source files modified by this work; one new test file plus this checkpoint untracked. No Alembic migration file, configuration, database, host, stage/commit/merge/push changed.

## 5. Risks and remaining gates

- PostgreSQL locking, statement timeout and concurrent worker deadlock freedom are NOT_RUN/HOLD; the candidate must be verified on a dedicated nonproduction PostgreSQL Test backend satisfying the existing S2 preflight/ownership/empty DB guards.
- SQLite FOR UPDATE is not a row lock; SQLite tests prove service call ordering, not PostgreSQL transaction blocking.
- This is only FIX-02 Session-first Assistant lock-order source correction. FIX-02 full mixed LEGACY/Durable writer SQL fence (marker+trigger migration 32b) remains DESIGN/HOLD, as do HTTP idempotency, execution owner and postcommit terminal/outbox.
- Retain ENFORCED OFF and do not install a trigger or switch worker config until reviewed PostgreSQL GREEN, old/new worker compatibility and rollback evidence.
- Post-merge/release requires independent audit, canonical Issue authority and explicit Owner approval.

**Exit:** IMPLEMENTATION_SCOPED_PASS_WITH_LIMITATIONS / PG_LIVE_HOLD / NO_RELEASE.
