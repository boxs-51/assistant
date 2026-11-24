# PS-STAB-03 FIX-KERNEL-PARTIAL — RED-only checkpoint

Date: 2026-11-20 (Asia/Ho_Chi_Minh)
Version: PS-STAB-03-FIX-KERNEL-RED/v1.0
Repo: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)
Prior checkpoint: docs/checkpoints/current/PS_STAB03_FIX_MAIN_LIFESPAN_RED_ONLY_DESIGN_20261120.md
Verdict: 3 new behavioral RED / 1 PASS in Kernel; combined baseline 16 RED / 3 PASS. Production remains UNMODIFIED; release HOLD.

## Scope and constraints

REQ-K01: dispose initialized-but-not-started runtimes on bootstrap failure in reverse dependency order; never dispose runtime not acquired (CREATED).
REQ-K02: failure of stop() for one runtime must not block cleanup of dependent/other runtimes. Preserve primary error.
REQ-K03: asyncio.CancelledError must remain visible while the remaining acquired resources are reclaimed.
REQ-K04: ordinary shutdown must retain reverse dependency order and exactly-once disposal, including repeated stop_all.
Cannot modify pre-existing dirty main.py without explicit scope approval. No production edits, no Main Host, owner DB, deploy, ENFORCED cutover, stage/commit/push/merge.

Frozen baseline before modifications: .test-runtime/ps_stab03_kernel_red_20261120/baseline.json, SHA256 56f49e424bf70b6533ad1b2ebfd573a97461aacd119b4df1fe1a6143dbaec3b6. Pinned 143 original working-tree paths and relevant source hashes.
Protected source includes:
se/src/main.py SHA256 2e80725446695b94dcf78bad171f5149a41080f45bc2875fa4115b77762ab002
se/src/kernel/kernel.py SHA256 a1aa3726ed4dddf2c57ff7a9004b4e3a16646f7d3d928480d3ff43ccfdb4d7dc
se/src/kernel/lifecycle.py SHA256 8a33528089b4ae070153dffc8a95e3ac6f7dde357c697b0efbbaa2868f8e022d
se/src/kernel/base.py SHA256 17e97da60456a8907cf5cc6c09a6135ca881cf67c7104447b595a13bcf8b2718
New files only: se/tests/transport/test_ps_stab03_partial_kernel_red.py and this checkpoint.

## Trace-back and root cause

Personal launcher -> se.src.main.lifespan -> bootstrap_runtime_kernel -> RuntimeKernel.bootstrap -> LifecycleManager.initialize_all -> individual Runtime.initialize -> LifecycleManager.start_all -> Runtime.start.
Rollback path: RuntimeKernel.shutdown -> HealthMonitor.stop -> LifecycleManager.stop_all -> EventingManager.shutdown.

Source behavior:
- LifecycleManager.stop_all only processes RUNNING/STARTED/PAUSED. A runtime that completed initialize() but is INITIALIZED when a later initialize raises is skipped without dispose.
- A child runtime stop failure triggers its own dispose in finally, but propagates before the loop can stop/dispose the parent. CancelledError has the same effect.
- RuntimeKernel.shutdown skips EventingManager.shutdown when stop_all raises. This may strand a dispatcher started by RuntimeKernel.bootstrap. Other main.py cleanup defects were proven in prior checkpoint (13 RED).

## Evidence — real tests on current code

NEW test: se/tests/transport/test_ps_stab03_partial_kernel_red.py
Command: venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_stab03_partial_kernel_red.py

Actual result: exit 1, 3 FAILED / 1 PASSED, all failures substantive runtime cleanup assertions:
1. initialize_all fails on second runtime: earlier INITIALIZED runtime and failing INITIALIZED runtime do not dispose; CREATED one should remain untouched.
2. child stop raises: child disposal happens, but parent stop/dispose is skipped.
3. child stop raises CancelledError: parent remains RUNNING and is not disposed.
Control PASS: happy-path reverse-dependency cleanup and repeated stop_all perform exactly one stop/dispose each.

Receipt: .test-runtime/ps_stab03_kernel_red_20261120/partial_kernel_red.txt
SHA256 622004c4b003d0a2a0bd7e9efac03c0a6e6b5ab423486a457b12ab1b6b1c493f.

Combined with previous main.py fault matrix:
Command: venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=line se/tests/transport/test_ps_stab03_lifespan_failure_matrix.py se/tests/transport/test_ps_stab03_partial_kernel_red.py
Actual result: 16 FAILED / 3 PASSED (intentional baseline RED; pytest exit 1).
Receipt .test-runtime/ps_stab03_kernel_red_20261120/combined_red_matrix.txt
SHA256 1eb1efc9af4585e756679cdd64541503a8746091cfd82212ce964905e441b522.

Test proof tier: genuine LifecycleManager, RuntimeRegistry, DependencyResolver, BaseRuntime states with synthetic in-memory resource hooks, not simulated external SQL/process. Prior normal 2-PID Windows restart PASS does not prove mid-startup failure cleanup.

## Minimal future implementation plan (NOT EXECUTED)

FIX-K01: Add an ownership-aware INITIALIZED cleanup path in LifecycleManager.stop_all; no start/stop calls on never-acquired CREATED runtime. Check concrete runtimes that allocate tasks during initialize before relying on base dispose.
FIX-K02: Traverse all runtimes in reverse topological order despite independent stop/dispose errors. Preserve primary stop error and any secondary teardown error without skipping other owners. Preserve cancellation semantics; never swallow CancelledError to game test results.
FIX-K03: Make RuntimeKernel.shutdown attempt EventingManager.shutdown even if a runtime stop fails, accounting for existing Eventing quiesce in main.lifespan so dispatcher is not double-disposed.
FIX-MAIN: Apply the previous lifespan ownership-ledger design with partial ApplicationContainer early handoff and H1A cleanup after explicit authority to touch dirty main.py. Must preserve the ChatGrantEpochAuthority diff byte-for-byte in semantics.
VERIFY: Convert all 16 RED to GREEN without disabling cases; maintain 3 PASS. Run scoped Client/Auth/Agent/Tool/Provider/SQLite regressions and isolated Windows startup-fault E2E. Then independent review and separate merge/deploy gate.

Risks:
- BaseRuntime.dispose default only marks DISPOSED, does not prove all real runtime handles are closed.
- initialize() can allocate resources then raise before setting INITIALIZED; requires further ownership proof.
- stop and dispose can fail together; error precedence and cancellation need explicit contract.
- No live Owner DB, real Provider, physical Desktop or Main Host exercised.
Status: SOURCE_TRACED, NEW_RED_3_PASS_1, COMBINED_RED_16_PASS_3, PRODUCTION_UNMODIFIED, IMPLEMENTATION_HOLD.
