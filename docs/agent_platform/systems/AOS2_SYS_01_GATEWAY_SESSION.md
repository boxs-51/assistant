# SYS-01 — Gateway, Transport, Session & Realtime (AOS-2 integration design)

| Field | Value |
| --- | --- |
| Artifact | AOS2-SYS-01-001 |
| Version / date | 0.1 / 2026-10-29 |
| Status | **PROPOSED / NOT FROZEN** — documentation only, no implementation/release authority |
| Baseline | Source inspected on local `main@858004fae17732f3b388383c28146c12b36ecdb9`; reverify exact HEAD before owner review |
| Owner | Gateway/Session/API owners; Auth owns principal; AE owns Task/Execution state |
| Relationship | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md), [Cross-System Tests](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md); [ADR-001](../AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md), [ADR-002](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md) |

## 1. As-is evidence and limits

- `se/src/transport/gateway/api/v1/chat_router.py` exposes `POST /v1/chat/completions` and has distinct streaming-event and nonstreaming response paths. `se/src/runtimes/workflow/runtime.py` currently dispatches either DIRECT or AGENT execution profiles.
- `se/src/runtimes/session/runtime.py` handles request/session loading and transcript persistence. Its `_on_request_received` catches `MessageAccessDeniedError` and can return without emitting a correlated failure — **known target gap**, not a proven network timeout.
- `se/src/transport/gateway/api/v1/events_router.py` supports realtime `/ws`, capability envelopes, execution resume and waiting-ticket handling. `multi_agent_router.py` still exposes create/session/task/branch endpoints as compatibility API.
- `session_router.py` retrieves messages, edits and regeneration through owner-checked session routes. It is **not** an Auth token session; these concepts have different owners.

## 2. Responsibilities and trust/data ownership

| Domain object | Canonical authority | AOS-2 constraint |
| --- | --- | --- |
| `request.state.identity` | Middleware/Auth | Never replace with user-supplied metadata, request body or tool output |
| Chat session and message history | SessionRuntime / Session repositories | All reads/writes owner-checked; keep transcript writer canonical |
| AGENT task/execution | AE / Coordinator | Gateway does not create a second reasoning loop or durable replay engine |
| HTTP/SSE response envelope | Gateway + event bus | One terminal result/failure per logical request; no silently abandoned correlation |
| WebSocket connection generation | Connection/Client runtimes | Transport affinity, not user ownership or reusable permission token |

HTTP route identity must be validated **before** owner-scoped Session/Task work; separate auth-enabled, guest-enabled and auth-disabled behavior according to [ADR-002 §3.4](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md).

## 3. Interfaces and lifecycle

| Surface | Observed anchor | Target observable contract |
| --- | --- | --- |
| Chat completion | `chat_router.py:chat_completions_proxy` | Agent-enabled path uses approved server default; preserve request/response streaming shape |
| Session CRUD/history | `session_router.py:_owned_session` and handlers | Owner-scoped, no cross-user projection or unauthorized regeneration |
| Realtime / resume | `events_router.py:websocket_endpoint` | Bind `connection_id` and authenticated generation; reject old-identity resumes |
| Task/create/assign | `multi_agent_router.py` | Preserve public compatibility, product UI uses one logical Agent |
| Events | `se/src/infrastructure/event_bus/bus.py` | Correlate request → stream → task → execution/attempt with no missing terminal signal |

**Message/data contract:** emit stable `request_id`, `session_id`, `task_id`, `execution_id`, `invocation_id` and `connection_id` only when relevant, never fake absent IDs. Error format may be route-specific; use existing typed envelopes where present, not fabricated HTTP statuses.

## 4. Target behavior and integration sequence (not yet implemented)

~~~mermaid
sequenceDiagram
  participant U as Client UI
  participant G as Gateway
  participant A as Auth
  participant S as SessionRuntime
  participant W as Workflow
  participant R as AgentRuntime
  U->>G: chat or Task request
  G->>A: resolve and authenticate principal
  A-->>G: trusted Identity or reject
  G->>S: load owned session
  S->>W: context-ready event
  W->>R: AGENT mode: approved default
  R-->>W: tool/results/progress or typed failure
  W-->>G: correlated terminal response/event
  G-->>U: HTTP completion or SSE final event
