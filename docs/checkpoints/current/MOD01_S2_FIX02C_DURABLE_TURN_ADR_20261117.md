# ADR MOD-01 S2-FIX-02C-DURABLE-TURN — Transactional Chat Turn Ownership

**Document ID:** MOD01-S2-02C-DT-ADR
**Version:** 0.1 / design proposal
**Date:** 2026-11-17 (Asia/Ho_Chi_Minh)
**Status:** PROPOSED — NOT APPROVED FOR PRODUCTION MIGRATION
**Author role:** Engineering architecture / evidence collection
**Source code SHA:** 7fe1980632b9ebfe3fa6b94a9019005718e5135e
**Owner:** Session/Message application authority; migration and merge require separate Owner authorization
**Scope:** additive schema, SQL transaction owner, replay/deduplication/rollback contract and gated PostgreSQL acceptance. No production edits in this design slice.

## 1. Verified AS-IS, traced from result back to caller

- HTTP/SSE Gateway emits transport.event.request_received with server-created turn_id and authenticated Identity. EventDispatcher schedules independent events and handlers concurrently, with optional event_id cache. Its cache is not a durable transaction fence.
- WorkflowRuntime is the Chat ingress owner. It checks Agent policy/manifest/authorization, mints an in-process one-use ticket and issues chat.command.persist_admitted.
- SessionRuntime consumes the ticket and calls CanonicalMessageService.persist_request_messages. SQL ownership and asset checks are performed in the service's UnitOfWork. Workflow then builds Context and Agent execution from session.event.loaded.
- On request, CanonicalMessageService calls SessionRepository.add_message for every admitted delivery. On provider.chat.responded and provider.stream.completed, SessionRuntime calls CanonicalMessageService.persist_message, which also calls add_message for each delivery.
- The SQL Message model has UNIQUE(session_id, sequence), but turn_id is a nonunique index. Historical 5b_conversation_temporal_contract migration deliberately permits multiple Message rows for one turn (user + assistant, potential history and multiple outputs).
- RED evidence at commit 6df626ee5f1e030ff5011c344f98d3556abbd19e: 6 reproducible failures, including duplicate request and Assistant messages in real SQLite, two independently admitted copies of one turn, and grant revocation while the writer is blocked. Existing controls prove single-ticket replay, pre-consumption revoke and simulated stop fail closed.
- Existing SQL/Alembic head verified read-only: 31t_direct_terminal_permission. No new production schema exists for chat_turn_receipts or chat_turn_outputs.

## 2. Decision D1: one transactional authority, not a gateway memory lock

**Choose:** A dedicated *durable* per-turn request receipt plus per-output slot receipts, owned by CanonicalMessageService and repositories in the SAME SQL transaction as Session/Message/asset references. Keep Workflow's one-use ticket as a non-durable pre-admission control; do NOT reuse it as the SQL receipt.

**Rejected:**
- UNIQUE(session_id, turn_id) on messages: rejects a legitimate user and assistant Message in one turn.
- An asyncio.Lock, process cache, EventBus processed_event id or TTL dictionary: process-local, susceptible to restart/multiworker and independent re-admission.
- An authorization-only subscriber: EventDispatcher uses asyncio.gather, so a sibling handler cannot order SQL writes.
- Duplicate checks before SQL commit without a unique index: classic time-of-check/time-of-use race.
- Reusing Agent task resume claims as Chat turn receipts: separate owner, lifecycle and correlations; would couple Chat persistence to Agent-specific execution schema.
- SELECT FOR UPDATE without unique claim insertion: does not protect a missing row in READ COMMITTED.

## 3. Proposed SQL schema — illustrative PostgreSQL DDL, NOT executed

Names, column types and indices below are proposals. A future reviewed Alembic migration must implement a portable equivalent (SQLite fixture for local tests, PostgreSQL for production) and use the THEN-CURRENT Alembic head; do not hardcode a migration head at implementation time.

