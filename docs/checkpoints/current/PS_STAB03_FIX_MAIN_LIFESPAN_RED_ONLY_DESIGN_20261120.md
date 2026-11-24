# PS-STAB-03 FIX-MAIN-LIFESPAN — RED-only audit and implementation design

Date: 2026-11-20 (Asia/Ho_Chi_Minh)
Version: PS-STAB-03-FIX-MAIN-RED-DESIGN/v1.0
Repository: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)
Intent: Continue the last unresolved PS-STAB-03 personal-server startup-cleanup gate after user follow-up ".". This turn is READ/AUDIT + NEW RED TEST + DESIGN ONLY. Do not edit protected main.py, do not activate ENFORCED, do not touch Main Host, production owner data, migrate, stage, commit, push, merge or deploy.
Verdict: AUDIT_COMPLETE / 13 CONFIRMED_BEHAVIORAL_RED + 2 PASS / FIX-DESIGN_READY / PRODUCTION_FIX_NOT_AUTHORIZED / PERSONAL_SERVER_RELEASE_HOLD.

## Goal Ledger and restrictions

REQ-01: Trace backwards from leaked resources to their owners and startup stage in real current source. Evidence: AST and current main.py, kernel/lifecycle, EventingManager, StorageEngine, H1A.
REQ-02: Produce deterministic RED oracles for early startup failure, H1A partial failure, shutdown interruption, CancelledError and double fault while retaining the current healthy shutdown order.
REQ-03: Compare alternatives for minimal safe correction without duplicating implementations or overriding dirty work. Deliver correction plan and rollback/verification gates.
MUST_NOT: change se/src/main.py, existing dirty paths, ENFORCED, external Provider/main service; NO actual SQL migration and no unfenced physical desktop activity.
REQ-04: Recheck preservation of initial working tree and retain runnable receipts in the ignored .test-runtime root.

Pre-task frozen baseline .test-runtime/ps_stab03_fix_main_red_20261120/baseline.json SHA256 0a4d290337bb0a1d051f589562104274c84bf7b4aeed85ee4c85497431bc8091. Initial 141 Git porcelain paths, all regular file SHA256 pinned. Head dc123e92.
Protected main.py SHA256 2e80725446695b94dcf78bad171f5149a41080f45bc2875fa4115b77762ab002.
Its actual git diff is only 12 inserted lines and one deleted line (one import + ChatGrantEpochAuthority created and passed into CanonicalMessageService and ApplicationContainer); keep byte-identical.
Only new repository artifacts from this turn: se/tests/transport/test_ps_stab03_lifespan_failure_matrix.py and this checkpoint.

## Exact call graph and runtime ownership

Existing personal_preflight_launch.main -> load_personal_config -> personal_preflight DB/migration gate -> create_personal_app -> se.src.main.create_app -> FastAPI lifespan.

main.py lifespan lines approximately 1464-1546:
1. bootstrap_observability, instrument FastAPI (before low-level acquisitions).
2. CircuitBreakerManager and httpx.AsyncClient: constructed before try.
3. await bootstrap_storage: StorageEngine.connect opens drivers, returns SQL UoW factory.
4. _observe_legacy_waiting_residue (currently catches its own expected probe failures).
5. EventingManager constructed, bootstrap_security, bootstrap_skill_publication_authority.
6. ONLY HERE existing try/except wraps bootstrap_runtime_kernel, disposing Skill engine on failure but leaving HTTP/Storage/Eventing undisposed.
7. H1ARecoveryControlPlane constructed and start() awaited outside cleanup try.
8. app.state.container assigned only after H1A start, then yield in a try/finally.
9. Existing finally sequentially calls H1A.quiesce; supervisor.quiesce; agent_runtime publication quiesce; EventingManager.quiesce; MultiAgentCoordinator.shutdown; supervisor.shutdown; RuntimeKernel.shutdown; MCP.stop; Skill engine dispose; httpx.AsyncClient.aclose; StorageEngine.disconnect. Any earlier quiesce/shutdown exception aborts the later cleanup calls.

Internals of bootstrap_runtime_kernel (lines ~978-1456) create ApplicationContainer at ~1110, then start MCP health checker BEFORE RuntimeKernel.bootstrap at ~1222 and before returning container to lifespan. RuntimeKernel.bootstrap starts EventingManager dispatcher, initializes/starts runtimes and HealthMonitor; any failure before return strands partial runtime ownership outside the outer lifespan's container scope. RuntimeKernel.shutdown in turn calls LifecycleManager.stop_all and EventingManager.shutdown. EventingManager.shutdown itself performs quiesce, which is ALREADY called in main.lifespan; double-quiesce/idempotency requires explicit oracle and no double-dispose.
LifecycleManager.stop_all currently only stops states RUNNING/STARTED/PAUSED. A runtime that reached INITIALIZED before initialize_all/start_all fails is NOT disposed by stop_all; this is a separate partial-initialization cleanup hazard. It must be covered before declaring full startup-cancellation cleanup GREEN.

