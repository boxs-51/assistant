# MOD-01 S2-FIX-02C-DURABLE-WRITER — RED → GREEN, PostgreSQL HOLD

**Checkpoint version:** 0.1
**Date:** 2026-11-18, Asia/Ho_Chi_Minh
**Workspace:** E:/assistant
**Branch:** feature/mod01-s2-server-default-red-first
**Starting HEAD:** 0fa2c417c982c8161159c1ee2fb78fcd1eee25d6
**Writer source/test commit:** f3ce83b939cb3cd3139b1d38dfffb9c4e93cace9
**Input-validation source/test commit:** 16fc7cbd3c71e17258049bede4a73861ebcb79d5
**Disposition:** SCOPED_SQLITE_GREEN / PG_LIVE_HOLD / CR02_AND_OUTBOX_HOLD / ENFORCED_OFF / NO_DEPLOY

## 1. Objective and canonical architecture

Implement opt-in transaction-owned durable Chat request and Assistant output writes using the existing additive 32a receipt/output schema, without enabling ENFORCED, changing Main Host, merging, pushing, changing unrelated R14 dirty files, or claiming exactly-once external Agent execution.

Traced integration:
- Gateway transport.event.request_received -> WorkflowRuntime server Agent pre-admission -> one-use RAM admission ticket -> SessionRuntime._on_admitted_request -> CanonicalMessageService.persist_request_messages -> same SQL UoW for Session/ChatTurnReceipt/Message/asset references.
- Only after committed CREATED outcome SessionRuntime emits session.event.loaded -> Context -> Workflow Agent. REPLAY_SAME and CONFLICT emit one sanitized correlated provider.failed; they do NOT dispatch Context/Agent again.
- Verified server-origin marker _server_durable_turn is set only after committed request and is relayed via Workflow to final provider.chat.responded or provider.stream.completed. SessionRuntime uses strict durable output semantics when this marker is present, even if rollout settings change midflight. It removes a client/forged marker from admitted input before reconstructing trusted route.

Data owner: CanonicalMessageService with TurnReceiptRepository sharing the exact uow.session, not EventBus cache or a second SQL transaction. Existing Message/session/asset write APIs and UoW are reused. Existing LEGACY/DIRECT behavior remains unchanged unless the explicit server-owned rollout gate is enabled.

## 2. Scoped implementation

Files in commit f3ce83b9:

- se/src/application/messages/service.py: opt-in durable_turn request, deterministic versioned canonical request SHA-256 (Session, owner, organization, turn, Agent, policy and validated messages); a typed DurableRequestOutcome(created, session_created). Claim request under the same UoW as canonical Messages and asset edges. For durable output, lock parent receipt and compare output slot's canonical response digest; return existing Message for exact replay, typed conflict on changed content, typed result-expired on Message deletion, and require prior receipt for strict output.
- se/src/infrastructure/storage/repositories/chat_data/turn_receipts.py: dialect-specific PostgreSQL/SQLite INSERT ON CONFLICT DO NOTHING RETURNING and row locking; existing owner Session binding, per-turn uniqueness, historical Message collision detection; same-transaction output receipt binding.
- se/src/application/messages/errors.py and __init__.py: typed MessageTurnConflictError, MessageTurnNotReadyError, MessageTurnResultExpiredError, MessageTurnLegacyCollisionError and DurableRequestOutcome export.
- se/src/infrastructure/config/schemas.py: AgentSettings.durable_turn_writer_enabled defaults False. Validation forbids the flag unless AgentSelectionPolicySettings.mode is ENFORCED. No config was turned ON.
- se/src/runtimes/session/runtime.py: gate by verified server route and operator config, publish safe 409 TURN_ALREADY_ADMITTED / TURN_PAYLOAD_CONFLICT / TURN_UNTRACKED_LEGACY and safe 503 DURABLE_TURN_UNAVAILABLE / DURABLE_TURN_STORAGE_UNAVAILABLE; no second session.event.loaded on replay. Strict final output uses SQL slot; failed SSE persistence retains stream buffer.
- se/src/runtimes/workflow/runtime.py: forward verified durable-output provenance to Agent final nonstream/stream events only, not arbitrary client metadata.
- se/tests/architecture/test_mod01_s2_fix02c_durable_writer.py and test_mod01_s2_fix02c_durable_runtime.py: opt-in real SQLite, independent-connection race, rollback, asset, tombstone, provenance and compatibility tests.
- se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py: opt-in PostgreSQL test calls now target durable request/output, not legacy bypass. PG fixture still has strict isolation and requires explicit approved S2 DB.

Follow-up commit 16fc7cbd: fail closed on empty or invalid Durable Session/owner/organization identifiers before SQL. The two fresh RED oracle cases (empty Session ID and empty owner ID) turned GREEN without modifying the LEGACY path.

## 3. RED-first proof and scoped GREEN

