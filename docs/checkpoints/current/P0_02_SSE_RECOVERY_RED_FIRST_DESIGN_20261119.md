# P0-02-SSE-RECOVERY — RED-first design, post-commit SSE loss

Artifact ID: ASSISTANT-P0-02-SSE-RECOVERY-DESIGN-20261119
Version: 1.0 | Date: 2026-11-19, Asia/Ho_Chi_Minh
Owner goal: Finish single-owner personal server DIRECT Chat safely before multi-user expansion.
Repo: E:\assistant | Branch: feature/mod01-s2-server-default-red-first
Read source HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Contract: DESIGN_ONLY. Production source, existing tests, dirty files, migrations, Main Host, deployment, commit/merge/push are out of scope. ENFORCED OFF.
Delivery: DESIGN_COMPLETE / RED_NOT_RUN / GREEN_NOT_RUN / LIVE_FAULT_INJECTION_HOLD / IMPLEMENTATION_APPROVAL_REQUIRED.
Source-of-truth: current inspected working-tree source (not Git HEAD alone because sources are dirty). Inputs: PROJECT_PERSONAL_SERVER_FIRST_20261119; P0_02_CHAT_RED01_TEST_ONLY_20261119; P0_02_CHAT_FIX_ABCD_SOURCE_20261119; P0_02_METRICS_FIX_RED_GREEN_20261119; P0_02_CHAT_OS_PROCESS_RESTART_ACCEPTANCE_20261119.

## 1. Frozen requirement contract C0

SR-01: Distinguish loss of SSE mid-chunk, after Provider completion, after Assistant SQLite COMMIT, after event acknowledgement and after TCP [DONE] is sent but before client receives it.
SR-02: Do not equate EOF/error/timeout with SQL rollback. Client stays INDETERMINATE and retains partial text until a trustworthy outcome exists.
SR-03: Reconcile with owner-scoped GET only; no automatic POST retry or EventSource reconnect POST. Preserve sequence, turn IDs, message IDs, conversation/auth generation.
SR-04: Prevent duplicate POST locally; specify the extra Server durable identity needed for across-restart exactly-once admission, without falsely claiming it already exists.
SR-05: Fail closed when session/turn matching is ambiguous, history truncated, concurrent same-content sends, or Owner changes.
SR-06: RED-first unit + deterministic event barriers + actual loopback TCP/SQLite + Windows bounded jobs, restart/cleanup proof, no sensitive log content.
SR-07: Preserve LEGACY, LOCAL_OFFLINE, AGENT, owner authorization, ENFORCED OFF, existing P0-02 fixes.
SR-08: Record source/test SHAs, RED/negative controls, proof tiers and exact fault stage; never promote fake test PASS to real crash evidence.

No production implementation/migration is authorized by this design.

## 2. Observed call graph and facts

Client JS app.js submit_prompt -> cl/src/ui/bridge.py::UIBridge.submit_prompt (around line 625), passes conversation_id as session_id with agent_enabled=false and config.stream=true -> cl/src/core/gateway_client.py::GatewayLLMClient.send_request/_stream_response -> Gateway POST /v1/chat/completions.

Gateway chat_router.py around lines 365-770 creates a NEW server-owned turn_id for each POST; DIRECT requires chat.output.committed before sending [DONE]. DIRECT chunk is annotated with session_id, not durable client_request_id/turn_id for post-failure correlation. SSE generator breaks/unsubscribes on request.is_disconnected; independent EventBus/Workflow processing may continue but exact disconnect behavior is UNVERIFIED.

Workflow runtime.py::_execute_direct around lines 486-545 sends provider.stream.chunk_emitted then provider.stream.completed. SessionRuntime around lines 568-635 buffers by session_id/turn_id, calls _persist_assistant_message -> CanonicalMessageService.persist_message -> uow.commit at service.py around line 900. On success it publishes chat.output.committed; on failure chat.output.failed. There is no DIRECT durable outbox/status authority.

