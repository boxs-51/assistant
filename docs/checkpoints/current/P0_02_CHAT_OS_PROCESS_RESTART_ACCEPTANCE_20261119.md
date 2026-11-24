# P0-02-CHAT — OS-process restart, SQLite readback and cleanup

**Date:** 2026-11-19 (Asia/Ho_Chi_Minh)\
**Checkpoint:** P0_02_CHAT_OS_PROCESS_RESTART_ACCEPTANCE_20261119 / v1.0\
**Repo:** E:\assistant\
**Branch:** feature/mod01-s2-server-default-red-first\
**HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)\
**Scope:** VERIFY_ONLY / personal server DIRECT chat. Production source, dirty files, ENFORCED, migrations, Main Host, commit, merge, push, deploy unchanged.\
**Task verdict:** PASS — two independent OS processes, same SQLite, restored Owner-scoped session, clean stop.\
**Broader P0-02 release:** HOLD — crash-after-commit, interrupted in-flight SSE and registered production Owner acceptance not proven.

## 1. Test architecture and authority

Windows 11 Host Computer Bridge 31 APIs. Use Host-owned **bounded terminal_launch jobs** (max_runtime_seconds=180), not child processes or scheduled services. Jobs execute an isolated QA run_worker.py entrypoint directly. It imports actual se.src.main.create_app and serves Uvicorn on **127.0.0.1:64425** with actual Gateway authentication, Workflow/SessionRuntime, SQLAlchemy SQLite UoW and offline Mock Provider. P0-02 Client GatewayLLMClient sends actual HTTP/SSE over loopback. Both jobs use the *same* SQLite path and temporary synthetic test credentials, with Agent selection LEGACY and durable_turn_writer_enabled false, post_audit_lifecycle_enabled false. A protected witness endpoint verifies process PID, test root, DB name and flags; a protected shutdown endpoint requests normal Uvicorn shutdown. The Host job state and exit_code are checked independently.

No real production service is bound, no outbound model provider called, and no Main Host replaced. No PostgreSQL migration, Agent ENFORCED or direct POST replay enabled.

Isolated QA root (ignored by Git):
E:\assistant\.test-runtime\p0_02_chat_osrestart_e2e_20261119

QA code:
- run_worker.py (direct registered Host Python with repo-local venv prioritized)
- worker.py (source-pinned from prior disposable P0-02 worker)
- client.py (stage1, stage2, verified shutdown, offline and SQLite/source audit)

The original Host Python package path conflicted with repo-local OpenTelemetry during an initial launch. That job exited with error before Uvicorn served. The QA wrapper then prioritized repo-local venv imports; **no production change**. Both subsequent registered Host jobs completed normally. Initial unsuccessful probe is not counted as a product E2E failure or evidence of restart success.

## 2. Live evidence — two independent OS processes

| Check | S1 | S2 | Result |
|---|---|---|---|
| Job ID | 2675f31f006ac9c478c4311bbd66a7a5 | 74d23c628dab63c54c9e832838ce4279 | PASS |
| Real PID (protected witness) | 23088 | 17788 | Distinct Windows processes |
| Host job state / exit code | exited / 0 | exited / 0 | PASS |
| HTTP /health and /ready | 200 / 200 | ready 200 | PASS |
| Agent flag | LEGACY, ENFORCED OFF | LEGACY, ENFORCED OFF | PASS |
| Guest test principal / JWT | generated and authenticated | same token and user ID restored | PASS |
| DIRECT nonstream | response with server-owned session_id | third turn appended | PASS |
| SSE | 1 content chunk, [DONE], session_id parity | existing stream history read intact | PASS |
| Owner-scoped history | 4 Messages, two turns | exact same 4 Messages | PASS |
| Owner isolation | other guest GET returned HTTP 403 | same Owner token verified | PASS |
| Additional DIRECT turn | — | total 6 Messages, three turns | PASS |
| Cleanup | PID gone, port closed | PID gone, port closed | PASS |

