# Personal Server First — P0 functional source audit + real Chat acceptance

Date: 2026-11-21, Asia/Ho_Chi_Minh
Checkpoint version: PERSONAL-P0-SOURCE-AND-CHAT-20261121-v1
Repo: E:\assistant; branch feature/mod01-s2-server-default-red-first
HEAD at audit: dc123e92e7c3c925448ff4fad0eac225ded855a3
Authority: User asks to continue original personal-server-first goal; examine CURRENT source and original objective, identify PARTIAL/BROKEN in Client–Gateway–Provider–Agent–Capability/Tool–Persistence, prioritize usable functionality, minimal authorized edits, ENFORCED OFF, no merge/deploy.
Contract: One personal Owner and functional daily use; do not expand multiuser, HMAC-v2, distributed recovery, PostgreSQL multiworker, or ENFORCED. No preexisting dirty-source edits without explicit scope. Do not invent Provider production availability.

## 1. Source-of-truth and Goal Ledger

Original project goal: docs/checkpoints/current/PROJECT_PERSONAL_SERVER_FIRST_20261119.md (goal priority, not broad implementation grant).
Current code: se/src/personal_server.py, se/src/personal_preflight_launch.py, se/src/main.py, se/src/transport/gateway/api/v1/chat_router.py, se/src/runtimes/workflow/runtime.py, se/src/runtimes/provider/runtime.py, se/src/runtimes/session/runtime.py, se/src/runtimes/agent/coordinator.py, cl/src/core/gateway_client.py, cl/src/ui/personal_chat_bridge.py, cl/src/main.py.
Historical/checkpoints are only clues, not evidence of current behavior. Re-ran current source and real local TCP.
Current session baseline: .test-runtime/ps_p0_completion_20261121/baseline.json, SHA256 fc2a89a8f8c7ae76ef9e2dd0a5c20bb2ccea5b170eaa81f40d98573169d3ad45. 153 Git status entries frozen before QA work, no staged files. All QA artifacts in ignored .test-runtime. No production or test code changed this slice.

## 2. Functional matrix (source + direct runtime evidence)

P0-01 Bootstrap/Auth/Readiness/Shutdown: PARTIAL / WORKING_SCOPED. Genuine Owner JWT/login and /health,/ready HTTP 200 on actual FastAPI/SQL; Windows QA TCP server cleanly shutdown, PID 9412 absent and port closed. Strict SQLite migration preflight had prior 7 PASS. However F-01 pre-Kernel EventingManager.shutdown omission remains 3 test RED from checkpoint PS_STAB03_F01_EVENTING_RED_ONLY_20261120.md; real leak not proven. First-user live schema prep requires operator-controlled migration; no Main Host production deployment.

P0-02 Client→Gateway→Provider DIRECT chat: WORKING for offline Mock Provider, PARTIAL for real external Provider/physical UI. Actual FastAPI + real SQL-backed Owner: unauthorized POST Chat 401; valid Owner 200; response provider mock; history /v1/sessions 200 and /v1/sessions/<id> 200; SSE contains content and [DONE]; restart separate FastAPI lifespan and GET owned session 200; SQL one session/four messages and PRAGMA integrity_check ok.
Evidence direct_chat_stream_restart_v3_run.txt exit 0 SHA256 bb224f2f7ea70c3ba37540e9ed45de30c5c8e8c624ccae145dd4dd7e4c875c07.
PHYSICAL OS TCP acceptance: Windows Job-owned genuine Uvicorn worker PID 9412, 127.0.0.1 ephemeral port. Genuine cl.src.core.gateway_client.GatewayLLMClient.login, send_request DIRECT and ._stream_response, get_session all PASS. Unauthorized HTTP Chat 401. SSE parsed by real Client with 1 nonempty GatewayStreamChunk. Worker shutdown and port closed, no private QA credential file remains; SQL Session count 2, Messages 4→8 and integrity ok. Evidence client_tcp_acceptance_v3_run.txt exit 0 SHA256 5d476cca2ab19a481d59ade58db1af66faf3f84ed5034413cce76a8e40ec1f59; client_tcp_v3_receipt.json SHA256 68011450c5aa9cb3f494eff250f14de9e011cb558fa5e572c394ce45034f6ae0.
NOT VERIFIED: real Internet Provider model, real secret custody/egress, physical Windows WebView, multiple simultaneous requests, retries after actual dropped connection. No claim of full release.

P0-03 AgentRuntime/Task/Provider: PARTIAL. Current test run of PS-F03 durable task and MOD01 routing: 51 PASS, exit 0; p0_agent_task.txt SHA256 88f9de9c0eb6dc380ba036528a6ae5f44a2509bb25b5b8a374b66dd0179e36d1. Prior real ASGI + signed JWT + Mock inference + SQL Task and cold readback success in PS-F03 checkpoint, but not rerun physical Client Agent on current slice. Current code uses agent_registry lookup by assigned_agent_id for new execution, with a separate durable Task store; restoring arbitrary dynamic Agent definition after process restart is not proven. Real external inference NOT VERIFIED.

