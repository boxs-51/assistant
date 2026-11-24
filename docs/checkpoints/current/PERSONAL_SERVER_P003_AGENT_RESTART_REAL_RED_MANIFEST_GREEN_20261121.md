# P0-03 Personal Server — Agent restart source-first audit

Date: 2026-11-21, Asia/Ho_Chi_Minh
Version: PERSONAL-P003-AGENT-RESTART-RED/v1.0
Workspace E:\assistant; branch feature/mod01-s2-server-default-red-first
HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Original Owner goal: single-Owner daily-use personal server before multiuser/scale. ENFORCED OFF; no merge/deploy/Main Host changes. Current user said "Tt" to continue P0-03 from PERSONAL_SERVER_P0_REAL_FUNCTIONAL_MATRIX_20261121.md. No authorization to change protected dirty main.py or executable capability publication/storage schema. This task ran QA and source tracing only.

Baseline before QA: .test-runtime/ps_p003_agent_restart_20261121/baseline.json; SHA256 103cc08ebeaeacf827f33fa3002dd5af291d5da1f462380edf06bbd747d51621. 154 original git status paths pinned SHA256. Current HEAD unchanged, no staged files. No production source modified. Only new repository artifact is this checkpoint. All QA scripts, synthetic databases and receipts are ignored under .test-runtime.

## Owner objective / observed functional truth

P0-03 goal: Agent definition survives application restart, can be selected in a fresh Agent Session, create and COMPLETE a NEW Task; existing completed Task remains Owner-readable and foreign Owner access denied.

Case A: HTTP caller-registered Agent; BROKEN after restart.
- Input: synthetic authenticated Owner, POST /v1/capabilities/agents with name psf03-personal-agent, real create_personal_app / AgentRuntime / Mock Provider / canonical SQLite.
- First app: ready 200, register Agent 201, PersonalChatBridge.run_agent success, Task COMPLETED with output, SQL task row COMPLETED and integrity_check=ok, foreign Owner denied.
- Second fresh FastAPI app on SAME SQLite: GET old Task 200, foreign Owner GET 403, GET /v1/agents/psf03-personal-agent = 404; POST /v1/multi-agent/sessions with same agent ID = 403. Cannot create a NEW Task.
- Result: specific executable assertion P003_DEF_LOST_AFTER_RESTART, exit 1; behavioral RED, not fixture import/crash.
- Script: .test-runtime/ps_p003_agent_restart_20261121/agent_restart_red.py
- Log: .test-runtime/ps_p003_agent_restart_20261121/agent_restart_baseline.txt SHA256 92d161d5f31caf25359f833af0c95e3ad887c2fa6540b89d502c1d4438707efc.

Case B: server-managed manifest-backed Agent; WORKING without production changes.
- Test creates a QA-only manifest under ignored .test-runtime, passes its agents_dir to the EXISTING register_builtin_support implementation, and uses real app/JWT/AgentRuntime/Mock/SQLite. No writes to repository agents/v1.
- First app GET manifest Agent 200, first Agent Task COMPLETED and SQL persisted, foreign Owner denied.
- Fresh second app on same SQLite: GET old Task 200, foreign Owner 403, GET Agent 200, POST new Agent Session 201, POST NEW Task 201, POST start 200, second Task COMPLETED with nonempty output.
- Independent read-only SQL: TWO completed Agent Tasks and integrity_check=ok.
- Script: .test-runtime/ps_p003_agent_restart_20261121/agent_manifest_positive_v2.py
- Log: .test-runtime/ps_p003_agent_restart_20261121/agent_manifest_positive_v2_run.txt SHA256 46ac75e63a3655ede7a88f4225c298497fb1258065dcfed64e7803383c471b31.
- Receipt: .test-runtime/ps_p003_agent_restart_20261121/agent_manifest_v2_receipt.json SHA256 e7d710ccdca8f9b028b1a9272c0eaa82516ed164a55e8f2a9ad85fc090b03d65.
- Earlier QA manifest script sent input as string, got 422 schema validation; fixed only QA payload to a dict. Do not count that as a product defect.

## Source trace/root cause

Client PersonalChatBridge.run_agent -> GatewayLLMClient -> FastAPI multi_agent_router -> MultiAgentCoordinator -> AgentRuntime -> ProviderInferenceAdapter -> Mock Provider -> durable Task SQL.

se/src/transport/gateway/api/v1/capability_router.py: register_agent_capability reserves caller namespace and registers AgentDefinition into process-local CapabilityCatalog and AgentRegistry, binds AgentCapabilityDriver. It does not persist executable AgentDefinition for boot hydration.
se/src/main.py: bootstrap_runtime_kernel constructs a fresh AgentRegistry and CapabilityCatalog every time; Coordinator._require_agent requires an Agent authorized in this new Catalog and Registry. Readback of completed Task is SQL-backed, independently of Agent definition. Thus old Task can be read but the dynamic Agent cannot be selected in new Session.
se/src/runtimes/capability/builtins.py and local_support_loader.py: LocalSupportLoader discovers server-managed Agent manifests in the existing default agents/v1/<name>/manifest.json directory and registers lazy capability drivers each boot. AgentRegistry already delegates missing get to this loader. No second registry needed.
se/src/infrastructure/storage/repositories/capability_publications.py: the SQL publication authority is PostgreSQL-focused and publish_user_context accepts only Skill CONTEXT_ONLY. Cannot simply write executable HTTP Agent into Skill direct publication or treat caller data as trusted SYSTEM manifest. No generic durable AgentDefinition repository found in the scoped SQL model/repository search.

## Product/status implications

P0-03 is PARTIAL, not fully completed. Stable manifest-managed Agents are WORKING. Dynamic HTTP registration is presently per-process, despite 201 at registration, and BROKEN for NEW Tasks after reboot. This is a user-facing gap worth fixing, unlike earlier proxy tests that only missed a SessionRuntime fixture.

Short-term supported single-Owner operation: explicitly provision trusted Agent manifest in the existing operator-owned agents/v1 directory; restart personal launcher; run Agent again. This is a server-managed trusted workflow, not persistence of arbitrary HTTP caller agents. Do not automate caller promotion into this trust tier.
For durable HTTP Agent registration, seek scoped approval for new Owner-only persistence semantics and startup hydration (owner identity, namespace conflicts with trusted manifests, immutable/update/revoke, fail-closed errors). Reuse existing AgentRegistry, CapabilityCatalog, AgentCapabilityDriver, AuthorizationService and UoW. Keep ChatGrantEpochAuthority unchanged, no new registry/architecture, ENFORCED OFF, no merge/deploy. RED-first test must use actual two-lifespan Agent task completion and foreign Owner/namespace/rollback negatives.
Potential implementation alternatives are an Owner-owned SQL Agent definition repository or a safe separate Owner-data manifest with explicit provenance; DO NOT use the existing trusted server manifest path for direct HTTP input and DO NOT alter the Skill publication contract.

Evidence tier: real FastAPI lifespan/TestClient, real SQLite and signed synthetic JWT, Mock inference, not Internet Provider, physical Desktop or external TCP Agent call. Release remains HOLD.

Goal ledger: SOURCE_TRACED, DYNAMIC_RESTART_REAL_RED, MANIFEST_RESTART_REAL_GREEN_CONTROL, P0-03_PARTIAL, PRODUCTION_UNMODIFIED, FOLLOWUP_DURABLE_HTTP_AGENT_SCOPE_DECISION.