Client parser raises GatewayStreamError(SSE_INCOMPLETE) on unexpected EOF without [DONE]; UIBridge maps connection error/timeouts to INDETERMINATE; app.js locks input for that state. Selecting a session loads GET history but DOES NOT currently prove which request committed or reset the pending state. Session Router GET /v1/sessions/{session_id} verifies owner and returns id, role, content, turn_id, sequence, timestamps; SessionRepository orders sequence ascending with LIMIT 100. DB schema only guarantees UNIQUE(session_id, sequence), not UNIQUE(session_id, turn_id, role) nor a Client POST identity mapping.

The Agent-only /v1/chat/completions/status and Idempotency-Key preflight are gated by agent_enabled AND ENFORCED AND durable_writer_enabled AND post_audit_lifecycle_enabled. They MUST NOT be reused for DIRECT while ENFORCED OFF.

## 3. Fault windows and expected outcomes

A Client records local pending intent and issues one POST.
B Server admits turn, persists User Message.
C Client may receive a first SSE chunk.
D Provider emits stream.completed (NOT an SQL commit).
E Assistant SQL UoW commit returns; independently readable from another SQLite connection.
F EventBus emits chat.output.committed.
G Gateway writes [DONE] into transport.
H Client parser receives [DONE].

A-B: POST may or may not be admitted. C-D: partial text is untrusted for durability. D-E: Provider completion does not imply storage. E-F, F-G, G-H: SQL can be fully committed while Client remains INDETERMINATE. Even G is not proof of H. On SSE disconnect, Generator cleanup/unsubscribe MUST NOT silently cancel canonical work or make a second POST safe.

Proposed UI recovery states (NOT SHIPPED):
BUSY -> SUCCEEDED only after received terminal H.
BUSY -> INDETERMINATE on unknown disconnect.
INDETERMINATE -> RECONCILING via GET-only.
RECONCILING -> RECOVERED_COMMITTED only with owner-authorized, strong request-to-turn mapping and canonical Assistant Message committed.
RECONCILING -> INDETERMINATE on any ambiguity, timeout, 401/403, missing/truncated history, incomplete output or unknown status.
FAILED_CONFIRMED needs authoritative durable failure state; absence of messages is NOT failure.
Canonical history replace MUST eliminate duplicated partial text, not append it, and must be fenced by conversation_id/execution_id/auth_generation. No second POST.

## 4. Architecture decision record

ADR-SR-01 (RECOMMEND FIRST) — GET-only conservative reconciliation.
Use Client-owned local pending operation UUID, auth_generation, conversation_id/session_id, baseline high-water sequence, execution_id, request intent digest and monotonic start witness. Keep one unresolved turn per Client conversation; never log raw prompts, credentials or signed URLs. On lost terminal, GET owned Session; inspect new message IDs, turn_id, role, sequence and completed_at. The current Server DOES NOT persist the Client operation UUID, so text/time matching is only advisory. If attribution cannot be demonstrated beyond doubt, display potential committed history but KEEP INDETERMINATE; do not automatically unlock or claim exactly-once. The 100-row history limit also prevents definitive negative conclusions. GET is bounded, no POST retry, no change of Owner.

ADR-SR-02 (PROPOSED, OWNER APPROVAL + P0-05) — Server-side durable DIRECT request identity.
Client creates cryptographically random >=128-bit client_request_id BEFORE the first POST. Gateway validates owner and immutable canonical intent, maps owner_user_id + session_id + request_id digest to Server-issued turn_id. SQLite must enforce a unique scoped key. Same key + same intent returns existing status; same key + different intent rejects 409; foreign Owner learns nothing. Admission receipt must be committed before side effects; Assistant Message and COMMITTED state are persisted atomically or with proven transaction fencing. Read-only owner-scoped status GET must return a durable result/Message IDs/turn_id across OS restart, including crash after commit before [DONE]. Pending, failed, tombstone, expiry, revocation and response retention need explicit policy. The new endpoint/schema do not exist today; do not invent availability or silently turn on HMAC-v2, 32i or Agent ENFORCED. Until this ADR is implemented and tested, Client POST is NEVER retried automatically.

