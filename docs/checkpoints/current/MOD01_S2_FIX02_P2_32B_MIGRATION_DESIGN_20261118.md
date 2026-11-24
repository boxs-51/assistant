# MOD-01 S2 FIX-02 — Phase P2 PostgreSQL readiness and migration 32b design

**Artifact:** MOD01-S2-FIX02-P2-32B-DESIGN-20261118 / v1.0
**Authored:** 2026-11-18 / Asia/Ho_Chi_Minh; role: engineering design / evidence review
**Exact inspected HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**State:** DESIGN_READY_FOR_REVIEW / PG_LIVE_HOLD / MIGRATION_NOT_IMPLEMENTED / WRITER_UNCHANGED / ENFORCED_OFF
**Authority:** User requested readiness check + 32b design only, explicitly forbids production implementation, Main Host change and changes to eight existing dirty files. No canonical Issue production/merge approval inferred.
**Upstream D0:** MOD01_S2_D0_FROZEN_CONTRACT_20261118.md
**Upstream P1 RED:** MOD01_S2_FIX02_P1_RED_BASELINE_20261118.md
**Owner review pending:** Session SQL / Gateway admission / Agent execution / Migration & Release / Test DB owners.

## 1. Read-only PostgreSQL Test readiness (fresh proof)

Ran the existing tools/s2_fix02c_pg_preflight.py in repository venv without --strict; this ONLY checks environment, DSN syntax and driver presence. It does not connect to PostgreSQL.

- status: HOLD
- gates.asyncpg_driver: true
- gates.enabled: false
- gates.require_backend: false
- gates.dedicated_loopback_database_and_role: false
- missing: enabled, require_backend, dedicated_loopback_database_and_role
- db_contacted: false; ddl_executed: false; pg_tests_executed: false.

Independently ran:
`venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02c_pg_guard.py`
Result: 10 PASS, exit=0, 8.17 s, synthetic/guard-only, NOT PostgreSQL E2E.

Sanitized machine-readable evidence:
`.test-runtime/mod01_s2_fix02_p2/pg_readiness_dc123e92.json`
SHA-256: `51a573a8f59bdc9a75d6e2ee25ad6b4ca35c693de8a96c42c6607b9e3ff68ca2`.
The receipt contains boolean gates and selectors, no DSN or password.

Offline Alembic/config/ORM inspection (no database contact):
- only migration head: 32a_s2_durable_turn_receipts, parent 31t_direct_terminal_permission
- SQLAlchemy Message has NO durable_writer_marker at HEAD
- existing Message unique constraint is only uq_messages_session_sequence
- existing 32a downgrade refuses when receipt/output tables have data.
- 32b revision is NOT present and must NOT be treated as applied or tested.

Preflight is insufficient for readiness. An approved dedicated EMPTY loopback PostgreSQL DB + nonprivileged exclusive S2 owner role, secret-safe Test DSN, enabled and require_backend opt-ins, live attestation, advisory lock and cleanup ownership remain absent/unverified. Do not contact an arbitrary DB or start/create Test Host to fill the gap.

## 2. Verified AS-IS; root cause and extra lock-order finding

Callers: Gateway -> WorkflowRuntime chat admission -> SessionRuntime -> CanonicalMessageService -> TurnReceiptRepository / SessionRepository -> Session, Message, Receipt and AssetRef SQL.

- Durable inbound request acquires/creates owned Session with INSERT ON CONFLICT then SELECT FOR UPDATE, claims receipt, checks prior Message and writes request Message and assets in ONE UoW.
- Legacy request calls add_message without receipt check; Legacy Assistant path in persist_message can insert duplicate after a durable output.
- SessionRepository.add_message updates sessions.next_message_sequence first; this provides Session sequence serialization, NOT a mixed-version write fence. Direct ORM INSERT and identity UPDATE bypass its checks.
- Important NEW review blocker: durable Assistant persist_message currently performs ordinary Session SELECT, then TurnReceiptRepository.lock_request_for_output (receipt UPDATE/FOR UPDATE), THEN SessionRepository.add_message updates/locks Session. Thus current output lock sequence is Receipt -> Session, which conflicts with the frozen D0 target Session -> Receipt. Before enabling 32b, adjust only the approved application output pathway to lock owned Session first, then receipt/output slot, then insert Message/AssetRefs. Do not presume D0 lock order is already implemented.
- Regenerate Session response has a fallback direct add_message. Database trigger must protect unpatched code without the new service checks.
- The five Phase P1 SQLite RED assertions remain at baseline: R00 2 vs 1, R01 3 vs 2, R04 2 vs 1, R05 2 vs 1; R08 actual (sequence, messages, receipts, refs, revision)=(2,2,1,1,1), expected=(1,1,1,0,0). Four legitimate controls PASS; inherited existing 20 Durable Writer tests PASS. These are historical P1 evidence, not newly rerun here.

