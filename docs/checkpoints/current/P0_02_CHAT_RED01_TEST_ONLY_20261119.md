# P0-02-CHAT-RED01 — Test-only checkpoint

Artifact ID: ASSISTANT-P0-02-CHAT-RED01-20261119
Version: 1.0
Date/timezone: 2026-11-19 / Asia/Ho_Chi_Minh
Owner goal: personal AI server and desktop client before multi-user expansion
Repo/branch: E:\assistant / feature/mod01-s2-server-default-red-first
Exact HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Authority: test + fixture + checkpoint only; no production, schema, ENFORCED, Host, staging, merge or push.
Exit: BEHAVIORAL_RED_CONFIRMED / BASELINE_GREEN / PRODUCTION_UNCHANGED / RELEASE_HOLD.

## 1. Protected source

Initial Git porcelain entries: 76, including existing dirty and untracked paths.
Baseline protected manifest SHA256 (names plus SHA of regular files):
6d16f46d42685c6b12b6188bedd6c219c63f03044ede2dfbe4091ce870530634.
After adding six test/fixture files: 82 entries; excluding these six, 76 protected entries and exact same digest. Old dirty files and CHECK_POINT_ACTION.md were not changed. This new checkpoint is independent, not a rewrite of old checkpoint history.

Host: Windows 11, Computer Bridge, workspace assistant, repository venv/Scripts/python.exe, pytest and Node v24.19.0.
No actual Provider/network/SQL service invoked, no real user secrets in fixtures.

## 2. New paths and pinned SHA256

| New test/fixture path | SHA256 |
|---|---|
| cl/tests/fixtures/p0_02_chat_wire.json | 7d4a548f57d5d45cc1410329f157e39a19d7efc909f2789bfb5daf9b27cef1ea |
| cl/tests/test_p0_02_chat_gateway_contract.py | 47ed253e1735469c6a5573ad36e9e2467c4b7a43bd3f252be4fcd9c4f33e1ee0 |
| cl/tests/test_p0_02_chat_ui_terminal.py | 9c476b8bf7a8a5a3a6e84f403f24d7eea6c95b73dc036bdcaf60473c015a3821 |
| cl/tests/test_p0_02_chat_conversation_store.py | 6792fad20e7c73b00a43c73e1d0242d3ce0c0cc8b67dcc47521c6829b9dedc25 |
| se/tests/transport/test_p0_02_direct_chat_terminal.py | a2db5e0b648c07b8198ae333235e6eb516e465b5cf0cca61df8d3e035075f534 |
| se/tests/architecture/test_p0_02_chat_history_contract.py | c8a499aeee784a9e6cd8bbd326a31375158ec38d3aa50745de9ea8da6878f368 |

No existing tracked test or production source was modified.

## 3. Executed tests and scope evidence

Run all five newly authored Python test files with repo venv, pytest -q -p no:cacheprovider --tb=line:
**15 failed, 16 passed; exit 1 expected RED; 0 collection errors; no xfail/SKIP counted.**

Sanitized local receipt: .test-runtime/p0_02_chat_red01_20261119/new_suite.txt
Receipt SHA256: a0cc94ba82c74a3710cf71dba4eba4ddab21a62fa5b7eb459728cf7cf0a32426

Fresh regression selectors: cl/tests/test_schema_contracts.py; cl/tests/test_cl_ui_2a_conversation_state.py; cl/tests/test_ui_app_bridge.py; cl/tests/test_client_auth_session.py; se/tests/architecture/test_chat_execution_profiles.py; se/tests/transport/test_r2_1_failure_transport.py; se/tests/transport/test_chat_sse_lifecycle_regressions.py:
**55 passed; exit 0.** The earlier smaller 34-pass baseline was superseded by 55-pass expanded regression.

### RED findings, all behavioral (15)
- 3: C03/C04/C08 POST connect/nonstream-read/SSE timeout absent.
- 1: C06 EOF without DONE silently treated as complete.
- 1: C07 structured provider error misrouted to Pydantic SSE chunk validation.
- 3: C09 malformed UTF-8, malformed JSON, oversize frames lack bounded classified failure.
- 2: C14 history GET timeout missing, transient safe GET retry absent.
- 2: C11/C21 UIBridge and JS state collapse unknown outcome into TERMINAL.
- 2: C17 actual Gateway route returns provider success before held SessionRuntime commit and after injected persistence failure.
- 1: C19 generated Session ID absent from response.

### Comparator success (16)
Existing request DTO/response behavior, SSE ordering and repeated legitimate chunks, HTTP status, no blind POST retry, owner-scoped Session read, sequence order, mixed content codec, and conversation selection.

## 4. Limits and risk

C17 uses real chat_completions_proxy and SessionRuntime._on_provider_responded but the SQL write and EventBus are controlled fakes. It proves an ordering gap, NOT actual database crash/restart behavior.
History uses fake UoW plus actual SessionRepository query construction and ContextEngine codec. Live database/socket, real provider and post-restart acceptance are untested.
Agent ENFORCED-only Idempotency status is NOT reused for DIRECT. Never auto-rePOST after unknown DIRECT result without a new approved canonical replay fence.
The proposed INDETERMINATE terminal and SSE_FRAME_TOO_LARGE code are test contracts, not shipped APIs.

## 5. Gate status and next handoff

- G0 HEAD, protected bytes and branch: PASS.
- G1 baseline and synthetic fixture: PASS.
- G2 Client SSE/error/retry behavioral RED: CONFIRMED.
- G3 Gateway/SQL terminal and omitted Session ID RED: CONFIRMED.
- G4 history ordering, Owner isolation, codec: SCOPED PASS; real SQLite/PG/restart HOLD.
- G5 production RED-to-GREEN: NOT APPROVED / NOT RUN.
- G6 live personal-server acceptance: HOLD.

Next separate Owner-approved source slices: FIX-A bounded HTTP + SSE parser; FIX-B UI state; FIX-C postcommit DIRECT terminal and Session ID (coordinate P0-05); FIX-D safe read-only history retry. Re-run these tests and existing regression after any change.
No git add/commit/merge/push or configuration changes in RED01.

Change log: v1.0 2026-11-19, first source-accurate P0-02 test-only implementation and receipt.
