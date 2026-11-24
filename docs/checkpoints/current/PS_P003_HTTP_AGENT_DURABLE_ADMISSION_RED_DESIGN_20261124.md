# PS-P003 — Owner HTTP Agent durability: RED-first and minimal design
Date: 2026-11-24, Asia/Ho_Chi_Minh; version PS-P003-DURABLE-AGENT-RED-01.
Status: REAL_RESTART_RED / OWNER_ADMISSION_RED / PRODUCTION_HOLD.
Repo E:\assistant, branch feature/mod01-s2-server-default-red-first, HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Goal: finish one-Owner Client -> HTTP Agent registration -> fresh app -> NEW Task, not fleet/multi-tenant architecture.
Authority: continuation QA, test-only RED and design checkpoint. NOT approval for production SQL schema, migration or bootstrap changes. ENFORCED OFF, no stage/merge/deploy.
Prior checkpoints: PERSONAL_SERVER_P003_AGENT_RESTART_REAL_RED_MANIFEST_GREEN_20261121.md and PERSONAL_SERVER_P001_P004_FUNCTIONAL_FIX_RED_GREEN_20261123.md.

## Root cause, inspected source
Current HTTP /v1/capabilities/agents sets source HTTP_CALLER, require_auth, caller_owner_user_id and implementation owner_type USER, but only mutates process-local CapabilityCatalog, AgentRegistry and AgentCapabilityDriver after optional namespace reservation. No AgentDefinition UoW commit. Main bootstrap creates new Registry/Catalog; LocalSupportLoader discovers trusted operator manifests only. Coordinator requires current Catalog/Registry for Agent session/task admission. Existing AgentRepository persists Task/Execution/Session, not caller definition. Existing PostgreSQL Skill publication is not executable Agent-definition storage.
The trusted manifest path agents/v1 must not accept arbitrary HTTP caller content.

## Fresh E2E proof
Reused original ignored QA script from .test-runtime/ps_p003_agent_restart_20261121/agent_restart_red.py through a new QA wrapper in .test-runtime/ps_p003_agent_restart_20261124_red/run_restart_red.py. Only test output directory changed; no real data/credentials or public network.
Bounded Host job 5b9639b916229554acc5fed88b54c739 exited code 1 in 98.531s with complete output. Actual FastAPI TestClient, Owner/foreign synthetic JWT, isolated SQLite, AgentRuntime, Mock Provider.
First app: health/ready 200, registration 201, Agent Task COMPLETED, independent SQL integrity ok, foreign Task readback denied.
Second app same SQL: old Task GET 200 COMPLETED, foreign GET 403, Agent GET 404, fresh Agent Session POST 403; exact assertion P003_DEF_LOST_AFTER_RESTART.
Read-only independent SQLite witness: integrity ok, 57 tables, 1 COMPLETED Task, no AgentDefinition catalog table.
One earlier attempt failed cmd/Python inline quoting before test start, not a product RED. QA wrapper corrected it.
New test-only se/tests/transport/test_ps_p003_http_agent_durable_admission_red.py: 2 intended FAIL + 6 existing Owner controls PASS, exit 1. Failure: missing UoW or simulated UoW-open failure still allows registration to report success. Existing Agent tests 57/57 PASS, exit 0 in 2.72s.

## Proposed ADR — minimum Owner-owned SQL (NOT APPROVED)
Preferred: one Owner-owned SQL AgentDefinition table, narrow methods on EXISTING AgentRepository/UoW, startup hydration into EXISTING AgentRegistry/CapabilityCatalog/AgentCapabilityDriver. No new registry.
Rejected: placing HTTP caller manifests under trusted operator agents/v1, or abusing PostgreSQL Skill CONTEXT_ONLY CapabilityPublicationRepository as executable Agent storage.
Alternative HOLD: separate Owner-data manifest directory with atomic file writes, but worse SQL Task/backups coupling.
Proposed table (review only): personal_agent_definitions, globally unique agent_id (existing global namespace), owner_user_id non-null FK users.id, format_version=1, canonical definition_json, canonical SHA256 digest, positive revision, state ACTIVE/REVOKED, origin HTTP_CALLER, created_at/updated_at. Canonical instruction is private Owner data: do not log, never mistake for trusted SYSTEM.
Phase A immutable CREATE: first create, same Owner+same digest idempotent replay, changed definition/foreign Owner/System manifest ID gets 409 and no mutation. Revoke/update not included until independently approved.
SQL transaction must commit before HTTP 201 and before exposing process-local Agent. On SQL failure, return explicit unavailable/conflict without Catalog/Registry/driver mutation. Use SQL unique name and SQLite/PostgreSQL native conflict readback.
Hydrate ACTIVE, validated Owner rows only after trusted manifests register and before personal readiness. Verify identity, digest, schema, namespace, tool/Skill availability; install USER implementation with Owner ID. Unknown/corrupt row or unavailable required DB must fail closed, not bypass to SYSTEM.

