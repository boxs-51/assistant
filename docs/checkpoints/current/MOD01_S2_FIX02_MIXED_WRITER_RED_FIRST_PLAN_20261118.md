# MOD-01 S2 post-audit FIX-02 — Mixed LEGACY/Durable writer RED-first test design

**Artifact:** MOD01-S2-FIX02-RED-DESIGN-20261118 / v1.0
**Date/timezone:** 2026-11-18 / Asia/Ho_Chi_Minh
**Source HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**State:** TEST_DESIGN_READY / TESTS_NOT_IMPLEMENTED / NOT_RUN / PG_LIVE_HOLD / ENFORCED_OFF
**Design authority:** MOD01_S2_D0_FROZEN_CONTRACT_20261118.md; this plan alone cannot authorize implementation, SQL DDL, production rollout, merge or Main Host change.
**Protected working tree:** preserve the four original dirty files byte-for-byte, with no Git reset, stage, commit or push.

## 1. Root cause, existing code and reuse-first hooks

Trace: Gateway/Workflow admission -> SessionRuntime._persist_admitted_request -> CanonicalMessageService.persist_request_messages(durable_turn True/False) -> TurnReceiptRepository -> SessionRepository.add_message -> messages/asset refs. Assistant writes enter CanonicalMessageService.persist_message; Session regenerate has a direct SessionRepository fallback.

Source evidence:
- se/src/application/messages/service.py: legacy request branch calls add_message without inspecting ChatTurnReceipt; durable branch locks Session/receipt and rejects prior legacy Message; legacy persist_message also permits Message insert without mandatory receipt fencing.
- se/src/infrastructure/storage/repositories/chat_data/sessions.py: add_message UPDATE sessions.next_message_sequence then INSERT Message.
- se/src/infrastructure/storage/repositories/chat_data/turn_receipts.py: ensure_owned_session, claim_request, existing_message_for_turn, lock_request_for_output; reuse rather than duplicating.
- se/src/infrastructure/storage/models/sql/chat_data/session.py: Message UNIQUE(session_id,sequence), no origin field; receipt/output schemas live in turn_receipt.py.
- se/src/transport/gateway/api/v1/session_router.py: conditional direct add_message, which future application-only checks cannot guarantee old workers obey.
- Existing tests: se/tests/architecture/test_mod01_s2_fix02c_durable_writer.py, test_mod01_s2_fix02c_durable_runtime.py, test_mod01_s2_fix02c_pg_guard.py, se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py (explicit opt-in), test_mod01_s2_durable_turn_migration.py, and se/tests/architecture/test_f4_message_asset_integration.py UoW fixture.

The invariant is NOT one Message per turn: legitimate initial history and assistant output can contain multiple rows under one turn. Reject only unauthorized LEGACY insert/update into a turn with committed or in-transaction matching durable receipt.

## 2. Planned test files and protected test environment

1. New test-only architecture selectors: se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py. Check source/schema future marker/trigger contract, existing SQLite LEGACY-only control and per-turn Message cardinality. Do not falsely claim SQLite proves PostgreSQL trigger/row locks.
2. New opt-in non-auto-discovered integration file: se/tests/integration/mod01_s2_fix02_mixed_pg_red_oracles.py. Import and extend existing isolated_postgres() only after its fixture DDL allowlist, ownership and cleanup explicitly support the new owned trigger/function/marker. Never weaken the existing table/FK whitelist.
3. Two actual Windows worker processes: OLD worker loaded from an immutable source snapshot of dc123e92, running unpatched CanonicalMessageService legacy path/SessionRepository.add_message; NEW worker loaded from candidate post-fix source, running Durable request/output. Separate process imports, independent DB connections and SQL transactions. A same-process call of durable_turn=False is a useful baseline but NOT a cross-version old-binary proof.
4. PostgreSQL preflight gates inherited unchanged: only approved EMPTY dedicated S2 database, loopback port 55000-55999, non-superuser owned role matching s2_fix02c_ namespace, no prod/R14/default database, opt-in env S2_FIX02C_PG_TEST_ENABLED=1, REQUIRE_BACKEND=1 and restricted DSN; exclusive advisory lock; attest schema empty before fixture DDL; remove only fixture-owned trigger/function/tables; verify no residual objects. Never start/reconfigure Main/Test Host to make tests run.
5. All test fixture data synthetic; no live signed URLs, token keys, PII or actual external Provider/Tool calls. Use bounded statement_timeout/lock_timeout. Fail closed if worker identity/version, backend attestation or cleanup ownership cannot be proved.

