# PERSONAL SERVER P0 — functional continuation / 2026-11-23

Version: P0-OWNER-FUNCTIONAL-20261123-v1.0
Status: P0_PARTIAL / SQL_ONLY_BACKUP_GREEN / FULL_SQL_CAS_BACKUP_RED / ENFORCED_OFF.
Owner objective: one working personal server and desktop client before multiuser, HMAC-v2, Gemini live, advanced recovery or architectural expansion.
Repo: E:\assistant; branch feature/mod01-s2-server-default-red-first; HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Authority: continuation QA/source inspection and test-only RED fixture; NO approved production schema, backup API, or Agent persistence changes; no merge/deploy, production DB, real credentials, external calls, or service restart.
Source references: PROJECT_PERSONAL_SERVER_FIRST_20261119.md; PERSONAL_SERVER_P0_REAL_FUNCTIONAL_MATRIX_20261121.md; PS_STAB03_F01_EVENTING_RED_GREEN_20261122.md; PS_CLIENT_OWNER_TCP_REAL_E2E_20261122.md; PERSONAL_SERVER_P003_AGENT_RESTART_REAL_RED_MANIFEST_GREEN_20261121.md; PS_F04_PERSONAL_TOOL_HITL_SQL_TEST_FIRST_20261120.md.

## Refreshed P0 matrix — current source + actual QA
P0-01 WORKING_SCOPED: personal_server.py loopback/Auth/legacy profile; personal_preflight_launch.py strict SQLite/Alembic preflight. F-01 Eventing startup leak was fixed and scoped-GREEN on 2026-11-22 (avoid recycling stale 2026-11-21 RED as current). Full personal deployment still HOLD.
P0-02 WORKING_SCOPED: local Owner-only Client config and token binding, Client->Gateway DIRECT Mock HTTP/SSE/SQL verified in prior real TCP acceptance. Fresh six Client suites 56/56 PASS, exit 0, 6.66s. Actual physical WebView and external LLM inference NOT VERIFIED.
P0-03 PARTIAL: manifest-backed Agents survive FastAPI recreation and execute NEW Tasks; HTTP caller-created AgentDefinition only process-local, old Task persisted but fresh Agent selection 404/403 after restart. Root cause capability_router.py registers in CapabilityCatalog/AgentRegistry without executable Owner-owned durable record/hydration; never auto-promote HTTP caller to trusted SYSTEM manifest. New Owner-only durable persistence requires specific approval.
P0-04 WORKING_SCOPED: prior real local WebSocket Tool allow/deny and SQL Task/ToolResult proof; physical human GUI confirmation NOT VERIFIED.
P0-05 PARTIAL: personal_storage.backup_database()/restore_database() are explicitly SQL-only, no clobber, digest-checked, proven by existing tests. file_blobs and files record canonical metadata; real object bytes live outside SQLite under object-local root. Database-only restore cannot restore a READY blob: data-completeness gap.
Fresh server combined P0 command (8 selected files: bootstrap, readiness, Eventing F-01, Task readback, F05 storage, MOD01 S2 Agent, direct Chat, auth) printed **102 PASSED, 2 SKIPPED, one dependency warning in 82.49s**. Host terminal wrapper reported timed_out=true despite stdout and exit_code=0, so record as TEST_OUTPUT_COMPLETE/WRAPPER_TIMEOUT, not a clean command receipt.

## NEW P0-05 source-backed RED-first
New test-only se/tests/transport/test_ps_f05_sql_cas_bundle_red.py; sha256 71ebb527e7a0b33392b84b94ccb2f935d0bcdb8a4c6899504d0efd3b5854c630.
Isolated real ORM SQLite schema, synthetic Owner, READY FileBlob + FileAsset and physical local object bytes. No real Owner data or external calls.
GREEN control: existing backup_database/restore_database preserves SQL blob metadata and integrity but does NOT restore external bytes. This is correct under its SQL-only contract.
RED desired feature: separate backup_personal_bundle + restore_personal_bundle API does not yet exist.
Bounded Host job f9f6079c88e3cb83f6613febc94a9c7b: 1 PASSED, 1 FAILED (intentional missing bundle API), exit 1 in 72.32s. Earlier synchronous 35s attempt timed out; the independent Host job completed with a verified exit.
Source hashes: personal_storage.py f4dda67a4db767e710a4f18d7375de79a6e291cff95da9854de67a54d4ece652; object-local driver 81f6ed20b4d05d033732d19c38c064eaa2390af978aa9d14db20f6cc9e4e216e; AssetRepository fab27ba566c8d91c7f36295cf9a38305179bf86229f435ee2b2486699f54ea8b.

## Minimal completion plan — pending separate Owner approval for production
P1: Require personal server STOPPED, SQL and object-local writers quiesced; reuse existing SQL backup_database, no changes to working SQL-only APIs and no new storage abstraction.
P2: Inspect READY file_blobs in consistent SQL snapshot. For each object-local blob: validate confined object_key, reject symlink/nonregular paths, verify size/sha256, copy into isolated staging. Fail if missing/changed/unknown storage backend.
P3: Produce versioned manifest tying SQLite digest, source revision and per-file object digest. Atomically publish only complete fresh bundle; no overwrite or accidental read from private config/secret paths.
P4: Restore only to TWO fresh paths (SQL and asset directory). Verify entire bundle and each database reference before either publish. Roll back only own staging/new outputs on validation/publish failure; old Owner files untouched.
P5: RED-first: missing READY blob, symlink traversal, tampered byte, malformed key, stale SQL reference, crash during copy, duplicate destination, safe partial rollback and real AssetService readback after fresh-process restore. Keep config/Chroma/secrets a separately controlled recovery item; do not mislabel SQL+CAS as all-data recovery.

## Other functional targets
P0-03 dynamic HTTP Agent persistence remains BROKEN after restart; manifest-backed Agents WORKING. Existing CapabilityCatalog, AgentRegistry, LocalSupportLoader and SQL UoW should be reused, but adding durable Owner-owned AgentDefinition plus startup hydration/rollback is a separate significant schema/API change requiring explicit Owner approval. Never auto-promote caller definitions into SYSTEM trusted manifests.
P0-04 real physical HITL dialog and P0-02 real local LLM/physical WebView remain NOT_VERIFIED. Prioritize one-owner daily use; no multiuser, HMAC-v2, Gemini live, ENFORCED or distributed scaling in this lane.

## Authority and risk
HIGH: secret leakage via object files, symlink traversal, inconsistent SQL/CAS timestamps, overwrite, report of incomplete restore as success. Do not implement production storage/archive without approval and fault-injection tests.
Current work: source audit, existing regression execution, test-only P0-05 RED, progress checkpoint. No production/config edits, no personal DB or credentials read, no stage/commit/merge/deploy, no active service restart. Preexisting dirty files preserved; ENFORCED OFF.
Progress ledger: goal reconciled -> current source traced -> 56 Client PASS -> 102 Server PASS and 2 SKIP printed (wrapper timeout) -> 1 new SQL control GREEN + 1 functional bundle RED -> design gated.
