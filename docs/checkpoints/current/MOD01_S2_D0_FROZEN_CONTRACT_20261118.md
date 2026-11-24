# MOD-01 S2 post-audit — D0 frozen design baseline

**Artifact:** MOD01-S2-D0-20261118 / v1.0
**Date/timezone:** 2026-11-18 / Asia/Ho_Chi_Minh
**Source HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**Disposition:** D0_DESIGN_BASELINE_FROZEN / CROSS_OWNER_REVIEW_HOLD / NO_IMPLEMENTATION / PG_LIVE_HOLD / ENFORCED_OFF
**Authority:** User authorized review/freeze of D0 engineering contracts and RED-first FIX-02 test design. This is NOT authorization for production, implementation, SQL migration execution, rollout, merge, push or Main Host changes.
**Upstream proposed ADR (untouched):** MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ADR_20261118.md
**Next plan:** MOD01_S2_FIX02_MIXED_WRITER_RED_FIRST_PLAN_20261118.md

## 1. Source-backed AS-IS and reverse caller trace

- Gateway ingress -> WorkflowRuntime._on_chat_request_received -> one-use server admission ticket -> SessionRuntime._on_admitted_request / _persist_admitted_request -> CanonicalMessageService.persist_request_messages.
- Durable request: CanonicalMessageService._persist_durable_request_messages -> TurnReceiptRepository.ensure_owned_session (INSERT ON CONFLICT then Session SELECT FOR UPDATE) -> claim_request (receipt INSERT ON CONFLICT then receipt FOR UPDATE) -> existing_message_for_turn -> SessionRepository.add_message -> asset references -> one UoW COMMIT.
- Legacy request: CanonicalMessageService.persist_request_messages(durable_turn=False) -> SessionRepository.add_message; no mandatory receipt fence. Legacy Assistant reply: persist_message(durable_output=False) likewise permits an unguarded Message insertion.
- SessionRepository.add_message increments sessions.next_message_sequence before inserting Message. This serializes sequences but DOES NOT enforce durable turn ownership.
- Session regenerate API in se/src/transport/gateway/api/v1/session_router.py has a fallback direct SessionRepository.add_message (for test/minimal containers). An app-only patch cannot protect unpatched worker or direct ORM inserts.
- ChatTurnReceipt PK=(session_id,turn_id), ChatTurnOutput PK=(session_id,turn_id,output_slot); Message UNIQUE(session_id,sequence). Multiple legitimate Messages can share a turn; NEVER add UNIQUE(session_id,turn_id).
- Existing MOD01-S2 PostgreSQL fixtures require a dedicated EMPTY loopback DB, nonprivileged owner, exclusive advisory lock and explicit opt-in. At this baseline the nine PG oracles are inherited SKIP/HOLD.

## 2. Frozen D0 identity and provenance (future-only contract)

| Identity | Authority and invariant |
|---|---|
| attempt_id | Gateway-generated for EVERY authenticated HTTP/SSE attempt; never accepted from client; used for attempt-specific settlement, NOT execution authorization. |
| turn_id | Canonical logical user action; a future owner-scoped Idempotency-Key maps retry attempts to one stable turn; different key even with equal content means a distinct user action. SQL receipt key stays (session_id,turn_id). |
| execution_id + execution_epoch | Server Agent owner for one active generation of a durable turn. Output slot/event must match generation; integrate AgentExecutionContext and AE R12 lease without creating a second Agent execution authority. |
| owner/session/organization | Verified Auth identity and owned SQL Session; check before revealing receipt/replay existence or committing Message/Asset. |
| internal transport provenance | Strip/ignore client fields _server_route, _server_admission_ticket, _server_durable_turn, attempt_id and execution_epoch; reconstruct solely after trusted admission. |

The three identities (attempt, turn, execution) MUST NOT be conflated. A provider event, client metadata, message marker or budget idempotency key is never an authorization grant.

## 3. Frozen D0 canonicalization and transport semantics

- Existing server receipt request_hash v1 MUST preserve CanonicalMessageService._stable_digest behavior: UTF-8 sorted compact JSON, allow_nan=False, SHA-256; payload keys version, session_id, turn_id, owner_user_id, organization_id, agent_id, policy_fingerprint, messages normalized using GatewayMessage.model_dump(mode=json, exclude_none=True). Version change requires a migration and golden vectors.
- Future HTTP CLIENT intent digest v1 is a separate domain: validated client message payload/options, endpoint/mode, authenticated owner and any supplied session_id. Exclude server-minted turn_id and initially absent server-minted session_id. Freeze canonical byte vectors and omitted/null behavior BEFORE implementing FIX-01; do not reuse the existing receipt hash as an HTTP retry fingerprint.
- Future Idempotency-Key is mandatory only for opted-in durable Agent HTTP requests after contract rollout; mapping is owner+endpoint scoped with a versioned HMAC digest, not stored plaintext and not User Budget idempotency. Missing key -> 428. Retention, key rotation and status endpoint location are subsequent FIX-01 decisions and remain HOLD.
- Same key with changed intent -> 409. Authorized replay while running -> own 202 + Retry-After + owner-scoped status (NO provider.failed to the original attempt). Completed retained result -> return committed result; expired response -> typed 410. Foreign owner -> sanitized denial with no existence disclosure.
- Provider.chat.responded and provider.stream.completed are upstream signals ONLY. Future chat.output.committed/chat.output.failed are post-commit terminal events for opt-in flow, correlated with attempt, turn and execution generation. No successful HTTP 200 / SSE success [DONE] before Assistant output SQL COMMIT.
- Output slot is keyed by (session_id,turn_id,output_slot), preserving same-identity replay and tombstones. Stale execution is denied; do not assert exactly-once external Agent/Tool effects. Event delivery lost after SQL commit remains RECOVERY_REQUIRED / outbox HOLD, not an automatic Tool retry.

