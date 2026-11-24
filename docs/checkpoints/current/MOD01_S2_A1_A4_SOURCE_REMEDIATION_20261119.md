# MOD01 S2 — A1–A4 RED-first source remediation

Date: 2026-11-19, Asia/Ho_Chi_Minh
Artifact: MOD01-S2-A1-A4-SOURCE-REMEDIATION-20261119 / v1
Base HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Branch: feature/mod01-s2-server-default-red-first
Parent: MOD01_S2_S_FREEZE04_RESPONSE_TTL_GC_TOMBSTONE_20261118.md
Authority: Owner approved source A1–A4 only; no live PostgreSQL E2E, SQL DDL/GRANT, ENFORCED flip, Main Host replacement, merge or push.
Verdict: SOURCE_SCOPED_PASS / SECURITY_AND_KEY_ROTATION_HOLD / PG_MULTIWORKER_HOLD / RELEASE_HOLD.

## Protected baseline

67 pre-existing dirty/untracked files SHA-256 pinned in ignored .test-runtime/a1_a4_remediation_20261119/baseline.json, file hash b5c5e3273683c209f933d2ef06496052173f84af478f67e08a608b6508d0bbbf. Initial 66 Git status entries. Preserve unrelated bytes; do not stage or commit. HEAD unchanged.

## A1: execution ownership

RED: old worker with same execution_id retrieved new Chat epoch after R12-F2 takeover. Added repository/service fence prohibiting any ordinary claim_execution on a receipt carrying recovery_claim_id. R12->Chat activation CAS remains the only path to a new epoch. Recovered persist_message and persist_execution_terminal now require the server-caller's claim ID, lease generation and owner instance ID; verify with shared require_matching_r12_caller comparator AND authoritative active R12 SQL lease before Session/Receipt CAS and commit. No second lease owner. Positive R12 fixture now supplies authentic activation witness.
Test: initial 1 behavioral RED; A1 plus S-FREEZE-02 11 PASS, offline SQLite. Real R12 multiworker/Agent physical continuation still HOLD.

## A2: security boundaries

RED: Gateway preflight and GET status leaked raw SQLAlchemy DBAPIError with query/params for 42501/40P01/PZ204. Both reuse the S-FREEZE-03 classify_sql_failure function, exposing only fixed status/code. Legacy transport unchanged.
RED: durable Agent selection/resolver exceptions could escape preclaim as str(exc). Sanitize advanced lane from the earliest trusted server route marker; bound HTTP status and code. Keep existing LEGACY failure behavior.
RED: EventDispatcher DLQ duplicated input event payload, exception message and stack traceback. It now preserves only diagnostic name/id/handler/type, and constant redacted fields. Error logs no longer emit raw SQL/stack; existing DLQ envelope keys remain but payload shape intentionally narrowed. Consumers needing full failed_event need compatibility review.
Review-only SQL grants are NOT applied. Members grant epoch / Agent lease generation privileges, SECURITY INVOKER functions and revoke-vs-commit still P1/HOLD.

## A3: HTTP/SSE and response parity

RED: existing SSE replay returned JSONResponse. New opt-in durable SSE replay emits a single canonical Message content delta + DONE when committed, pending frame WITHOUT DONE for 202, and safe failed frame + DONE for persisted FAILED. Real LF LF framing RED first (literal backslash-n was wrong), then GREEN. No new Agent/Tool execution; original provider chunk timing is not reconstructible.
RED: tombstoned output RESULT_EXPIRED lacked public HTTP 410 detail and POST parity. Shared expired_result_detail() now provides stable error and preflight returns same HTTP error envelope as GET status metadata.
HMAC remains HOLD: current key digest is unkeyed SHA-256. Before production opt-in, require separately supplied server HMAC secret and approved key IDs, rotation, dual lookup for old SHA records, mixed-version anti-replay and migration. Do not silently reuse JWT/session secret or invalidate existing key mappings.
Provider model, token usage and original chunk metadata are NOT persisted completely by current canonical Message. Full byte-for-byte response parity remains HOLD until versioned response schema review.

## A4: TTL and bounded tombstone

RED: when the seven-day key TTL expired, RUNNING and WAITING_FOR_CONNECTION returned 410 despite active executions. Current owner+grant+epoch-validated status returns 202 for REQUEST_PERSISTED, RUNNING and WAITING; expired keys still cannot enter a new Agent/Tool admission. Once terminal FAILED/OUTPUT_PERSISTED, expired keys return 410.
GC joins canonical receipt and only tombstones expired terminal rows in bounded batches, preserving mapping/intent digest and preventing re-admission. No physical deletion or background scheduler.
Existing TTL/GC tests were updated to create actual FAILED terminal receipts before expecting 410. New active RUNNING/WAITING tests prove 202 -> terminal 410 -> tombstone. PostgreSQL locking and storage growth HOLD.

## Evidence and limitations

A1/A2/A3/A4 behavioral RED evidence observed. Source aggregate .test-runtime/a1_a4_remediation_20261119/a_suites_latest.txt: 67 PASS, 2 inherited Alembic warnings, EXIT 0. Legacy/Durable Writer/Gateway/CR-02 .test-runtime/a1_a4_remediation_20261119/legacy_final.txt: 65 PASS, EXIT 0, recorded before last A2 earliest-selection change; that change subsequently passed 3/3 focused A2 and is covered by latest 67-source suite. Counts overlap; do not add as unique test coverage.
No real PostgreSQL transaction/concurrency, R12 crash/lease transfer, HTTP socket, outside Tool, HMAC rotation, DB migration/GRANT, Main Host or ENFORCED changes.

## Remaining P1 blockers for Owner decision

1. A1 actual R12 client callback proof propagation, multiworker takeover and F2/F3 bridge composition remains OFF.
2. A2 outbox currently waits on EventBus.publish while SQL owner/receipt/outbox locks are held; moving publication outside locks without a durable claim lease can expose races. Design and independently test a two-phase delivery lease/ack before refactor.
3. A2 SQL privileges and trigger lock ordering need least-privilege reviewed runtime/mutator roles and real PG revoke-vs-output COMMIT tests.
4. A3 versioned HMAC key provisioning/rotation and preexisting digest migration, plus canonical metadata/model/usage parity, are not source-complete.
5. A4 physical retention/crypto-shred and terminal-only GC throughput/storage budget need a separate safe retention policy.
6. EventDispatcher DLQ subscriber compatibility must be checked before production.
No code freeze/merge/release decision granted. A1–A4 are source remediations with explicit integration blockers.
