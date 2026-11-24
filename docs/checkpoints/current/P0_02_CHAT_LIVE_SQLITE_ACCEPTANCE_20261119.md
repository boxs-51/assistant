# P0-02-CHAT LIVE SQLite acceptance (2026-11-19)

Repo: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Authority: VERIFY_ONLY; no production, migration, ENFORCED, Main Host, commit/merge/push changes.
Overall: PARTIAL_PASS / RESTART_HOLD

## Scope and method

Actual production create_app(ConfigSchema) + Uvicorn TCP bound to 127.0.0.1, actual authentication middleware, Workflow/SessionRuntime, actual offline Mock Provider and SQLAlchemy SQLite UoW. Actual Client GatewayLLMClient tested over HTTP.
Isolated SQLite: .test-runtime/p0_02_chat_tcp_r2_20261119/live.sqlite
Harness: .test-runtime/p0_02_chat_live_20261119/test_tcp_sqlite.py
Evidence: .test-runtime/p0_02_chat_tcp_r2_20261119/evidence.json
Evidence SHA256: 98ea10059a2d826ac42a2d951dab904f87f55c5c7d571f351e27a01b2965995d

All test data synthetic. Provider only mock, no external provider calls. Authentication enabled, guest access permitted. Agent selection LEGACY; durable writer and post-audit lifecycle both false.

## Test outcomes

| ID | Observation | Status |
|---|---|---|
| LIVE-01 | Gateway /health and /ready: 200 | PASS |
| LIVE-02 | Guest auth issued token, independent unauthenticated GET: 401 | PASS |
| LIVE-03 | DIRECT nonstream HTTP, response and session_id | PASS |
| LIVE-04 | DIRECT SSE: 1 chunk, [DONE], matching session_id | PASS |
| LIVE-05 | GET history: 4 messages and sequence 1..4 | PASS |
| LIVE-06 | Foreign guest history: 403 | PASS |
| LIVE-07 | Gateway shutdown, connection refusal for Client POST and GET | PASS |
| LIVE-08 | In-process app restart | FAIL, DuplicateTimeseries |
| LIVE-09 | Independent OS-process restart | NOT_RUN; safe job launch blocked |
| LIVE-10 | Session readback after OS-process restart | NOT_RUN |
| LIVE-11 | Midstream network interruption and crash window | NOT_RUN |

Read-only SQLite witness after shutdown: 57 tables; 1 Session; 4 Messages; 2 synthetic Users. Message roles user, assistant, user, assistant, two distinct turn IDs, sequence 1..4 in the same Session. SQLite size 1,175,552 bytes. SHA256 bf0dbafd46991c70716b8930c29cdeddb6d3f3cc344ed4044409ea910764408f.

An earlier unauthenticated check incorrectly reused the first guest HTTP cookie and returned 200. This was a test-harness bug; the fresh cookie-free Client check returned 401 on the clean second run. This is not a production auth failure.

## Confirmed P1 application lifecycle issue

After successful first Uvicorn shutdown, recreation of the app in the SAME Python process fails with prometheus_client.registry.DuplicateTimeseries (P0_02 TCP QA_requests_total). The source chain:
- se/src/main.py:1469 bootstrap_observability
- se/src/main.py:767 setup_gateway_observability
- se/src/transport/gateway/middleware/metris.py:132 init_observability
- se/src/infrastructure/observability/__init__.py:18 constructs another GatewayMetrics
- se/src/infrastructure/observability/metrics.py:7 Counter uses the global registry.

This finding is limited to same-process application recreation, not fresh OS process restart. No metrics registry was reset and no production files were changed.

## Verification and remaining holds

Prior FIX-A–D source/test SHA manifest .test-runtime/p0_02_chat_fix_20261119/changed_path_sha256.json was read back and matched all files. Source HEAD is unchanged. First server task completed before network-refusal checks. The separate OS-process job attempt was blocked by host safety control before job creation; no attempt to bypass it.

Remaining: RED-first metrics lifecycle repair (separate approval), true OS-process restart with source/SQLite owner readback, network loss during active SSE, SQL commit->terminal crash gap. No change to advanced Agent ENFORCED or DIRECT automatic POST retry.

Production release / merge / deployment: HOLD / NOT AUTHORIZED.
