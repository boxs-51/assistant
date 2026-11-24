# MOD01 S2 — Source slices FIX-01, FIX-04, CR-02, outbox, FIX-03

Artifact: MOD01-S2-POSTAUDIT-SOURCE-SLICES-20261118 / v1
Date: 2026-11-18, Asia/Ho_Chi_Minh
Baseline: dc123e92e7c3c925448ff4fad0eac225ded855a3, feature/mod01-s2-server-default-red-first
Status: SOURCE_PARTIAL_WITH_SCOPED_PASS / CR02_BLOCKED / PG_E2E_DEFERRED / ENFORCED_OFF
Authority: source work only, preserve backward compatibility, defer E2E/multiworker. No production DDL, Host replacement, merge, release or rollout.

## Context, provenance and ownership

Read PROJECT_SOURCE_COMPLETION_FIRST_MATRIX_DC123E92_20261118.md, the proposed MOD01 S2 post-audit FIX-01..04 ADR and action checkpoint, D0 contract and exact current source in Gateway chat_router, WorkflowRuntime, SessionRuntime, CanonicalMessageService, TurnReceiptRepository, SQL UoW and ChatTurnReceipt/Output. Distinguish historical S2-FIX-01 policy version and S2-FIX-03 foreign Session denial (previous scoped PASS) from POST-AUDIT FIX-01 HTTP idempotency and FIX-03 committed terminal (new source slices).

## Implementation matrix

| Slice | Added/reused code | Current proof and gap |
|---|---|---|
| FIX-01 owner-scoped Idempotency-Key | application/messages/idempotency.py versioned canonical normalized payload and SHA-256 key digest; ChatRequestIdempotency mapping owner+endpoint+key hash; TurnReceiptRepository.claim_idempotency first in SAME request UoW before Session/Receipt; Gateway read-only replay preflight, SessionRuntime handles duplicate attempt via chat.request.pending. | Atomic mapping and replay SQLite test PASS; real HTTP status/retained final response, 2-worker races, TTL/GC and result fetch endpoint NOT DONE. Advanced policy gate OFF. |
| FIX-04 execution generation and output slot | Receipt active_execution_id/epoch, output committed_execution_id/epoch; CanonicalMessageService.claim_execution locks Session then receipt; persist_message rejects stale execution and binds owner; stream buffer can key by epoch. | Scoped service test PASS; Workflow live generation claim and controlled recovery takeover blocked by missing CR-02 epoch authority. |
| CR-02 revoke-versus-commit | Workflow rejects advanced mode with CHAT_GRANT_EPOCH_UNAVAILABLE before admission/SQL/Agent; Gateway refuses preflight without a grant epoch owner; ApplicationContainer port placeholder defaults None. | Fail-closed guards PASS. Actual Auth/Capability SQL grant row authority, revocation fencing and epoch CAS NOT IMPLEMENTED. NO parallel shadow grant store was created. |
| Outbox | ChatTurnOutbox model and repository enqueue in SAME final-output UoW, once per session/turn/output slot; application/messages/outbox.py provides bounded explicit drain_once, publishes after existing canonical Message commit, records delivery and can replay. | SQLite outbox once/replay PASS. At-least-once, not exactly-once. No proven automatic startup/recovery scheduler or event/attempt dedupe across restart. |
| FIX-03 HTTP/SSE terminal | SessionRuntime emits chat.output.committed after successful canonical output commit and chat.output.failed when persistence fails; Gateway advanced nonstream ignores raw provider.chat.responded and advanced SSE ignores raw provider.stream.completed; pending duplicate does not emit false successful DONE. | Source wired behind post_audit_lifecycle_enabled False; full HTTP/SSE provider/event ordering/disconnect/timeout/crash acceptance NOT_RUN. LEGACY behavior retained by default. |

## Additive migration and rollout

New source migration 32c_s2_chat_lifecycle_source is linear after 32b_s2_mixed_writer_fence. It adds nullable execution bindings, owner-key mapping table, ChatTurnOutbox with immutable slot event and delivery state. Older 32a and 32b migrations are not modified. Two existing migration-head tests were reconciled to current head 32c while retaining earlier parent assertions.

