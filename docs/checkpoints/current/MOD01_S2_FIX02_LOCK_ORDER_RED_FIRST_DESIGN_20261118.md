# MOD-01 S2 FIX-02 — Durable Assistant lock-order RED-first PostgreSQL proof design

**Artifact:** MOD01-S2-FIX02-LOCKORDER-RED-DESIGN-20261118 / v1.0
**Date/timezone:** 2026-11-18 / Asia/Ho_Chi_Minh
**Pinned source HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**Status:** TEST_ONLY_HARNESS_READY / PG_LIVE_HOLD / RED_NOT_PROVEN_LIVE / MODEL_GREEN_NOT_PROVEN_LIVE / PRODUCTION_UNCHANGED / ENFORCED_OFF
**Authority:** Owner authorizes RED-first design and two-transaction verification planning, NOT production code/migration/rollout/host replacement. Protect nine existing dirty files byte-for-byte.
**Source-of-truth:** current user request > exact HEAD/source > D0 frozen contract > fresh test evidence > historical checkpoints.

## 1. Goal, scope and checked code

Goal: prove/reject a concrete deadlock caused by the existing Session->Receipt request lock order versus Receipt->Session Durable Assistant lock order. Candidate correction: for `durable_output=True` and `durable_output_if_present=True`, acquire owned Session transaction row lock BEFORE Receipt lock, then output slot, Message and AssetRefs; one SQL UoW/COMMIT. Avoid rewriting unrelated Agent, transport, asset, migration and 32b marker logic.

Source trace:
- `se/src/runtimes/session/runtime.py::_persist_admitted_request` -> `CanonicalMessageService._persist_durable_request_messages` -> `TurnReceiptRepository.ensure_owned_session` => Session INSERT ON CONFLICT then `SELECT ... FOR UPDATE`; `claim_request` => receipt INSERT ON CONFLICT then `SELECT ... FOR UPDATE`.
- `se/src/runtimes/session/runtime.py::_persist_assistant_message` -> `CanonicalMessageService.persist_message` -> `uow.sessions.get_by_id` performs ordinary SELECT (no row lock) -> `TurnReceiptRepository.lock_request_for_output` => no-op `UPDATE chat_turn_receipts` + `FOR UPDATE` -> `SessionRepository.add_message` => UPDATE Session.next_message_sequence then INSERT Message. Existing Assistant path thus holds a Receipt row lock before requesting the Session row lock.
- `SessionRepository.get_by_id(session_id, options=None)` exists and may be extended with keyword-only `for_update=False` rather than creating a duplicate Session owner-lock helper. Keep old callers' default behavior; check identity/ownership after the lock. An alternative is a reviewed repository-level method if its actual semantics cannot be expressed by the existing API.
- `SqlAlchemyUnitOfWork` rolls back on exceptions; successful `commit` is single SQL commit. Retain output slot hash, reply identity, AssetRef accounting and multi-Message-per-turn semantics.
- The current P1 mixed writer RED suite and 32b design are distinct; lock order alone does not close the LEGACY writer SQL fence and does not fix pending HTTP/Agent execution races.

## 2. PostgreSQL Test readiness: actual evidence

Existing `tools.s2_fix02c_pg_preflight.py` run in repo venv:
- asyncpg_driver true
- enabled false
- require_backend false
- dedicated_loopback_database_and_role false
- status HOLD, db_contacted false, ddl_executed false, pg_tests_executed false.

No authorized isolated PostgreSQL Test DSN/role/database was visible in this process. Do not substitute a default or R14 DB, create a Host, change env flags, or run migrations.

Created new test-only **non-autodiscovered** module:
`se/tests/integration/mod01_s2_fix02_lock_order_pg_oracles.py`.
SHA-256: `a7724a78eb0cda5f8add1bb12e89fff3da5b9d95379bdd9eb17d493e304b221a`.

Explicit selector:
`venv/Scripts/python.exe -B -m pytest -q -rs --tb=short -p no:cacheprovider se/tests/integration/mod01_s2_fix02_lock_order_pg_oracles.py`
Actual result: **exit 0, 2 SKIPPED**, with reason `S2 PostgreSQL HOLD: no verified dedicated test backend`. This is a successful fail-closed gating check, NOT a PostgreSQL lock test, RED observation, or GREEN proof.
Local ignored receipt:
`.test-runtime/mod01_s2_fix02_lockorder/pg_not_ready_dc123e92.txt`
SHA-256: `59559689afaf0d7415dc5adabcc581a150a87eb9f1b0b8a48cf3115aaa238d6d`.

Reuse test-owned `isolated_postgres()` and `_seed_user_and_session` fixture in the existing opt-in PostgreSQL oracle module. It requires exclusively named, dedicated EMPTY loopback PostgreSQL Test DB, non-superuser DB owner, matching role, exclusive advisory lock and known table/FK allowlist. Module never weakens these gates. Live fixture setup would create/drop only its owned test tables and must be explicitly approved beforehand.

## 3. Deterministic two-connection RED choreography (test R-LOCK-01)

