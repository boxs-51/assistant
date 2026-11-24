# PS-STAB-03 F-01 — Eventing shutdown RED-only checkpoint

Date: 2026-11-20 (Asia/Ho_Chi_Minh)
Version: PS-STAB03-F01-RED-ONLY/v1.0
Repo: E:\assistant
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Branch: feature/mod01-s2-server-default-red-first
User continuation: "." after self-review report describing F-01 P2. No new explicit permission to change dirty production main.py. This slice: test/inspection only, no production change, ENFORCED OFF, no merge or deploy.

## Frozen baseline

Pre-task baseline stored in .test-runtime/ps_stab03_f01_red_20261120/baseline.json (SHA256 47a93368793858ae6a1bc504fb831827e108bfcbf3bdea7b8667a4169f7fdecf).
151 Git status entries before this slice; all files under prior status and explicit source pins preserved. At start:
- se/src/main.py SHA256 f0a5af723b766f295fc17c15018945ee57a8de4c6e3f641d5e1db3bc6082781d
- se/src/kernel/kernel.py SHA256 7748f0b4e03fd624d9a1ef2658bc54f6d5665757e53c3dec362107bdd796055d
- se/src/kernel/lifecycle.py SHA256 7376773f31b5ca7b2acd088ae2c1eb380c95dbb2399f6c1aa757a3e093390473
No staged files; source HEAD unchanged.

New files: se/tests/transport/test_ps_stab03_f01_eventing_red.py and this checkpoint only.

## Defect F-01 (P2 — verified contract omission, not verified real WebSocket leak)

Trace-back:
personal_server -> create_personal_app -> main.lifespan -> EventingManager creation -> bootstrap_security / bootstrap_runtime_kernel -> partial pre-Kernel exception -> main.lifespan.finally.

Existing main.lifespan calls EventingManager.quiesce unconditionally, then if a container has a runtime_kernel, calls RuntimeKernel.shutdown; RuntimeKernel.shutdown calls EventingManager.shutdown even if other runtime teardown operations fail. Before a Kernel exists, no other path owns EventingManager.shutdown.

EventingManager.quiesce cancels EventDispatcher and drains its tasks, but DOES NOT shut down WebSocketConnectionManager. EventingManager.shutdown calls quiesce then ws_manager.shutdown. WebSocketConnectionManager.shutdown closes all registered connections with code 1001.

Observed behavior: When startup fails at bootstrap_security or after on_container_created but before runtime_kernel attachment, eventing shutdown is never called. This also means a secondary shutdown exception cannot be surfaced or aggregated with the original startup error.

Limitation: ASGI does not normally accept external WebSocket clients before lifespan startup completes. These tests inject synthetic connections to assert lifetime ownership. Thus the missing shutdown call is verified, while an actual leaked live WebSocket/Windows socket is NOT verified; do not exaggerate severity.

## RED-first test evidence

New: se/tests/transport/test_ps_stab03_f01_eventing_red.py.
Command: venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_stab03_f01_eventing_red.py
Actual output: 3 failed / 2 passed, intended RED, exit 1.
Log: .test-runtime/ps_stab03_f01_red_20261120/f01_red_log.txt
SHA256: 048fdf14e759a62526fde0e84290e67decf3f4239610b668c66e6002c0bb6f14.

Behavioral fails:
1. pre-Kernel security bootstrap fault, EventingManager.shutdown count 0 (expected 1).
2. partial container handoff before runtime_kernel, EventingManager.shutdown count 0 (expected 1).
3. secondary Eventing shutdown exception never observed because shutdown was never attempted.

Positive controls:
4. healthy Kernel path executes EventingManager.shutdown exactly once and closes synthetic WS manager.
5. REAL EventingManager.quiesce stops dispatcher but leaves WS manager unclosed; REAL EventingManager.shutdown closes it.

Combined with unchanged original PS-STAB03 GREEN tests:
Command: venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=line [three original lifespan/kernel suites] [partial_handoff suite] [new F01 suite]
Observed: 3 failed / 25 passed, exit 1. Thus the original 23 GREEN stay GREEN; 2 fresh positive controls also PASS.
Log: .test-runtime/ps_stab03_f01_red_20261120/f01_combined_red.txt
SHA256: 53f2cd79075784df5fe31ecdd7f9923634fd1385075a885d359456e7151f0387.

## Minimal future fix proposal — NOT PERFORMED

Source boundary: only se/src/main.py, currently dirty, with the existing ChatGrantEpochAuthority block frozen. Within its single owned-finally, decide ownership based on whether a real RuntimeKernel is attached:
- pre-Kernel or no Kernel: call full EventingManager.shutdown() exactly once, even if security/Agent bootstrap raises; aggregate its error without masking the initiating failure;
- Kernel attached: preserve existing EventingManager.quiesce() then Kernel.shutdown -> EventingManager.shutdown() exactly once;
- avoid calling EventingManager.shutdown twice, avoid disposing a not-yet-started kernel incorrectly, preserve original shutdown order and independent HTTP/Storage cleanup;
- adjust only fixtures necessary for the new accurate contract, with unchanged original behavioral assertions; never skip/xfail the 23 existing tests.

Required GREEN evidence: 5/5 F-01, all original 23/23, direct SQLite fault cleanup and real Windows graceful restart. Separate E2E fault in a real isolated OS worker would increase confidence but is not yet present. Review actual WS manager state before claiming a physical leak.

Do not use this test-only slice as authorization to patch main.py, merge or deploy. Remain focused on single-Owner personal-server reliability, ENFORCED OFF.
