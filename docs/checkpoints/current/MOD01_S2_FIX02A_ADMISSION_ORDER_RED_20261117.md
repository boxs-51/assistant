# MOD-01 S2-FIX-02A — Ordered Agent admission RED-first evidence

**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Branch:** feature/mod01-s2-server-default-red-first
**Starting exact HEAD:** fa4f2d02c967ff801c4830d5505b3574444ca29e
**Source owner baseline:** MOD01_S2_ADMISSION_BEFORE_PERSISTENCE_ADR_20261117.md (ADR v1.0, PROPOSED)
**Disposition:** RED_ORACLES_PINNED / PRODUCTION_IMPLEMENTATION_HOLD / ENFORCED_OFF
**Authority:** Scoped S2-FIX-02A tests and checkpoint only; S2-FIX-02B event wiring, S2-FIX-03 owner-denial behavior, runtime enablement, merge and release are not authorized by this slice.

## 1. Objective and invariant

Create reproducible RED tests showing that ENFORCED Agent Chat must validate trusted owner, approved Agent selector, canonical manifest provenance, current catalog grant and runtime availability BEFORE any Session/Message/Asset work, then issue a trusted ordered persistence command. Current production code is intentionally unchanged in this 02A test-only checkpoint.

The intended zero-write invariant applies to initial admission **denials**. Valid admitted requests can persist, and revocation AFTER commit is a distinct CR-02/HOLD boundary.

## 2. Verified caller and event ordering

- AuthMiddleware assigns validated identity to connection.state.identity; chat_router emits transport.event.request_received.
- SessionRuntime.initialize currently subscribes its _on_request_received to that ingress. WorkflowRuntime.initialize subscribes only to session.event.loaded, context.event.built and capability.event.executed.
- SessionRuntime._on_request_received calls CanonicalMessageService.persist_request_messages; service creates Session, Message and asset reference records under the UoW and commits. Only then is session.event.loaded published.
- WorkflowRuntime._execute_agent eventually checks AgentResolver.select_product, LocalSupportLoader.verify_product_agent and AuthorizationService.is_allowed **after** ContextRuntime.
- EventDispatcher._dispatch_event_task schedules siblings using asyncio.gather, so a sibling admission handler would not create an ordering fence. Dedicated passing control test proves an independent handler can run while a synthetic preflight is blocked.

All paths above inspected on exact source HEAD fa4f2d02; no new Agent execution engine or authorization service added.

## 3. RED test artifacts and implementation technique

**Explicit oracle command (intentionally returns exit 1 before S2-FIX-02B):**

venv/Scripts/python.exe -B -m pytest -q se/tests/architecture/mod01_s2_fix02a_admission_red_oracles.py --tb=no --show-capture=no

This oracle file is deliberately named without the normal pytest test_ prefix: future CI/default suites stay green while 02B remains HOLD; invoke the exact path to run these contracts.

Uses real EventRegistry + EventBus + EventDispatcher, real SessionRuntime and WorkflowRuntime subscriptions, real CanonicalMessageService, reused source_loader()/policy() and test_phase2 FakeSessionRepository/FakeUow. RecordingUow measures commit count and message/session writes. All identities, assets and selectors are synthetic. No provider, Tool, network, PostgreSQL or real asset operations.

Expected after 02B: denied ENFORCED requests create NO session, NO message, NO asset read/pin/ref call, NO Context or Agent/Tool execution and send correlated typed failure; approved canonical Agent passes once through internal admitted command; DIRECT/LEGACY remain compatible.

## 4. Oracle outcome matrix

| Oracle family | Cases | Current result | Required future outcome |
|---|---:|---|---|
| One Workflow ingress owner and Session admitted-command subscriber | 1 | RED, Session still receives ingress | one ordered trusted ingress owner |
| ENFORCED denied selector: unapproved, whitespace, nonstring, conflict | 4 | RED, fake UoW committed 1 each | 0 writes, typed failure |
| ENFORCED denied owner, catalog, pin SHA, missing runtime | 4 | RED, fake UoW committed 1 each | 0 writes, typed failure |
| Forged client admission + claimed policy generation | 1 | RED, fake UoW committed 1 | ignore caller claims, 0 writes |
| Approved default Agent must pass admitted command | 1 | RED, no subscribed internal command | admitted command before Session commit |
| Disallowed Agent with canonical asset payload | 1 | RED, asset pin attempted | no asset read/pin/ref before admission |
| Missing trusted Identity gives correlated terminal failure | 1 | RED, silently returns (timeout oracle) | one typed 401/403, no write |
| DIRECT persisted message | 1 | PASS, 1 commit | preserve compatibility |
| LEGACY Agent persisted message | 1 | PASS, 1 commit | preserve compatibility |
| Forged standalone internal command with no trusted decision | 1 | PASS, 0 commit currently due absent handler | remains rejected when handler is added |
| EventBus sibling handlers are concurrent | 1 | PASS, proves no inter-handler fence | remain concurrent; use ordered command |

