# PS-STAB-03 FIX-KERNEL + FIX-MAIN-LIFESPAN — RED→GREEN

Date: 2026-11-20 (Asia/Ho_Chi_Minh)
Version: PS-STAB03-KERNEL-MAIN-GREEN/v1.0
Project: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)
Owner authorization: explicitly approved minimum edits to lifecycle.py, kernel.py, main.py while preserving dirty ChatGrantEpochAuthority, all other dirty paths, ENFORCED OFF, no merge/deploy.
Verdict for authorized task: GREEN_CONFIRMED / PASS_WITH_LIMITATIONS. Wider personal-server production release: HOLD.

## 1. Frozen baseline, allowed change surface

Pre-change baseline: .test-runtime/ps_stab03_green_20261120/baseline.json SHA256 2f486de64069f6c7e725d29d26ea2696269dc34562208122b422365fa5654e6f.
HEAD and status captured before edits: 147 porcelain entries. All original entries and byte hashes must remain unchanged except the explicitly authorized dirty se/src/main.py. Before-edits source:
- se/src/main.py SHA256 2e80725446695b94dcf78bad171f5149a41080f45bc2875fa4115b77762ab002 (original dirty).
- se/src/kernel/lifecycle.py SHA256 8a33528089b4ae070153dffc8a95e3ac6f7dde357c697b0efbbaa2868f8e022d (previously clean).
- se/src/kernel/kernel.py SHA256 a1aa3726ed4dddf2c57ff7a9004b4e3a16646f7d3d928480d3ff43ccfdb4d7dc (previously clean).
- Original 18 RED/3 PASS tests pinned; NOT edited or weakened.

Modified production ONLY:
1. se/src/kernel/lifecycle.py SHA256 7376773f31b5ca7b2acd088ae2c1eb380c95dbb2399f6c1aa757a3e093390473.
2. se/src/kernel/kernel.py SHA256 7748f0b4e03fd624d9a1ef2658bc54f6d5665757e53c3dec362107bdd796055d.
3. se/src/main.py SHA256 f0a5af723b766f295fc17c15018945ee57a8de4c6e3f641d5e1db3bc6082781d.

New supplement test ONLY: se/tests/transport/test_ps_stab03_partial_handoff.py.
This checkpoint is a new untracked file. No schema, migration, Auth, Agent, Capability, Client or Provider production edits. All other previously dirty entries remain bytewise identical; no stage/commit/push/merge/deploy/Main Host update.

The original ChatGrantEpochAuthority import, construction using catalog+authorization_service, CanonicalMessageService grant_epoch_authority injection and ApplicationContainer field were checked present exactly once and semantically untouched. main.py remains LF-only; kernel.py and lifecycle.py retain CRLF; git diff --check clean.

## 2. Lifecycle ownership implementation

REQ-K01 initialized-but-not-started runtime: LifecycleManager records each _init_attempted BEFORE awaiting runtime.initialize. stop_all disposes initialized/failed/previously attempted owners without stopping a never-started runtime. CREATED and never attempted are skipped.

REQ-K02 partial-start worker: LifecycleManager records _start_attempted BEFORE await runtime.start. stop_all calls stop then dispose even if start failed with public state still INITIALIZED. DependencyResolver reverse order reused, no second registry/manager created.

REQ-K03 shutdown errors: independent runtime stop and dispose attempted for every acquired owner; BaseException/CancelledError and other cleanup errors retained, single error re-raised, multiple surfaced via BaseExceptionGroup. Already disposed resources skipped on next stop_all.

REQ-K04 Kernel: RuntimeKernel.shutdown attempts health_monitor.stop, lifecycle_manager.stop_all and eventing_manager.shutdown independently, even if an earlier cleanup throws. Existing EventingManager remains the owner; no new dispatcher.

REQ-M01 Main: full lifespan resource acquisition is inside try/finally. HTTP client, Storage, Eventing, Skill engine, partial ApplicationContainer, H1A are retained as soon as acquired. bootstrap_runtime_kernel gained optional on_container_created callback called after ApplicationContainer construction and BEFORE starting MCP health checker or Kernel, so an internal failure before return still has an outer cleanup owner.
REQ-M02 Main: H1A recorded before await start; app.state.container published only after complete bootstrap and removed on exit. Teardown preserves prior ordering H1A → Supervisor quiesce → AgentRuntime publication quiesce → Eventing quiesce → Coordinator shutdown → Supervisor shutdown → Kernel shutdown → MCP stop → Skill dispose → HTTP close → Storage disconnect.
REQ-M03 Main: cleanup continues across failures/cancellation; initiating RuntimeError/CancelledError is not overwritten by cleanup errors, multiple errors use BaseExceptionGroup. Existing ChatGrantEpochAuthority functional injection untouched.

## 3. Required RED→GREEN proof

Original untouched test suites:
- se/tests/transport/test_ps_stab03_lifespan_failure_matrix.py
- se/tests/transport/test_ps_stab03_partial_kernel_red.py
- se/tests/transport/test_ps_stab03_kernel_partial_start_red.py

