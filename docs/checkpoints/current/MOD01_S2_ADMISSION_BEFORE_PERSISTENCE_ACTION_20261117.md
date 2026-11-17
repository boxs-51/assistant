# MOD-01 S2 Admission-before-persistence — Design action checkpoint

**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Source HEAD:** 121b0355580a1ad4c5d8a368f4b2b43765f8a82e
**Branch:** feature/mod01-s2-server-default-red-first
**Status:** DESIGN_DRAFTED_AND_SOURCE_TRACED / PRODUCTION_IMPLEMENTATION_HOLD
**Authority:** Design-only; no runtime/config/SQL/test mutation, live Host cutover, merge or push.

## Objective
Design source-backed Gateway → Workflow admission → Session persistence → Context → Agent sequencing that guarantees zero business writes when initial ENFORCED Agent admission is denied.

## Inspected current code and trace
1. Gateway chat_router.py, AuthenticationMiddleware, Identity and GatewayChatRequest: validated transport payload and server identity.
2. EventBus._dispatch_event_task: asynchronous concurrent handlers. A second admission subscriber is NOT an ordering barrier.
3. SessionRuntime._on_request_received → CanonicalMessageService.persist_request_messages: owner guard in existing UoW; Session/Message/asset commit precedes Context and Agent admission.
4. ContextRuntime._handle_build_context + ContextEngine.load_context: existing session-owner read protection after commit.
5. WorkflowRuntime._execute_agent → AgentResolver.select_product → LocalSupportLoader.verify_product_agent → AuthorizationService.is_allowed → AgentRegistry: existing single Agent authority.
6. Exact preceding audit 3443e257 and receipt 121b0355: unsupported version, pre-admission commit and silent foreign Session denial reproduced RED. Preceding seven-file baseline 105 PASS; no new tests run in design slice.

## Design decisions proposed
- Workflow is sole ingress subscriber for transport.event.request_received.
- A separate internal chat.command.persist_admitted follows authoritative ENFORCED admission, not concurrent with it.
- Session consumes only admitted command; validation of trusted origin/binding precedes persistence. SQL UoW still checks Session owner.
- Existing AgentResolver, manifest SHA/catalog/authorization and CanonicalMessageService reused; no second Agent engine/store/selector.
- Execution rechecks current privileges and honors already approved canonical Agent; unauthorized request never reaches DIRECT.
- Foreign Session error is sanitized correlated terminal response (proposed 404 SESSION_NOT_ACCESSIBLE for ENFORCED; legacy compatibility review required).
- S2-FIX-01 policy version allowlist is a necessary precondition. CR-02 grant-revoke linearization, actual ASGI and real PostgreSQL remain HOLD.

## Implementation/acceptance sequence (not yet authorized)
1. S2-FIX-01 unknown version fail-closed tests and fix.
2. S2-FIX-02A RED tests for admission ordering and no Session side effects; event subscription ownership.
3. S2-FIX-02B shared owner admission + sequential internal command; preservation of existing Session SQL transaction.
4. S2-FIX-03 terminal foreign-owner denial for HTTP/SSE.
5. S2-FIX-02C policy revision, grant-revoke and Session ownership race negatives; full compatibility and resource benchmarks.
6. Exact-commit suite, independent audit, ASGI/SQL acceptance, owner signoff before any ENFORCED enablement or release.

## Limits, risk, rollback
No fresh runtime tests in this design-only slice. The earlier RED/GREEN outcomes are inherited evidence, not re-certified here. Event delivery/retry may duplicate commands; must check turn_id/durable idempotency and terminal dedup before migration. Policy changes between pre-admission and SQL commit need a trusted immutable generation/revision fence; post-admission revocation cannot retroactively make an already committed message vanish. Keep legacy default and existing capability grants; no DB migration.

Design source: MOD01_S2_ADMISSION_BEFORE_PERSISTENCE_ADR_20261117.md.

**Unrelated dirty files protected:** CHECK_POINT_ACTION.md and AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md.
**Exit:** scoped architecture design ready for Owner review only. Implementation HOLD.