~~~

**TARGET-01:** choose the server-approved AgentDefinition for product chat; caller `agent_id`/metadata selectors are compatibility hints and must not create a second loop. **TARGET-02:** checked owner at session/task admission and each owner-resource handoff. **TARGET-03:** terminal error for rejected owner in both HTTP and SSE; do not wait until unrelated timeout. **TARGET-04:** realtime resume does not change owner or bypass AE WAITING/replay logic. **TARGET-05:** DIRECT read-only tool rounds remain as-is compatibility only until separately approved tool-free narrowing.

## 5. Failure, security, compatibility and rollback

- Cross-owner session/task: deny before transcript/context/model, emit a bounded nonleaking terminal result. Verify whether current 403/404/stream failure is actually produced rather than inferring from documents.
- Missing server Agent default / incompatible selector: typed fail-closed AGENT error, **no fallback to DIRECT** or client loop.
- Disconnect after remote tool handoff: preserve AE invocation lineage; resume via existing waiting tickets. No speculative second tool dispatch.
- Credential expiry/switch: reject new handshake and fence old generation; logout refresh-token revoke alone does not imply immediate cancellation of access JWT.
- Failure to persist transcript: report correlation and persistence error; never claim successful durable Session state without storage acknowledgement.
- Rollback is route/adapter-level, preserving current public Multi-Agent consumers until caller inventory and compatibility proof; do not delete APIs or data tables in this design stage.

## 6. Verification matrix — to implement only after approval

| ID | Test and pass criterion |
| --- | --- |
| GW-01 | Auth enabled/guest/disabled matrix, recognized-invalid credentials and malformed-header **as-is vs target** cases |
| GW-02 | User A requests B's session, messages, regeneration and task: terminal deny, **zero** context/model/tool |
| GW-03 | AGENT valid, missing, unknown, unauthorized, alias/mismatched selectors in streaming/nonstreaming routes; no Direct fallback |
| GW-04 | SSE denial injected after stream opens: bounded terminal event exactly once; no silent hang/leak; assert stream correlation |
| GW-05 | WS stale connection/owner switch/resume rejects old generation and does not dispatch an action |
| GW-06 | Connection drop at remote invocation outcome UNKNOWN returns durable WAITING without unsafe duplicate effect |
| GW-07 | Existing public multi-Agent Task/Branch endpoints retain independently authorized compatibility behavior |

Run in minimal FastAPI/ephemeral Auth+Session DB first; composed `create_app` E2E later in isolated lane. Existing tests are baseline, not AOS-2 target certification.

## 7. Handoff, dependencies and release gates

- **Depends on:** owner-approved ADR-001 default selection, ADR-002 Auth/Core seam, AE-Task lifecycle, ClientRealtime affinity, CR-02 authorized tool fence.
- **Proof required:** owner/session/message negative tests, SSE end-to-end correlation, existing public API inventory, rollback switch, exact-head integration.
- **Blocked:** any unverified terminal-HTTP/SSE behavior and unresolved server-owned default are recorded as blockers, not green. No production cutover until AE-R14 independently clears HOLD.

## 8. Source / governing documents

- Source: `se/src/transport/gateway/api/v1/chat_router.py`; `session_router.py`; `events_router.py`; `multi_agent_router.py`; `se/src/runtimes/session/runtime.py`; `se/src/runtimes/workflow/runtime.py`.
- Existing owner reference: [APR runtime contract](../AGENT_PLATFORM_RUNTIME_CONTRACT.md); [AOS-2 pre-freeze review](../AOS_2_PRE_FREEZE_REVIEW_20261029.md).

**Non-claim:** these diagrams, acceptance oracles and API candidates do not demonstrate runtime implementation, owner approval, successful E2E, Git merge or production release.
