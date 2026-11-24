# PS-P003 Owner HTTP Agent durable definition — implementation checkpoint
Date: 2026-11-24 Asia/Ho_Chi_Minh. Version PS-P003-DURABLE-AGENT-v1.
Workspace E:\assistant; HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Authority: Owner explicitly approved P0-03 patch, scoped personal SQL AgentDefinition persistence and hydration, test-only database migration. Prior design PS_P003_HTTP_AGENT_DURABLE_ADMISSION_RED_DESIGN_20261124.md.
Verdict: P0-03 SCOPED_GREEN, PERSONAL_SERVER_PARTIAL, PRODUCTION_MIGRATION_HOLD, ENFORCED_OFF, RELEASE_HOLD.

## Implementation / boundaries
Existing AgentRepository and SqlAlchemyUnitOfWork: new personal_agent_definitions table with unique Agent ID, Owner FK, immutable version/revision, canonical JSON+SHA256, ACTIVE/REVOKED state and HTTP_CALLER provenance. Reuse existing native conflict-insert helper; active Owner checked before SQL commit. Same Owner and digest is idempotent; changed definition, foreign Owner, revoked row and trusted namespace conflict fail closed.
Additive migration 33a_personal_agent_definitions, linear child of 32h_s_freeze04_key_retention (single observed source head); no historical backfill or auto-migration. Downgrade refuses nonempty table. Test upgrade exercised on isolated SQLite via Alembic Operations; full historical chain and PostgreSQL E2E not certified by this slice.
Personal-only app flag set by create_personal_app; main lifespan hydrates after trusted manifest/bootstrap and before app.state.container publication/recovery control plane. Legacy create_app remains unchanged in behavior. Uses existing catalog, registry, driver, current Owner authorization, no second registry or change to SYSTEM manifests.
POST personal Agent: authenticated JWT -> existing tool/skill validation -> lock -> namespace check -> canonical SQL commit -> attach USER implementation and driver -> HTTP 201. Generic declarative AGENT registration denied in personal mode. Commit failure leaves no local Agent. Attach failure leaves committed row but removes only newly created matching bindings; exact retry reattaches safely. No new public revoke/update endpoint.
Hydrate verifies canonical digest/Owner, rejects SYSTEM collision, handles Agent dependencies in order, bounds active scan to 1000. Client Tool absent during boot stays unavailable until reconnect; existing runtime policy denies invocation, no privileges granted by persistence. Missing/invalid trusted Skill, foreign dependency or corrupt row aborts startup.

## Evidence
Prior independent real restart RED: HTTP 201, first Task COMPLETED, cold Agent GET 404, new Session 403. Two SQL-admission RED before source edits; 6 existing ownership controls PASS.
New real two-lifespan FastAPI TestClient + SQLite + signed synthetic JWT + actual AgentRuntime + Mock Provider: job 6db4dea99cb4b58cebf0c419dbfafdb9, exit 0, 59.296s. Reused prior QA oracle via .test-runtime/ps_p003_agent_durable_20261124/run_e2e.py; uses synthetic configuration instead of real dotenv for the E2E, suppresses optional skill-publication environment settings, no external inference. First and cold readiness 200; register 201; first Task COMPLETED; cold GET Task 200; foreign GET Task 403 and Agent 404; Agent GET 200; new Session 201; new Task 201; start 200; second Task COMPLETED. Independent read-only SQLite verification: 2 COMPLETED tasks, 1 ACTIVE HTTP_CALLER definition, 1 active Owner binding, 64-char digest, PRAGMA integrity_check ok, foreign_key_check empty. E2E receipt SHA256 cde3b1d2b277dfbbb3e722586dbd605d9a7836bdc1e24c3594b65114560748a8.
New tests se/tests/transport/test_ps_p003_http_agent_sqlite.py: nine tests exercising real SQLite/Alembic Operations and existing UoW; SQL rollback, exact replay, foreign conflict with empty catalog, attach failure+retry, corrupt digest, trusted collision, revoked row, nonempty downgrade protection and offline Client Tool. Last case reproduced boot failure RED before fix; now unavailable Tool is denied by existing policy.
Updated two prior durable-admission RED fixtures to select personal mode; both GREEN. Existing 57 Agent controls still PASS. Updated two P0-01 mocked create_app fixtures to provide app.state, preserving original assertions; initial combined run 89 PASS/2 fixture failures, corrected 91 PASS. Existing migration graph assertion extended for new child, all prior parent assertions intact.
Final post-patch selected suite job b3b2ba3f43dd6677c24af5b84b0e9706 exited 0, output_complete true, 115 passed, one existing Alembic path_separator deprecation warning in 10.30s. Includes P0-01, P0-03, P0-02 recovery and P0-04 HITL safety. Not a full project test run. E2E was before final offline-Tool-only refinement and shared definition builder; no second physical process acceptance.
AST parses all 13 changed/new source/test Python files. git diff --check exit 0 (inherited CRLF warnings), index empty, HEAD unchanged. No production database migration, stage/commit/merge/deploy or ENFORCED activation.