H1ARecoveryControlPlane.start sets _started True BEFORE bounded sweep and may create a periodic task; a start failure/cancellation must be followed by quiesce even if ready was never published.
StorageEngine.connect already performs its own rollback on a failed connect. bootstrap_skill_publication_authority already disposes its own engine if internal ensure_ready fails. Outer lifespan should only own these resources AFTER successful acquisition/return, not double-dispose them.


## RED-first evidence matrix

New RED-only test path:
se/tests/transport/test_ps_stab03_lifespan_failure_matrix.py

Run:
venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_stab03_lifespan_failure_matrix.py

Final fresh result: 13 FAIL (intended behavioral RED) / 2 PASS, pytest exit 1.
Receipt .test-runtime/ps_stab03_fix_main_red_20261120/failure_matrix_red_v2.txt
SHA256 1c6257053bdd44d37f7222791dc76478b01cc61625911aaddb3f046806bdb3a2.
All failures are assertion-level missing cleanup in current main.py; neither dependency missing nor unsupported host features. Synthetic injected events and fake resources ONLY; no TCP, external Provider, production DB or privileged actions.

Seven startup RED cases:
- bootstrap_storage error after HTTP acquired => HTTP must close.
- legacy residue probe throws unexpectedly after Storage opens => Storage/HTTP close.
- EventingManager ctor failure => Storage/HTTP close.
- bootstrap_security failure => Eventing/Storage/HTTP close.
- Skill authority bootstrap failure => Eventing/Storage/HTTP close.
- bootstrap_runtime_kernel failure => Skill engine/Eventing/Storage/HTTP close.
- H1A start fails after container created => quiesce partial H1A + container and all lower resources.

Three shutdown RED cases:
- H1A.quiesce throws;
- EventingManager.quiesce throws;
- supervisor.quiesce throws;
Each must still complete independent lower-owner cleanup, including kernel, Skill, HTTP, Storage.

Additional RED cases:
- CancelledError during bootstrap_runtime_kernel cannot strand resources or publish partial app.state.container.
- H1A.start partial failure must still quiesce worker, supervisor, Agent runtime, Eventing, coordinator, kernel, MCP and low-level dependencies exactly once.
- If security startup fails AND Storage.disconnect fails, the original and cleanup failures must BOTH be preserved (e.g., exception aggregation), and HTTP must still close.

Two PASS controls:
- A raised error inside the active lifespan body triggers normal complete shutdown exactly once.
- Successful ordinary shutdown preserves current dependent order, H1A -> supervisor -> Agent publication -> Eventing -> coordinator -> supervisor shutdown -> kernel -> MCP -> Skill -> HTTP -> Storage.

Prior PS-STAB-03 baseline had an independent confirmed 1 RED for bootstrap_security missing Storage/HTTP closes in test_ps_stab03_startup.py, still untouched.

Existing 7 GREEN PS-STAB-03 preflight/launcher tests were rerun unchanged using -k not existing_main_early_security_failure: 7 PASS, one deliberately excluded known RED, one minor Alembic deprecation warning.
Comparator .test-runtime/ps_stab03_fix_main_red_20261120/prev_stab03_green_comparator.txt
SHA256 816f2b68bcea2ad62f84fb84350bfa0c8dd0fd5e54b76caf83b32d2772addee8.

Evidence level: main.py actual executable fault-injected lifecycle with fake resources; it does NOT prove real OS orphan PID or actual SQLite lock state after a mid-bootstrap crash. The previous PS-STAB-03 normal 2-PID Windows restart PASS remains a different claim, not a replacement.

## v0.2 alternative comparison and recommended approach

Option A — Add broad try/finally around existing lifespan and close only HTTP/Storage/Skill.
Pros: smallest visual diff, quick fix for the older 1 RED case.
Cons: does not own partial ApplicationContainer before bootstrap_runtime_kernel returns; does not drain MCP health checker/Event dispatcher/partial Kernel; a failing teardown step may still abort remaining cleanup. REJECT as inadequate for all 13 RED cases.

