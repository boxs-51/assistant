# MOD-01 S2-FIX-02C — Admission Race, Replay, Turn Idempotency and Performance

**Date:** 2026-11-17, Asia/Ho_Chi_Minh
**Workspace:** E:/assistant
**Branch:** feature/mod01-s2-server-default-red-first
**Source baseline / code unchanged:** 64452925bfe676405ea10019e02b7de026d03398
**Evidence commit:** 6df626ee5f1e030ff5011c344f98d3556abbd19e
**Status:** RED_ORACLES_PINNED / EXISTING_REGRESSION_GREEN / DURABLE_FIX_HOLD / ENFORCED_OFF
**Owner scope:** S2-FIX-02C RED-first investigation and benchmark. No Main Host update, no production policy change, no push/merge/release. A durable SQL schema/authorization migration requires separate explicit design, acceptance and review.

## 1. Objective and proof strategy

Verify ordered Agent admission against race, replay, duplicate incoming/outgoing turns, grant/policy revocation, and process-local ticket expiry/restart. Measure the cost of real pinned-manifest verification, including wall latency, process CPU, filesystem reads, allocation probe and synthetic 8-way concurrency. Make the default CI suite test safe controls, while keeping intentionally failing durable acceptance tests callable explicitly.

Do not hide a multiworker/transactional defect with a process-local dictionary, TTL or EventBus cache. Production source and SQL schema were deliberately NOT changed in this S2-FIX-02C RED/evidence slice.

## 2. End-to-end root cause / dependency trace

1. Gateway produces transport.event.request_received with session_id, turn_id and a trusted Identity. WorkflowRuntime is its sole registered Chat handler and uses AgentResolver.select_product, LocalSupportLoader.verify_product_agent, Catalog and AuthorizationService.
2. WorkflowRuntime._on_chat_request_received creates a fresh cryptographically random _server_admission_ticket for every accepted ingress, bound to request/Identity/Session/turn and in-process policy object. This defends against replaying the SAME ticket.
3. SessionRuntime._on_admitted_request consumes the ticket once and rechecks current Agent policy/grant. It then calls CanonicalMessageService.persist_request_messages.
4. CanonicalMessageService checks Session owner and canonical assets within its UoW, but always calls SessionRepository.add_message for a repeated turn. No durable request-turn receipt is claimed, and neither identical nor conflicting replays are distinguished.
5. The SQL Message table has a unique (session_id, sequence), but only a nonunique turn_id index. A single turn legitimately can include user and assistant messages. An arbitrary unique (session_id, turn_id) constraint on Message is therefore NOT an acceptable shortcut.
6. SessionRuntime's provider.chat.responded path and CanonicalMessageService.persist_message similarly append an Assistant message each time the same provider result is replayed.
7. EventDispatcher's optional event_id cache, even when present, is not a transactionally authoritative (session_id, turn_id, owner, input fingerprint) receipt. Tests deliberately run with cache_driver=None; a new Workflow ticket or concurrent ingress can commit twice.
8. AuthorizationService and manifest are rechecked before writer entry and again before Agent execution, but the current grant state is not jointly linearized with SQL commit. If a grant changes AFTER the precommit check while the writer is blocked, the request can still commit. Postcommit Agent execution is separately rechecked (02B tests), but that cannot undo a committed Message.

## 3. RED-first admission/transaction oracles

File: se/tests/architecture/mod01_s2_fix02c_red_oracles.py. This basename intentionally does not start with test_, so it is not auto-collected by pytest.

Run explicitly:

    .\venv\Scripts\python.exe -B -m pytest -q se/tests/architecture/mod01_s2_fix02c_red_oracles.py --tb=no --show-capture=no

**Exact committed source result:** 6 FAILED / 0 PASSED in 2.92 s, exit code 1 EXPECTED. Each failure was tied to one observable invariant, rather than a test import/harness error:

| RED oracle | Observed at 64452925 baseline | Required contract |
|---|---|---|
| Same turn and same content retried (real SQLite) | 2 Message rows | 1 durable request application |
| Same turn with changed input (real SQLite) | 2 Message rows | no second durable message; define a typed conflict response |
| Same ingress replay with fresh Workflow ticket (real EventBus/fake UoW) | 2 commits | 1 durable turn |
| Grant revoked while synthetic SQL writer is blocked | 1 commit after revoke | owner-defined revoke/commit linearization, no stale commit |
| Two parallel independent admissions for one turn (real EventBus/fake UoW) | 2 commits | one winner, one replay/conflict outcome |
| Replayed Assistant response, same turn (real SQLite) | 2 Assistant rows | one durable Assistant result |

**Scope precision:** SQLite scenarios demonstrate actual serial duplicates, not PostgreSQL multiwriter races. Parallel EventBus cases use the existing synthetic FakeUow, not a real database. The blocked writer is an intentionally injected scheduling point. The revoke/commit test expresses a strict cancellation contract that requires an explicit canonical decision on linearization semantics.

## 4. Existing GREEN controls and regression

File auto-collected by CI: se/tests/architecture/test_mod01_s2_fix02c_admission_guards.py. Three tests, **3 PASSED**, covering:
- Parallel use of the SAME bearer admission receipt: 1 write and 1 fail-closed replay terminal.
- Grant revoked BEFORE Session consumes receipt: no commit, typed failure.
- Simulated in-process Workflow stop/lease clearing: pending receipt becomes unusable, no SQL write.

Historical 02B controls also prove postcommit execution rechecks policy rather than downgrading to DIRECT. This does not create a durable revoke-vs-commit fence.