Use TWO physically distinct PostgreSQL backend connections with different `pg_backend_pid()` and `READ COMMITTED`; a THIRD independent observer connection reads `pg_blocking_pids(waiter_pid)`. Seed a synthetic owned Session and one committed ChatTurnReceipt via existing CanonicalMessageService (and one original user Message). No real Agent/Provider/Tool/secret/network egress.

SQL lock steps are conceptual excerpts; they are encoded in the opt-in test module, but NOT executed against a DB this task.

| Step | Transaction A — request replay | Transaction B — Assistant reply | Third connection |
|---|---|---|---|
| R1 | BEGIN; SELECT Session FOR UPDATE, holds S | BEGIN | record distinct backend PIDs |
| R2 | holds S | UPDATE ChatTurnReceipt SET updated_at=updated_at; holds R | verify initial seed committed |
| R3 | attempts SELECT Receipt FOR UPDATE; WAITS R | holds R | `pg_blocking_pids(A)` includes B |
| R4 | holds S, waits R | attempts UPDATE Session.next_message_sequence; WAITS S | observe cycle/terminal SQLSTATE |
| R5 | one PostgreSQL transaction aborted with `40P01` | other can proceed after victim ROLLBACK | fresh third-connection readback |

**RED expected on current lock order:** observe `40P01 deadlock_detected` from real PostgreSQL for one participant (victim may be either; do not pin which one). Test asserts a no-deadlock invariant; a real `40P01` is an expected *pytest FAILURE* labelled `EXPECTED_RED`. Capture backend PIDs, ordered lock-barrier receipts, isolated SQLSTATE and exact source/test SHA; do not include DSN, SQL parameters carrying real user content, stack secrets or full raw DB exception.

If `55P03` lock-not-available or `57014` query-canceled happens before deadlock detection, this is `INCONCLUSIVE_TIMEOUT/HOLD`, NOT proof of 40P01. Follow the existing fixture lock_timeout=5000ms, statement_timeout=20000ms and read server `deadlock_timeout` without changing privileged config; require an adequate detection budget. PostgreSQL chooses the deadlock victim nondeterministically; protect cleanup for both outcomes.

After handling error/rollback, a fresh third connection MUST confirm that Session sequence, Message count, receipt and output count match the pre-interleaving snapshot. The in-test sequence UPDATE is rolled back; this test does NOT create actual Assistant Message/AssetRefs. Actual application atomicity must be certified separately.

## 4. SQL model GREEN choreography (test G-LOCK-01; not application proof)

| Step | Transaction A — request replay | Transaction B — corrected Assistant SQL model | Third connection |
|---|---|---|---|
| G1 | BEGIN; SELECT Session FOR UPDATE; holds S | BEGIN | record distinct PIDs |
| G2 | holds S | attempts SELECT Session FOR UPDATE; WAITS S, holds no Receipt | `pg_blocking_pids(B)` includes A |
| G3 | UPDATE Receipt (now legal, no B Receipt owner) | still waits S | verify no A blockage |
| G4 | COMMIT, releases S and R | gets Session lock, then UPDATE Receipt | completion/latency |
| G5 | completed | COMMIT | no 40P01/55P03/57014; semantic state unchanged |

This test deliberately models SQL Session-first behavior. It can prove **SQL ORDER MODEL GREEN** on a real PostgreSQL Test DB without modifying production. It cannot prove the production `persist_message` writer has been corrected.

## 5. Actual application GREEN gates after separate implementation authority

A future production candidate must be RED-tested against its unmodified predecessor and independently accepted on real PG. Scope only:
1. Reuse `SessionRepository.get_by_id` with opt-in row locking or a reviewed canonical repository API; acquire owned Session `SELECT FOR UPDATE` before `lock_request_for_output` for both `durable_output=True` and `durable_output_if_present=True`.
2. Validate Session exists and owner after locking; fail closed if Session is missing/foreign; preserve old LEGACY-only behavior when no durable receipt is present.
3. Preserve lock order `Session -> Receipt -> Output slot -> Session sequence/Message -> AssetRefs -> COMMIT`. Avoid any new call that locks Receipt then Session.
4. Preserve replayed output semantics: identical hash returns original Message, conflict raises typed conflict, tombstone raises expired, no duplicate slot; keep zero persistence before Agent admission.
5. SQL-level model GREEN alone does not imply app-level GREEN. Instrument real unmodified request and candidate Assistant callers at precise lock boundaries using a test-only SQL observer/barriers (not a mock mutex). Execute two distinct PostgreSQL transactions, verify no 40P01 and correct Message/slot/sequence after both commit; also run reverse scheduling.
6. Repeat with two independent OS worker processes for the old/new code identity/mixed-writer 32b gate. This lock-order fix is only one prerequisite; the marker+INSERT/UPDATE trigger remains separate.
7. Run existing `se/tests/architecture/test_mod01_s2_fix02c_durable_writer.py` and P1 R00/R01/R04/R05/R08 compatibility tests. Do not misstate SQLite trigger cases as GREEN when only PG has SQL fence.

## 6. More tests / failure budget