```sql
-- New table; request owner/receipt is independent of message sequence.
CREATE TABLE chat_turn_receipts (
    session_id VARCHAR(255) NOT NULL
        REFERENCES sessions(id) ON DELETE CASCADE,
    turn_id VARCHAR(255) NOT NULL,
    owner_user_id VARCHAR(255) NOT NULL, -- immutable owner binding, no user-FK deletion blocker
    request_hash CHAR(64) NOT NULL,
    policy_fingerprint CHAR(64),
    canonical_version SMALLINT NOT NULL DEFAULT 1,
    request_message_count INTEGER NOT NULL DEFAULT 0
        CHECK (request_message_count >= 0),
    state VARCHAR(24) NOT NULL
        CHECK (state IN ('REQUEST_PERSISTED','RUNNING',
                        'OUTPUT_PERSISTED','FAILED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (session_id, turn_id)
);
CREATE INDEX ix_chat_turn_receipts_owner_state
    ON chat_turn_receipts (owner_user_id, state, updated_at);

-- One logical Assistant output slot; not a global UNIQUE on turn_id.
CREATE TABLE chat_turn_outputs (
    session_id VARCHAR(255) NOT NULL,
    turn_id VARCHAR(255) NOT NULL,
    output_slot VARCHAR(128) NOT NULL, -- e.g. 'assistant.final.0'
    response_hash CHAR(64) NOT NULL,
    message_id VARCHAR(255)
        REFERENCES messages(id) ON DELETE SET NULL, -- keep replay tombstone on retention
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (session_id, turn_id, output_slot),
    UNIQUE (message_id),
    FOREIGN KEY (session_id, turn_id)
        REFERENCES chat_turn_receipts(session_id, turn_id)
        ON DELETE CASCADE
);
```

**Identity and uniqueness:**
- (session_id, turn_id) is the unique REQUEST claim, scoped to the Session. A foreign owner never sees receipt contents: Session owner verification occurs inside the same transaction before claim/replay lookup.
- (session_id, turn_id, output_slot) is the unique Assistant output claim. Stable slot identifiers are determined by the provider turn protocol, NOT by a retried transport event_id. The first terminal assistant response is assistant.final.0; multi-output steps require explicit documented ordinal/phase.
- There is no unique constraint on Message.turn_id. Existing Message sequence and multiple messages per turn stay valid.
- request_hash is SHA-256 over a *canonical, versioned, server-derived effective request* (owner, normalized persisted messages, validated routing parameters and approved policy fingerprint). No raw request body, secrets or signed URLs in the receipt. Define exact canonical bytes with test vectors before writing the migration; avoid JSON default=str nondeterminism. Owner binding intentionally has no direct users FK: Session row controls access, and adding a restrictive FK could block existing user-deletion semantics. Session deletion cascades its receipts.
- policy_fingerprint may be NULL for LEGACY/DIRECT; this is not an entitlement epoch. A hash alone cannot serialize revoke/commit.
- output response_hash uses the canonical persisted response (role + content + output slot + canonical version). A changed response for the same slot must fail closed, never silently overwrite. On explicit Message retention/delete, message_id may become NULL while the output receipt stays as a replay tombstone; return REPLAY_RESULT_EXPIRED, never recreate the deleted Message. During successful new output insertion, application logic requires a non-NULL message_id in the committed transaction.
- Existing sessions and historical messages remain untouched. No automatic backfill can reconstruct full original request provenance for legacy turns.

## 4. Transaction protocol and ordering (proposed)

**Request phase, one SQL UnitOfWork (READ COMMITTED):**
1. Retain Gateway/Workflow trusted admission ticket checks. At the SQL boundary, verify the authenticated owner; atomically create the Session if absent using a conflict-safe insert, or SELECT Session FOR UPDATE. If the current Session owner does not match, deny without writing receipt/message/asset. A concurrent owner claim/delete must serialize on the same Session row.
2. Compute canonical request_hash before claiming; validate input and asset ownership with existing CanonicalMessageService/AssetRepository as appropriate. Begin the UoW transaction; issue INSERT INTO chat_turn_receipts ... ON CONFLICT DO NOTHING RETURNING with PRIMARY KEY (session_id, turn_id). PostgreSQL unique index waits for an uncommitted competitor; then query the committed row SELECT ... FOR UPDATE.
3. If a committed receipt exists: owner mismatch -> deny; same hash/version -> REPLAY_SAME (no new Message, asset reference or Agent dispatch); different hash -> new typed MessageTurnConflictError (proposed code TURN_PAYLOAD_CONFLICT, HTTP 409, generic nonleaking body). Never mutate prior accepted payload. This exception and transport mapping are NOT implemented in this design slice.
4. If this transaction won the claim: write all admitted request Messages and canonical asset references via existing SessionRepository and AssetRepository; set request_message_count and state REQUEST_PERSISTED; UoW.commit() once. A thrown exception before commit rolls back Session creation, receipt, messages and asset edges together.
5. Return a typed outcome (CREATED / REPLAY_SAME / CONFLICT / DENIED) to SessionRuntime. Only CREATED may emit an execution-start signal. REPLAY_SAME either returns cached durable response when output exists or a deterministic in-progress/correlated reattach result. Do NOT start another Agent execution. Choosing HTTP 202 vs 409 for in-progress is a separate transport decision.
6. Session.event.loaded and further Context/Agent work are dispatched ONLY after successful commit, not from uncommitted SQL state.