32c is SOURCE ONLY: no real PostgreSQL DDL executed, no migrations applied, no ENFORCED activation. A new ORM requires the new database columns/tables; do not deploy this code onto older 32a/32b schema without a coordinated migration and worker drain. PostgreSQL downgrade refuses automatically without external drain/retention review.

Operator gate AgentSettings.post_audit_lifecycle_enabled defaults False and requires the older Durable Writer switch. Even if force-enabled, advanced Gateway/Workflow admission fails closed until the canonical grant epoch authority exists. This is intentional; no production feature is claimed usable.

## Evidence ledger

- RED-first initial test attempt: test module timed out at 35 seconds before useful RED; NOT a valid RED witness.
- New lifecycle source module initial subset: 5 PASS, exit 0 (after correcting a test-only keyword mismatch).
- After outbox and 32c: 7 PASS, exit 0, one inherited Alembic config warning.
- Subsequent 9-test aggregate: Python subprocess TimeoutExpired at 145 seconds during collection; INCONCLUSIVE_TIMEOUT, NOT PASS.
- Two CR-02/Gateway negative guards isolated: 2 PASS, 7 deselected, exit 0, 13.07 seconds; no SQL touched on denied path.
- Existing targeted Durable Session Runtime + legacy Gateway SSE: 30 PASS, exit 0, 5.48 seconds.
- ast.parse 13 changed/new Python files PASS. Git diff --check PASS with Windows LF/CRLF advisory warnings.
- Source migration lineage regression after 32c: 32b offline + historical 32a HEAD test selected by -k 32b or migration_is_linear_child_of_reviewed_head => 9 PASS, 5 deselected, 2 inherited Alembic config warnings, exit 0 in 21.39 seconds. No Alembic upgrade or real DB DDL invoked.
- Live PostgreSQL two-worker interleaving, ASGI auth/HTTP/SSE, crash/restart, real revocation, performance p50/p95 and independent security review: NOT_RUN/HOLD by user-selected one-wave strategy.

## Risks, incomplete source and next actions

P1: CR-02 canonical grant epoch ownership remains the dependency blocker. Need inspect/agree Auth/Capability authoritative grant row, shared SQL transaction/lock order and SQLSTATE; cannot fake a grant epoch or turn a precheck into revoke-vs-commit guarantee.

P1: FIX-01 pending/committed 202 cannot replace a canonical owner-scoped status resource, retained final-result replay or TTL/tombstone semantics; finish these source interfaces before product rollout.

P1: FIX-04 still lacks Workflow execution-generation binding after accepted CR-02 authority and tested epoch takeover; direct service defense is not the full event provenance path.

P1: Outbox dispatcher is explicit/manual and may deliver twice after crash; implement scheduling/lease and reconnect status, with idempotent event/attempt consumption, without re-executing Agent or Tool.

P1: FIX-03 needs full event/attempt correlation including commit failure, late callbacks, disconnect and streaming response. Current advanced path intentionally blocks before execution because CR-02 missing.

P1: PostgreSQL SECURITY INVOKER privileges and 32b/32c deployment/migration/rollback/old-worker compatibility remain independent release gates. No automatic ES/PG migration.

## Working tree and immutable history

Initial 22 dirty paths pinned in ignored .test-runtime/fix01_04_cr02_outbox_03/baseline_manifest.json, SHA-256 1867dfa8c9ba7068da97b85c1ffb2fc8fa7399a44d52e417452ada090a2b0562. Initial snapshot check verified 18 original paths byte-identical; four related original dirty paths edited for source and Alembic lineage:
- se/src/application/messages/service.py
- se/src/infrastructure/storage/models/sql/chat_data/session.py
- se/tests/integration/test_mod01_s2_durable_turn_migration.py
- se/tests/architecture/test_mod01_s2_fix02_32b_offline.py

Other work: new idempotency.py, outbox.py, 32c migration, lifecycle tests; targeted revisions to Gateway/Workflow/SessionRuntime, config/container, receipt ORM/repository. Historic checkpoints and unrelated dirty files preserved. No git stage/commit/push/merge; no Host changes, real PG DDL or ENFORCED activation.

Exit: SOURCE_PARTIAL_WITH_SCOPED_PASS / CR02_SOURCE_BLOCKED / FULL_E2E_DEFERRED / RELEASE_HOLD.
