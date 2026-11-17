# MOD-01 S2-FIX-03 — Foreign Session Terminal Failure, RED → GREEN

**Date:** 2026-11-17 (Asia/Ho_Chi_Minh)
**Branch:** feature/mod01-s2-server-default-red-first
**Starting HEAD:** 59f1588cad10bf58d26446e97b9a9d1cbf4bafef
**Exact source/test commit:** dcb7f1c13f65c13e4c457ea730369a8cb2ac1827
**Disposition:** SCOPED_GREEN / ENFORCED_OFF / ASGI_POSTGRES_MULTIWORKER_HOLD

## Objective and owner-approved scope

Continue MOD-01 from S2-FIX-02B, finish the foreign-Session denial terminal path using the existing Workflow → admitted Session → CanonicalMessageService UoW. For a foreign Session on an ENFORCED Agent turn, preserve SQL owner checks; return one correlated, sanitized provider.failed without waiting for Gateway timeout or leaking Session/owner/SQL data. Keep DEFAULT LEGACY and DIRECT compatibility and do not modify Main Host, deploy, push, merge or enable ENFORCED.

## AS-IS trace / root cause

- GatewayChatRequest and authenticated identity enter Gateway chat_router, which emits transport.event.request_received and awaits provider.chat.responded/provider.failed with matching session_id and turn_id.
- WorkflowRuntime owns the ingress, validates ENFORCED Agent admission and sends chat.command.persist_admitted; SessionRuntime consumes a server-only bound decision before calling the existing CanonicalMessageService writer.
- CanonicalMessageService.persist_request_messages checks the existing Session owner within a SQL UoW before creating a Message or asset reference. Ownership denial raises MessageAccessDeniedError without committing.
- Previously SessionRuntime caught MessageAccessDeniedError and silently returned, emitting no provider.failed. Gateway HTTP or SSE therefore waited until timeout. For LEGACY/DIRECT, that silent behavior was intentionally an existing compatibility contract.
- During verification, an additional real SQLite RED test demonstrated that MessageAccessDeniedError also represented foreign canonical asset access. Initial naive error mapping incorrectly returned SESSION_NOT_ACCESSIBLE for an owned Session with a foreign asset; typed subclasses were required to avoid error misclassification.

## RED evidence

New file: se/tests/architecture/test_mod01_s2_fix03_foreign_session_terminal.py.

- Before the fix, in-process real EventBus/Dispatcher and Gateway invocation plus fake SQL UoW produced **3 FAILED, 1 PASSED**: nonstream HTTP timeout, SSE timeout, and no provider.failed from Session. LEGACY control passed. Failure was observed without any Agent execution or Session Message commit.
- After the initial Session terminal fix, **4/4 PASS**.
- SQLite asset-collision probe added next; with an owned Session and a foreign asset, the initial mapping was RED: **1 FAILED (7 deselected)**, expected ASSET_NOT_ACCESSIBLE but received SESSION_NOT_ACCESSIBLE.
- After application Message access type refinement, final **8/8 PASS**.

## Minimal production change and contracts

- se/src/application/messages/errors.py introduces MessageSessionAccessDeniedError and MessageAssetAccessDeniedError, both subclasses of the existing MessageAccessDeniedError to retain compatible broad exception handling.
- se/src/application/messages/service.py raises MessageSessionAccessDeniedError for existing Session owner mismatch in both request/message writers; it raises MessageAssetAccessDeniedError for foreign canonical asset permission failures. Existing single-UoW atomic owner/message/asset operations are preserved.
- se/src/application/messages/__init__.py exports the typed subclasses.
- se/src/runtimes/session/runtime.py catches the common MessageAccessDeniedError at the admitted persistence boundary, classifies the subtype, logs only safe error type and mode (no raw exception/IDs), and for server-verified ENFORCED Agent turns publishes one correlated provider.failed. Event details:
  - Foreign Session: HTTP 404, error_code SESSION_NOT_ACCESSIBLE, failure_domain SESSION_ACCESS, retryable false; generic error.
  - Foreign asset: HTTP 404, error_code ASSET_NOT_ACCESSIBLE, failure_domain MESSAGE_ASSET, retryable false; generic error.
  - Other MessageAccessDeniedError: HTTP 404, error_code MESSAGE_ACCESS_DENIED, failure_domain MESSAGE_PERSISTENCE, retryable false; generic error.