## 3. RED-first baseline and case matrix (not executed)

| ID | Scenario / interleaving | Expected invariant after fix | RED expectation at dc123e92 |
|---|---|---|---|
| R00 | Durable request COMMIT then unpatched LEGACY request same Session+turn | Old write rejected, exact original receipt and Message counts unchanged | FAIL: legacy path can append duplicate |
| R01 | Durable request+output committed then unpatched LEGACY Assistant output same turn | Old output rejected, final slot/message unchanged | FAIL: legacy persist_message can append |
| R02 | Durable worker holds Session lock before COMMIT; OLD begins write and waits | After Durable commits, OLD rejected and SQL transaction rollback | FAIL or demonstrates unfenced second commit |
| R03 | OLD takes Session row lock first, writes and COMMITs; NEW then claims same turn | NEW raises legacy-collision and rolls back receipt, no duplicate | Expected BASELINE CONTROL PASS; must stay green |
| R04 | OLD INSERT via direct ORM (no SessionRepository sequence update) after durable receipt | DB trigger protects direct writer, not just app path | FAIL: no hard DB fence |
| R05 | INSERT ordinary legacy Message then UPDATE its session_id/turn_id to durable-owned turn | Database rejects turn reclassification | FAIL: existing schema has no reclassification fence |
| R06 | New Durable marker without existing receipt in DB | Reject orphan marker; no Message or AssetRefs | TEST_AFTER_SCHEMA; baseline cannot encode marker |
| R07 | Receipt exists, marker omitted/null/unrecognized | Fail closed irrespective of caller and engine cache | FAIL for absent marker fence |
| R08 | Old worker denied, including sequence increment before rejected INSERT | Session.next_message_sequence unchanged; no Message/AssetRef and no partial commit | FAIL: old insert currently commits |
| R09 | OLD wins, NEW tries to write AssetRefs + receipt and hits collision | No new receipt/message/assets; previous legacy remains | Existing collision control, enforce rollback |
| R10 | Multiple LEGACY Messages with same turn, NO receipt | All accepted; sequence monotonic and unique | Compatibility control PASS |
| R11 | Durable initial 2+ Messages with same turn; later legitimate durable Assistant | N authorized Messages retained; one receipt/one final output | Compatibility control PASS |
| R12 | Same Session, different legacy turn while another turn is durable | Different-turn legacy allowed; no false positives | Compatibility control PASS |
| R13 | Two concurrent worker processes across both arrival orders, repeated many times | Exactly one winning mode per contested turn; no deadlock/timeouts except bounded expected lock waits | Untested on baseline; expected failure on durable-first |
| R14 | Foreign Session/owner or deleted/reclaimed Session on both code paths | Fail closed; no receipt disclosure/new Message | Owner/regression + new SQL race checks |
| R15 | Trigger-related SQL error / abort before COMMIT, including duplicate asset content | Entire UoW rolled back; typed/sanitized response; never false HTTP/SSE success | Mixed writer not yet protected |
| R16 | PostgreSQL trigger/marker migration from 32a, old ORM insert on legacy-only turns | Nullable marker compatible, no effect on legacy-only traffic | Schema design control, migration NOT IMPLEMENTED |
| R17 | Nonempty receipt/output data and downgrade attempt | No unsafe DROP trigger/marker or receipt loss; explicit HOLD | Downgrade design control |
| R18 | Two-worker trigger overhead, Session contention, lock upgrade/flush ordering | Bounded measured p50/p95 and zero unexplained deadlock; thresholds chosen before release | No measurement at baseline |

RED admission rule: Before implementation, run R00/R01/R04/R05/R08 against exact baseline and capture a *reproducible assertion failure*. R03/R10/R11/R12 are pre-existing safety controls that may PASS on RED baseline; do not fabricate failure to force all cases red. R06/R16/R17 require schema candidate and are NOT_RUN until that exists.

## 4. Mandatory SQL transaction witness and assertions

Run each contested case with two separate PostgreSQL connections (and cross-version cases with two OS process IDs), READ COMMITTED, independently controlled BEGIN/COMMIT barriers. Record backend PID, process ID, transaction ordering, row-lock wait and result without connection strings/secrets.