ADR-SR-03 (REJECT) — Matching by identical prompt text, timestamps or partial response alone. A second tab could have submitted identical text; wrong turn may be falsely marked successful. In all such ambiguous cases, remain INDETERMINATE.

Decision tradeoff: ADR-01 needs little infrastructure but cannot guarantee exact request identity. ADR-02 provides deterministic recovery/Server admission fence but requires schema, transaction/retention security, tests and separate explicit Owner approval. Avoid broad multi-user/KMS design.

## 5. RED-first test matrix — planned, NOT executed

| ID | Layer | Fault or input | Required oracle |
|---|---|---|---|
| SR-R01 | Client fake transport | First chunk then EOF | INDETERMINATE; one POST; partial preserved |
| SR-R02 | Client fake transport | ReadTimeout after chunk | UNKNOWN; no POST replay |
| SR-R03 | Client fake transport | Committed terminal [DONE] | Success exactly once |
| SR-R04 | Client fake transport | SSE error frame then DONE | Typed FAILED; no false success |
| SR-R05 | UI Node/Bridge | History callback after selecting another chat | No cross-conversation mutation |
| SR-R06 | UI Node/Bridge | Auth generation/Owner rotated during GET | Old callback ignored; no data disclosure |
| SR-R07 | UI Node/Bridge | Two Retry clicks or refresh | Only one reconciler; POST count 1 |
| SR-R08 | UI Node/Bridge | Matching text from another turn | Remain UNKNOWN, do not unlock |
| SR-R09 | SQLite repo | User committed, Assistant not yet committed | UNKNOWN, not FAILED |
| SR-R10 | SQLite repo | Durable request mapping proves Assistant committed | RECOVERED_COMMITTED; replace partial once (ADR-02 HOLD) |
| SR-R11 | SQLite repo | History missing/truncated (LIMIT 100) | No POST retry and no false failure |
| SR-R12 | SQLite repo | Two identical concurrent prompts | Different turn IDs; do not guess mapping |
| SR-R13 | Gateway fake EventBus | provider.stream.completed before SQL commit | No successful [DONE] |
| SR-R14 | Gateway real SQLite | Cut TCP after first chunk before commit | Read-only SQL witness, Client UNKNOWN |
| SR-R15 | Gateway real SQLite | Commit barrier E before commit event F; disconnect | Assistant present; no Client terminal; one POST |
| SR-R16 | Gateway real SQLite | After F, before [DONE] write | Committed history recoverable by GET |
| SR-R17 | Gateway real SQLite | [DONE] emitted by Server but never received by Client | Still UNKNOWN until correlated GET |
| SR-R18 | Gateway real SQLite | SQL rollback/write failure | No Assistant committed; no false recovery |
| SR-R19 | Auth | Other Owner attempts GET status/history | 403/404, no turn/message leakage |
| SR-R20 | Proposed SQL ADR-02 | Same request ID + same intent, repeated POST | One admitted turn and one assistant output slot |
| SR-R21 | Proposed SQL ADR-02 | Same request ID + changed intent | 409; zero second execution |
| SR-R22 | Proposed SQL ADR-02 | OS kill after commit, before terminal | Restart and read same committed receipt, no Provider replay |
| SR-R23 | Regression | LEGACY, LOCAL_OFFLINE, AGENT, ENFORCED OFF | Existing semantics preserved |
| SR-R24 | Host cleanup | Interrupted/live QA exit | Correct bounded job canceled/stopped, PID/port/WAL cleaned |

R01-04/R13 overlap existing RED01 comparators and should REUSE them. R05-12, R14-22 are new missing behaviors; never fake GREEN by editing assertions or marking xfail. R20-22 require a separate schema/source approval. Running a static test that checks a missing endpoint may be a behavioral RED for that proposal, not proof the endpoint exists.

## 6. Isolated fault-injection harness

