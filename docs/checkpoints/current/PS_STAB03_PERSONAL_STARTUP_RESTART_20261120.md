# PS-STAB-03 — Personal Server Startup, Migration & Windows Restart

Date: 2026-11-20 (Asia/Ho_Chi_Minh)
Version: PS-STAB-03/v1.0
Repo: E:\assistant; branch feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)
Authority: Continue the personal-server-first goals after PS-STAB-02, keep all original dirty files and ENFORCED OFF, no merge/push/deploy/Main Host replacement.
Verdict: PARTIAL_GREEN / STARTUP_CLEANUP_RED_HOLD / NOT_RELEASE_READY.

## Baseline / changes

Original baseline: .test-runtime/ps_stab03_20261120/baseline.json, SHA256 e86b80c7517ddf947ffd2a2e8a401b8522a33eafdae63231dc89578dcc20758a.
All 137 original Git porcelain paths and separate source hashes are protected. Source path changes must be limited to three NEW files:
- se/src/personal_preflight.py
- se/src/personal_preflight_launch.py
- se/tests/transport/test_ps_stab03_startup.py
Plus this checkpoint. No changes to dirty se/src/main.py, existing personal_server.py, health_router.py, SQL UoW or any previous PS-F01–F05 work.

## Trace-back / root cause

Existing personal_server.main -> create_personal_app -> se.src.main.lifespan -> bootstrap_storage, HTTP client creation, security services, skill authority, AgentRuntime, H1A.
Main lifespan allocates HTTP client and connects Storage Engine BEFORE the primary try/finally protecting shutdown. A synthetic error inside bootstrap_security before yield leaves Storage Engine and HTTP client unclosed.
The new executable test test_existing_main_early_security_failure_releases_open_resources establishes an actual behavioral RED:
events ['storage_opened','security_failed'] with missing ['storage_disconnected','http_closed'].
Evidence .test-runtime/ps_stab03_20261120/main_startup_cleanup_red.txt, SHA256 a7d4900d66f71903bfe0b1b784f47dc7bb008cf56435d99cca7f9d5bb5f46c00.
This remains RED/HOLD because main.py is pre-existing dirty and protected. The opt-in preflight cannot repair cleanup of arbitrary in-process startup failure; do not falsely mark this GREEN.

## Opt-in safe startup modules

New se.src.personal_preflight.assert_personal_database_ready reads existing SQLite ONLY, refuses missing/linked path and wrong core schema; validates Owner-only localhost, auth secrets, LEGACY Agent/ENFORCED OFF, PRAGMA integrity_check, foreign_key_check and core Session/Message/Task/Tool persistence tables via existing personal_storage._inspect.
Uses Alembic config and local migration scripts to resolve exactly ONE current HEAD. Existing alembic_version must contain exactly that revision or fail closed. For Base.metadata.create_all-only SQLite with no version table, reports ABSENT rather than falsely claiming migration verification.

New se.src.personal_preflight_launch is an OPTIONAL strict command that calls load_personal_config, the above preflight and explicitly requires migration_status=HEAD_VERIFIED BEFORE creating FastAPI or binding 127.0.0.1, one worker, reload false. It reuses the existing personal_server factory and leaves original opt-in launcher untouched. This does not create or migrate any database.
Operational command, after Owner provisioned an approved migrated SQLite: venv\Scripts\python.exe -B -m se.src.personal_preflight_launch

RED-first:
- structural missing preflight/launcher tests initially RED (missing new modules).
- genuine behavioral RED: invalid Alembic revision was incorrectly accepted and strict launcher did not fence a missing version table, two tests failed before patch.
- migration_head_red.txt SHA256 39f8cce21a80d3fab3189c5ea0871e9f804933fc6af0cd805ab64ee27e127476.
- Final dedicated suite: 7 PASS, 1 known main-lifespan test deliberately deselected, 1 minor Alembic config warning.
- preflight_migration_gate_final.txt SHA256 a2f817a352f7f158e4de08dfcbcc242bb2a6ea840e14f499a9476f97da676da0.


## Fresh schema and normal lifespan

