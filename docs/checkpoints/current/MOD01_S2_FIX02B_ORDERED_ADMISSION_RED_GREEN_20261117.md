# MOD-01 S2-FIX-02B — Ordered Workflow Agent Admission Before Session Persistence

**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Repo/branch:** E:/assistant / feature/mod01-s2-server-default-red-first
**Initial baseline:** 983fb21a655a4fedaa6bb0908bced24c68dabe20 (S2-FIX-02A RED)
**Protected exact source HEAD tested:** 1884425104c454eb5fe0a62051dda6a332e48f74
**Status:** SCOPED_PASS_WITH_LIMITATIONS / SERVER_ENFORCED_OFF / MERGE_RELEASE_HOLD
**Authority:** Owner explicitly requested S2-FIX-02B implementation; no Main Host changes, push, merge, deployment, Agent default enablement, schema migration, new persistent store or external provider executions.

## 1. Goal and authority

Make WorkflowRuntime the only Chat ingress subscriber to transport.event.request_received. An ENFORCED Agent request that fails selector, owner, canonical manifest/provenance, current catalog/grant or runtime-availability admission must generate a correlated typed failure BEFORE any Session/Message/asset SQL writer. Session may persist only on a trusted admitted command. Preserve DIRECT/LEGACY compatibility and existing Message/Asset transaction owner. S2-FIX-03 foreign Session terminal transport and CR-02 durable revoke/replay are independent HOLDs.

Owner approval in this turn covers 02B implementation and scoped local commits only; it does not authorize production activation or merging.

## 2. Source trace and bounded implementation

1. Gateway authenticates Identity, parses DTO and emits transport.event.request_received.
2. WorkflowRuntime.initialize is the ONLY Chat-specific subscriber for that event. SessionRuntime no longer subscribes to transport ingress.
3. WorkflowRuntime._on_chat_request_received selects and checks ENFORCED Agent through a SHARED _select_authorized_agent owner (existing AgentResolver.select_product, LocalSupportLoader.verify_product_agent SHA/provenance, Capability Catalog, AuthorizationService.is_allowed, AgentRuntime availability). No Agent lazy load/Tool dispatch at preflight. Failures emit one typed provider.failed and stop before Session UoW.
4. Workflow issues a 24-byte entropy one-use internal admission token, bound to request_body, trusted identity data, session_id, turn_id and current in-process selection_policy object. TTL 60 s, maximum 1024 live entries; only digest/route/immutable policy snapshot kept in RAM. Client-provided admission flags and internal marker fields are stripped/overwritten. A forged standalone admitted command cannot authorize SQL writes.
5. SessionRuntime subscribes only to chat.command.persist_admitted, validates and consumes the Workflow-issued receipt, rechecks the same Agent grant/provenance before commit, then calls its private _persist_admitted_request writer. The existing CanonicalMessageService.persist_request_messages retains Session owner check and atomic Message/Asset/Session UoW; no SQL migration.
6. Only ENFORCED admitted turns carry a server-derived _server_route binding through Context to Workflow, containing approved canonical Agent ID, selector source and policy SHA. DIRECT and LEGACY do not receive this additional event data. Before AgentRuntime, Workflow reuses the same Agent policy authority, verifies the original route/policy fingerprint, and rejects an accidental AGENT-to-DIRECT downgrade if policy or mode changed.
7. Session writer method previously named _on_request_received is now _persist_admitted_request. It is not an event subscriber or Gateway handler, and only Session's admitted handler calls it in production. Two Phase2 tests are explicitly retained as low-level writer tests, with the private helper target renamed. The frozen older direct-method oracle from the prior audit is historical, no longer a valid callable acceptance selector.

**Changed source:**
- se/src/runtimes/workflow/runtime.py
- se/src/runtimes/session/runtime.py
- se/src/runtimes/agent/resolver.py

**New tests:**
- se/tests/architecture/test_mod01_s2_fix02b_admission_integrity.py (one-use receipt, request/owner/turn binding, current grant, policy/source change, TTL, no DIRECT fallback)
- se/tests/architecture/test_mod01_s2_fix02b_full_pipeline.py (in-process Gateway HTTP/SSE -> real EventBus/Dispatcher -> Session -> Context -> Agent and denied request)
- Existing Phase2 direct writer assertions adjusted to their explicit unit-level responsibility.

## 3. RED → GREEN and exact-commit proof

**Previously pinned RED baseline (02A, initial commit 983fb21a):** se/tests/architecture/mod01_s2_fix02a_admission_red_oracles.py, 13 expected FAIL + 4 PASS. The code at that time persisted a Message before Agent validation. No production code was modified in 02A.

**Current GREEN (source 18844251, Windows E:/assistant venv, source SHA pinned):**
- 17/17 original explicit 02A admission-order oracles PASS.
- 14/14 new admission-integrity/replay/revocation tests PASS.
- 4/4 full in-process Gateway HTTP/SSE accepted/denied path tests PASS.
- 114 existing S2/Gateway/SSE/Agent/Phase2 regression cases PASS.
- 39 existing canonical Message/Asset and CAS integration regressions PASS.
- Total combined explicitly selected set: **188 PASSED, 0 FAILED, 0 SKIPPED, 1 existing Starlette HTTP_422_UNPROCESSABLE_ENTITY deprecation warning, 6.15 seconds, exit code 0**.
- Command: python -B -m pytest -q [explicit 02A oracle] [both new 02B test files] [8-file S2/Gateway regression list] [F4 message asset integration] [CAS R1 integrated regression].
- Syntax compileall on Workflow/Session/Agent resolver returned exit code 0.
- Staged Git diff --check at source commit returned exit 0.
- Real Session/Context/Workflow EventBus and canonical message service were exercised using synthetic test identities and fake UoW; no real PostgreSQL, network server, physical Tool or external provider action. Gateway path called the handler in process, not live ASGI/Auth middleware.

