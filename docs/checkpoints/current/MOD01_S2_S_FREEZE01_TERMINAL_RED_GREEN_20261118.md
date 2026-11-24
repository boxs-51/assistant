# MOD01 S2 — S-FREEZE-01 terminal settlement and durable failure

**Artifact:** MOD01-S2-S-FREEZE-01-RED-GREEN-20261118 / v1.0\
**Date:** 2026-11-18 / Asia/Ho_Chi_Minh\
**Branch/HEAD (unchanged):** feature/mod01-s2-server-default-red-first / dc123e92e7c3c925448ff4fad0eac225ded855a3\
**Scope:** only S-FREEZE-01: raw provider.failed attempt/epoch, durable WAITING 202, durable FAILED SQL terminal and outbox. No PostgreSQL Test E2E/DDL, no Main Host change, no ENFORCED activation, no merge/release authority.
**Parent checkpoint:** MOD01_S2_CR02_FIX04_STATUS_OUTBOX_SOURCE_20261118.md.
**Overall source status:** SOURCE_IMPLEMENTED_SCOPED; POSTFIX_SCOPED_PASS; PG_LIVE_HOLD; ENFORCED_OFF; RELEASE_HOLD.

## Invariants and owner boundaries

1. Preclaim raw provider.failed may terminate only its own server-created HTTP attempt ID. After chat.execution.claimed, raw provider.failed cannot settle an advanced HTTP/SSE turn; SQL-committed chat.output.failed is authoritative. Legacy/DIRECT retains old provider callbacks.
2. WAITING_FOR_CONNECTION is not final success or assistant.final.0. For opt-in post-audit Agent turns, normalized R7 waiting ticket is obtained, then the canonical receipt is committed as WAITING, then chat.request.pending is published with attempt ID + execution ID/epoch and HTTP nonstream obtains 202. SSE delivers a pending frame and exits without claiming successful [DONE].
3. FAILED is persisted as an immutable terminal receipt state with a single chat.output.failed intent in the existing ChatTurnOutbox UoW. Failure and replay/status are sanitized to explicit error_code/status_code, never raw SQL or Provider exception. A callback after FAILED cannot insert another Message or output slot, nor reclaim execution for Agent/Tool rerun.
4. Failure from Assistant output persistence follows the same SQL-first rule; if the database write fails, no fabricated durable terminal is published. The client may time out and use owner-scoped status/recovery; success/error-before-SQL is prohibited.
5. CR-02 real current-grant check continues using the canonical Auth/Capability membership row, then Session -> Receipt -> Outbox under the established lock order. The new source does not replace or bypass CR-02.

## Changed source

- transport/gateway/api/v1/chat_router.py: _matches_raw_failure enforces preclaim attempt and rejects postclaim raw error; _matches_pending validates attempt and monotonic active epoch. Existing _matches_advanced_terminal remains the only accepted committed success/failure route.
- application/messages/idempotency.py: shared server_attempt_failure_fields helper; used by WorkflowRuntime and SessionRuntime before claim without duplicating parser/store.
- runtimes/workflow/runtime.py: preclaim admission/asset/runtime failures carry server attempt; advanced WAITING commits canonical receipt before 202 and retains R7 waiting ticket fields; claimed Agent failures call SQL persist_execution_terminal then the existing ChatOutputOutboxDispatcher; LEGACY raw Provider failure/result remains.
- runtimes/session/runtime.py: preclaim SQL errors are attempt-bound; strict advanced output requires server execution+attempt provenance; failing output commits FAILED SQL before dispatch; stale output is ignored; no raw failure is claimed as a durable terminal.
- application/messages/service.py: new persist_execution_terminal with Auth -> Session -> Receipt locking, generation/owner/grant checks; WAITING commit, FAILED commit + outbox enqueue in same UoW; rejects late success once receipt.state is FAILED.
- infrastructure/storage/repositories/chat_data/turn_receipts.py: existing enqueue_output supports either committed success or failed terminal, requires consistent message link/event type; claim_execution rejects FAILED/OUTPUT_PERSISTED.
- application/messages/status.py: WAITING returns durable 202; FAILED returns sanitized status/error code from committed outbox and never re-runs Agent.
- application/messages/outbox.py: restores chat.output.failed notification using event_name/error payload and existing identity/epoch/attempt reconciliation; delivery remains at-least-once, not exactly-once.
- infrastructure/storage/models/sql/chat_data/turn_receipt.py: WAITING_FOR_CONNECTION allowed in receipt SQL CHECK.
- New migration source: 32e_s_freeze01_terminal_states.py (linear child of 32d), expands CHECK only. PostgreSQL downgrade refuses automatically; no live DDL applied.
- Three existing Alembic head contract tests updated from head 32d to head 32e, retaining old lineage.
- New tests: architecture/test_s_freeze01_durable_terminal.py, transport/test_s_freeze01_terminal.py, architecture/test_s_freeze01_workflow.py.