Reuse verified Computer Bridge registered bounded terminal_launch jobs (NOT unrestricted subprocess or scheduled service), synthetic guest Owner, real production create_app, Uvicorn 127.0.0.1 only, offline Mock Provider, fresh .test-runtime run root and SQLite. Never reuse prior SQLite or credentials; ENFORCED OFF, no Main Host update.

Inject faults only in QA ASGI send wrapper or loopback SSE proxy. For E, use a distinct SQLite reader after real UoW.commit and a bounded synchronization barrier; for F inspect exact chat.output.committed. Do NOT infer order by sleep timestamps alone. Test distinct cuts: AFTER_FIRST_CHUNK, AFTER_SQL_COMMIT_BEFORE_EVENT, AFTER_COMMIT_EVENT_BEFORE_DONE, AFTER_DONE_WRITE_BEFORE_CLIENT_RECEIPT. A controlled socket drop is different from a real hard kill; record proof tier separately.

For each case record exact number of POST and GET, Client raw chunks/DONE presence, Gateway event ordering, SQL count/turn IDs/sequence, unauthorized access negative, source/test SHA-256, process PID/port and cleanup receipt. Use separate user/session and isolated databases to avoid cross-test state. Hard-kill is allowed only via verified bounded job and precise worker identity; never broad process kill. Safety stop on PID mismatch/dirty file change/failed cleanup, preserve evidence.

Test-only proposed locations:
- cl/tests/test_p0_02_sse_recovery_transport.py
- cl/tests/test_p0_02_sse_recovery_ui.py
- cl/tests/test_p0_02_sse_recovery_conversation_store.py
- se/tests/transport/test_p0_02_sse_disconnect_barriers.py
- se/tests/integration/test_p0_02_sse_recovery_sqlite.py
- .test-runtime/p0_02_sse_recovery_<run>/ (ignored QA receipts)
- se/tests/architecture/test_p0_02_direct_request_identity_contract.py (ADR-02, HOLD).

Regression reuse: Client RED01 transport, UIBridge and Node selection, Server direct terminal, Session history, SSE lifecycle, Metrics-FIX, and LEGACY compatibility.

## 7. Gate plan, risks and Owner decisions

G0 — Read-only baseline/traceback and checkpoint: DONE for design.
G1 — NEW RED-only unit/fixture R01-13, no production edit: requires explicit follow-up implementation instruction.
G2 — LIVE SQLite/TCP fault injection R14-19/24, cleanup and frozen receipts: separate follow-up instruction; no production edit.
G3 — Production GET-only reconciler and UI fence (ADR-01): requires Owner implementation approval.
G4 — Direct durable request identity, SQL uniqueness, status contract/retention (ADR-02/P0-05): requires schema/security Owner approval; ENFORCED stays OFF.
G5 — RED-to-GREEN + race/ABA/Owner revocation, two process restart, independent review, release decision: HOLD.

High risks: no durable Client-request/turn linkage; EventBus is not durable; generator disconnect may unsubscribe while persistence is still active; history limit 100; Client pending state lost on restart; duplicate same text; Owner/auth changes. Readback absence is not rollback. Use fail-closed UNKNOWN rather than false success or second POST.

Proposed next approval: G1 RED-only then G2 LIVE QA. ADR-02 stays a proposed design until evidence and Owner decision; no multiuser/KMS/32i expansion.

## 8. Progress and evidence

Task: DESIGN COMPLETE; review: self-authored only, no independent reviewer.
Test execution for this new slice: NOT_RUN; RED_NOT_RUN; GREEN_NOT_RUN; LIVE_NETWORK_FAULT_NOT_RUN.
Source/flag/migration: UNCHANGED. ENFORCED OFF.
Pre-document Git snapshot: 99 porcelain entries; raw status SHA-256 fcd6c805a25abf660d6f24ec7467aec083b2916277974a87cf4fe0578c814b12; original name+file digest 72039f05bf6e07296309d6838fa895ddf24573368c651a36da41cefe852fc4d9.
This document is a design checkpoint; nothing in it grants authority to modify production, migrate SQL, replay requests or activate ENFORCED.