P0-04 Capability/Tool/HITL: PARTIAL. Current test run se/tests/integration/test_ps_f04_tool_hitl_persistence.py: 3 PASS, exit 0; p0_tool_hitl.txt SHA256 512347ca8a8041ebbdd48edd48b4a5e8f6f3283d4e9f761a295e5eb53cd1d930. Includes true localhost TCP WebSocket, allowed Tool invoked once, denied Tool no effect, SQL Tool Result durable. However HITL callback is QA-driven rather than physical desktop GUI; actual OS file side effects not certified. No source changes required.

P0-05 Session/Message/Task Persistence & Backup: PARTIAL. New actual Client TCP turns produced two Sessions/eight Messages with one synthetic Owner; independent SQLite after stop integrity_check ok. Full backup_database/restore_database into fresh QA paths preserves all eight Message rows and digest, two Sessions, Owner; PRAGMA foreign_key_check empty. p0_full_chat_restore_receipt.json SHA256 8ce57e38ae6cbcc6a81cc9eb0d3d752aac4a447a9cdfb3a3cf9d48f6edd3a723. Prior PS-F03 and PS-F04 each cover Task and ToolResult durability. Still missing complete object-local assets/Chroma/config/secret backup and hard-crash in-flight operation recovery. No actual production Owner DB touched.

Desktop UI: PARTIAL. cl/src/main.py instantiates PersonalChatBridge; current PS-F02 Client safety/UI bridge regression 36 PASS. Actual WebView/window/click/HITL confirmation is NOT_RUN, and cl/src/main.py hardcodes localhost:8000 while server port can vary; needs a deliberate desktop configuration/packaging test before the UX can be declared complete.

## 3. RED in old offline test is fixture mismatch, not demonstrated production outage

Command: venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/e2e/test_v1_offline.py::test_v1_provider_apis_are_offline
Observed 504 GATEWAY_RESPONSE_TIMEOUT after 5s, test exit 1. Log offline_provider_baseline.txt SHA256 2b43ca8ffccd25a2d729eaad343ae3bfbd724172ccdefd002c0ce922cccb849a.
Source trace: test fixture offline_app builds InlineEventBus, WorkflowRuntime and DirectChatRuntime but lacks SessionRuntime and its provider.chat.responded→persistent assistant output→chat.output.committed event. In current chat_router.py non-Agent DIRECT requires chat.output.committed before non-streaming HTTP completes. Therefore the old fixture does not implement the updated real runtime chain. This is strong fixture contract drift, not evidence that production DIRECT chat fails, as contradicted by the fresh true FastAPI and physical Client TCP acceptances above. Do not mask by simply increasing response timeout; preserve security/persistence guarantees. Fix the existing dirty test fixture separately when its authorized scope is confirmed.

## 4. QA harness limitations and false signals

Initial attempt to copy an older Alembic-migrated fixture into a new QA DB hung before Chat; no actual Chat requests were sent. Replaced with fresh isolated SQLAlchemy create_all only in QA. This timeout is NOT a product Chat defect.
Two early TCP worker QA generations had /ready 200 but probe treated them as unhealthy because the witness endpoint required Owner JWT in addition to QA token. Corrected QA runner to login first, then verify PID with JWT+witness. Those fixture mistakes were not promoted as production failures.
One concurrent regression run timed out in the orchestration layer; the completed per-suite logs show Agent 51 PASS, HITL 3 PASS, Client 36 PASS; combined Owner/Backup run was not recorded as PASS. Backup/restore independently verified directly on synthetic Chat DB.
The real TCP worker process and QA-only credential file were cleaned up; no service, permanent listener, production account or extra Host was created.

## 5. Prioritized concrete next functional actions

A. P0-03: reproduce an Agent definition + completed Agent Task across restart, then create a NEW Task with that same Agent after restart. Determine whether built-in definitions loaded by register_builtin_support are sufficient or dynamic Agent definitions must be persisted/reloaded; reuse existing registry/catalog/SupportLoader rather than adding another Agent store. Only fix an observed functional RED.
B. P0-02: real Provider selection and Client→Gateway Chat with an explicitly supplied, approved credential configuration; verify effective provider, stream/error/fallback and Owner history. Never log/print Provider secrets. Physical Desktop WebView/bridge acceptance next; respect the user-specified local gateway port.
C. P0-04: physical HITL UI approve/deny with a safe Tool, verifying no unapproved side effect.
D. P0-05: complete asset/Chroma/config backup with secure Owner-only custody; do not claim SQLite backup covers external resources.
E. P0-01: close F-01 Eventing partial-start cleanup without architecture refactor and preserve previously pinned main.py ChatGrantEpochAuthority; defer until safe scoped authorization. This is P2 lifecycle and should not indefinitely stall core user-facing functionality.

Do not reactivate ENFORCED, multiuser or HMAC-v2 solely on roadmap references. Read the current actual source and prove user-facing behavior before marking WORKING.

Task verdict: CURRENT_P0_MATRIX_COMPLETE; P0-02 MOCK_REAL_TCP_WORKING; SOURCE_UNCHANGED; WHOLE_PERSONAL_SERVER_PARTIAL_NOT_RELEASE_READY.
