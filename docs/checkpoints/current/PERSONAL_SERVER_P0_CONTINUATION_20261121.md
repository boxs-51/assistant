# Personal Server P0 — checkpoint 2026-11-21 v1

Branch feature/mod01-s2-server-default-red-first; HEAD dc123e92.
Goal: one Owner, working Client → Gateway → Provider → Agent → Tool → Persistence. ENFORCED OFF. No production source, staging, merge or deploy changed.

Fresh QA:
- Startup/lifespan/F-01: 33 passed, 3 failed (all F-01 Eventing pre-Kernel shutdown), 1 warning; exit 1.
- Chat/Agent Task/HITL/readiness/Client safety: 38 passed; exit 0.
- Git status rechecked: dirty pre-existing source preserved.
Trace: se/src/main.py lifespan quiesces Eventing but before Kernel exists never shuts down WebSocketConnectionManager. F-01 pending scoped production authorization.

P0-02 Mock DIRECT Chat real TCP is scoped working, live Provider and desktop unverified.
P0-03 SQL Task readback survives restart, but HTTP-created AgentDefinition is lost after restart; built-in manifest path is stable. Needs explicit design/approval for durable HTTP Agent authority; never auto-promote to SYSTEM manifest.
P0-04 Tool/HITL scoped TCP working, desktop unverified.
P0-05 SQLite backup/restore scoped working, assets/Chroma/config/secrets not covered.
Client main.py fixed localhost:8000 is a configuration mismatch risk.

Next: verify built-in Agent OS restart; test physical Client/WebView with approved local port; fix F-01 only after scoped approval; then physical HITL and complete backup. No external Provider calls or migrations.

## Continuation v2 — P0-03 evidence and proposed repair gate

Fresh command: venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_f03_task_readback.py se/tests/architecture/test_mod01_s2_server_agent_policy.py cl/tests/test_skill_lazy_loading.py
Result: 53 passed in 8.65s, exit 0. This is a selected test suite, not a real OS Agent process restart.

Source trace:
- se/src/agent/registry.py keeps _agents in process memory; set_loader reloads server-managed manifests only.
- se/src/main.py boot creates a fresh AgentRegistry and CapabilityCatalog; register_builtin_support(container) reloads trusted agent manifests.
- capability_router.py register_agent_capability accepts authenticated HTTP AgentDefinition and writes only process-local catalog/registry/driver. Current driver CapabilityImplementation owner_type=SYSTEM even for a caller-created Agent; any durable design must correct owner provenance rather than promoting caller data into system trust.
- CapabilityRuntime.reserve_caller_namespace is a no-op when publication_authority is absent; the current PostgreSQL publication authority allows namespace reservations but DIRECT_CONTEXT publication is Skill CONTEXT_ONLY, not executable Agent persistence.
- Coordinator._require_agent authorizes and then loads AgentRegistry; SQL Task durability does not make a missing Agent definition executable after restart.

Proposed scoped design pending Owner authority: canonical SQLite Owner-owned AgentDefinition record with owner_id, agent_id, immutable revision/digest, status, definition JSON; enforce collision with trusted SYSTEM ids, same-owner replay, changed-definition conflict, explicit revoke, owner-authorized hydration before new task admission; instantiate existing registry/catalog/driver only after durable commit, with failed-materialization fail-closed/reconciliation. Do not reuse PostgreSQL Skill publication as a generic Agent store; no new global registry. RED-first: two-lifespan new completed task after restart; foreign owner deny; conflicting manifest/name; broken JSON/DB rollback; revoked Tool/Agent; stale revision; SQL fail no 201/no local effect; then physical two-process Windows TCP test.

Attempted new two-process QA harness creation was blocked by the tool execution safety layer, not by the app. Partial 868-byte ignored worker.py and empty QA directory were explicitly cleaned; no OS runner launched and no product verdict based on that attempt. No production source or owner database changed.

Status: P003 HTTP DYNAMIC RESTART BROKEN (prior behavioral RED); manifest-managed Agent reload WORKING in prior ASGI two-lifespan E2E; fresh 53 PASS unit/architecture; PHYSICAL OS-RESTART Agent acceptance NOT_RUN; Owner authorization required before production persistence schema/API change. ENFORCED OFF, no merge/deploy.