## 3. Proposed additive revision and schema (DESIGN, not executable migration)

**Revision ID candidate:** `32b_s2_mixed_writer_fence`; `down_revision = "32a_s2_durable_turn_receipts"`; same linear Alembic head, no branch merge.

**Schema change:** `messages.durable_writer_marker VARCHAR(24) NULL`, NO default, NO historical backfill, NO uniqueness change. Version 1 recognized value is `S2_DURABLE_V1`. NULL identifies pre-32b/legacy-origin insert for compatibility; unknown non-NULL value must fail closed. The marker is an origin discriminator and NOT an auth credential or proof of Agent permission.

**Migration objects:** named PostgreSQL trigger function (proposed `public.s2_guard_message_durable_origin_v1`) + one row-level BEFORE INSERT OR UPDATE OF session_id,turn_id,durable_writer_marker trigger on `public.messages`. Name/namespace schema pinned at implementation review; reject dynamic search_path or untrusted schema.
- Use SECURITY INVOKER; minimize grants and schema-qualify table references. No dynamic SQL, superuser behavior, session bypass config flag or bulk-trigger disable.
- Function must acquire a transaction-scoped row lock `SELECT id FROM public.sessions WHERE id = NEW.session_id FOR UPDATE` before looking up the durable receipt. Missing Session => fail closed, not a bypass.
- For identity-reclassification UPDATE, also evaluate whether OLD (session_id,turn_id) is durable-owned. If yes and identity/marker is being changed, reject; the output receipt and AssetRefs must not silently refer to a moved row.
- Cross-Session Message reparenting is not observed in current canonical writer callers. Recommend DENY cross-Session identity UPDATE in normal runtime, with explicit owner-reviewed repair/migration path if legitimate use is later identified. This is a potential compatibility policy decision, NOT yet approved.
- For same-Session turn changes, acquire/retain the Session lock first and check OLD and NEW receipt ownership. Content-only edit remains available: trigger only targets identity/marker fields, not generic content update.
- Do NOT implement UNIQUE(session_id,turn_id) on messages; a legitimate new Session may have 2+ initial Messages, then one Assistant response under the same turn.
- Do NOT change 32a receipts, outputs, existing hashes, retention or output-slot tombstones in this slice.

**Allowed state matrix AFTER locking Session, with explicit SQLSTATE categories:**

| Matching receipt for NEW turn | NEW marker | Decision |
|---|---|---|
| absent | NULL | ALLOW legacy-only Message |
| present | S2_DURABLE_V1 | ALLOW authorized durable Message (app still checks owner/admission) |
| present | NULL or unknown | DENY legacy-over-durable (proposed internal SQLSTATE PZ201) |
| absent | S2_DURABLE_V1 | DENY orphan durable marker (proposed PZ202) |
| absent | non-NULL unknown | DENY malformed marker (proposed PZ202) |
| any | identity UPDATE from an existing durable-owned row | DENY reclassification (proposed PZ203) |

Use stable private SQLSTATE only after confirming PostgreSQL validation and SQLAlchemy/asyncpg translation. Error strings MUST NOT expose Session, turn, content, asset metadata, key or SQL credentials. App can sanitize SQLSTATE; unpatched old worker may surface a generic 500 but must not persist an invalid row. Do not claim good transport UX from database rejection alone.

**Conceptual transactional procedure, NOT executable SQL:**
1. For Message INSERT or identity UPDATE, obtain parent Session row FOR UPDATE (direct raw ORM included).
2. On UPDATE, reject moves away from an existing durable-owned (OLD.session_id, OLD.turn_id), including marker stripping. For cross-Session move, deny by default pending owner review.
3. SELECT existence of matching ChatTurnReceipt AFTER the Session lock in the same READ COMMITTED transaction. Re-evaluate after waits; check snapshot visibility by live PostgreSQL tests, not by assumption.
4. ALLOW only receipt+recognized-marker OR no-receipt+NULL. Else raise sanitized exception. A thrown exception must make whole UoW rollback, including incremented sequence and asset edges.
5. A legitimate new Durable writer must claim receipt before inserting stamped Messages; the same transaction sees its own receipt. A legitimate legacy writer must never synthesize a durable marker.

## 4. Lock ownership and race/deadlock graph

