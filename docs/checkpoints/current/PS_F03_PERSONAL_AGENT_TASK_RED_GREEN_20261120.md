# PS-F03 Personal Server — Agent Task RED-first (2026-11-20)

Artifact: PS-F03-PERSONAL-AGENT-TASK-v1.0
Repo: E:\assistant; branch feature/mod01-s2-server-default-red-first; HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3, unchanged.
Authority: Implement Client–Gateway–AgentRuntime–Provider–Task Persistence, minimum source edits, preserve all dirty files, ENFORCED OFF; no merge, push, Main Host update, multi-user or advanced SSE recovery.
Task verdict: PASS_WITH_LIMITATIONS. Full personal server and release: PARTIAL/HOLD.

## Baseline and scope

Baseline recorded BEFORE writing test/source:
.test-runtime/ps_f03_20261120/baseline.json
SHA256 7d6419b2a598108cd201e4ffb4ef8ff114442c4aa2aedfbe72c9b99f29bbc810
Initial Git status contained 122 entries, all paths and regular-file byte SHA256 frozen. Every original entry preserved byte-for-byte. No staged files. Protected dirty se/src/main.py, se/src/runtimes/workflow/runtime.py, se/src/infrastructure/storage/core/unit_of_work.py, cl/src/ui/bridge.py, cl/src/core/gateway_client.py and prior PS-F01/F02 changes untouched.

Previously clean source modified:
1. se/src/runtimes/agent/coordinator.py SHA256 290f862914fc4932642673b8751e5b9a6bbf7a8e509fe1638759b1002a2b9d26
2. se/src/transport/gateway/api/v1/multi_agent_router.py SHA256 942e99812c100db8bdbfde10ef0b3f8f2bd238d7b124b7074960f828bd2b269a

New tests:
se/tests/transport/test_ps_f03_task_readback.py SHA256 ddc3bafe8ea2a42b469f72cc3093a3ec989ed1ae60e6e06fa3670a2e39ca300b

## Source trace / root cause

Client UIBridge.run_agent -> GatewayLLMClient.create_agent_session -> create_agent_task -> start_agent_task -> FastAPI multi_agent_router -> MultiAgentCoordinator -> AgentExecutionSupervisor -> AgentRuntime.execute -> ProviderInferenceAdapter -> Provider Mock -> DurableAgentStore/TaskBudgetService in canonical SQL Unit of Work. These objects already existed; no duplicate Provider, Agent, or persistence layer added.

Confirmed defect: GET /v1/multi-agent/tasks/{task_id} invoked synchronous coordinator.get_task that only consulted process-local _tasks and _sessions. After recreating the Coordinator these empty caches caused HTTP 404, despite a persisted SQL Task with COMPLETED output.

Fix: get_task_readback is an async, read-only method on MultiAgentCoordinator which uses existing _load_owned_task_record and _task_from_record for durable storage. Checks task.created_by against identity.user_id before returning output, fails closed for foreign or missing task. In absence of a durable store, retains existing get_task behavior. Router GET awaits this method when present, preserving compatibility with pre-existing FakeCoordinators. No changes to Task creation/Agent execution/SQL schema or Agent ENFORCED.

## RED → GREEN

Added five tests before modifying the two source files:
- cold Coordinator can read completed Task and output from durable store;
- foreign Owner denied;
- missing Task returns 404;
- durable record wins over stale local Task view;
- legacy no-durable Coordinator still serves in-memory Task.

Before fix: 2 FAIL / 3 PASS, HTTP 404 on cold Coordinator; real assertion-level RED, not missing test dependencies.
Proof readback_red.txt SHA256 62eb7178ec7ec41bf9d6a10b84aa09516bff2f5a39af4280be1e144ad7c090e1.
After fix: 5/5 PASS, exit 0.
Proof readback_green.txt SHA256 0bbacf32d90efc053273293d4286e19947171bf9c7afa4e83ef35e740a734f7e.
Command: venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_f03_task_readback.py.

## Real application E2E on Windows + SQLite

QA harness (ignored): .test-runtime/ps_f03_20261120/agent_e2e.py.
Real production create_personal_app and FastAPI lifespan; actual Client PersonalChatBridge.run_agent, GatewayLLMClient, FastAPI routes, AgentRuntime, ProviderRuntime with configured Mock Provider, canonical SQLite and TaskBudget persistence. Client HTTP requests forwarded through in-process ASGI TestClient, not physical TCP/WebView. Actual signed JWT is minted by existing JwtHelper for two synthetic SQL-backed users in isolated agent_task_e2e_v2.sqlite. No real Owner secrets, production DB or Internet calls.

Observed:
- /health 200; /ready 200;
- register Agent via /v1/capabilities/agents returns 201;
- Client run_agent returns success, creates Session and Task, starts Agent;
- Task reaches COMPLETED, output nonempty, one Agent iteration with inference_request_id, no error_code;
- foreign Owner GET denied;
- after normal application shutdown: independent SQLite read-only PRAGMA integrity_check = ok, agent_tasks status COMPLETED;
- recreate FastAPI and Coordinator on same SQLite: authenticated GET Task 200 and exactly same output;
- foreign JWT on restarted app: 403.

E2E log agent_e2e_v2_run.txt SHA256 21ab8139f54b6e128edc08a185d1a4c4cfc1da4b7fab6aaa595ea50811be093e, exit 0.
JSON receipt agent_task_e2e_receipt.json SHA256 e811a4195cdfb639d543eb273c9988e84a841176695323ff461b3d1b3edac2cd.

Earlier QA fixture attempt was denied HTTP 401 by AuthMiddleware because FastAPI dependency_override could not bypass request middleware. This was a fixture-auth error, not an Agent product failure. Corrected QA-only fixture to seed isolated users and use signed real JWT. Initial preserved log agent_e2e_first_run.txt SHA256 3a613740deadaad3ae8e2614c4a08cf931ea47e4bfda20d7979b96e64c3fbb48.

## Regression

Windows repo venv:
- 93/93 Server PASS, exit 0, 1 Starlette deprecation warning. Includes PS-F03 new tests, Phase4 multi-agent, R5 supervisor, MOD01 S2 Gateway/Agent, PS-F01 bootstrap/readiness. Log psf03_server_regression.txt SHA256 292bedca88a47878f3c2c146def47451c1c1a9f30dbcca771c0f2ad9f292cc84.
- 62/62 Client PASS, exit 0. Includes UI Bridge Agent actions, PS-F02 Chat safety, Client gateway contracts. Log psf03_client_regression.txt SHA256 649687b1e3c317c0249889ecb01ac0d193a46f7f7245d02d9b5b8717ec0b76e4.

## Limits and next gate

Provider was Mock through the genuine ProviderRuntime/AgentRuntime, not an external LLM. Synthetic signed JWT subjects did exist in isolated SQL, but Owner onboarding and login with real credentials remain PS-F01 HOLD.
Application/Coordinator was recreated, not a hard OS-process crash; in-flight Task reactivation and post-crash exactly-once are not proven.
Agent definitions are in-memory and may require re-registration for NEW tasks after restart; completed Task readback works without re-registering.
No Tool call/HITL (PS-F04); task output and SQL are real; Execution GET durability and comprehensive backup/recovery (PS-F05) not tested.
Existing SSE/Agent ENFORCED work remains HOLD, no production migration, commit, push or merge.
No independent review; self-check only.

PS-F03 outcome RED_GREEN_CONFIRMED / PASS_WITH_LIMITATIONS. Main personal-server goal still PARTIAL. Next logical slice PS-F04 Agent→Capability/Tool→HITL, reusing current ports and clients rather than rebuilding orchestration.
