# MOD-01 S2 — Independent Auth / Gateway / Session audit

**Ngày:** 2026-11-17, Asia/Ho_Chi_Minh
**Branch/HEAD:** feature/mod01-s2-server-default-red-first @ 5ca84c51
**Scope:** source read-only + synthetic oracles; no runtime changes, ENFORCED enablement, push or merge.
**Status:** THREE_FINDINGS_OPEN / NETWORK_E2E_HOLD. Same assistant environment, not actor-distinct formal review.

## Caller trace
AuthenticationMiddleware.dispatch → get_current_identity → chat_completions_proxy → transport.event.request_received → SessionRuntime._on_request_received → CanonicalMessageService.persist_request_messages (includes UoW.commit) → session.event.loaded → ContextRuntime / ContextEngine.load_context → context.event.built → WorkflowRuntime._execute_agent → AgentResolver.select_product → LocalSupportLoader.verify_product_agent → catalog authorization → AgentRuntime.

S2 Agent admission happens AFTER the Session message commit. Earlier Gateway S2 handler tests bypassed Session and Context.

## Findings

### IA-01 — P1 unapproved policy version accepted
AgentSelectionPolicySettings.validate_selection_policy (se/src/infrastructure/config/schemas.py) restricts canonical agent-coordinator + empty aliases only for version mod01-s2-v1.
- RED oracle: test_s2_unapproved_enforcement_policy_version_must_fail_closed: FAILED/DID NOT RAISE ValueError.
- Read-only probe: SCHEMA_ACCEPTED ENFORCED unapproved-experimental agent-web-researcher.
- With real SHA-256 fingerprints of the checked-in specialist manifest/instruction, verify_product_agent also accepted it: PROVENANCE_ACCEPTED agent-web-researcher.
- Boundary: operator-controlled config; no evidence a remote user can alter it or bypass Tool grants.

### IA-02 — P1 Session message persisted before Agent selector validation
SessionRuntime._on_request_received calls persist_request_messages before AgentResolver; canonical service creates session, writes message, and commits.
- RED oracle: test_s2_invalid_agent_request_must_not_enter_message_persistence: FAILED / persist awaited 1 time.
- Positive reproduction: existing test_phase2 FakeSessionRepository + FakeUow; synthetic invalid AGENT selector produced uow.committed=True, one added message, and session.event.loaded; 1 PASS in 2.02s.
- Proves code path with fake UoW, not a real PostgreSQL receipt; no claim of Tool execution.

### IA-03 — P1/P2 foreign-session denial misses terminal event
SessionRuntime catches MessageAccessDeniedError and logs/returns, without provider.failed. Gateway waits on Future/SSE queue for correlated completion.
- RED oracle: test_s2_foreign_session_denial_requires_terminal_failure: FAILED / zero published provider.failed events.
- Risk: request may time out rather than return typed 403/404. Actual ASGI timeout/status NOT YET TESTED.
- Owner checks exist in CanonicalMessageService and ContextEngine; no evidence of cross-owner access.

### IA-04 — P2 known DTO / resolver wire mismatch
Malformed nonstring agent_id is rejected by Gateway DTO with HTTP 422 before S2 AgentResolver's typed 400. No wire contract changed in this audit.

## Receipts
- 3 synthetic RED oracles: 3 FAILED in 5.07s (intentional, current source).
- One real message-service/fake UoW positive reproduction: 1 PASS in 2.02s.
- 7 selected existing test modules: 105 PASS, 0 FAIL, 0 SKIP in 3.64s, 1 Starlette 422 deprecation warning.
- Windows local E:\assistant venv, synthetic identities; no provider, Tool, network or PostgreSQL action. RED oracles frozen at docs/checkpoints/current/MOD01_S2_INDEPENDENT_AUTH_GATEWAY_RED_ORACLES_20261117.py outside default test collection; originally executed from ignored .pytest_tmp.
- Preserve pre-existing dirty CHECK_POINT_ACTION.md and R14 COMP02 cleanup checkpoint; no staging of those files.

## Next steps / owner gate
1. S2-FIX-01: RED-first reject unknown policy versions; S2 v1 canonical+empty alias only. Future versions need explicit typed approval.
2. S2-FIX-02: move Agent admission before Session persistence by reusing existing resolver, loader, catalog, Auth; no duplicate owner; preserve LEGACY/DIRECT/Multi-Agent.
3. S2-FIX-03: emit one correlated, sanitized terminal denial for foreign sessions through HTTP and SSE without leaking session/user IDs.
4. S2-FIX-04: decide versioned 422-vs-400 contract with Gateway/Client.
5. Exact-SHA tests, independent review, ASGI/multiuser acceptance before ENFORCED rollout; R14 recovery stays HOLD. No production implementation/merge in this audit.

## Exact-commit verification (audit-only)
- Committed checkpoint/oracles: 3443e257e55cbcb08691e07a737d1f12d80808bd (source identical to prior audit baseline).
- Explicit saved RED oracles at committed HEAD: 3 FAILED + 1 PASSED in 9.57s; exit code 1 is EXPECTED because three fixes remain unimplemented.
- Existing seven-file regression at same HEAD: 105 PASSED, 0 FAIL, 0 SKIP in 6.39s; exit 0; one Starlette HTTP 422 deprecation warning.
- Do not interpret the 105 green tests as closure of the independent RED cases. No runtime or deployment changes were made.