## 4. Invariant and owner matrix

| Invariant | Evidence | Status |
|---|---|---|
| Single Workflow ingress subscriber | EventRegistry ownership oracle | PASS (in-process wiring) |
| Denied AGENT has zero Session/Message/asset activity | 8 denial cases + forged request + asset oracle | PASS (fake-UoW) |
| Valid Agent reaches Session only after trusted admission | admitted command and positive Gateway chain | PASS (in-process) |
| Replay/mutated request/identity/turn/owner fails | 14 integrity tests | PASS (bounded in-memory receipt) |
| Current grant/pins rechecked before commit | policy/grant/provenance race tests | PASS (synthetic) |
| No postcommit policy/mode switch to DIRECT | route-binding/fingerprint tests | PASS (synthetic) |
| DIRECT/LEGACY behavior retained | 02A and existing suite | PASS (scoped) |
| Canonical SQL Message/Asset write remains one owner | source trace and F4 SQLite tests | PASS (scoped) |
| Real PostgreSQL owner concurrency / crash atomicity | not executed | HOLD |
| Multiworker restart/replay and duplicate durable turns | not executed; EventBus cache is not durable fence | HOLD |
| Foreign-owner Session typed terminal error / no hang | not fixed by 02B | HOLD / S2-FIX-03 |
| Full Auth middleware and network ASGI | not executed | HOLD |
| CR-02 durable entitlement/revocation fence | separate independent gate | HOLD |

## 5. Risks and limitations

- Session's owner check is still executed inside the CanonicalMessageService UoW. Existing foreign-owner MessageAccessDeniedError branch silently returns and needs 02B follow-up S2-FIX-03 to return one sanitized 404/403 terminal. The old direct-call IA-03 oracle no longer targets the subscribed method, so it cannot be used to claim foreign-owner completion.
- Post-admission revocation after a legitimate Message commit prevents Agent execution via present per-execution recheck; it cannot retroactively guarantee zero durable Message writes. Exact revoke-vs-SQL-commit linearization still CR-02 HOLD.
- The one-time admission lease is intentionally process-local. In multiworker/broker/restart or after its 60-s TTL it fails closed rather than granting replay; queue/retry/restart behavior and durable exactly-once Session turn guarantees need separate design and E2E.
- SHA checks may read the two canonical source files at preflight, precommit and execution; measure p95/p99, CPU/file I/O in S2-FIX-02C before considering any cache (do not weaken provenance for performance).
- The in-process EventBus supports arbitrary additional handlers; audit any global wildcard/publisher and verify no other component can persist Chat ingress. Current built-in Chat subscription is one Workflow owner, confirmed by test.
- The SHA fingerprint compares immutable policy content. Object identity is also checked before Session commit; equivalent operator config republish after commit should be validated under separate generation-cutover gate.
- HTTP malformed nonstring selector DTO 422 vs Agent resolver 400 remains IA-04 compatibility decision.
- No activation of ENFORCED, no deployment, no Multi-Agent/public API migration, no production throughput or physical Tool test.

## 6. Git/change safety

- 983fb21a: previous 02A RED checkpoint (base).
- f096b8faa58a5b9c068b451484f6538b057fb949: scoped event owner/receipt/authorization implementation, new tests.
- 1884425104c454eb5fe0a62051dda6a332e48f74: isolate admitted-only Session writer and adapt two direct Phase2 writer tests.
- Preserve unrelated pre-existing dirty CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md: NOT edited, staged, committed or reset.
- No push, merge, Main Host or production policy updates. Documentation-only checkpoint commit can follow; source SHA above remains the evidence baseline.

## 7. Exit decision and handoff

**S2-FIX-02B: SCOPED_PASS_WITH_LIMITATIONS** for in-process admission ordering, zero pre-admission canonical Message/Session/Asset calls under denied ENFORCED requests, one-use ticket binding and Gateway handler bridging. **Operational/production activation HOLD** until foreign Session terminal (S2-FIX-03), current-grant/replay/crash multiworker assurance (S2-FIX-02C / CR-02), isolated actual ASGI/Auth/PostgreSQL acceptance, independent review and Owner-controlled cutover.

Next: (1) S2-FIX-03 RED-first correlated nonleaking foreign Session failure; (2) S2-FIX-02C race/expiry/replay/performance/E2E; (3) exact-SHA independent architecture/security review before any ENFORCED enablement.

## 8. Integrity references

Prior design: MOD01_S2_ADMISSION_BEFORE_PERSISTENCE_ADR_20261117.md.
Prior RED checkpoint: MOD01_S2_FIX02A_ADMISSION_ORDER_RED_20261117.md.
Prior S2 FIX01 checkpoint: MOD01_S2_FIX01_POLICY_VERSION_GATE_RED_GREEN_20261117.md.
Frozen independent audit: MOD01_S2_INDEPENDENT_AUTH_GATEWAY_AUDIT_20261117.md.
Doc checkpoint status: pinned to protected source commit 18844251, not evidence of Main deployment.
