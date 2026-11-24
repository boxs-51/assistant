# PS-STAB-03 F-01 Eventing RED→GREEN — 2026-11-22

HEAD dc123e92, branch feature/mod01-s2-server-default-red-first. Goal P0-01 personal-server-first, approved minimal main.py lifecycle patch. ENFORCED OFF, no merge/deploy/migration/Main Host modification.

## Cause and scope
main.lifespan finally originally called EventingManager.quiesce even if bootstrap failed before Kernel ownership. quiesce drains dispatcher but not WebSocketConnectionManager; EventingManager.shutdown also closes WebSocket owner. Existing RuntimeKernel.shutdown already invokes EventingManager.shutdown when Kernel is attached.

Only se/src/main.py changed, pinned source SHA before f0a5af723b766f295fc17c15018945ee57a8de4c6e3f641d5e1db3bc6082781d; after 1e3707c9b84dc25c11c75d847f1e618aa9a36075a0dda8645b8876b30fce5600. Pre-Kernel: full Eventing shutdown. Attached Kernel: quiesce then existing Kernel.shutdown. Legacy mock missing shutdown uses quiesce. ChatGrantEpochAuthority and prior dirty diff preserved. Kernel SHA 7748f0b4e03fd624d9a1ef2658bc54f6d5665757e53c3dec362107bdd796055d, lifecycle SHA 7376773f31b5ca7b2acd088ae2c1eb380c95dbb2399f6c1aa757a3e093390473 unchanged.

## RED→GREEN
Unmodified F-01 tests before: 3 FAILED, 2 PASSED. After: 5 PASSED. Combined original lifecycle: 28 PASS. Wider P0-01 startup, auth and personal profile: 59 PASS, two dependency warnings.

Isolated QA .test-runtime/ps_stab03_f01_green_20261122:
- Real SQLite security bootstrap fault: Eventing.shutdown and WebSocketManager.shutdown exactly once; HTTP close, Storage disconnect once, SQLite exclusive lock and integrity ok. Receipt SHA256 2487fbb042a73be0158e6e173d813121a856dd2eac64b035ac90900d1df43029.
- Two independent Windows processes PID 16124 and 7060, real healthy Gateway, Owner-scoped Session/Task readback, controlled graceful stop, port closed, SQLite integrity ok, no foreign keys or private QA secret file. Host job 0e3aff89f45dde3ef9e21236b06411dd exited code 0; receipt SHA256 11ba9a4e8333a61a4122a8d43ae0fd25dfec6533ffaf5989f4d97b88dac11f7d.
- Scoped git diff --check PASS, AST PASS, staging empty, HEAD unchanged.

Verdict F-01 GREEN_SCOPED. Overall personal-server production release HOLD. Tests prove missing cleanup contract, not observed live WebSocket leakage before lifespan startup. Possible further investigation: EventingManager.shutdown currently does not guarantee ws_manager.shutdown if quiesce raises, outside this main.py-only patch.