For every scenario read back in a fresh THIRD connection:
- Exact (session_id,turn_id) count and role/content identity of Messages. For a simple one-user request winner: expected 1 initial Message; for two initial Messages: expected 2; for valid final response add exactly one Assistant Message. Never assert all turns have one Message.
- ChatTurnReceipt uniqueness and request_message_count/state, ChatTurnOutput (session_id,turn_id,slot) uniqueness and retained message_id, with no misplaced tombstones.
- sessions.next_message_sequence exactly equals successfully allocated canonical sequence total; rejected transaction cannot consume sequence or produce gaps caused by failed transactional increment.
- FileReferenceRecord/Message asset references have no orphan edges from a rejected Message; no duplicate canonical AssetRef additions.
- Transaction isolation: uncommitted receipt must not be falsely visible as committed success, and after the winning commit the losing writer must fail before any of its writes COMMIT.
- PostgreSQL raised SQLSTATE should be specific, sanitized and deliberately mapped at the application boundary. Do not depend on raw DB exception body as client contract.
- No extra Context/Agent dispatch and no false HTTP/SSE success from rejected attempts; complete transport proof belongs to FIX-03 separate gate.

For crash/forced-stop test, prove rollback and release of Session lock after the OS process exits; distinguish DB rollback from lost response/event delivery. Use time bounds and independent PID/port/SQL snapshots, never a mock-only lock.

## 5. Prospective schema/trigger acceptance (NO DDL now)

Candidate 32b additive marker nullable on messages; new Durable request/output Message insertion passes explicit recognized marker within the existing UoW. OLD binary omits marker and remains free to write turns with no receipt. The trigger locks parent Session FOR UPDATE before testing receipt, rejecting:
A) missing/unrecognized marker when receipt exists; B) recognized marker when no receipt exists; C) UPDATE that changes Session/turn/marker to violate A/B.
Re-check old-first and durable-first interleavings on real PostgreSQL; READ COMMITTED row visibility and lock ordering are critical. Validate no unexpected trigger recursion or deadlock from ORM flush and FK behavior.
The marker is NOT security proof against privileged SQL access; review role grants and direct SQL writer inventory. Benchmark legacy-only and durable request inserts against pre-trigger baseline; freeze an explicit permitted latency regression and timeout budget BEFORE rollout, not after observing results.
Do not remove trigger while any protected receipts exist. Migration rollback and retention require explicit owner review and proof.

## 6. Planned RED/GREEN and gates (all NOT_RUN this task)

- Phase P0: independently inspect candidate source SHA and record four dirty-file hashes; validate approved Test DB identity/readiness; no changes to Main, ENFORCED or upstream proposal.
- Phase P1 RED: add baseline-failing R00/R01/R04/R05/R08 tests; confirm old commit, expected failures, good safety controls and zero fixture leakage. Separately freeze reference OLD-worker snapshot SHA and process identity.
- Phase P2 GREEN, only after approved source implementation: marker + SQL trigger/app checks in one reviewed migration/UoW; run all R00..R18 with 2+ real workers; test lock/restart/rollback/performance; preserve original negative oracles.
- Phase P3 integration gates: re-run existing durable writer SQLite suite and PG fixture tests, Gateway/Session owner/Auth and asset tests; exact source SHA/exit code/evidence archived; independent audit. CR-02, outbox, HTTP idempotency and execution owner remain separate HOLDs.
- Phase P4 release: Owner/canonical Issue authorization, reviewed migration/rollback, worker compatibility matrix, freeze gate and explicit ENFORCED rollout decision; no automatic merge/deploy.

**Recommended selectors after files are implemented (NOT executed here):**
  - python -B -m pytest -q se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py
  - python -B -m pytest -q se/tests/integration/mod01_s2_fix02_mixed_pg_red_oracles.py (only in verified isolated S2 PG test)
  - Existing test_mod01_s2_fix02c_durable_writer.py and mod01_s2_fix02c_durable_pg_red_oracles.py must remain in regression set.

## 7. Risks/HOLD and exit

Risk: INSERT trigger can contend on Session row, and direct SQL or ORM UPDATE pathways can bypass a too-narrow fence; validate full writer inventory. An unpatched worker may turn a trigger exception into generic 500; that is fail-closed for DB invariants, not proof of safe transport UX. Trigger+marker is a compatibility discriminator, not a grant; database superuser or disabled triggers are outside its guarantees. New HTTP retry key, execution provenance, CR-02 transactional revoke, outbox/restart and exactly-once Tool side effects are NOT fixed by FIX-02.

**Status:** TEST_DESIGN_READY only; 0 new tests implemented, 0 new tests run, 0 DDL executed, no S2 PostgreSQL Test readiness. D0 frozen design and post-audit upstream dirty ADR remain distinct. Require independent review and normal implementation authority before source changes.
