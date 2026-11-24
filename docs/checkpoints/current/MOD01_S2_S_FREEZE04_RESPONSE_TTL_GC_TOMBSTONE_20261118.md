# MOD01 S2 — S-FREEZE-04 response parity, Idempotency TTL, GC/tombstone

Artifact: MOD01-S2-S-FREEZE04-RED-GREEN-20261118 / source checkpoint v1
Date: 2026-11-18, Asia/Ho_Chi_Minh
Base HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Parent: docs/checkpoints/current/MOD01_S2_S_FREEZE03_SQLSTATE_GRANTS_LOCK_20261118.md
Authority: source and synthetic/offline test only. No PostgreSQL DDL/GRANT, Main Host replacement, ENFORCED flip, commit, stage, merge, push.
Status: SOURCE_IMPLEMENTED_SCOPED; SCOPED_REGRESSION_PASS; PG_E2E_HOLD; RELEASE_HOLD.

## 1. Trace back / root causes

A. ChatTurnStatusService.find and ChatOutputOutboxDispatcher produced a separately handwritten 200 response. They currently matched for ordinary success, but could drift during further changes; no common authoritative response serializer.
B. FAILED committed outbox event returned an HTTPException detail that the owner-scoped GET /status did not reproduce. POST Idempotency replay also returned the status metadata envelope rather than the original HTTP failure envelope.
C. New chat_request_idempotency keys had no TTL or bounded GC. Deleting key rows would permit a previously used key to mint a new Session/Agent/Tool. Retention must preserve a permanent digested-key/intent anti-replay tombstone unless a separately reviewed purge policy exists.
D. Status replay took the current Auth grant lock but did NOT compare its grant epoch against a claimed receipt. This meant a changed grant epoch could expose terminal metadata. A genuinely unclaimed REQUEST_PERSISTED receipt has no active grant epoch yet and must still serve owner-scoped pending 202.
E. S-FREEZE-03 SQL role review manifest omitted the new single-column tombstone UPDATE privilege needed for maintenance.

## 2. Source change scope

- application/messages/response.py (new): committed_response returns the exact canonical persisted Message response object; failed_detail and expired_key_detail provide safe, deterministic public error details (no SQL, key, or raw exception).
- application/messages/status.py: reuse committed_response; return the FAILED public detail while preserving old /status metadata fields; return owner-scoped 410 IDEMPOTENCY_KEY_EXPIRED as soon as DB time reaches expires_at, even before GC. Recheck current Auth grant ID/organization/epoch under the canonical Member -> Session -> Receipt lock order. Only genuinely unclaimed REQUEST_PERSISTED with no execution/epoch/grant may return pending 202 without an epoch comparison.
- application/messages/outbox.py: reuse committed_response and failed_detail; initial committed/failed result body now shares the same representation with status and duplicate POST.
- transport/gateway/api/v1/chat_router.py: only for POST preflight FAILED and IDEMPOTENCY_KEY_EXPIRED, return the same HTTPException-style detail envelope as the original request. Existing successful 200 replay remains raw committed response; 202 preserves Retry-After and status envelope; explicit GET /status retains owner-scoped metadata and is not silently rewritten.
- application/messages/idempotency.py: one source constant IDEMPOTENCY_TTL_DAYS=7; NULL expiry of pre-32h rows continues historical unlimited key eligibility. Raw keys never persisted.
- infrastructure/storage/models/sql/chat_data/turn_receipt.py: nullable ChatRequestIdempotency.expires_at and tombstoned_at, indexed for bounded maintenance. No shadow store, no backfill.
- infrastructure/storage/repositories/chat_data/turn_receipts.py: new key inserted with database-local SQL expression NOW+7 days (SQLite equivalent for source tests), not an application-worker clock. Existing key lookup performs DB-time expiry check after intent digest comparison and fails with MessageTurnResultExpiredError; it never deletes/reuses the mapping or dispatches Agent/Tool.
- application/messages/retention.py (new): explicit bounded ChatIdempotencyRetention.tombstone_expired(limit=1..100) selects expired mappings in ordered batches FOR UPDATE SKIP LOCKED (SQLite source-only semantics), CAS-updates only tombstoned_at under existing SQL UoW. No scheduler, Message deletion, receipt deletion, output deletion, outbox purge or Agent/Tool execution. Repeated GC is idempotent. Physical key deletion is NOT authorized as it can void the anti-replay fence.
- runtimes/session/runtime.py: preclaim expired key sends status 410 with safe code, preserving attempt provenance. Import missing on first regression was corrected; not a new postclaim terminal.
- infrastructure/storage/sql_contracts/chat_permissions.py: reviewed-only single-column GRANT UPDATE(tombstoned_at) for runtime role and read-only has_column_privilege probe. No actual SQL GRANT executed.
- migrations/sql/versions/32h_s_freeze04_key_retention.py (new): additive linear child of 32g; no PostgreSQL DDL executed, PG downgrade refuses, SQLite downgrade refuses if any TTL/tombstone data survives. No historical mutation of 32b/32d/32f/32g.
- Five previous Alembic head assertions updated narrowly from 32g to 32h with 32h->32g lineage.

