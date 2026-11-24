# Project assistant — Source-completion-first backlog and consolidated validation plan

**Artifact ID:** ASSISTANT-SOURCE-FIRST-COMPLETION-MATRIX-20261118 / v1.0
**Date/timezone:** 2026-11-18 / Asia/Ho_Chi_Minh
**Source baseline:** feature/mod01-s2-server-default-red-first @ dc123e92e7c3c925448ff4fad0eac225ded855a3
**Status:** READ_ONLY_AUDIT_COMPLETE / SOURCE_BACKLOG_OPEN / INTEGRATION_TESTS_DEFERRED / ENFORCED_OFF
**Authority:** User prefers finishing incomplete modules/interfaces first, then one grouped verification and remediation wave. This checkpoint is planning only; it does not authorize production migration, deployment, Main Host changes, merging, default-Agent cutover or ENFORCED activation.
**Snapshot:** 46 current checkpoint markdown files, 311 project docs markdown files. 21 pre-existing dirty paths pinned via SHA-256 aggregate digest f9bb41d3bee93b030cf3c8120e382a470652631d365cb37aa20a11313c83624c. Protect all; create no additional production diff in this audit.

## 1. Source-of-truth and reconciliation rules

Priority: current owner request > exact working-tree source/config/tests > approved subsystem architecture > fresh exact-source test evidence > older checkpoint claims. A previous DESIGN_NOT_IMPLEMENTED label is NOT current truth if a later source/test exists. Distinguish DONE_SOURCE, PARTIAL_SOURCE, NOT_FOUND_IN_REVIEWED_PATHS, DESIGN_ONLY, RESERVED, and TEST_HOLD. No blanket rewrite of historical records.

**Name collision:** Historical MOD01 S2-FIX-01 (policy version gate) and S2-FIX-03 (foreign Session denial) are separate, scoped source-complete slices. The *post-audit* FIX-01 (HTTP idempotency) and FIX-03 (postcommit terminal) have different requirements and remain open. Never mark the latter DONE based on the former.

**Stale ledger:** CHECK_POINT_ACTION.md was last substantively updated for R14 on 2026-11-17 and still describes old main/audit branch priority; MOD00_ACTION still says MOD-01 NOT_STARTED; D0 document says 32b NOT_IMPLEMENTED. They are historical checkpoints, not the current integrated board. Preserve old text and use THIS reconciliation until an owner-authorized documentation cleanup.

## 2. MOD01 / Agent admission, durable chat and lifecycle — current source-backed inventory