| ID | Scenario | Required result |
|---|---|---|
| R-LOCK-01 | Existing A Session->Receipt, B Receipt->Session | Real PostgreSQL `40P01` expected RED, only after observing both waits |
| G-LOCK-01 | Same pair ordered Session->Receipt | Real PostgreSQL no deadlock; two commits and clean independent readback; MODEL GREEN only |
| G-LOCK-02 | Actual candidate Assistant `durable_output=True` vs request replay | No deadlock; Assistant final slot committed once |
| G-LOCK-03 | Actual candidate `durable_output_if_present=True` vs request | Correct conditional durable/legacy behavior; no reverse lock |
| G-LOCK-04 | Wrong/foreign owner concurrent | No receipt leakage, no Message, no cross-owner lock bypass |
| G-LOCK-05 | Duplicate final, changed hash, expired tombstone | Existing exact replay/conflict/expiry unchanged |
| G-LOCK-06 | In-flight rollback/exception | Session next sequence and AssetRefs unchanged, no partial turn |
| G-LOCK-07 | 2 OS workers, many iterations, both lock arrival orders | No deadlock; bounded latency; receipts/outputs consistent |
| G-LOCK-08 | Session deletion / concurrent owner change | Explicit ownership and lock scope; fail closed |
| G-LOCK-09 | PostgreSQL timeout/statement cancellation | Separate 40P01, 55P03 and 57014; SQL rollback, sanitized errors |
| G-LOCK-10 | No-R14/other-schema contamination | Fixture empty attest, exclusive advisory lease and known-object cleanup |

**State:** R-LOCK-01 / G-LOCK-01 = TEST CODE PRESENT, LIVE PG NOT_RUN/HOLD. G-LOCK-02..10 = planned only, NOT_RUN. Never label 2 skips as proof of RED/GREEN.

## 7. Risks, isolation and rollback

- The observer's `pg_blocking_pids` is a real PostgreSQL lock graph, not a sleep-only scheduler. The test polls with a fixed deadline; if it cannot prove a blocking edge, mark INCONCLUSIVE.
- SQLSTATE `40P01` is deadlock_detected; `55P03` lock_not_available; `57014` query_canceled. Catch and sanitize at application boundary in a separately authorized phase. PostgreSQL documentation: https://www.postgresql.org/docs/current/explicit-locking.html and https://www.postgresql.org/docs/current/errcodes-appendix.html.
- Default Test role cannot be assumed privileged to change `deadlock_timeout`; never require host config mutations just to force a result. Read it, ensure sufficient lock/statement timeout or HOLD.
- The fixture's setup and cleanup DDL is explicitly owner/empty-database guarded, but the user has not authorized a live Test DB here. Therefore only the no-DB guard path was executed; no database DDL occurred.
- A deadlock abort automatically invalidates a victim transaction; explicitly ROLLBACK and release both pooled connections, then use independent postcondition witness. If test orchestration is interrupted, cancel outstanding tasks, close sessions and validate no lingering blockers before promoting proof.
- A candidate application change must be separately approved and tested; no Main/Test Host, ENFORCED, migration 32b or production writer edited here.

## 8. Working-tree and evidence integrity

Protected original nine dirty paths were pinned at entry; preserve them byte-for-byte:
- CHECK_POINT_ACTION.md / git blob `6c4ee842e9724e48f67ee8fff55983c259f23d37`
- docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md / `0c49efc6a09e97f58744bd794df1e9dcd8f29f1e`
- docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ACTION_20261118.md / `c729fd00e0a3cb3f0139128125957a804899789a`
- docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ADR_20261118.md / `0099ff742029c46f9b87c5b8201dac6bcd5ef471`
- docs/checkpoints/current/MOD01_S2_D0_FROZEN_CONTRACT_20261118.md / `58e9c04e90251caf7d83d513a27a7c69bcbea3f7`
- docs/checkpoints/current/MOD01_S2_FIX02_MIXED_WRITER_RED_FIRST_PLAN_20261118.md / `27f9914ffc76af16c0aa84714650f2867341c1cb`
- docs/checkpoints/current/MOD01_S2_FIX02_P1_RED_BASELINE_20261118.md / `5dd743390685a10bd6e697aadef30810de7ff4a3`
- se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py / `4bd8af3c4c89453d47dc4ea0a71eb621b0d8e1e4`
- docs/checkpoints/current/MOD01_S2_FIX02_P2_32B_MIGRATION_DESIGN_20261118.md / `be8ea9719e690a0519f51ceb944ab2fde3bfc389`.

Additional only two files: new opt-in test-only module and this design checkpoint, both untracked. Ignored test receipt is separately pinned. No Git staging/commit/merge/push, no production edits, no migration DDL, no real PostgreSQL connection or Host change.

**Exit:** DESIGN_AND_TEST_ONLY_HARNESS_READY / PG_LIVE_HOLD. RED SQL cycle and SQL-model GREEN are TEST-PREPARED, NOT PROVEN by PostgreSQL. Actual app GREEN and PostgreSQL multi-worker proof remain HOLD until approved Test DB exists and source implementation authority is separately granted.