**Assistant output phase, second SQL UnitOfWork:**
1. Correlate Session, turn_id and stable output_slot. Require existing request receipt and Session owner. Lock the PARENT chat_turn_receipts row SELECT ... FOR UPDATE, then inspect chat_turn_outputs for this slot. The parent lock serializes independent worker attempts for the same turn even when the output slot is initially absent.
2. If output exists with the same hash, return replay without inserting another Message. If the hash differs, raise a typed conflict. If output exists with NULL message_id (retention tombstone), return REPLAY_RESULT_EXPIRED, never recreate the deleted message.
3. If no output exists under the parent lock: persist canonical Assistant Message and asset references, INSERT chat_turn_outputs with the newly allocated non-NULL message_id and response_hash, update the parent receipt state, commit once. The unique output key is a secondary SQL fence; transaction rollback removes every candidate side effect. Do not publish before COMMIT.
3. For SSE, a whole assembled final response maps to a stable final output slot. Stream deltas alone are non-durable progress; after a crash, do not claim replay of exact token-by-token streaming without an additional durable stream/outbox contract.

**Crash/output dispatch caveat:** Durable Message receipts prevent repeat SQL side effects but do not guarantee exactly-once external provider/tool invocation or timely postcommit event delivery. A transactional outbox with unique (session_id, turn_id, phase) and a durable execution lease is a follow-up design dependency for end-to-end replay/resume. Until then, a committed but not dispatched request must be classified RECOVERY_REQUIRED/HOLD rather than blindly re-running tools.

## 5. Migration and coexistence plan

**Proposed additive migration (no migration file created in this slice):**
- Re-check current Alembic head and repo topology. Current observed head is 31t_direct_terminal_permission; that is a SOURCE observation, not authority to create 32a automatically.
- Introduce ORM metadata and Alembic upgrade for exactly the two new receipt tables, constraints and owner-state index. No modifications to messages.turn_id, existing Session sequencing, existing Agent tables, or source project files. Backward compatibility must be explicitly pinned in tests.
- Keep feature flag disabled by default. New writes adopt receipt protocol only after schema presence + migration completion + owner/grant gates; legacy persisted conversations retain existing format/readability. Direct/Legacy behavior remains unchanged until separately approved policy decision.
- Expand/verify migration on isolated SQLite and a dedicated clean PostgreSQL DB; then run supervised staging cutover with database backup/restore rehearsal and rollback plan. Never auto-apply from application startup.
- If upgraded schema exists but feature is OFF, leave tables unused; rollback runtime to previous code is schema-compatible. To downgrade schema itself, require feature OFF, drained writers/replayers/outbox, no active receipts or unresolved dependent outputs, backup verified, and exact release evidence. **Never DROP a table containing accepted receipts just to make downgrade succeed.** If receipt data exists, downgrade is HOLD and use forward fix.
- Read-only migration preflight must detect drift/duplicate Alembic heads, table/constraint mismatch, FK types and failed interrupted upgrade. On PostgreSQL, Alembic transactional DDL should commit atomically; on SQLite, validate batch migration separately.

**Transaction rollback matrix:**

| Crash/fault boundary | Required durable result | Recovery |
|---|---|---|
| Admission rejects before SQL | 0 Session/Message/receipt/asset writes | sanitized correlated terminal |
| Before receipt INSERT | no writes | safe retry |
| Receipt inserted but Message write fails before COMMIT | all transaction writes rollback | safe retry |
| Asset edge fails before COMMIT | no partial edge/message/receipt | safe retry |
| Unique-claim competitor commits | exactly one owner | loser sees committed hash and replays/conflicts |
| After request COMMIT, before event dispatch | one request receipt + Messages | durable recovery/outbox required, no blind rerun |
| During external Agent/Tool execution | request persists, external effects uncertain | execution lease/outbox HOLD, not just SQL idempotency |
| Output Message + receipt before COMMIT fails | neither side visible | safe output retry |
| Output COMMIT then duplicate delivery | one Message/one output slot | same output hash returns replay |
| Owner/session deletion or claim concurrent | row lock/re-check maintains owner boundary | deny or retry after rollback |
| Operator schema downgrade with live receipts | downgrade refused | backup/forward repair |

## 6. Revocation-vs-commit dependency (CR-02) — NOT solved by D1