## Remaining gates
Existing personal SQLite must be backed up and migrated through approved canonical head before deployment; startup fails closed if required table missing. Do not run migration against actual Owner database without separate approval. PostgreSQL/optional namespace authority cross-database atomicity, full historical migration chain, physical Client GUI and real Provider not proven. In-process single-writer personal profile only; no multiprocess guarantee. Missing trusted Skill/corrupt record deliberately blocks readiness, so recovery requires operator repair. No owner-facing mutable/revoke API in this phase. P0-05 SQL+CAS backup still RED, whole release HOLD.

## Final file hashes
- se/src/infrastructure/storage/models/sql/agent/definition.py: f35e40b56c116d900a145666340e14ad89b7af29cba923f1753ae17fca131cff
- se/src/infrastructure/storage/models/sql/agent/__init__.py: 2b86aa5a18b3087aea93d3995290768f543c8fdd737d77a1272cff4ce0a3482e
- se/src/infrastructure/storage/migrations/sql/versions/33a_personal_agent_definitions.py: b70ee3ae5a1c4588db059c94a58ab21902a0df24b9b66b678ac0cfdbb284d086
- se/src/infrastructure/storage/repositories/agent.py: 7c22f5f4850a34a94ec9ed7052e54f187bb9ea81254938ffa1c091143ff662cb
- se/src/application/personal_agents.py: 4b9d46f8419ba28186b4385f457aa2052d38217ed75680ecc7c6dbad56507ffe
- se/src/runtimes/capability/catalog.py: 598aa929ccfc9d6a88be17e2353cbb815c3e8b0387a5529812615bca4452709e
- se/src/transport/gateway/api/v1/capability_router.py: 6d75121a5236dffbc2575ccecc4f9b56600e0c40a167f63e37b636c87445e6c6
- se/src/main.py: d53ef27e4dae6acfbefdb742a0308c1ab2bd4d428eb12678dc7e4cec963f5b0d
- se/src/personal_server.py: 953897414bd0bbf3ff2e5c5632f4e20d53195a6e0d6875aa81a3fe85e5ab6c5c
- se/tests/transport/test_ps_p003_http_agent_sqlite.py: c0bc265bcfbf29a9bd7209ebc4ba89bb993ef8eb66e917a862eeeb2008d00f16
- se/tests/transport/test_ps_p003_http_agent_durable_admission_red.py: d581cc7e6acdb8bdacfe9648fe23966e6ee178df599b3b39c0db04a4fbefa9bc
- se/tests/architecture/test_ps_f01_personal_bootstrap.py: afaa0da37be7a016cb85ca6c9742fcf001423092d5a0f2f065b6aebf2816802e
- se/tests/integration/test_mod01_s2_durable_turn_migration.py: 14a6bbf31bba3a6858914eb237a030348303a0362285e6efb3cfdb73c3baec7b

Progress: prior real RED -> explicit Owner approval -> SQL model/migration -> repository -> HTTP durable admission -> runtime hydration -> two-lifespan E2E GREEN -> offline Client Tool RED/GREEN -> 115 PASS -> release HOLD.