- Initial durable writer oracle suite: **9 FAILED / 1 PASSED** before implementation: opt-in request API/typed errors absent; LEGACY control PASS.
- Initial feature implementation: **10/10 PASS** focused, then added independent SQLite two-connection request/output concurrency, asset reference deduplication and foreign ownership rollback, real SqlAlchemyUnitOfWork, precommit output rollback, receipt tombstone, legacy-cutover conflict, missing-schema fail-closed 503, correlated 409, provider response marker and SSE stream-buffer retention.
- Specific additional RED → GREEN observations: wrong output-slot regex prevented durable replies; corrected and tests green. Missing SQL schema initially exposed raw OperationalError; now sanitized 503 and no session.event.loaded. SSE stream buffer was removed after failed persistent write; now retained. Previously persisted LEGACY turn without receipt could be reclaimed; now denies and rolls back. Finally empty Session/user identifiers silently passed; rejected before SQL.
- After first source commit f3ce83b9, selected combined suite: **239 PASSED**, one existing Starlette HTTP_422_UNPROCESSABLE_ENTITY deprecation warning.
- After second source/test commit 16fc7cbd, selected combined suite: **241 PASSED, 0 FAILED, 0 SKIPPED, one existing Starlette warning, 64.29 s**, exit code 0. This comprises 32 opt-in Durable Writer tests and 209 selected existing regression/guard tests. Python compileall PASS; scoped staged git diff --check PASS.
- SQLite checks use real database connections and two-connection race but are NOT a substitute for PostgreSQL multiworker isolation and crash witness.
- The original **six historical S2-FIX-02C RED oracles** use the original low-level LEGACY/fake pipeline and are intentionally NOT evidence of opt-in durable writer readiness. In particular, strict CR-02 policy revocation during SQL commit remains NOT FIXED. Do not label all six RED as closed or globally exactly-once.
- Existing LEGACY behavior and Gateway/F4 asset writer selected regressions remain passing.

Exact reproduction command for scoped writer tests:

```powershell
.\venv\Scripts\python.exe -B -m pytest -q se/tests/architecture/test_mod01_s2_fix02c_durable_writer.py se/tests/architecture/test_mod01_s2_fix02c_durable_runtime.py
```

The full 241 test suite also includes selected MOD01-S2-01/02A/02B/03, Gateway HTTP/SSE, Agent, Phase2, F4 Message/Asset and CAS regressions. The test path list was used as a single explicit pytest invocation on committed SHA 16fc7cbd.

## 4. PostgreSQL test and release gate

PostgreSQL opt-in oracles (7 request/response/owner/rollback cases plus 2 schema migration cases) were invoked on exact 16fc7cbd source SHA. **9 SKIPPED in 9.91 seconds** because no isolated approved S2 PostgreSQL database/role/DSN has been supplied. Neither Main Host nor Test Host was changed or started, no DB migration or DDL was executed outside pytest-owned SQLite. PostgreSQL multiworker, lock contention, backend-specific unique race and multi-process restart remain HOLD.

Safe opt-in commands, only after the dedicated empty S2 test database passes the existing read-only preflight and live ownership attestation:

```powershell
.\venv\Scripts\python.exe -B -m tools.s2_fix02c_pg_preflight --strict
.\venv\Scripts\python.exe -B -m pytest -q se/tests/integration/mod01_s2_fix02c_durable_pg_red_oracles.py se/tests/integration/mod01_s2_durable_pg_migration_oracles.py
```

No secrets/DSN should be written to checkpoint or source. Readiness alone is not real PostgreSQL acceptance.

## 5. Risk matrix and remaining HOLD

| Contract | Evidence / outcome | State |
|---|---|---|
| Request receipt claim and same payload replay | Real SQLite + independent connections | SCOPED GREEN |
| Changed input/Agent/policy fingerprint | Typed conflict; no second write | SCOPED GREEN |
| Owner Session/foreign canonical assets | Fail closed; transaction rollback | SCOPED GREEN |
| Assistant output slot identical replay/conflicting result | One Message+slot or typed conflict | SCOPED GREEN |
| Deleted Message retained output tombstone | Replay cannot recreate deleted content | SCOPED GREEN |
| Legacy/DIRECT and disabled gate behavior | Existing regression + new controls | PASS |
| Missing 32a table during opt-in | Sanitized 503, no legacy downgrade | SCOPED GREEN |
| Buffered SSE final write failure | Buffer retained for retry | SCOPED GREEN |
| Postcommit event lost / restart before Context | No transactional outbox or lease in this slice | HOLD |
| Provider/Agent/Tool exactly-once across crash | SQL receipts alone cannot guarantee this | HOLD |
| Strict CR-02 grant revoke vs SQL commit | No canonical transactional grant epoch | HOLD |
| Live PostgreSQL multiworker and ASGI/Auth E2E | Not executed, PG 9 SKIP | HOLD |
| Production rollout default ENFORCED | Not activated; server gate False | OFF |

## 6. Git hygiene and handoff

- Exact source/test commits: f3ce83b9 and 16fc7cbd.
- Did not touch/stage/reset existing unrelated dirty CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md.
- No Main Host config/restart, external database migration, push, merge, or release.
- Proposed next independent audit: check server-origin marker lifecycle, SQL Session owner race, request-hash canonicalization, modified asset metadata and output-slot ownership, stream response error terminal behavior.
- Proposed next acceptance slice: provision approved S2 PostgreSQL dedicated loopback test DB; RED-first 2+ real worker SQL contention, abort/restart/rollback, crash-after-commit, replay and SSE/ASGI transport.
- CR-02 entitlement linearization and durable outbox/recovery require separate owner decisions; do not claim solved by this writer.

**Exit:** S2-FIX-02C-DURABLE-WRITER scoped SQL/SQLite GREEN with server-side rollout OFF. Operational, PostgreSQL multiworker, grant revoke and exactly-once external execution acceptance are pinned HOLD.