## 3. RED-first acceptance ledger

- Initial new offline test suite before code: 4 RED (committed response helper, missing TTL constant, missing expires_at column, missing GC) and 1 preexisting output Message tombstone PASS.
- After source: 5 PASS (successful response parity, new TTL, legacy NULL, expiry before GC, bounded GC tombstone and output Message tombstone).
- Supplemental FAILED/replay parity RED: 3 FAIL (missing status detail and expired-key detail helper). After source: 8 PASS for the expanded source suite.
- Revoked grant epoch RED: status still returned metadata after receipt grant epoch was changed (DID NOT RAISE), fixed by strict current-grant epoch check. Unclaimed REQUEST_PERSISTED regression had to remain 202; stricter unconditional check was corrected to allow that one proof state.
- GC SQL role privilege RED: reviewed manifest omitted UPDATE(tombstoned_at); fixed with a column-only GRANT, no DELETE grant.
- TTL never permits a second Session/turn admission or Agent/Tool execution: mapping remains with digested key, intent, canonical turn identity, even after tombstoning. Intent changes continue to return conflict before expiry disclosure.

## 4. Test evidence, limitations and next gates

Receipts are located in ignored .test-runtime/s_freeze04_20261118.
Earlier:
- green_1.txt: initial 5 PASS / EXIT=0.
- parity_green.txt: expanded FAILED replay tests 8 PASS / EXIT=0.
- migration_final.txt: 14 PASS / 9 inherited Alembic warnings / EXIT=0, source/SQLite only.
- Regression after initial strict status patch exposed 2 real issues: missing MessageTurnResultExpiredError import, and incorrectly denying unclaimed pending status; fixed under RED-first workflow.
- regression_fix.txt: 27 PASS / EXIT=0 (CR02, S-FREEZE03, durability source).
- revoked_replay.txt: 3 PASS / EXIT=0 (expired replay and GC).
- Final S-FREEZE-04 source suite: freeze04_final.txt, **16 passed / 1 inherited Alembic warning / EXIT=0** (15.48s). Includes 32h source contract, PG/SQLite downgrade refusal mocks, owner grant revoke, HTTP 200/FAILED/410 parity, bounded GC, null TTL backwards compatibility and anti-replay.
- Final LEGACY/Durable Writer/SessionRuntime/Gateway SSE: legacy_postfix.txt, **56 passed / EXIT=0** (56.62s).
- Final S2/CR02/S-FREEZE-01/02/03 source regression: source_postfix.txt, **64 passed / 3 inherited Alembic warnings / EXIT=0** (17.74s).
- Final migration source/SQLite receipt: migration_final.txt, **14 passed / 9 inherited Alembic warnings / EXIT=0** (144.03s); no live PostgreSQL contact or DDL.
- Results overlap: do NOT sum test counts into unique coverage. Initial test failure receipts are preserved, not overwritten by claims of initial success.

Risk HOLD:
1. PostgreSQL physical SQL retention migration, least-privilege runtime GRANT (UPDATE tombstoned_at), SQL role metadata, lock behavior/skip-locked and rollback require a dedicated isolated PostgreSQL Test and Owner authority. No DDL was performed.
2. GC is logical anti-replay tombstone maintenance, NOT destruction of persisted Message/receipt/outbox or digested keys. Physical retention/crypto-shred beyond the key window requires a separate explicit retention and data-deletion policy that preserves anti-replay constraints. Mapping will grow until that policy is approved; no unreviewed automatic pruning.
3. SQLite cannot attest multiworker, trigger ordering, READ COMMITTED, clocks, COMMIT vs revoke, crash/restart, HTTP/SSE real socket behavior or external Tool exactly-once.
4. Legacy NULL expires_at rows never expire automatically by design, protecting prior contracts. A future owner-approved policy could migrate them with a separately designed cutoff, never an implicit backfill.
5. S-FREEZE-01/02/03 live integration, ENFORCED activation and PostgreSQL E2E continue to be held.

## 5. Worktree controls

Before source work, 62 preexisting dirty file entries were SHA256-pinned in ignored .test-runtime/s_freeze04_20261118/baseline.json (snapshot file SHA256 9e48920d0455a165aca8acb27817ca8075e2210c631ffb46bca91ffa96bf30b3). Final byte comparison: **49/62 unchanged; 13/62 modified exclusively in related source/tests; zero unrelated dirty files changed or missing**. Four pre-existing migration sources 32b/32d/32f/32g remain SHA-identical. New untracked 32h, response.py, retention.py, S-FREEZE-04 tests and this checkpoint. **AST 17 PASS; git diff --check EXIT=0; HEAD dc123e92 unchanged; git staging empty**. No stage/commit/merge/push, live PostgreSQL DDL/GRANT, ENFORCED flip or Main Host replacement.

**Exit:** S_FREEZE04_SOURCE_SCOPED_PASS / PG_E2E_AND_PHYSICAL_PURGE_HOLD / ENFORCED_OFF / RELEASE_HOLD.