## RED-first proof ledger

| Oracle | Before change | After change |
|---|---|---|
| Different attempt/raw failure cannot settle claimed request; preclaim identity | 2 target FAIL; wrong HTTP 409 instead of authorized 503/committed result (red_transport.txt) | transport 4 PASS |
| WAITING/FAILED persistence API | 3 target FAIL (missing canonical terminal writer, red_sql.txt) | durable terminal 4 PASS |
| Late success after FAILED | 1 target FAIL: Message committed after FAILED, observed explicit "DID NOT RAISE" | targeted late-output GREEN; no extra output |
| Claim same execution after FAILED | 1 target FAIL: no MessageTurnConflictError | targeted GREEN after SQL claim guard |
| Workflow WAITING SQL-before-202 and FAILED SQL-before-outbox | Supplemental simulated runtime stubs | Workflow source 4 PASS including Session persistence exception negative |
| Migration head 32e | New source head/ORM CHECK contract | Offline/SQLite Alembic tests; no PostgreSQL DDL |

**Final scoped receipts:** \`source_postfix.txt\`: **30 PASS, 2 inherited Alembic warnings, exit 0** (6.37s); \`legacy_postfix.txt\`: **56 PASS, exit 0** (46.71s); \`migration_offline.txt\`: **14 PASS, 9 inherited Alembic warnings, exit 0** (94.03s). Additional \`test_s_freeze01_durable_terminal.py\` re-run after final failed-event/reclaim test extensions: **4 PASS, 1 inherited warning, exit 0**. \`test_s_freeze01_workflow.py\`: **4 PASS, exit 0**. These overlap earlier aggregates and should not be summed as unique tests.

Evidence tier: source/SQLite in-memory or event-bus mock, NOT physical PostgreSQL race/ASGI, not multiworker, not a release gate. All test receipts are under \`.test-runtime/s_freeze01_20261118/\`.

## Explicit remaining HOLDs and next actions

- S-FREEZE-02: crashed execution takeover, controlled lease/epoch CAS and replay without Agent/Tool re-execution remain untouched; new terminal guard prevents FAILED resurrection.
- S-FREEZE-03: 32b/32d PostgreSQL trigger privileges, lock order, SQLSTATE (PZ201..PZ204), conflict/deadlock/revoke-vs-commit still need source and real PG proof; do not infer real SQL concurrency from SQLite.
- S-FREEZE-04: canonical response representation/parity and Idempotency-Key TTL/GC/tombstones remain open.
- Live Wave V: dedicated isolated PostgreSQL Test, 2+ pinned worker processes, ASGI HTTP/SSE disconnect/cancel/retry, failed outbox crash between COMMIT and delivery, benchmark and independent review. Keep ENFORCED OFF until owner release authority.
- Observe EventBus at-least-once: stale future callbacks must not be considered exactly-once; owner-scope status remains fallback.

## Worktree protection

Starting snapshot: ignored .test-runtime/s_freeze01_20261118/baseline.json captured 44 pre-existing dirty files and HEAD. Only S-FREEZE-01 source and tests deliberately changed plus this new checkpoint. Historical R14 checkpoint and unrelated dirty content untouched. No git stage/commit/push/merge, no Main Host replacement, no real PostgreSQL DDL and no ENFORCED activation.

**Exit:** S_FREEZE01_SOURCE_GREEN_SCOPED / SOURCE_FREEZE_NOT_YET_APPROVED / PG_E2E_DEFERRED / ENFORCED_OFF.
