# MOD-01 S2 FIX-02 — Migration 32b/source writer RED-first handoff

**Artifact:** MOD01-S2-FIX02-32B-SOURCE-RED-GREEN-20261118 / v1.0
**Date:** 2026-11-18 (Asia/Ho_Chi_Minh)
**Baseline HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**Scope authority:** implement SOURCE of migration 32b, durable_writer_marker, PostgreSQL INSERT/UPDATE trigger and existing writer integration. No live DDL, no Host replacement, ENFORCED OFF, no release/merge authorization.
**Exit:** SOURCE_IMPLEMENTED / OFFLINE_RED_GREEN / POSTGRESQL_LIVE_HOLD / NO_DDL_EXECUTED / NOT_MERGED.

## 1. Root cause and architecture

The legacy request and assistant paths write Message without durable receipt ownership checks; direct ORM Message INSERT and identity UPDATE bypass application-only checks. Canonical durable request already holds Session -> ChatTurnReceipt, then SessionRepository.add_message and AssetRefs. The previously implemented Durable Assistant Session-first fix is retained. A PostgreSQL SQL trigger is required to fence unpatched old LEGACY workers against committed durable turns.

32b remains the linear child of 32a_s2_durable_turn_receipts; 32a, receipt ownership, output slots, request hash and canonicalization are unchanged. Multiple Messages can legitimately share a turn; there is NO new UNIQUE(session_id,turn_id).

## 2. Source changes

- `se/src/infrastructure/storage/models/sql/chat_data/session.py`: server-origin constant `DURABLE_WRITER_MARKER_V1 = "S2_DURABLE_V1"`; nullable `Message.durable_writer_marker: VARCHAR(24)`, no default/historical backfill.
- `se/src/infrastructure/storage/repositories/chat_data/sessions.py`: reuse existing `SessionRepository.add_message` with optional `durable_writer_marker`; only NULL or the versioned marker accepted BEFORE sequence UPDATE; one canonical writer, same UoW.
- `se/src/application/messages/service.py`: durable inbound request stamps the Message; durable assistant stamps only when receipt is owned/present; LEGACY and if_present-without-receipt write NULL. Preserve preexisting Session->Receipt lock order fix, output slot replay/conflict/tombstones and asset transaction.
- `se/src/infrastructure/storage/migrations/sql/versions/32b_s2_mixed_writer_fence.py`: additive column; PostgreSQL VOLATILE SECURITY INVOKER function (schema-qualified, constrained search_path) and row-level BEFORE INSERT OR UPDATE trigger. SQLite gets nullable column only, with NO claim of DB-level enforcement. Any other dialect fails closed.
- `se/tests/integration/test_mod01_s2_durable_turn_migration.py`: historical 32a migration remains testable; Alembic HEAD assertion acknowledges new linear child 32b (test selection only, no DB migration run).
- New `se/tests/architecture/test_mod01_s2_fix02_32b_offline.py`: offline schema, fake-Alembic trigger, origin stamping, legacy compatibility, invalid marker and downgrade guards.
- New `se/tests/integration/mod01_s2_fix02_32b_pg_oracles.py`: non-autocollected Test PG SQLSTATE oracle using the existing EMPTY dedicated-loopback guard. Its trigger/function are installed only in an UNCOMMITTED test transaction and then rolled back. Explicit opt-in needed; NOT run with active PG here.

## 3. SQL trigger contract (source implemented; PostgreSQL semantics NOT live-proven)

**INSERT:** validate known marker; lock parent `public.sessions` row FOR UPDATE; then inspect matching `public.chat_turn_receipts` after serialization. Receipt+marker => allow, receipt+NULL => reject `PZ201`, orphan/unknown stamp => reject `PZ202`, no receipt+NULL => allow. This rejects unpatched legacy and direct ORM inserts on a claimed durable turn, without changing other legacy turns.

**UPDATE:** immediate fail-closed rejection `PZ203` of ANY change in Message.session_id, turn_id or marker. PostgreSQL UPDATE may already hold a Message row lock before firing a BEFORE UPDATE trigger; do NOT lock Session in this UPDATE branch. Unchanged identity/marker allows content-only edits. A full BEFORE UPDATE trigger also sees values changed by earlier same-row BEFORE triggers, but arbitrary unreviewed triggers and privileged trigger disable are out of this source's security boundary.

**Execution order:** Session row lock -> receipt claim/lookup -> Message -> AssetRefs. SQLSTATE messages exclude identifiers and user content. Marker is a compatibility origin discriminator, NOT Agent admission or Auth proof. Actual PG snapshot, lock wait, trigger order, privilege matrix and parallel old/new worker proof remain HOLD.

**Rollback:** runtime rollback keeps schema/trigger but disables durable adoption. 32b PostgreSQL schema downgrade refuses even when tables are empty because Alembic alone cannot attest drained external workers; refuses any receipt/output/marked Message. SQLite empty-only downgrade drops its non-enforcing column. Physical PG rollback requires separate approved downtime/drain and retention plan, not an automatic script.

## 4. RED-first and evidence boundaries

**Initial fresh RED before source changes:** `venv/Scripts/python.exe -B -m pytest -q -x --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02_32b_offline.py` -> exit 1 EXPECTED, first assertion fails `Alembic HEAD 32a != 32b`; import and fixture crash absent.