| Item | Current scope verdict | Source/doc evidence | Remaining code/interface |
|---|---|---|---|
| MOD-00 ownership map | DOC_SOURCE_ATLAS_DONE / OWNER_REVIEW_OPEN | MOD00 architecture+action and owner/edge CSVs | Reconcile owner decision D00-01..07 and cross-module authority; do not invent new architecture |
| MOD-01 Agent selection/default S2 | SCOPED_SOURCE_IMPLEMENTED / CUTOFF_HOLD | S2 implementation action, v1 default-policy design and red/green checkpoints | Final Owner policy/compat alias/local-offline approval; independent audit, explicit cutover gates |
| S2-FIX-01 old policy-version gate | SCOPED_SOURCE_PASS | MOD01_S2_FIX01_POLICY_VERSION_GATE_RED_GREEN_20261117.md | Operational approval/CR-02 still pending |
| S2-FIX-02A/B request admission ordering | SCOPED_SOURCE_PASS | MOD01_S2_FIX02B_ORDERED_ADMISSION_RED_GREEN_20261117.md | Cross-process replay, policy revoke/DB commit, transport acceptance |
| S2-FIX-03 old foreign-owner terminal denial | SCOPED_SOURCE_PASS | MOD01_S2_FIX03_FOREIGN_SESSION_TERMINAL_RED_GREEN_20261117.md | Broader gateway/durable attempt terminal behavior remains separate |
| S2-FIX-02C 32a durable receipt/output writer | SCOPED_SOURCE_PASS / SQL_LIVE_HOLD | 32a migration & durable writer receipts, CanonicalMessageService and TurnReceiptRepository | PG multiworker, crash/outbox, grant revoke, no broad ENFORCED |
| Post-audit FIX-02 32b mixed-writer fence | SOURCE_PRESENT / OFFLINE_SCOPED_PASS / PG_LIVE_HOLD | uncommitted 32b_s2_mixed_writer_fence.py; nullable marker; Session-first Assistant; offline 8 PASS, combined prior 54 PASS | PostgreSQL trigger privilege/visibility/locking, SQLSTATE transport mapping, old/new worker interop, DDL rollout/rollback plan, current aggregate timeout; PostgreSQL-only fence does not change intentional SQLite P1 RED |
| Post-audit FIX-01 owner-scoped Idempotency-Key | DESIGN_ONLY / SOURCE_PATH_NOT_FOUND | proposed ADR; no key mapping implementation found in inspected Gateway chat endpoint/CanonicalMessageService/chat-data models | Frozen client intent v1 hash; canonical owner+endpoint mapping SQL, 428/409/202/status, TTL/replay, no-session-id retry, 2-connection behavior |
| Post-audit FIX-04 execution-generation output ownership | DESIGN_ONLY / SOURCE_PATH_NOT_FOUND | proposed ADR; ChatTurnReceipt/Output currently lack active_execution_id/epoch fields in reviewed schema | Reuse AE R12 execution ID/lease; generation CAS, stale event/stream rejection, tombstone and output slot ownership, schema migration |
| CR-02 Auth grant revoke-vs-commit | OPEN_DESIGN/HOLD | MOD00/S2 design ledger and post-audit ADR; existing Auth/Capability still owns grant | Review grant epoch and SQL commit linearization, avoid duplicated auth parser or bypass |
| Durable transactional outbox/recovery | NOT_IMPLEMENTED_IN_REVIEWED_CHAT_PATHS / HOLD | SessionRuntime notes outbox needed; no chat outbox model/service in inspected chat persistence | Atomic output+event intent, recover committed output without re-running Agent/Tool, idempotent emission |
| Post-audit FIX-03 terminal after durable output commit | DESIGN_ONLY / SOURCE_PATH_NOT_FOUND | Gateway chat_router listens provider.* terminal, no chat.output.committed/failed in inspected Session/Gateway paths | Attempt correlation and committed terminal, SSE [DONE] only after SQL commit, 202 per duplicate, timeout/disconnect/error redaction; integrate with outbox |
| PG/ASGI/two-worker acceptance | TEST_HOLD / NOT SOURCE IMPLEMENTATION | no S2 Test DSN/opt-ins, current PG oracle skipped, P1 SQLite 5 intentionally RED | Run only AFTER source gates are closed and dedicated empty loopback PostgreSQL Test owner/role attested |

The 32b migration source is NOT applied anywhere; the new Message model requires column 32b on the target PostgreSQL schema, so never deploy the updated runtime against 32a in production. Failure of unmodified old durable worker to stamp marker is a mandatory drain/cutover condition.

## 3. Wider architecture backlog (module ownership first)

Original module audit A0..A7 identifies additional source architecture work. No dedicated completion checkpoint for MOD-02..MOD-07 was found in the 46 current checkpoint filenames; this means UNRECONCILED/NOT CERTIFIED, not proof all constituent code is absent.

| Priority | Track | Unfinished interface/contract | Existing owner to reuse |
|---|---|---|---|
| Core P1 | MOD-02 | Agent–Capability port direction and single Tool/HITL/grant authority; decouple reverse imports incrementally | ToolExecutionPort, CapabilityToolExecutionAdapter, CapabilityRuntime/AgentRuntime |
| Core P1 | MOD-03 | Durable Task/Claim/Execution/Branch persistence facades, preserve single UoW, CAS/lock and schema | DurableAgentStore, AgentRepository and same SQL UoW |
| Core P1/P2 | MOD-04 | TaskBudget versus UBQ reservation/admission/Task lifecycle; no split commit/double charge | TaskBudgetService, existing UBQ services |
| Core P2 | MOD-05 | Provider capability declaration versus implemented operation, typed unsupported paths | ProviderRuntime and existing handlers |
| Core P2 | MOD-06 | Context JSON helper DRY + client/server schema wire parity without changing hash bytes | current Context codecs and protocol schemas |
| UX P2 | MOD-07 | Client/MCP/HITL, typed DI, UI state and adapter lifecycle | existing ClientRuntime/UIBridge/DI/dispatcher, no duplicate tool executor |
| Later | R14 composed A2/B/C, R9-H full matrix, R14 release, Owner approvals | Existing source tests and incomplete test/operational gates; do not class as missing product feature | historical R14 evidence / approved test harness |

AIC/AAT/TBO remain RESERVED/NOT OPEN: intentionally excluded from this completion drive unless the owner separately activates their scope.

## 4. Recommended source-first execution order and dependencies

