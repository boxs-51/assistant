# PS-F04 Personal Server — Tool/HITL/SQL test-first acceptance (2026-11-20)

Artifact: PS-F04-PERSONAL-TOOL-HITL-TEST-FIRST-v1.0
Repository: E:\assistant; branch feature/mod01-s2-server-default-red-first
HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3, unchanged.
Owner request: PS-F04 RED-first for Client–Gateway–AgentRuntime–CapabilityRuntime–Tool/HITL–Persistence, allow/deny, minimal source changes, retain dirty, ENFORCED OFF. No advanced SSE, migrations, production/Main update, commit, push, merge or deploy.
Verdict: PS-F04 scoped behavioral path PASS_WITH_LIMITATIONS. NO PRODUCTION BEHAVIORAL RED identified; test-first GREEN; production patch not required or attempted. Personal-server release remains HOLD.

## 1. Requirements, baseline and scope

REQ-01: Exercise actual Client HTTP run_agent through Gateway MultiAgentCoordinator to AgentRuntime and CapabilityRuntime.
REQ-02: Invoke HIGH-risk desktop Tool over real TCP/WebSocket with real ClientCapabilityRuntime, CapabilityDispatcher, LocalCapabilityExecutor and HITLManager; approve executes once, deny executes zero times.
REQ-03: Persist Tool Call, Tool Result and Task terminal state/output in canonical SQLite; independent read-only SQL verifies exact execution ID, Tool Call ID, error and output.
REQ-04: Preserve all original dirty files, ENFORCED OFF, do not enable migrations/multiuser/advanced recovery or release anything.
REQ-05: Use existing code paths and tests, avoid introducing a second authorization/Tool/HITL/persistence implementation.

Frozen pre-task git state: 126 porcelain entries, no staged; baseline .test-runtime/ps_f04_20261120/baseline.json SHA256 9613da790995963cb9cb88df0a10cce9be236740cc4f853055e0714f27334457.
Every original file/entry SHA256 remains unchanged, including dirty se/src/main.py, MultiAgentCoordinator from PS-F03, cl/src/ui/bridge.py and prior PS-F01/02/03 artifacts. Protected relevant production AgentRuntime, CapabilityRuntime, Provider adapters, Agent SQL persistence, Client CapabilityDispatcher, LocalCapabilityExecutor, HITL and source are byte-identical before/after.

New test ONLY: se/tests/integration/test_ps_f04_tool_hitl_persistence.py SHA256 74f4dbef0b8174f4d7482d7e571c2fe6daa41263d0c017c5fc9a7784c3511f73.
No production source modified, no dependencies added, no migrations or database changes outside isolated test fixtures.

## 2. Traced execution and reuse

Desktop PersonalChatBridge.run_agent → GatewayLLMClient HTTP → FastAPI multi_agent_router → MultiAgentCoordinator.create_session_async/create_task_async/start_task → AgentRuntime.execute with deterministic Inference → CapabilityToolExecutionAdapter → CapabilityRuntime → RemoteClientDriver → real local TCP WebSocket → GatewayRealtimeClient/ClientCapabilityRuntime → CapabilityDispatcher → LocalCapabilityExecutor → HITLManager (HIGH) → optional desktop.echo effect → capability.result or HITL_DENIED → AgentRuntime second inference → durable AgentToolCall/AgentToolResult and final AgentTask via existing DurableAgentStore/SQL UoW.

Reused original server/client E2E fixtures from se/tests/e2e/test_phase6_10_true_websocket_agent_client_loop.py, including real TCP Uvicorn and R14-C HIGH risk Tool registry. Reused _SqliteUow from se/tests/integration/test_r3_nested_agent_durable_lineage.py; reused existing AgentRuntime, MultiAgentCoordinator, Router, Client Gateway, Tool port, CapabilityRuntime and actual HITLManager. No test-only manual capability.result injection, direct dispatcher.dispatch or mocked ToolExecutionPort. Fake only deterministic Provider inference and injected synthetic owner identity on the minimal E2E Gateway; see limitations below.

## 3. Test-first evidence and interpretation

Step 1 (before modifications): reran preexisting R14-C real WebSocket approve and deny tests. 2/2 PASS, exit 0. Receipt .test-runtime/ps_f04_20261120/initial_hitl_e2e.txt SHA256 e5a5b7c64da9ae9f182220ffcb132fe7500e2e6fd753aa6ec2d8229bb0f8a914.

Step 2: added new integrated test before touching any production source. First test collection had ModuleNotFoundError from an incorrect NEW test-only import (se.src.infrastructure.storage.models.sql.multi_agent); classified FIXTURE_ERROR, not production behavioral RED. Removed unused incorrect import. Receipt e2e_red_initial.txt SHA256 3566dcf7fcd184323169435443405ae86ac8fcfcbf1d6fc2e2fda9310e935ddc.