Existing AuthorizationService rechecks grant before entry and again before Agent execution. RED test demonstrates revocation AFTER the precommit check but BEFORE database COMMIT may still leave a persisted Message. For strict revoke-wins semantics, the grant authority must supply a monotonic authoritative epoch and serialize a lock/verification in the SAME database transaction or an equivalently strong transactional decision point. A Python callback, SHA file or in-process grant cache is not sufficient across processes.

Proposed CR-02 decision options:
- Option A (simpler): authorize at pre-transaction and allow the in-flight request to finish; revocation forbids subsequent Agent/Tool execution after its own recheck. Persistence is not retroactively rolled back. This is NOT the original strict RED oracle.
- Option B (strict): canonical SQL grant epoch and lock tied to the same transaction, with explicit ordering relative to revoke COMMIT. Revoke-before-request-COMMIT must prevent stale writes; begin/commit order and owner changes must be specified and tested.
- **No decision made in this ADR.** Require Owner approval for policy semantics before changing CR-02. Strict revoke-vs-commit RED remains OPEN, not silently waived or reclassified.

## 7. Test design and PostgreSQL safety

**Test artifacts:**
- tools/s2_fix02c_pg_preflight.py: pure read-only readiness with redacted results, no DB connection.
- se/tests/architecture/test_mod01_s2_fix02c_pg_guard.py: positive/negative DSN policy tests; no credentials disclosed.
- se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py: explicit opt-in integration oracles (non-test_ name).
- Existing se/tests/architecture/mod01_s2_fix02c_red_oracles.py: 6 committed SQLite/fake-UoW RED acceptance cases.

**Opt-in environment:** S2_FIX02C_PG_TEST_ENABLED=1; S2_FIX02C_PG_REQUIRE_BACKEND=1; S2_FIX02C_PG_TEST_DSN must be postgresql+asyncpg on loopback with explicitly dedicated high port 55000–55999 and database/role names s2_fix02c_[a-z0-9_]{6,}. Never use existing Assistant, R14, default postgres, remote database or shared user database.

The live PostgreSQL fixture refuses DDL unless:
1. Actual database, role, database owner and loopback server address match DSN.
2. Dedicated nonprivileged role is not SUPERUSER/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS.
3. Advisory exclusive lock acquired and database contains **zero** user objects across tables, views, functions, types, extensions and non-system schemas.
4. No unexpected FK dependencies; only five verified ORM tables users/organizations/projects/sessions/messages plus reviewed two receipt tables are permitted. Every fixture-owned table is dropped on exit.
5. Backend has explicit opt-in; otherwise the PG oracle suite SKIPs and readiness returns HOLD; it cannot be called a PG PASS.

**RED PostgreSQL planned:** seven explicit opt-in cases are authored: receipt/output ORM schema presence, same input retry, two independent concurrent SQL connections, repeated Assistant output, conflicting input requiring typed MessageTurnConflictError, rollback after injected pre-COMMIT failure, and foreign-owner denial. Additional cases required at implementation gate: immediate Session creation conflict; owner claim/delete; two-worker race with barriers; crash before/after COMMIT; asset-reference ownership/rollback; Alembic upgrade/downgrade and stalled SELECT FOR UPDATE lock timeout; multiworker and API error/SSE correlation.

**Observed environment at time of design:** no opt-in env or DSN. The Windows venv does provide asyncpg (distinct from system Python), but no validated dedicated PostgreSQL database is available. PostgreSQL live tests are NOT executed or evidenced; skip/HOLD is mandatory.

## 8. Risk and handoff

| Item | Source evidence | Decision |
|---|---|---|
| Duplicate request same turn | 6 RED suite / real SQLite | HIGH / schema needed |
| Replayed provider output | real SQLite RED | HIGH / durable output slot |
| One-shot ticket replay | 02C auto controls PASS | retain |
| Revocation while writer blocked | RED fake UoW | CR-02 separate approval |
| PostgreSQL serialization and rollback | opt-in suite authored; backend unavailable | HOLD, not PASS |
| Migration and downtime | no production migration done | HOLD |
| Gateway/client retry with NEW server-generated turn_id | not deduplicated by the proposed key | explicit external idempotency-key contract later |
| Legacy and Direct historical Session semantics | existing 199+ regressions | preserve |

**Exit:** This ADR is a design candidate only. The next authorized implementation slice must (a) approve exact receipt/output schema and idempotency semantics, (b) add one RED-first migration/test revision, (c) run a dedicated PostgreSQL database concurrency matrix, (d) reconcile CR-02 ordering separately, and (e) produce exact-SHA test/rollback evidence before any merge, enabling ENFORCED or production migration.