## Gated implementation plan (production authority required)
1. Pin source hashes/dirty diff and linear Alembic head; current unmerged migrations 32a-32h are NOT blanket migration authority. RED-first on isolated SQLite, no Owner DB changes.
2. Add one canonical SQL model and additive approved Alembic child; no legacy process-only Agent backfill (no durable source). FK Owner, unique Agent name, bounded canonical JSON, digest/state constraints; fail preflight if migration not installed. Preserve SQLite/PostgreSQL semantics.
3. Add narrow read/create/idempotent-replay methods to existing AgentRepository/UoW. Avoid new StorageService or duplicate Agent registry.
4. In register_agent_capability: validate authenticated Owner, tool/skill/manifest namespaces and SQL reservation, commit Owner AgentDefinition BEFORE publishing Catalog/Registry/driver. A SQL failure returns no HTTP success and leaves no ghost Agent. A later runtime attach failure must never return 201; retry and fresh boot must safely reattach the committed row without overwriting another Owner or trusted Agent.
5. In personal bootstrap only: load SQL Owner rows after trusted LocalSupportLoader manifest discovery and before readiness; reuse AgentCapabilityDriver, AgentRegistry, CapabilityCatalog with owner_type USER. Never put caller definitions into server-managed agents/v1.
6. Real two-lifespan acceptance: POST register 201, complete Task, fresh app SAME isolated SQLite GET Agent 200, create new Agent Session 201, create/start NEW Task and reach COMPLETED, old Task readback and foreign 403 intact.
7. RED-first negative suite: missing SQL, failed commit, foreign Owner replay/collision, trusted manifest collision, same Owner idempotent/different payload, corrupted digest, missing tool/skill, crash between commit and attach, invalid bootstrap row, SQL loss, no partial success or unrelated mutations. Separate PostgreSQL test approval if necessary.
8. Preserve existing dirty files, main Kernel dependencies, V1/V2, Gemini native, Tool/HITL; ENFORCED OFF. Release, stage/merge/deploy remain HOLD pending separate acceptance.

## Risk and architectural guards
HIGH privilege confusion: SQL Owner Agent can never acquire trusted SYSTEM manifest status.
HIGH partial commit/runtime failure: CapabilityCatalog lacks a public remove_definition, although driver_registry.unbind, registry.unregister and AgentRegistry.remove exist; avoid assuming partial Catalog mutation can safely be rolled back. Validate and bind with explicit reconciliation or refuse incomplete admission.
HIGH schema drift: latest 32h migration exists as unmerged dirty source, do not pick/move head or auto-migrate personal data without review.
MEDIUM sensitive Agent instruction content at rest: apply Owner DB ACL/backup controls, do not log payload, digest comparison only.
MEDIUM stale Skill/Tool permissions: validate at use/hydration; do not reuse old grants.
Performance: one bounded startup SQL scan and unique-name lookup; no polling, no multiuser expansion.
ADR verdict: PROPOSED / NOT APPROVED. P0-03 remains PARTIAL; source production untouched.

## Final source/test integrity and progress ledger
- New test SHA256 9e0535cf55fd679c10f8f4b5df70bdb725c48e5d110927d3f8f597a65b119a58 (1,890 bytes); Python AST parsed.
- Protected source unchanged this turn: capability_router.py SHA256 2c672dfd631f1cd8e93d0271e8b1e1f20f5df479ab950810a4b907ec567ea693; main.py SHA256 1e3707c9b84dc25c11c75d847f1e618aa9a36075a0dda8645b8876b30fce5600; AgentRepository SHA256 50cfe742250d0b16626259f37e7bbc4a9e648f492fe1d3dd5a4bc142c3c6d551. All had existing code; no production modifications.
- Git staged index empty, git diff --check exit 0 (inherited CRLF warnings); HEAD same dc123e92e7c3c925448ff4fad0eac225ded855a3.
- Real E2E uses ignored .test-runtime, confirmed git check-ignore .gitignore:23, no registered public network task, no real Owner DB.
- Failure verdict is expected RED for missing functionality, NOT a successful production patch. Baseline 57 controls green. No PostgreSQL E2E performed.
- Progress: audited checkpoints/dirty source -> traced registration/boot/SQL -> reused isolated real two-lifespan harness -> confirmed HTTP 201 and first Task completion -> after restart Agent 404 / new session 403 -> independent SQLite integrity -> 2 new durable admission RED + 6 PASS -> 57 scoped regression PASS -> proposed minimal SQL ADR -> HOLD at Owner production authority gate.