Migrated a completely new isolated QA SQLite through the existing Alembic chain to 32h_s_freeze04_key_retention (single head): 58 tables; database integrity and source-aligned migration status confirmed. No production or Owner DB touched, no migrations changed.
Proof .test-runtime/ps_stab03_20261120/fresh_alembic_migration.txt, SHA256 98d3658c06c9382b1adb8a9b59750227080261b00d9f9b4bcf8291f48f1ed325, CLI exit 0.

Fresh-migrated SQLite started real FastAPI create_personal_app lifespan with offline Mock Provider: /health 200, /ready 200, self-registration 403, unauthenticated Session 401; clean normal stop and exact Alembic head.
Proof .test-runtime/ps_stab03_20261120/migrated_app_final.txt, SHA256 5b0f60eff9c01606c5a29f86e88b390518dd1047a5c4c0864a0d326d07a52ac5, exit 0.

## Two independent Windows processes / same SQLite

Reused existing OwnedWindowsProcess / Windows Job with KILL_ON_JOB_CLOSE, real bounded Python/Uvicorn server on ephemeral 127.0.0.1 port. QA worker: .test-runtime/ps_stab03_20261120/os_worker.py; runner os_restart_smoke.py.
Data: a new ignored QA copy of the previous synthetic PS-F03 successful Agent Task DB, plus ONE synthetic Message and ONE synthetic ToolCall/ToolResult referencing its real recorded Execution and Iteration. The injected tool result is a SQL durability witness, NOT proof this restart test executed a Tool; PS-F04 separately tested real Tool execution/HITL.

Worker 1 PID 6916 and worker 2 PID 16792:
- actual /ready HTTP 200, Owner GET Session 200, Owner GET completed Agent Task 200 with matching output;
- self-registration 403, unauthenticated Session 401, foreign JWT denied 401;
- graceful protected QA shutdown, both Job-owned processes terminated and port closed.
- after stop PRAGMA integrity_check ok, foreign_key_check empty; sessions=1 messages=1 agent_tasks=1 agent_tool_calls=1 agent_tool_results=1; persisted ToolResult output unchanged.
- final QA SQLite SHA256 9eb9b67797c931bc517f0a8e2987960fbb596cc8e9308128875ada75634715c4.
- no surviving PIDs (independently checked), no leftover private secrets file, no auto-started service.
- OS fixture DB was created with SQLAlchemy metadata from PS-F03 and did not contain alembic_version. This OS test proves core SQLite durability and actual process restart; migration-verified FastAPI startup was independently tested above, NOT in these OS processes.

Log .test-runtime/ps_stab03_20261120/os_restart_fourth.txt SHA256 8fc8f76e090148ec7bca35d44ccd807ad332f6d5577f7cbf356668a367bb2f28, exit 0.
Receipt os_restart_receipt.json SHA256 999f0f6cff6bc8757111e8ad0ca2c61e900fdbb70a90ae85ff117a568100d319.
Early QA fixture errors from import paths and missing synthetic SQL foreign key were corrected only in ignored QA scripts with fresh database generations; these are NOT product RED or accepted OS E2E.

## Regression / residual risks

Server scoped PS-F01, PS-STAB-02, PS-F03 and PS-F05: 51 PASS, 2 SKIP (physical Windows symlink test not permitted), 2 nonblocking Starlette/Argon2 warnings.
Receipt stab03_scoped_server_regression.txt SHA256 9700b126632ffc7a5146f284bee6d4e85812942c5b6564142f5c08a7e4bce55c.
Client PS-F02: 36 PASS, receipt stab03_client_regression.txt SHA256 a53ea8d474a7ea5053c0942f08caf99358ff0b9680f9a2f8b34463668a772a76.

HOLD: se.src.main.lifespan early-startup cleanup remains actual RED; changing its dirty source requires separately reviewed authority. First-run live Owner DB migration was NOT performed (only fresh isolated QA). No full strict-preflight Windows OS-run with both migrated DB and populated ToolResult combined. In-flight hard crash Tool/Agent, advanced SSE recovery, physical Desktop/HITL, external Provider, assets/Chroma/secret backup remain HOLD.
No production activation, ENFORCED remains OFF, no Main Host changes, no stage/commit/push/merge and no independent review.

Next practical gate: authorized minimal dirty-main lifespan cleanup for all partial bootstrap branches, followed by PS-STAB-04 real Provider and complete daily-use acceptance. Do not claim stable release while the startup cleanup RED remains unresolved.