Option B — Explicit startup ownership ledger with bounded, ordered cleanup (RECOMMENDED).
Use an async resource scope (AsyncExitStack or equivalent lifecycle owner) established BEFORE allocating httpx.AsyncClient. Register each successfully acquired external resource immediately. Track EventingManager, Skill engine and partial ApplicationContainer when each becomes owned. Add a backward-compatible optional early container handoff to bootstrap_runtime_kernel immediately after constructing ApplicationContainer and BEFORE starting MCP health checker. Track H1A as soon as constructed and quiesce even if start fails.
On failure, clean started resources in dependency-safe order and attempt independent cleanup steps even when a previous one fails; preserve the original boot exception and secondary cleanup errors together; never show secrets/DSNs in public errors. App state is published only after complete successful bootstrap. On normal shutdown, retain existing functional order and exactly-once ownership, especially preventing duplicate Eventing shutdown via both lifespan and Kernel.
Pros: closes all observed windows, narrow interface change to one existing bootstrap caller and a typed optional callback; minimal new abstractions, reuse current .shutdown/.stop/.quiesce methods. Cons: touching protected main.py and careful cancellation/error grouping required. Re-evaluate the already-started RuntimeKernel if initialization throws, including INIT-only runtimes and event dispatcher.

Option C — Inner bootstrap_runtime_kernel owns partial cleanup, outer lifespan owns complete container and lower resources.
Pros: can avoid new callback parameter.
Cons: requires broad indentation/catch changes across a ~480-line bootstrap routine or extensive helper extraction and risks double cleanup. Not preferred for this personal-server priority.

A transaction-oriented cleanup routine must not mistake absence of a container (return not reached) for absence of internal started tasks; design B's early handoff is mandatory for the selected path.

## Proposed scoped future implementation (not performed here)

FIX-01 [REQ-01/02]: After explicit Owner approval for protected main.py, preserve its current working byte hash and CR-02 ChatGrantEpochAuthority hunk; implement outer lifetime owner BEFORE HTTP/Storage initialization. Close HTTP if bootstrap_storage fails; StorageEngine if later stages fail; Eventing and Skill engine after ownership transfer. No new EventBus/Storage/Provider implementation.
FIX-02: Extend bootstrap_runtime_kernel with optional early container-ownership registration, before await mcp_manager.start_health_checker and await kernel.bootstrap. Preserve existing calls by default; do not shift Agent/Capability/Chat routing.
FIX-03: Maintain exactly-one H1A cleanup after construction including failed start. Add phase-aware resource stop ordering and exception collection that NEVER prevents HTTP/Storage release; preserve original RuntimeError/CancelledError and independently report teardown faults.
FIX-04: Add targeted RED-first initialized-but-not-started Kernel regression before changing LifecycleManager.stop_all. Only alter lifecycle module if new oracle proves that partial initialized runtimes retain resources and change is authorized; no speculative refactor.
FIX-05: GREEN all 13 behavior RED plus existing PS-STAB-03 old RED, both normal controls, and Auth/Session/Agent/Tool/Provider regressions. Then Windows isolate: inject a pre-yield failure in a real OS worker, assert no orphan Job descendants, listening port closed, no lingering SQLite locks, no background Event dispatcher/MCP/H1A tasks; retry clean boot on the SAME isolated DB and compare rows. Maintain ENFORCED OFF and reject public access.
FIX-06: Independent review of teardown ordering, concurrency/cancellation, branch preservation, no dirty clobber and release gate before any production merge or activation.

## Risks and STOP gates

- Protected main.py has active unmerged CR-02 grant epoch work. Changing it without explicit scope authorization is forbidden; no automatic reformat or CRLF conversion. Its SHA256 was frozen.
- AsyncExitStack LIFO is not a substitute for dependency-aware teardown. Register/call callbacks carefully; retries of Eventing quiesce and Kernel shutdown may double-dispose and violate at-most-once semantics.
- Kernel partial initialize risk: LifecycleManager.stop_all currently skips INITIALIZED state; must be proved and resolved or leave gate HOLD.
- Cancellation: BaseException/CancelledError can interrupt cleanup; do not swallow it or claim SIGKILL recovery. Bounded teardown and awaited task ownership need explicit proofs.
- Masking: if cleanup also fails, do not replace the root startup exception or silently ignore the second error.
- No PostgreSQL, external Provider, physical WebView, Owner DB or Main Host exercised. No ENFORCED cutover or advanced SSE recovery.

Goal ledger: TRACE_DONE, DIRTY_DIFF_PINNED, RED_MATRIX_13_CONFIRMED, NORMAL_SHUTDOWN_2_PASS, EARLIER_PREFLIGHT_7_PASS, DESIGN_READY, PRODUCTION_CHANGE_HOLD.
Next action only after scoped approval: implement FIX-01–04 under pinned baseline and RED-first acceptance. Release remains HOLD.