**Fresh offline GREEN:** after source integration, offline contract `6 passed`; after adding downgrade retention branches, selector `8 passed, 1 preexisting Alembic config DeprecationWarning`. No PostgreSQL DDL executed.

**Historical migration graph:** `venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/integration/test_mod01_s2_durable_turn_migration.py -k test_migration_is_linear_child_of_reviewed_head` -> 1 passed, 5 deselected. No migration upgrade/downgrade test executed.

**P1 control compatibility:** `venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py -k control` -> 4 passed, 5 deselected. Five full SQLite P1 RED tests remain untouched and are NOT claimed GREEN: a PG-only trigger cannot fence SQLite direct ORM bypass.

**PG opt-in oracle:** `venv/Scripts/python.exe -B -m pytest -q -rs --tb=short -p no:cacheprovider se/tests/integration/mod01_s2_fix02_32b_pg_oracles.py` -> 1 SKIPPED due to S2 PostgreSQL HOLD. Only the Python test harness ran; no SQL transaction/DDL executed.

**Test PostgreSQL preflight:** asyncpg present, opt-in flags and dedicated Test DSN absent, `HOLD`, `db_contacted=false`, `ddl_executed=false`. Do not use a shared DB or create Test Host as workaround.

**Wide regression evidence:** initial combined selector on current production SOURCE (Durable Writer, Durable Runtime, preexisting lock-order, initial 32b offline six cases and PG guard) => **54 passed, 1 preexisting Alembic warning, exit 0 in 51.64s**. Only the new 32b offline TEST file was subsequently expanded with two additional downgrade guards; its standalone 8-case selector => **8 passed, exit 0 in 8.90s**. A later attempt to rerun all five selectors after that test-only expansion was killed by the **Python wrapper's 185s timeout** (subprocess.TimeoutExpired), with no completed aggregate report: **INCONCLUSIVE_TIMEOUT**, NOT a regression PASS, and not proof of a source failure. Do not promote the last aggregate attempt to GREEN.

## 5. Rollout, risk and security gates

- New ORM Message model references a physical column: schema must be migrated 32a->32b BEFORE deploying the new model even when ENFORCED OFF. Do not release current working-tree code into an unmigrated DB.
- No PG SQLSTATE translation is installed for old workers: SQL rejection is fail-closed storage integrity but does not prove HTTP/SSE response UX or raw exception redaction in all LEGACY paths.
- PostgreSQL runtime role must have the precise `SECURITY INVOKER` SELECT/row-lock privileges on Session/Receipt and ownership limits. A forged marker by a privileged SQL caller is outside this compatibility fence; application Agent admission remains necessary.
- Test PostgreSQL READ COMMITTED snapshot after waiting Session lock, lock timeouts `55P03`, deadlock `40P01`, statement timeout `57014`, trigger composition with other triggers, performance/lock contention, and 2 independent OS old/new workers; NO such evidence exists yet.
- Physical rollback is intentionally unavailable automatically for live PG. Side effects outside one UoW and upstream transport confirmation/outbox are separate HOLDs.
- Production rollout and migration execution require canonical release/merge authority, independent audit, dedicated PG test attestations and Owner approval; ENFORCED remains OFF.

## 6. Original eleven protected files

The following files have pinned original Git blob hashes and MUST remain unchanged:
1. CHECK_POINT_ACTION.md / `6c4ee842e9724e48f67ee8fff55983c259f23d37`
2. docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md / `0c49efc6a09e97f58744bd794df1e9dcd8f29f1e`
3. docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ACTION_20261118.md / `c729fd00e0a3cb3f0139128125957a804899789a`
4. docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ADR_20261118.md / `0099ff742029c46f9b87c5b8201dac6bcd5ef471`
5. docs/checkpoints/current/MOD01_S2_D0_FROZEN_CONTRACT_20261118.md / `58e9c04e90251caf7d83d513a27a7c69bcbea3f7`
6. docs/checkpoints/current/MOD01_S2_FIX02_MIXED_WRITER_RED_FIRST_PLAN_20261118.md / `27f9914ffc76af16c0aa84714650f2867341c1cb`
7. docs/checkpoints/current/MOD01_S2_FIX02_P1_RED_BASELINE_20261118.md / `5dd743390685a10bd6e697aadef30810de7ff4a3`
8. se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py / `4bd8af3c4c89453d47dc4ea0a71eb621b0d8e1e4`
9. docs/checkpoints/current/MOD01_S2_FIX02_P2_32B_MIGRATION_DESIGN_20261118.md / `be8ea9719e690a0519f51ceb944ab2fde3bfc389`
10. docs/checkpoints/current/MOD01_S2_FIX02_LOCK_ORDER_RED_FIRST_DESIGN_20261118.md / `a4ac18a706e19bd47ebce7f25bb84ccadcea9527`
11. se/tests/integration/mod01_s2_fix02_lock_order_pg_oracles.py / `5993fcd78a1c4d50cf86e7c2927ddc3f6d561610`

Previously implemented lock-order source files are additive-edited in this task; the previous Session-first behavior is preserved. New 32b source, offline test, future PG oracle and THIS checkpoint are untracked; no staging, commit, push, merge, DDL, ENFORCED flip or Main Host change.

**Handoff:** independent review 32b SQL security, migration pre/post conditions and PG Test readiness, then live PostgreSQL race/rollback, old/new workers and transport error mapping. No auto-promotion from offline Green to release.