**Canonical lock order for FIX-02:** owned Session row -> ChatTurnReceipt -> ChatTurnOutput slot -> Message sequence/insert -> AssetRefs -> one COMMIT. Sequence UPDATE can occur before Message INSERT, but it must remain within the same transaction; no second UoW for marker.
- New Durable request already locks Session first, then receipt; retain existing CanonicalMessageService and TurnReceiptRepository methods.
- New Durable Assistant requires explicit correction: lock/authorize Session BEFORE calling lock_request_for_output. The current receipt-first order is a release blocker. Revalidate Session ownership after acquiring its row lock.
- Unpatched Legacy repository add_message obtains Session row lock through sequence UPDATE; DB trigger re-enters that lock in the same transaction and rejects if receipt exists.
- Unpatched direct ORM INSERT does not update sequence but trigger obtains Session row lock itself. This is essential for R04.
- Old-wins ordering: LEGACY owns Session lock and commits Message -> new Durable waits, claims receipt, discovers historical Message, rolls back receipt. No duplicate.
- Durable-wins ordering: Durable owns Session lock and receipt then inserts stamped Message, commits -> old writer waits, trigger then detects receipt and rejects, rolling back sequence/assets. No duplicate.
- Two different Sessions: do not acquire arbitrary second parent locks in inconsistent order. Restrict/deny cross-Session identity updates until proven safe; direct reparent repair is a separate reviewed operation.
- Future HTTP FIX-01: owner-scoped idempotency key lock BEFORE Session; no new code holding Session should then lock key. This is NOT part of 32b.
- Test PostgreSQL READ COMMITTED transaction visibility after Session wait, deadlock SQLSTATE 40P01, statement/lock timeout 55P03, FK/trigger ordering, trigger recursion, high-contention p95 and process crash cleanup.

## 5. Planned 32b migration/rollout stages (NONE executed)

P2-M0: source, model, D0 and P1 evidence hashes pinned, owner grants + 32a migration head checked. DB preflight HOLD must be resolved on an explicitly approved Test instance; no default/prod/R14 database, no Test Host auto-start.

P2-M1 (candidate source only after separate implementation authority): add nullable marker to Message ORM and a single optional origin parameter in SessionRepository.add_message, reused by CanonicalMessageService durable request and durable Assistant. LEGACY/DIRECT always pass NULL. No second writer; malformed marker fails closed. Keep ENFORCED OFF.

P2-M2 (isolated PostgreSQL Test only): additive nullable column, reviewed trigger function, INSERT and UPDATE trigger, fixed schema ownership and restricted grants. Transactional DDL with lock_timeout/statement_timeout and an audit of pending writes. Runtime adoption remains disabled. Verify exact 32a -> 32b revision path and old ORM compatibility.

P2-M3: test pinned old-code worker and candidate new-code worker in separate OS processes/DB connections; prove both interleavings, direct ORM bypass, rollback and output lock ordering. No shared global Python lock or mock-only tests.

P2-M4: only after independent audit and canonical Issue/release authority, consider coordinated code-then-trigger deployment with old DURABLE writers drained. Old LEGACY-only workers can coexist under trigger; any pre-32b durable worker that omits the marker MUST be drained before trigger activation. Do not permit mixed durable writers without a verified fence.

P2-M5: release gate checks SQLSTATE mapping, Auth/tenant isolation, P1 regression, 32a→32b lifecycle, rollback proof, measured performance and owner approval. No automatic ENFORCED promotion.

The column add (even nullable) and CREATE TRIGGER require PostgreSQL DDL locks; bound lock waits and measure rewrite/contention. Test-only DDL cannot be inferred safe for production.

## 6. Rollback and historical data (fail closed)

- **Runtime rollback** may turn new durable adoption OFF while retaining 32b schema/trigger. This is the safe default, never an automatic destructive downgrade.
- **Schema downgrade 32b→32a** MUST refuse by default if ANY receipt, output, stamped Message or unverified old/new active writer exists. Do not remove the trigger while protected receipts survive: otherwise an old worker could corrupt them.
- Even empty tables are NOT enough if workers can still write during downgrade. Require authorized all-writer drain, exclusive maintenance fence, DB/row count and active-session attestations, and post-downgrade validation. Nonempty receipts require separate reviewed data-retention/migration design, not CASCADE erase.
- Existing pre-32b durable historical Messages may have NULL marker. Do not backfill blindly; treat as historical rows. Trigger guards future identity-changing INSERT/UPDATE, not content-only edits. Existing outputs and tombstone semantics must remain.
- Cleanup of test trigger/function must be explicitly allowlisted and performed only against test-owned objects under the existing exclusive fixture lock. Avoid modifying or weakening se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py guard by accident.
- Manual intervention after interrupted migration: inspect Alembic revision, trigger/function/column ownership and active receipts before retry; never FORCE to a green state.

