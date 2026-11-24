# PS-STAB-03 — Kernel partial-start and Eventing RED-only

Date: 2026-11-20; version PS-STAB-03-KERNEL-EXT/v1
Repo: E:\assistant; branch feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Prior checkpoint: docs/checkpoints/current/PS_STAB03_FIX_KERNEL_PARTIAL_RED_20261120.md
Authority: User follow-up "." permits continued auditing/RED-only tests, not changing dirty main.py.
Verdict: behavioral RED confirmed, production implementation HOLD, personal server NOT_RELEASE_READY.

## Baseline

Before writing tests, git status contained 145 entries, raw SHA256 0e1f048a64c0c0db3af4a8a77d6675f045a724dd5e7904178d0621f356bf19de. No staged files.
Pinned SHA256 before changes:
se/src/main.py 2e80725446695b94dcf78bad171f5149a41080f45bc2875fa4115b77762ab002
se/src/kernel/lifecycle.py 8a33528089b4ae070153dffc8a95e3ac6f7dde357c697b0efbbaa2868f8e022d
se/src/kernel/kernel.py a1aa3726ed4dddf2c57ff7a9004b4e3a16646f7d3d928480d3ff43ccfdb4d7dc
se/tests/transport/test_ps_stab03_partial_kernel_red.py 4d2661a1654b851d48a29eaa8ac50ea7637c7375098e4fe13943bc8988b8410d
se/tests/transport/test_ps_stab03_lifespan_failure_matrix.py b9d00f9c1a30af0d47d81d6d5573119220034c539a3ef35fd81ea2a686134e3b
Existing 143 older paths can be verified using .test-runtime/ps_stab03_kernel_red_20261120/baseline.json.
New paths ONLY:
se/tests/transport/test_ps_stab03_kernel_partial_start_red.py
docs/checkpoints/current/PS_STAB03_KERNEL_PARTIAL_START_EVENTING_RED_20261120.md

## Source trace and root causes

Call chain: personal_preflight_launch -> main.lifespan -> bootstrap_runtime_kernel -> RuntimeKernel.bootstrap -> LifecycleManager.initialize_all -> start_all; rollback intended via RuntimeKernel.shutdown -> LifecycleManager.stop_all -> EventingManager.shutdown.

Direct source observations:
1. LifecycleManager.start_all awaits runtime.start() BEFORE setting the state RUNNING. If start() acquires a worker then raises, state remains INITIALIZED, and stop_all skips it. Simply disposing an INITIALIZED runtime is not sufficient when start already attempted and created resources.
2. LifecycleManager.stop_all skips CREATED and INITIALIZED and aborts loop on stop exceptions/cancellation; prior tests proved stranded parent owners.
3. RuntimeKernel.shutdown awaits health-monitor stop then lifecycle stop_all, then EventingManager.shutdown sequentially. A failure in stop_all prevents EventingManager.shutdown; dispatcher owner is left to outer cleanup, which itself may fail before yielding.

## RED-first evidence

New file se/tests/transport/test_ps_stab03_kernel_partial_start_red.py has two tests:
- REAL LifecycleManager and BaseRuntime subclass: start acquires synthetic background worker and raises before RUNNING. After stop_all, worker must be released via stop, runtime disposed; CURRENT CODE FAILS with background_owned True.
- REAL RuntimeKernel.shutdown with controlled dependencies: lifecycle stop_all raises; EventingManager.shutdown must still be attempted and original error preserved; CURRENT CODE FAILS, eventing shutdown not called.

Command:
venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_stab03_kernel_partial_start_red.py
Observed exit 1, 2 failed (assertion-level RED, no import/environment errors).
Log .test-runtime/ps_stab03_kernel_red_20261120/partial_start_eventing_red.txt
SHA256 84b8720656ab89e6407ac0dfde6fc0f73a2231856dbce7d4b89796f.

Combined all three PS-STAB-03 failure suites:
venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=line se/tests/transport/test_ps_stab03_lifespan_failure_matrix.py se/tests/transport/test_ps_stab03_partial_kernel_red.py se/tests/transport/test_ps_stab03_kernel_partial_start_red.py
Observed exit 1, 18 failed, 3 passed. Log .test-runtime/ps_stab03_kernel_red_20261120/combined_18_red.txt, SHA256 9de2ea04a19eac0bc9b564e4eea08ab67ce54b85dd44aa926ab1d23137c133f3.

Evidence tier: authentic LifecycleManager and RuntimeKernel methods with synthetic resource hooks, not a full real Windows-process startup failure. Earlier two-PID graceful restart PASS is not evidence for these failures.

## Revised implementation contract — not performed

FIX-K01: track init-attempted, init-completed, start-attempted and running ownership in LifecycleManager, not just Runtime.state. CREATED never acquired must be ignored; initialized but never started must dispose; partial-start ownership must call stop then dispose.
FIX-K02: continue reversed dependency teardown on stop/dispose exceptions, aggregate failures and preserve asyncio.CancelledError after all feasible cleanup. Preserve normal order and exactly-once behavior.
FIX-K03: RuntimeKernel.shutdown must still attempt eventing shutdown if lifecycle cleanup throws; avoid duplicate Eventing cleanup with main.lifespan.
FIX-MAIN: separately authorized minimal change of dirty se/src/main.py to move lifetime ownership to before HTTP/Storage acquisition and track partial ApplicationContainer and H1A startup. Preserve dirty ChatGrantEpochAuthority semantics and diff.
VERIFY: turn all 18 RED GREEN and preserve 3 PASS; then full Auth/Agent/Tool/Client/SQLite regressions, Windows OS fault-cleanup, independent reviewer, and explicit merge/deployment gate.

HOLD: No production changes, no live Owner database, no Main Host, no ENFORCED, no migrations, no merge/push/commit. Further needed: test runtime initialize() that acquires before assigning INITIALIZED, and double-failure cleanup with real runtime-specific hooks.
Progress: SOURCE_TRACED, NEW_RED_2, COMBINED_RED_18_PASS_3, TEST_ONLY, PRODUCTION_FIX_HOLD.