## 4. Frozen D0 transaction/lock order and FIX-02 choice

**Selected FIX-02 design target:** PostgreSQL hard fence via nullable messages.durable_writer_marker (versioned marker, not a secret) and a reviewed BEFORE INSERT trigger, plus application checks. This is the MIXED-WORKER design path, not an approval to install or enable it. If rejected after performance/security review, use VERIFIED NO-MIX with old workers drained; an app-only receipt SELECT cannot certify mixed-version operation.

- Preflight: Auth, trusted Gateway/Workflow admission and capability policy BEFORE any SQL write.
- Current FIX-02 transaction: ensure/lock owned Session FIRST -> claim/lock ChatTurnReceipt -> canonicalize/insert Message and AssetRefs via existing SessionRepository/UoW -> COMMIT once. For durable output lock Session, then receipt/output slot before adding Message. Do not acquire locks in reverse order.
- Future FIX-01 HTTP transaction (not implemented): owner-scoped idempotency mapping FIRST -> owned Session -> receipt -> Message/asset/output; no writer holding Session may later lock a mapping row. This ordering must be evaluated for absent session_id and deadlocks with two PostgreSQL processes.
- Trigger: lock parent Session row SELECT FOR UPDATE before checking matching receipt. Receipt exists + unmarked LEGACY write => SQL reject/rollback. Recognized durable marker without matching receipt => reject orphan. New marked writers still MUST validate owner/admission/receipt; marker is a compatibility discriminator, not security.
- Trigger also protects UPDATE of session_id/turn_id/origin marker (otherwise a legacy INSERT followed by reclassification can bypass the fence). Do not overwrite ordinary content-edit semantics in this slice.
- Legacy first (committed) -> new durable claim detects historical Message and rolls back receipt; Durable first (committed) -> legacy INSERT is rejected with its Session sequence increment and any asset edges rolled back. Use real separate SQL transactions to prove both.
- Legacy-only turns without a receipt remain valid, including multiple messages sharing a turn; other turns in the same Session remain writable. Do not impose one-Message-per-turn constraints.
- Reuse CanonicalMessageService, TurnReceiptRepository, SessionRepository.add_message, the canonical UoW and existing AssetRef authority. No duplicate dispatcher, new store or altered Auth/Capability/HITL grants.

## 5. Migration order, risk and rollback

Proposed additive 32b-after-32a only upon implementation approval: add nullable marker (old ORM omits it), update new writers to stamp genuine durable Messages while rollout stays OFF, install reviewed trigger/function, test against pinned unpatched worker and only then consider mixed rollout. No window with active mixed writers and absent SQL fence is acceptable.
Analyze PostgreSQL READ COMMITTED behavior, old direct ORM path, trigger recursion/row lock upgrade, Session contention, ORM flush ordering, deadlocks, SQLSTATE error sanitization and performance. Restrict DB privileges; a privileged caller disabling trigger or forging marker is outside a normal compatibility fence.
Never remove trigger/marker on downgrade while receipts requiring the fence remain. Retention/GC, tombstones, Auth CR-02 revoke-vs-commit and transactional outbox/recovery retain separate HOLDs. Keep ENFORCED OFF and no Main/Test Host changes.

## 6. Evidence and exit

| Item | State |
|---|---|
| D0 identity/semantics/lock design | FROZEN DESIGN under this user instruction, pending cross-owner review |
| FIX-02 SQL fence/32b | DESIGN TARGET, NOT IMPLEMENTED |
| 241 scoped tests | INHERITED checkpoint PASS, NOT fresh test in this task |
| Nine S2 PostgreSQL oracles | INHERITED SKIP/HOLD; no dedicated S2 DB proof |
| FIX-01/03/04, CR-02, outbox | HOLD or NOT_STARTED |
| Product/release/merge/host/ENFORCED | NOT AUTHORIZED / OFF |
| Four existing dirty files | SHA-pinned and left unchanged |

**Decision:** D0_DESIGN_FROZEN_ONLY. Does not close functional FIX-02 or override canonical Issue/owner/release gates. Next step: implement RED oracles in separately approved scope, then post-baseline PostgreSQL evidence before any production migration.

**Source references:** docs/checkpoints/README.md; current post-audit proposed ADR; Durable Writer RED/GREEN checkpoint; se/src/application/messages/service.py; se/src/infrastructure/storage/repositories/chat_data/sessions.py and turn_receipts.py; se/src/infrastructure/storage/models/sql/chat_data/session.py and turn_receipt.py; se/src/runtimes/session/runtime.py; se/src/transport/gateway/api/v1/session_router.py.