**Total:** 17 cases, **13 FAILED (expected RED) / 4 PASSED**, source unchanged. Explicit rerun after renaming to non-auto-collected oracle file: **13 FAILED / 4 PASSED in 2.88s**, exit code 1 as expected.

## 5. Existing GREEN baseline / scope

Existing eight selected test files (S2-FIX-01, S2 routing, R2.1 transport, SSE lifecycle, AOS1, builtin support, Session Phase2) were re-run at unchanged baseline: **114 PASSED / 0 FAILED / 0 SKIP in 5.65s**, one pre-existing Starlette HTTP_422 deprecation warning. No production source or Client UI diff.

The nonstring selector event is injected directly into internal EventBus to test internal ingress resilience; actual HTTP DTO already rejects malformed types with HTTP 422. Fake UoW commit receipt is proof of source call order, NOT evidence of a real PostgreSQL transaction. The asset case observes pre-admission asset-pinning attempt with a synthetic AsyncMock, not a physical asset write. The missing-Identity terminal timeout is within an isolated dispatcher test, not an actual network timeout.

## 6. S2-FIX-02B contract handoff

1. Make Workflow the sole registered request_received subscriber; make Session consume only a trusted internal persist_admitted command. Never add a second sibling ingress admission subscriber.
2. Extract/reuse existing Workflow/AgentResolver + pinned support loader + catalog/authorization logic as one admission authority. Deny before Session writer; no DIRECT fallback under ENFORCED.
3. Enforce immutable server-owned request/identity/session/turn/policy-revision binding at Session entry. Client metadata.admission flags or forged internal commands are not authority.
4. Keep CanonicalMessageService SQL UoW owner/asset transaction intact; recheck Session owner at actual write boundary. Do not duplicate repositories or change schema in 02B.
5. Preserve DIRECT and LEGACY semantics, and current Gateway SSE/nonstream correlation; add a safe terminal path for missing Identity. Foreign Session terminal error is S2-FIX-03, still separately gated.
6. Turn RED oracles GREEN, then run focused regression plus isolated real ASGI/SQLite and PostgreSQL concurrency before any enabling or merge. Recheck current grants before AgentRuntime; CR-02 revoke vs commit still HOLD.

## 7. Risks, limitations, evidence

- 02A **does not** repair sequencing; the RED results are proof of missing admission-before-persistence behavior and must not be described as PASS.
- Duplicate request delivery, DB idempotency, concurrent Session owner changes, policy revision races, multiworker, actual HTTP/SSE and physical Tool effects were NOT tested in this slice.
- The artificial nonstring/forged internal ingress bypasses HTTP DTO intentionally; do not interpret it as proven remote exploit.
- The current test file is not auto-collected (non test_ filename) so it can be pinned without breaking unrelated CI while 02B is unresolved; must be run explicitly for acceptance.
- No code edits in se/src or cl/src; no Main Host update, push, merge, deployment, or ENFORCED activation.
- Preserve unrelated dirty files CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md; never stage them.

**Exit:** RED-first tests established / implementation HOLD. Exact-commit receipt to be appended after test-only commit.
## 8. Exact committed-source verification

- **Source/test/doc commit:** 13891f91adaa65fb280c1095156b35afaf0f57b8 (base before test-only commit: fa4f2d02c967ff801c4830d5505b3574444ca29e).
- **Explicit RED acceptance replay on committed HEAD:** Command: venv/Scripts/python.exe -B -m pytest -q se/tests/architecture/mod01_s2_fix02a_admission_red_oracles.py --tb=no --show-capture=no. Result: **13 FAILED, 4 PASSED in 2.90 s; exit 1 EXPECTED**, with same thirteen scenarios as initial RED.
- **Existing green regression on same committed HEAD:** exact 8-file S2-FIX-01, Gateway R2.1/SSE, S1 Agent, builtin, Session Phase2 matrix returned **114 PASSED / 0 FAIL / 0 SKIP in 3.35 s; exit 0**, with 1 existing Starlette HTTP_422 deprecation warning.
- **Scope verification:** committed files are the non-auto-collected oracle and this checkpoint only; no production source or Client UI diff. Pre-existing R14 dirty docs remained outside staging/commit. No actual HTTP/SSE, PostgreSQL, physical tool, credential or Main Host test executed.
- **Why RED is retained:** S2-FIX-02A was authorized to establish proof and executable acceptance gates, NOT to change Workflow/Session event ownership. Do not run the explicit RED oracle as a required-green CI gate until S2-FIX-02B implementation is accepted.