Step 3: first executable new end-to-end behavioral tests already GREEN: 2/2 PASS, one for approval and one for denial, exit 0, with no production changes. Receipt e2e_first_executable.txt SHA256 e66446cc5b70183321d14c14577f7093321ff03617e405ddd03a366c00370be7.

Step 4: hardening the independent SQL oracle to check exactly one canonical AgentToolCall, same execution ID and exact call ID; adding a negative unit test that HIGH risk without any registered approval callback never invokes the Tool. All three final tests PASS, exit 0, in 47.04 seconds. Receipt psf04_final_e2e.txt SHA256 943333633c213b4e955951bebd82a931e4edc8a02f8d34730b30bfbc43c962d6.

Step 5: scoped regression across original R14-C real TCP/WebSocket cases, architecture boundary test, Agent Tool error contracts, existing AgentRuntime tests, ClientCapabilityDispatcher tests, PS-F02 Client safety and PS-F03 durable task readback: 44/44 PASS, exit 0. Receipt psf04_compat_regression.txt SHA256 702b032b9b1faba7d9ea2a58bd36d94b2286eacab131a1ffac7752f6a5296d47.

This is TEST-FIRST/GREEN, NOT an invented RED→GREEN product fix. No production defect was reproduced in the approved/denied scenarios; modifying stable source would violate the user priority to preserve working modules and dirty files.

## 4. Acceptance matrix

Approval / real WebSocket: PASS. One HIGH-risk human approval callback, client desktop.echo invoked once, real returned value feeds second Agent inference. Task COMPLETED, nonempty Task output; SQLite contains exact Tool Call and successful Tool Result matching execution ID.
Denial / real WebSocket: PASS. One HIGH-risk callback returns false, client tool never called, same Agent receives failed Tool Result with error_code HITL_DENIED, no duplicate Tool Call. Agent continues to second inference and provides final COMPLETED response that includes failure evidence in last_tool_results; SQL Tool Result has success false and error_code HITL_DENIED.
Absent callback / fail-closed: PASS. Actual LocalCapabilityExecutor/HITLManager refuses HIGH-risk call without side effects.
SQLite: PASS. Independent read-only connection after gateway and store shutdown verifies PRAGMA integrity_check=ok, one AgentToolCall, one AgentToolResult and Task status COMPLETED with exact output/error for both branches.
Resources: E2E temp db located in pytest isolated tmp_path; bounded Uvicorn localhost 127.0.0.1 random ephemeral port, explicit websocket close, dispatcher.shutdown, Uvicorn graceful stop and SQL engine dispose. No persistent host test or Main update.

## 5. Limitations / remaining gates

- The test Gateway is a minimal E2E FastAPI app importing the real multi_agent_router and real WebSocket events_router, NOT a full production create_app instance. Authentication identity is injected in the test dependency, so this does NOT prove real authenticated Owner login/roles or deployment configuration. PS-F03 separately proved a real signed JWT against SQL with Agent Task completion; not a substitute for new full live HITL+JWT E2E.
- Actual owner GUI dialog or manual Windows desktop click NOT_RUN. HITLManager approval_callback deterministic simulated response, but the real ClientLocalExecutor and realtime protocol are exercised.
- Inference is deterministic fixture, not external LLM; no real external user files/desktop effects. The Tool is a safe synthetic client echo.
- Agent final status COMPLETED after a denied Tool reflects that the Agent handled the denial and produced an answer, NOT a successful denied tool. Tool Result remains success=false and HITL_DENIED.
- Physical Client application, external Provider, Owner onboarding, offline replay/restart of an IN-FLIGHT client Tool and platform recovery are NOT_RUN/HOLD. No exactly-once guarantee after loss of connectivity is claimed.
- No dedicated production patch needed for tested behavior. If later findings require changes to already-dirty modules, return to Owner for scope-specific review, do not overwrite files blindly. Do not re-open advanced SSE recovery.

## 6. Progress / decision

PS-F04: TRACE_DONE → TEST_WRITTEN → FIXTURE_IMPORT_CORRECTED → E2E_APPROVE_PASS → E2E_DENY_PASS → SQL_READBACK_PASS → NO_CALLBACK_DENY_PASS → REGRESSION_PASS.
Production patch: NOT_NEEDED for tested functional path; dirty files: PRESERVED; ENFORCED: OFF; commit/merge/deploy: NOT_PERFORMED.
Release: HOLD. Next logical goal PS-F05 canonical persistence/backup/restore or physical Owner/HITL GUI acceptance when separately authorized.