- DIRECT and LEGACY turns preserve existing silent denial behavior by explicit scope gate. ENFORCED flag is server-owned in admitted Session payload; not accepted directly from client request metadata.
- Gateway already has correlation, SSE single error frame + one DONE, and subscriber cleanup; no changes to Gateway/authorization, Agent registry, DB schema or provider runtime.

## GREEN evidence: exact committed SHA

Windows venv, commit **dcb7f1c13f65c13e4c457ea730369a8cb2ac1827**:

- 8/8 focused S2-FIX-03 tests PASS. Includes single correlated nonstream HTTP 404, SSE exactly one error frame + [DONE], request handler cleanup, non-disclosure, no Context/Agent execution, no Message commit.
- Real SQLite fixture: foreign Session existing owner and zero new Message entries after denial; foreign asset existing file and zero message/asset-reference mutation; owner Session retained.
- Compatibility: LEGACY and DIRECT foreign Session still silent on low-level writer; normal accepted admission and older SSE remain intact.
- Combined selected S2-FIX-01, S2-FIX-02A/B/03, R2.1 Gateway, Agent, Phase2, F4 SQLite/CAS suite: **196 PASSED / 0 FAILED / 0 SKIPPED in 6.30 seconds**, exit code 0. One existing Starlette HTTP_422_UNPROCESSABLE_ENTITY deprecation warning.
- Python compileall for message application, Session and new test: PASS. Scoped Git diff --check: PASS.
- No full network ASGI/Auth middleware, real PostgreSQL concurrent foreign ownership, multiworker/restart replay, response cancellation under transport disconnect or production throughput benchmark was executed in this slice. In-process Gateway invokes the real handler with synthetic Identity, not live Auth middleware.

## Risk / decision matrix

| Contract or risk | Status |
|---|---|
| Foreign Session ENFORCED fails before Context/Agent and without DB write | PASS in-process + SQLite |
| One correlated nonstream HTTP 404 or SSE error + DONE | PASS in-process |
| No foreign IDs/owner/SQL in event payload or frames | PASS in-process |
| Foreign asset typed separately, no message/reference write | PASS with real SQLite fixture |
| LEGACY and DIRECT compatible | PASS scoped; legacy silent denial intentionally remains |
| Multiworker EventBus replay / durable exactly-once turn | HOLD (S2-FIX-02C) |
| PostgreSQL concurrent owner/claim/rollback and Auth middleware ASGI E2E | HOLD |
| Atomic current entitlement revoke vs commit (CR-02) | HOLD |
| ENFORCED default activation / production merge | HOLD until independent approval |

## Git safety and handoff

- Production/source commit: dcb7f1c13f65c13e4c457ea730369a8cb2ac1827.
- Explicit preserved dirty files: CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md. Neither was staged, committed, reset or modified for S2-FIX-03.
- Frozen pre-FIX-02B independent oracle calls a removed SessionRuntime._on_request_received method; retain as historical evidence only. New explicit S2-FIX-02A/B/03 acceptance tests are authoritative for the current event graph.
- Next: S2-FIX-02C investigate UoW/queue retry crash/replay and concurrency, PostgreSQL/ASGI acceptance, plus an independent code/security audit of committed ordered admission and typed failure contracts. No release or Main Host update from this checkpoint.

**Exit:** S2-FIX-03 scoped functional GREEN on source SHA above, with operational and release gates HOLD.