Unauthenticated GET /v1/sessions returned 401. Offline GET after each shutdown returned ConnectionError. No ambiguous POST was resent. S2 did **not** recreate the session: it read the persisted Session from SQLite using the S1 token and appended the next two messages.

**Important limitation:** owner identity is a persistent *synthetic guest principal* used by this fixture, not a real registered owner account from the user's server. This proves principal continuity and access scoping over OS restart, not full account enrollment behavior.

## 3. SQLite and shutdown evidence

Read-only SQLite audit after S2's Host job exited:
- PRAGMA integrity_check = **ok**
- sessions = **1**; messages = **6**; synthetic users = **2**
- one session_id, exactly three distinct turn_id values
- each turn has user + assistant, sequence 1..6
- SQLite file size = **1,175,552 bytes**
- SQLite SHA-256 = **c67980e7b8627b45609c0e53a978bb0a64982f94382a19dbec92a6241e32fa92**
- no active SQLite -wal or -shm file after graceful stop
- both PIDs absent and TCP port 64425 closed; no retained Host background job
- two synthetic credential files (private_config.json and private_owner_state.json) deleted after receipts were saved; QA SQLite, source fixtures and non-secret evidence retained

**Proof files:**
- .test-runtime/p0_02_chat_osrestart_e2e_20261119/audit_evidence.json — SHA-256 5c179dbb0cbfb4b8aed92ef4d7592ffc12773109606cab47d02a4c02b95dadf3
- .test-runtime/p0_02_chat_osrestart_e2e_20261119/job_receipts.json — SHA-256 ba8899c8256e87c24b8edf2d71d5fa7de47f237edb30b5d5dcda499c5a6175e2
- .test-runtime/p0_02_chat_osrestart_e2e_20261119/target_regression.txt — SHA-256 25c9faabe6cb81e48ff7ae5df825d85ae069b7ab1af29e3bc28dffb89c83c426

## 4. Source/dirty preservation and scoped regression

Repo HEAD stayed dc123e92e7c3c925448ff4fad0eac225ded855a3 and Git staged changes = none.

The prior metrics-fix baseline's **92 pre-existing dirty file SHA-256 hashes** were compared and all MATCHED. The P0-02 FIX-A–D manifest's **18 pinned source/test file SHA-256 hashes** also MATCHED. The Git status string was identical to the one frozen before this OS-process E2E. No production source, existing dirty file or original checkpoint modified.

Fresh regression with repo venv and -B -p no:cacheprovider:
- se/tests/architecture/test_p0_02_metrics_lifecycle.py
- se/tests/transport/test_p0_02_metrics_http_export.py
- se/tests/transport/test_p0_02_direct_chat_terminal.py
- se/tests/architecture/test_p0_02_chat_history_contract.py

**14 passed, 1 nonblocking Starlette/AnyIO deprecation warning.** This session did not repeat the former 271-test broad regression, which passed in the previous metrics-fix session.

## 5. Final result and remaining holds

**OS-process restart + SQLite persistence + cleanup: PASS** for one isolated personal-server DIRECT chat and synthetic guest principal. No production changes, ENFORCED OFF, no deploy/merge/commit.

**Still HOLD for separate tasks:** network disconnect while SSE is actively in flight, crash between SQL commit and durable response/terminal, protected canonical DIRECT replay/idempotency, end-user desktop acceptance with a real registered owner. The first live worker log warns that the optional Chroma driver is unavailable and config/routing/routing_rules.yaml was not found; this did not prevent mock DIRECT chat but needs separate P0-01/P0-03 assessment, not unapproved production changes here.

**Review independence:** self-verified source hash/runtime evidence; no independent reviewer performed.

**Changelog:** v1.0 — Host bounded direct jobs, real independent PIDs and clean shutdown, same-SQLite owner/history readback, SQL integrity witness, private QA credential cleanup, 14 scoped regression PASS.