Baseline pre-patch: 18 FAILED / 3 PASSED (read from previous checkpoint PS_STAB03_KERNEL_PARTIAL_START_EVENTING_RED_20261120.md). After authorized patch: **21/21 PASS**, exit 0, log .test-runtime/ps_stab03_green_20261120/all_21_first.txt, SHA256 7e4c885e0fd27e2925aa26a7e5c4bd8e4e5888242a2d819e828dd514af3da4ef.

Supplementary new tests (not a replacement of original tests):
- Partial ApplicationContainer registered through optional on_container_created, runtime boot throws before returning; all partial owners quiesced once and app.state.container not published.
- initialize() acquires resource then throws BEFORE BaseRuntime marks INITIALIZED; ownership tracker disposes it, does NOT call stop on never-started runtime.
After supplement: **23/23 PASS**, exit 0, .test-runtime/ps_stab03_green_20261120/all_23_final.txt SHA256 170b6f934e3e6bdab5ca6c0cf0e60634cc6b6dd8b716cb24be0af065c3efb308.

## 4. Regression

Windows Python venv; unchanged source commit HEAD with modifications explicitly listed above:
- Core lifespan/startup and runtime recovery tests: 35/35 PASS, 1 benign Alembic warning. Receipt stab03_all_and_preflight.txt SHA256 0504640097f9c33d10b50d71ac3d956a1ea1248d16ac5b3816edb3f30d68adbc.
- Personal server, PS-F01, PS-F03, PS-F05, PS-STAB02 Auth, Phase4/5 Agent: 111 PASS, 2 SKIP (Windows physical-symlink fixture privileges), 2 packaging warnings. Receipt personal_server_regression.txt SHA256 53b9e2368e3ca0992657126882a6b80e344fef23f009e8e80e71cb42ee6aab9c.
- Client PS-F02, UI bridge and Auth session: 42/42 PASS. Receipt client_regression.txt SHA256 be090352825843f1df43d53e1ba1579aae593ddab89f23ecf6b97592950142df.
- Real TCP/WebSocket Tool/HITL and canonical SQLite: 3/3 PASS. Receipt tool_hitl_e2e.txt SHA256 26fa70548c3f777eb8953c670a3d64561acea6c3a6f5fd923913a37966d938db.

## 5. Runtime/Windows evidence

Actual FastAPI TestClient + project SQLite Storage Engine and real HTTP client, synthetic local QA database copied from prior Alembic-migrated fixture: security bootstrap intentionally raises before yield. Recorded actual StorageEngine connect/disconnect once, HTTP client open/close once; SQLite independent exclusive lock succeeds, PRAGMA integrity_check ok. No real Owner data or external network; separate OS Python process for this acceptance script, ASGI TestClient not a bound TCP listener.
Log .test-runtime/ps_stab03_green_20261120/real_fault_run.txt SHA256 79259e2568ac1cd868f85e16f2b81ca32a5b2ebe23fca51c2b6b5f79039652cf.
Structured receipt real_fault_receipt.json SHA256 302efe616f0ce52bdd408916a5ef3ef6b23418957d81f305fa4cc871333216ac.

Two independent Windows Uvicorn processes using true loopback TCP, OwnedWindowsProcess/Windows Job and same isolated synthetic SQLite: PID 1708 and PID 20248 (different processes), /ready and Owner Session/Task reads succeed before and after restart, foreign bearer denied, registration blocked. After graceful stop both PIDs absent and port closed, SQLite integrity_check ok / foreign_key_check empty, persisted Session/Message/AgentTask/ToolCall/ToolResult each count 1. The ToolResult was seeded in QA SQL rather than produced by this restart test; PS-F04 separately tests actual HITL Tool execution. No production service created.
Log .test-runtime/ps_stab03_green_20261120/os_restart_green_run.txt SHA256 795d1d1064742975d67ccc07723d439388a6136ae1ba68c05f20acf37da1fba8.
Receipt .test-runtime/ps_stab03_20261120/os_restart_green_receipt.json SHA256 aed2a51b046cc99afe7208af59516e5f3e38299d920f6393181566298cdf685f.

## 6. Limits / delivery status

Implementation acceptance 18 RED→GREEN and original 3 PASS retained. Additional two ownership oracles GREEN. General baseline architectural code reviewed in-place but separate independent reviewer has NOT inspected this patch; do not call it independently approved.
OS clean restart and actual SQLite fault cleanup demonstrated, but hard-kill during in-flight Agent/Tool, concurrent multi-process writer, full external Provider real-account streaming, physical Desktop/HITL and assets/Chroma/config secret backup are NOT_RUN/HOLD. ENFORCED remains OFF. This is not an authorization to merge or deploy Main.
Next personal-server work: independent scoped review of cleanup ordering/double-failure and hard-fault robustness, followed by PS-STAB-04 real Provider acceptance. Do not reopen multi-user/HMAC-v2/SSE advanced recovery until core personal daily-use path is stable.
