# P0-02-CHAT FIX-A/B/C/D — RED to GREEN source checkpoint

Artifact: ASSISTANT-P0-02-CHAT-FIX-ABCD-20261119 / v1.0
Date/timezone: 2026-11-19 / Asia/Ho_Chi_Minh
Repo: E:\assistant (Windows 11)
Branch: feature/mod01-s2-server-default-red-first
Exact HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Source stage: IMPLEMENTED / SCOPED_GREEN
Product stage: LIVE_ACCEPT_HOLD / ENFORCED_OFF
Authority: user follow-up to fix P0-02 issues; no permission for commit/merge/push/migration/deployment/Main Host replacement.

## 1. Goal and scope

Restore personal-owner DIRECT chat reliability: bounded network operations, safe SSE terminal classification, no blind POST retry, distinct UI failure states, server post-SQL-commit terminal and discoverable Session ID, and bounded history GET retry.

Do not expand to multi-user/distributed workflows, HMAC-v2 or Agent ENFORCED. Existing LEGACY Agent and LOCAL_OFFLINE behavior remain compatibility surfaces.

## 2. Source and fixture changes

Production:
- cl/src/core/gateway_client.py: bounded connect/read/SSE timeouts, streamed bounded frame parser, typed failures, conservative handling of unexpected EOF, safe history GET retry only.
- cl/src/schemas/response.py and se/src/domain/schemas/response.py: optional session_id in GatewayResponse and GatewayStreamChunk.
- cl/src/ui/bridge.py: distinguish FAILED and INDETERMINATE, sanitize unexpected error display.
- cl/src/ui/web/js/app.js and cl/src/ui/web/js/state/conversationStore.js: preserve execution terminal states; block unsafe resend of indeterminate POST.
- se/src/runtimes/session/runtime.py: publish DIRECT committed/failed terminal after actual Assistant persistence result, without activating advanced durable receipt/outbox.
- se/src/transport/gateway/api/v1/chat_router.py: await DIRECT commit terminal for HTTP and SSE, correlate Session and turn, return session_id, with advanced Agent branches unchanged.

Test-only adjustments:
- se/tests/architecture/test_stream_content_contract.py: existing fake writer returns True on a successful commit (previously None); original buffer assertions preserved.
- se/tests/transport/test_chat_sse_lifecycle_regressions.py: existing simulated Provider-completion cases now emit simulated post-persistence commit event. Existing time/ordering/unsubscribe assertions preserved.
- se/tests/transport/test_p0_02_direct_commit_emission.py: five new direct SessionRuntime outcome tests.
- RED01 test files extended with HTTP/SSE Session identity, partial transport chunks, pending/waiting, legacy fallback, and direct SSE failure terminal. Original RED oracle expectations retained.

## 3. Source identity and preservation

Before FIX implementation, pre-existing 76 dirty/untracked entries pinned by name+file-SHA digest:
6d16f46d42685c6b12b6188bedd6c219c63f03044ede2dfbe4091ce870530634.

The existing dirty Server files were backed up byte-for-byte before touching:
- se/src/runtimes/session/runtime.py: 7dc4324b92c6030a1bfecfb66c5e0cad0bbafa56077097daa3c9f490a6da8b88
- se/src/transport/gateway/api/v1/chat_router.py: b01efb5c84af46c5ebae009ec157be6b2676811422e47b471853291da6f0e86e
- se/src/runtimes/workflow/runtime.py: 915acaf1f02edfecacd7189e0b98d874fb99c0e1af447fad697eeebe1df63280 (unchanged)

Backups: .test-runtime/p0_02_chat_fix_20261119/protected_before/
Diff to these backups contains only the intended DIRECT terminal changes. No old source was reset, staged or committed. Remaining prior dirty files retain their original hashes.

Exact source/test path hash manifest:
.test-runtime/p0_02_chat_fix_20261119/changed_path_sha256.json
SHA-256: 7fcf6dba90e985c4388bf1a0a150c9765a345e681988699866eda3f811e2018f

## 4. RED-to-GREEN test evidence

Original RED01 baseline on unchanged production: 15 failed / 16 passed; 55 legacy baseline passed, prior checkpoint P0_02_CHAT_RED01_TEST_ONLY_20261119.md. During remediation, two additional compatibility RED tests reproduced WAITING-with-error-code and AGENT_FALLBACK-with-error misclassification; reordering SSE status handling resolved both.

Fresh source-verification batches (venv Python, pytest -q -p no:cacheprovider):
- CLIENT: 83 passed; .test-runtime/p0_02_chat_fix_20261119/receipts/client.txt; SHA 65304b944869ab5337849c749b95cb22a32f7a5f8aaa2427786406bdcbdb8126
- SERVER_TRANSPORT: 39 passed; receipts/server_transport.txt; SHA 27cee2356fc1a93444c119355e6ec15ea5e13593fe0f89fba0b899eb9312b9de
- SERVER_ARCH: 70 passed; receipts/server_arch.txt; SHA dcfd7e01a4f4d1c325fb686fe0d719edfd1ea69ed41cc64ed510b9f6031200b3
- LEGACY_COMPAT: 74 passed; receipts/legacy_compat.txt; SHA 94945189630e7060e881d2780ce174559e16f4b031868a8b4565c40db0eb226a

Total: 266/266 PASS; zero test failures in these scoped selectors. Two nonblocking warnings: Starlette HTTP 422 deprecation and Alembic config path_separator.
Node --check for the two modified JavaScript files: PASS.
Python ast.parse for modified Python paths: PASS.
git diff --check: PASS; Git emitted line-ending normalization warnings only.

Proof tier: synthetic unit/transport and deterministic fake SQL/EventBus, not live external Client/Gateway/Provider/DB E2E.

## 5. Requirements and status

| REQ | Proof/status |
|---|---|
| A: timeout, safe streaming, malformed/error/EOF/oversize frames | SCOPED_GREEN |
| B: distinct UI FAILED/INDETERMINATE and no implicit resend | SCOPED_GREEN |
| C: DIRECT postcommit HTTP/SSE terminal and owner Session ID | SCOPED_GREEN |
| D: bounded history GET retry only; POST never automatically retried | SCOPED_GREEN |
| Agent legacy/local-offline compatibility | SELECTOR_GREEN; full UI not run |
| Existing ENFORCED safeguards | SOURCE_UNCHANGED flags; live E2E NOT_RUN |
| Live personal server acceptance | HOLD |

## 6. Risk and next handoff

Important limitation: DIRECT committed terminal is an in-process EventBus event. Crash between SQL commit and HTTP/SSE emission can still yield INDETERMINATE; no durable DIRECT replay/status exists. Do not auto retry POST, reuse advanced Agent status or claim exactly-once tool effects. Requires a separately authorized owner-scoped DIRECT idempotency/recovery design integrated with P0-05.

INDETERMINATE deliberately disables input on affected chat; the UI does not yet provide a verified safe reconciliation/unlock action. A new chat remains possible. For one-owner acceptance, add a readback-based reconciliation action (and proof of original turn) rather than silently resending POST.

No actual provider calls, actual desktop acceptance, PostgreSQL migration, real SQLite restart/crash replay, independent reviewer or deployment performed. Required true end-to-end functionality therefore remains HOLD/UNVERIFIED beyond the code-scoped changes.

Self-authored patch was self-reviewed against source backups and source trust boundaries; not independently approved. No stage/commit/merge/push, no ENFORCED, no Host changes.

## 7. Changelog

v1.0 2026-11-19: FIX-A/B/C/D source implementation, corrective compatibility RED tests, four scoped full-GREEN suites, protected dirty state verified, release HOLD.