**Wave F0 — Contract reconciliation & stop duplicate work (documentation/source review).**
Freeze one current owner/feature matrix using inspected source; record unresolved choices D00-01..07, S2 Idempotency key contract, Agent execution provenance and CR-02 authorization. Do not rewrite 6k-line modules en masse. Freeze the 21 dirty-path manifest and staged/diff scope.

**Wave F1 — Close current MOD01 persistence correctness (small source patches, no DB writes).**
Review/fix 32b SECURITY INVOKER grants, SQLSTATE mapping, full UPDATE identity-immutability policy, PostgreSQL/read-committed witness design, migration compatibility and rollback contract. Separate SQL fence source readiness from real PostgreSQL evidence. New runtime ORM and Alembic 32b must ship as coordinated rollout, never independently.

**Wave F2 — Complete HTTP durable request identity (post-audit FIX-01).**
Implement owner-scoped Idempotency-Key ingestion, versioned canonical client intent, SQL mapping (new additive migration/repository under one UoW), 428/409 and separate 202/status response; no duplicate Agent execution, no client-supplied attempt ID. Lock order: idempotency mapping -> owned Session -> receipt -> Message; verify against absent session_id and Session transfer.

**Wave F3 — Complete Agent output ownership (post-audit FIX-04 + CR-02).**
Extend receipt/output with execution_id/epoch and CAS; reuse R12 AgentExecutionContext/lease, protect stale Provider outputs/buffers; define/implement current-grant epoch versus SQL commit ordering with Auth owner. Preserve legacy output behavior and client trust boundary.

**Wave F4 — Complete reliable terminal settlement (outbox + post-audit FIX-03).**
Atomic outbox/recovery for committed response; publish terminal only after committed message/output, correlate unique HTTP attempt, SSE success only after DB success, no replay canceling leader, no silent lost result after crash. Avoid unverified exactly-once Agent/Tool promises.

**Wave F5 — Finish module architecture contracts.**
MOD-02 (Capability port) and MOD-03 (persistence facade) first; MOD-04 budget/UBQ next, then MOD-05 Provider, MOD-06 Context/schema and MOD-07 Client/UI/DI. Separate scoped source slices and ensure no duplication or public breaking change. These modules can be worked in bounded parallel lanes after ownership map is frozen; they do not all block a FIX-01..04 implementation.

**Wave V — ONE consolidated live verification / remediation wave (after code freeze).**
Then run full static/import and scoped local tests, actual isolated PostgreSQL 32a->32b and later migrations, direct ORM INSERT/UPDATE matrix, 2 real pinned-version processes (legacy/durable, both orders), Auth/CR-02 grant revoke, output stale epoch, attempt idempotency, HTTP/SSE terminal, outbox crash/recovery, performance p50/p95, Windows/Linux CI and R14 composed recovery. Repair by root cause, rerun exact failed selectors and complete final matrix. Preserve manual quality gates and release authority. This is ONE planned acceptance campaign, not a promise all tests can run without an attested backend.

**Safety exception:** Keep source-local RED-first unit/contract/syntax tests while developing each wave. Large integration PG/ASGI/multiworker, benchmark, restart and live UI tests are deferred to Wave V. Never disable guards or declare false GREEN to defer a source bug.

## 5. Risks / decisions / exit

1. Owner must explicitly decide whether the scope of 'everything unfinished' is the entire MOD-02..07 architecture program or the narrower MOD01 S2 product path before expanding invasive refactors. This document inventories both; no unconditional source-edit authority is inferred.
2. Critical release blockers: no approved S2 isolated PG Test, current 32b runtime/DB schema coordination, SQLSTATE error shaping, Auth grant epoch, ownership generation, postcommit outbox, cross-version old durable worker cutover.
3. Legacy naming overlap: old S2-FIX-01 and S2-FIX-03 scoped PASS must not be mistaken for post-audit FIX-01 and FIX-03 completion.
4. Historical checkpoint statuses are pinned to old HEAD and should not be mass-rewritten; use this reconciliation and a change log.
5. Fresh verification performed for THIS planning turn: Git HEAD/branch/dirty files, source existence/signature inspections and documentation inventory only. No pytest, PostgreSQL, DDL, service/Host or production code edits.

**Exit decision:** SOURCE_COMPLETION_BACKLOG_RECONCILED / ALL_FEATURES_NOT_YET_COMPLETE / ONE_WAVE_E2E_PENDING. Implementation/merge/release remain separate, approval-controlled steps. Next action: take F0/F1 bounded slices while preserving existing dirty working tree; no Host replacement, ENFORCED activation or production migration.