## 7. P2 verification matrix and evidence gates

| Gate | Required proof | Current |
|---|---|---|
| PG-00 | Valid dedicated Test DSN + role + exclusive lock + empty attestation; sanitized receipts | HOLD (no DSN/opt-ins) |
| SC-01 | Alembic head exactly 32a, 32b linear child; nullable marker; no new unique turn constraint | DESIGNED; baseline graph checked |
| SC-02 | Trigger INSERT decision matrix, unknown-marker and orphan cases; direct SQL | NOT_RUN |
| SC-03 | UPDATE identity/marker bypass R05, OLD and NEW turn checks; content-edit compatibility | NOT_RUN |
| LOCK-01 | Separate OS old/new workers; both transaction orders under READ COMMITTED | HOLD until Test PG |
| LOCK-02 | Durable Assistant Session-before-receipt and no deadlock | SOURCE CHANGE NEEDED; NOT_RUN |
| TX-01 | R08 rollback sequence, Message, AssetRefs and file revision | P1 RED inherited; P2 GREEN NOT_RUN |
| COMP-01 | R03/R10/R11/R12 compatibility; full 20 Durable Writer regressions | P1 inherited PASS; P2 not run |
| MIG-01 | 32a→32b migration with historical Messages/receipts; nonempty downgrade refuses | NOT_RUN |
| PERF-01 | Contention p50/p95, CPU and SQL lock wait against control; threshold set before release | HOLD |
| SEC-01 | DB grants, trigger ownership, SQLSTATE sanitization, foreign Session and credential redaction | REVIEW_PENDING |
| RELEASE | CI exact SHA, independent audit, canonical Issue authority, rollback and merge approval | HOLD |

**SQLite limitation:** P1 R00/R01/R04/R05/R08 run against SQLite and document true baseline violations. A PostgreSQL-only trigger will NOT automatically make raw SQLite ORM tests R04/R05 green. Retain these RED receipts unmodified. Future GREEN must prioritize real PostgreSQL integration or explicitly review a separate SQLite mirror-fence (SQLite has different writer-lock semantics); do not mislabel SQLite failure as passed or water down oracles.

## 8. Integrity, protected files, exit and handoff

At entry, original eight dirty paths were checked against their hashes; preserve them byte-identical:
1. CHECK_POINT_ACTION.md / 6c4ee842e9724e48f67ee8fff55983c259f23d37
2. docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md / 0c49efc6a09e97f58744bd794df1e9dcd8f29f1e
3. docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ACTION_20261118.md / c729fd00e0a3cb3f0139128125957a804899789a
4. docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ADR_20261118.md / 0099ff742029c46f9b87c5b8201dac6bcd5ef471
5. docs/checkpoints/current/MOD01_S2_D0_FROZEN_CONTRACT_20261118.md / 58e9c04e90251caf7d83d513a27a7c69bcbea3f7
6. docs/checkpoints/current/MOD01_S2_FIX02_MIXED_WRITER_RED_FIRST_PLAN_20261118.md / 27f9914ffc76af16c0aa84714650f2867341c1cb
7. docs/checkpoints/current/MOD01_S2_FIX02_P1_RED_BASELINE_20261118.md / 5dd743390685a10bd6e697aadef30810de7ff4a3
8. se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py / 4bd8af3c4c89453d47dc4ea0a71eb621b0d8e1e4

Created only THIS new documentation deliverable and sanitized test-readiness receipt in ignored .test-runtime; no repository source, 32a, 32b, DB schema, host, ENFORCED setting, git stage, commit, merge or push.

**Exit decision:** P2_DESIGN_READY_FOR_REVIEW / PG_TEST_HOLD. No migration source created or executed; no mixed-writer GREEN. Continue only with approved isolated PostgreSQL Test preflight, then source/migration RED→GREEN under proper authority and independent audit.

**Reviewed source pins:** docs/checkpoints/README.md; tools/s2_fix02c_pg_preflight.py; se/tests/architecture/test_mod01_s2_fix02c_pg_guard.py; se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py; se/src/infrastructure/storage/migrations/sql/versions/32a_s2_durable_turn_receipts.py; se/src/application/messages/service.py; se/src/infrastructure/storage/repositories/chat_data/{sessions,turn_receipts}.py; se/src/infrastructure/storage/models/sql/chat_data/{session,turn_receipt}.py; se/src/runtimes/session/runtime.py; se/src/transport/gateway/api/v1/session_router.py.
