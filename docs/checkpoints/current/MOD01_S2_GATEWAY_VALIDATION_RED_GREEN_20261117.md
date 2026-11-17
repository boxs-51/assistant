# MOD-01 S2 — Gateway error redaction and routed transport acceptance

**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Branch:** feature/mod01-s2-server-default-red-first
**Starting HEAD:** 73e5a210 (S2 source at e7ae49b0)
**Scope:** Gateway validation error privacy and integrated handler-to-Workflow S2 tests.
**Disposition:** SCOPED_GREEN / LIVE_ASGI_NETWORK_AND_RELEASE_HOLD

## Finding / root cause
The Gateway catch for Pydantic ValidationError in
`se/src/transport/gateway/api/v1/chat_router.py::parse_and_validate_request`
forwarded `val_err.errors()` unfiltered. For a synthetic malformed `agent_id`
mapping, the HTTP 422 response echoed the raw selector payload in its `input`
field. This occurs at DTO validation **before** AgentResolver can reject the
selector, so S2 resolver tests did not detect the leakage.

## RED → GREEN
- RED: `test_invalid_selector_does_not_echo_untrusted_payload` failed
  because synthetic marker `SYNTHETIC_SELECTOR_LEAK_MARKER` appeared in
  `HTTPException.detail` (1 FAILED; source unchanged at that point).
- Change: call `val_err.errors(include_input=False, include_context=False,
  include_url=False)`; preserve the existing 422 status, `message`, and
  structural validation fields. No new parser, Agent owner or bypass.
- GREEN: S2 routing + existing R2.1 transport + new transport tests:
  **56 PASS, 0 FAIL**, 1 Starlette 422 deprecation warning.
- Routed-handler tests use existing R2.1 event bus and S2 real support
  loader/catalog/registry: four negative HTTP/SSE cases (ownerless and
  unapproved selector), two positive no-selector cases. Mock AgentRuntime
  prevents provider and Tool side effects. No fallback to DIRECT.
- Redaction protects more than Agent selectors: all Chat DTO validation
  errors omit raw Pydantic input/context and documentation URL; this
  narrows diagnostic detail for callers, a deliberate privacy tradeoff.

## Regression expansion
- Same working source plus existing chat SSE lifecycle, R2.1 transport, S1 Agent resolution and builtin support files: **98 PASS / 0 FAIL / 0 SKIP**, 1 pre-existing Starlette HTTP 422 deprecation warning; test exit 0.
- Git diff --check: exit 0 before scoped commit.

## Gates not closed
- These are in-process Gateway handler tests, NOT full ASGI network, real
  auth, persistent session, provider, UI, concurrent owner, restart,
  multiworker, PostgreSQL or deployment tests.
- Malformed nonstring selectors still return Gateway DTO **422** before
  S2 resolver **400**. Aligning wire semantics requires a separate
  Gateway/DTO contract decision; no duplicate early selector parser added.
- S2 enforced server default is **not** activated. LEGACY remains default.
- Preserve pre-existing dirty `CHECK_POINT_ACTION.md` and R14 COMP02
  cleanup checkpoint; never stage or rewrite either.

**Next:** exact committed-source regression; independent review of S2
Gateway/DTO error status and Auth isolation, then separately gated
isolated network/ASGI and UI policy-discovery acceptance.


## Exact committed-source regression receipt

- Implementation/test/document commit: `a633c3bcc672da1d881504ef63f1b91d1eed935d`.
- Re-executed after commit on Windows project venv with the six selected test files listed in this checkpoint's regression expansion: **98 PASS / 0 FAIL / 0 SKIP in 3.00 s**; process exit 0.
- One Starlette HTTP 422 deprecation warning; no code warning fix in this slice.
- Post-test `git status --short` had only the two original unrelated R14 dirty docs; no S2 untracked/staged state.
- No push, merge, release, Main Host update, ENFORCED enablement, actual model/Tool action or real network E2E.