Existing selected 196 S2-FIX-01/02A/02B/03, Gateway, Session, F4 Message/Asset, CAS regressions plus these three new controls, rerun on committed evidence SHA: **199 PASSED / 0 FAILED / 0 SKIPPED, 18.51 s, exit 0**, with one pre-existing Starlette HTTP_422 deprecation warning. Python compileall on the 02C test/benchmark files PASS; Git staged diff --check PASS.

Explicit RED tests are excluded from normal CI discovery solely until a durable approved fix makes them GREEN. They remain pin-able independent acceptance gates, not waived requirements.

## 5. Admission microbenchmark / reproducibility

Script: se/tests/architecture/mod01_s2_fix02c_benchmark.py.
Machine-produced JSON: docs/checkpoints/current/MOD01_S2_FIX02C_ADMISSION_BENCH_20261117.json.

Command:

    .\venv\Scripts\python.exe -B -m se.tests.architecture.mod01_s2_fix02c_benchmark --samples 160 --output docs/checkpoints/current/MOD01_S2_FIX02C_ADMISSION_BENCH_20261117.json

**Windows warm/first-observed in-process synthetic baseline** (latest retained receipt, samples=160 each):

| Measured scenario | Mean ms | p95 ms | p99 ms | Additional evidence |
|---|---:|---:|---:|---|
| One real Agent selection + manifest SHA verification | 0.4786 | 0.4946 | 0.5877 | 160 verify calls, 320 file reads, 627,520 bytes |
| Ordered admission + precommit + fake UoW | 1.1655 | 1.2681 | 1.4030 | 320 verify calls, 640 file reads, 1,255,040 bytes, 160 fake commits |
| 8-way synthetic concurrent admission + fake UoW | 1.3043 | 1.3187 | 1.7444 | wall 0.2159 s, 741.11 accepted/s, 320 verify calls, 640 file reads |
| Rejected selector before SHA | 0.0030 | 0.0031 | 0.0046 | 0 verify calls, 0 file reads |

Process CPU during 160 ordered admission+precommit calls: **203.125 ms**; during 160 eight-way calls: **203.125 ms**. A separate traced allocation probe (12 validations) measured Python traced peak **43,791 bytes** (current 29,824 bytes). First-observed 0.6838 ms is NOT physical cold-cache I/O.

Each accepted precommit path currently does two SHA/provenance verification passes and reads the canonical manifest and instruction twice per pass. Execution may perform a third verification, NOT part of the measured fake-UoW admission path. File reads can hit Windows filesystem cache. Results are microbenchmarks only, not end-to-end production throughput, actual DB performance, network ASGI, or memory RSS/VRAM. There is no reliable cross-machine SLO derived from these numbers.

No caching optimizations or verifier bypass introduced; canonical SHA and grant checks remain unchanged and fail-closed.

## 6. Root-cause-safe next implementation plan (approval + gates)

**02C-DURABLE-TURN — requires explicit schema/ownership and E2E gate:**
1. Define per-turn durable ownership record keyed by (session_id, turn_id, request phase), with request fingerprint, owner binding, state transitions, receipt and migration/rollback strategy; ensure it coexists with multiple user/assistant messages per turn.
2. Claim the turn atomically INSIDE CanonicalMessageService's transaction using DB unique constraint/locking or INSERT ... ON CONFLICT with retry outcome. Identical replay must return a stable status without duplicating Message/Asset references; conflicting payload must fail closed (proposed 409).
3. Make queued/replayed provider response idempotent using a separate durable output phase/ordinal; handle crash between Session commit, outbox delivery and provider completion, rather than suppressing messages only in process memory.
4. Run actual PostgreSQL concurrent workers, owner race, crash before/after commit, timeout/HTTP SSE terminal, Asset references and rollback fixtures. Keep legacy format until explicit migration approval.

**CR-02-REVOCATION — separate canonical entitlement authority:**
1. Decide whether revocation invalidates in-flight persistence immediately or only Agent execution after an already authorized commit; define an explicit linearization point.
2. If strict precommit revocation is required, store/lock a monotonic canonical grant/policy epoch within the SAME transactional boundary as Session write; do not infer atomicity from a Python callback or another process's memory.
3. Test revoke-before-preflight, before receipt consumption, while transaction holds locks, after commit, and before Agent/Tool effects. Verify fail-closed multiworker restart behavior.

**02C-PERF/E2E:** Measure actual ASGI/Auth/PostgreSQL CPU/RAM/I/O and p50/p95/p99 under 1/8/32 concurrent requests with both warm/cold disk cases. Any provenance cache must be tied to an authoritative generation/immutable digest and revalidated on config rotate; defer optimization until real bottleneck evidence exists.

## 7. Scope, security and exit

- Only 02C test oracles, auto-collected passing guard tests, benchmark script and performance JSON were committed. No production source, SQL schema, config, auth, Agent Registry or persisted user data changed.
- ENFORCED used only by synthetic fixture in isolated Python process, not enabled in the running Assistant service. No external provider, real user credentials or Tool execution occurred.
- Did NOT start/reconfigure Computer Bridge Main Host, push/merge, perform DB migration, or release. Only existing Computer Bridge workspace terminal access was used for scoped E:/assistant tests.
- Existing unrelated dirty CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md were preserved without staging/resetting.
- **Exit:** S2-FIX-02C RED-first verification and performance evidence COMPLETE; security/durability acceptance NOT PASSED. Exactly-once request/response, independent-ticket replay and revocation-vs-commit remain HIGH-PRIORITY HOLD pending an approved durable design and PostgreSQL/ASGI acceptance.
