# SYS-04 — Client Runtime, UI Bridge, Auth Session & Remote Capability Host (AOS-2 integration design)

| Field | Value |
| --- | --- |
| Artifact | AOS2-SYS-04-001 |
| Version / date | 0.1 / 2026-10-29 |
| Status | **PROPOSED / NOT FROZEN** — no implementation or release permission |
| Evidence | Source and owner-document inspection on local `main@858004fae17732f3b388383c28146c12b36ecdb9`; E2E not rerun |
| Owner | Client application / UI / realtime / HITL owners |
| Parent | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) · [Cross-system gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) · [ADR-001](../AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md) · [ADR-002](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md) |

## 1. AS-IS source evidence

- `cl/src/ui/bridge.py:UIBridge` and its JavaScript facade expose login, Agent creation/run, model, Skill, Tool, chat and client preferences. UI is a consumer of server APIs, not an authoritative principal.
- `cl/src/core/client_runtime.py:ClientRuntime` holds auth/session lifecycle, a realtime generation, client capability registration and resume-ticket handling. `realtime_client.py:GatewayRealtimeClient` owns WebSocket handshake, registration ACK, heartbeat, result/cancel/reconciliation envelopes.
- `cl/src/core/capability_runtime.py:CapabilityRuntime`, `capability_dispatcher.py`, `client_invocation_ledger.py`, `local_capability_executor.py`, `cl/src/ui/hitl.py` provide physical capability execution/HITL and deduplication.
- `cl/src/core/agent_engine.py:AgentEngine.run_agent_session` remains a **legacy client-side reasoning loop**. `UIBridge.submit_prompt` exposes online and local modes; current source has compatibility affordances that AOS-2 proposes to phase out.
- `cl/src/core/auth_session.py:AuthSessionStore` persists client session state separately from server chat session/task authority.

## 2. Boundary / data and decision ownership

| Concern | Client responsibility | Strict limit |
| --- | --- | --- |
| Presentation and user action | UI state, draft, streaming view, explicit HITL | UI buttons cannot mint an Auth/Tool permission |
| AuthSessionStore | Restore/clear credential/session for client transport | Credentials never become server-side owner IDs just by being cached locally |
| Realtime connection | Current `connection_id`, heartbeat, generation, registration | No reuse of old generation after account switch/logout |
| Local capability host | Execute *server-admitted* and client-authorized tool invocation | No independent model/tool planning in target product path |
| Invocation ledger | Local idempotency/fingerprint/result cache for remote requests | Not a replacement for server AE or Capability store |
| Local AgentEngine | Legacy compatibility **as-is** | No new features; phase retirement requires separate evidence/approval |

Never merge AgentDefinition, active connection and user principal into a synthetic "Agent instance".

## 3. Interfaces and integration sequence

**Current:** UI calls `UIBridge` → `GatewayClient` / `ClientRuntime` → Gateway HTTP/SSE for chat and Task; WS capability envelopes reach `CapabilityRuntime.handle_message`; the local dispatcher completes, rejects or reconciles results. `ClientRuntime` separately handles identity generation and pending resume-ticket state.

**Proposed client request:** `{session_id?, mode: AGENT, content, model_preferences?, attachments?}` is illustrative; actual DTO stays defined by the Gateway schemas, not by this design page. The server must choose the approved Agent and allowed tools; client mode/profile must not grant capability access.

**Remote invocation invariant:** `{execution_id, invocation_id, capability_id, request_fingerprint, connection_id, target}` is validated at the client/server boundary, with exact schemas owned by the realtime/Capability tracks; a completion is correlated to the original admitted attempt.

## 4. TARGET contract (proposed only)

~~~mermaid
sequenceDiagram
  participant UI as UI Bridge
  participant CR as ClientRuntime
  participant GW as Gateway
  participant AR as AgentRuntime
  participant CAP as CapabilityRuntime
  participant HITL as Client HITL/Tool
  UI->>CR: Submit product chat request
  CR->>GW: Authenticated HTTP/SSE
  GW->>AR: Approved server Agent
  AR->>CAP: Canonical tool request
  CAP->>CR: Authenticated WS capability.invoke
  CR->>HITL: Target, fingerprint, approval gate
  HITL-->>CR: Result / deny / cancel
  CR-->>CAP: Realtime correlated response
  CAP-->>AR: Durable result
  AR-->>UI: Progress/final output through GW
~~~

Target invariants:
1. **One product reasoning authority** on server; no `AgentEngine.run_agent_session` in the normal product Chat/Task route after cutover.
2. Keep all unique client functions: local Tools/MCP/UIA/HITL, identity lifecycle, file selection/upload, reconnect/reconciliation, user drafts.
3. UI shows waiting, denied, uncertain, cancellation and terminal failure distinct from completed; do not fabricate successful Tool outcomes.
4. Model selection and Skill activation are user preferences, never evidence of capability authorization. Agent profile does not create new server Agent instance.
5. Stable `client_id` versus transient `connection_id` versus `session_id` remain separate. Revocation `R` may precede client physical execution for already admitted attempt `L < R`: cancellation is best effort, not guaranteed.

## 5. Security, failures, rollback and compatibility

- Logout/user switch: invalidate old realtime generation, clear or segregate client resume tickets and local invocation UI state; reject stale responses.
- Disconnect mid-tool: do **not** blindly resubmit an unknown external effect, preserve terminal/unknown ledger entries and wait for server reconciliation.
- HITL rejects/timeout or local window/OS target unavailable: report typed failure, never auto-approve or silently skip.
- Duplicate envelope same invocation: deduplicate by canonical fingerprint; mismatch/changed capability ID or cross-user generation denies.
- Local/offline compatibility may continue only until consumer inventory plus parity tests; preventing double agent loops matters more than deleting code early.
- Rollback: restore UI request routing while preserving server Task/Tool state; avoid dual-executing live invocations during cutover.

## 6. Verification / negative oracles

| ID | Pass criterion |
| --- | --- |
| CL-01 | Product UI Chat and Task never call local AgentEngine for autonomous planning after approved cutover |
| CL-02 | Existing legacy `LOCAL_OFFLINE` use cases inventoried, compatibility tests and rollback toggle documented before removal |
| CL-03 | Auth restore/refresh/logout/account switch: no stale identity or old connection generation |
| CL-04 | Server-driven Tool with required HITL: accept/reject/timeout/cancel each produces one correct response |
| CL-05 | Duplicate/reordered `capability.invoke` and same/different fingerprint; zero duplicate physical effect |
| CL-06 | Disconnected client, late result, uncertain outcome, reconnect and resume tickets respect server state |
| CL-07 | UI streaming error/WAITING/retry visibility; no cross-user conversation/task events |
| CL-08 | Local file/asset attachment and Skills use cases preserved without granting new permissions |

Baseline tests include `cl/tests/test_ui_app_bridge.py`, `test_client_auth_session.py`, `test_realtime_dispatcher_contract.py`, `test_r6_d_client_invocation_ledger.py`, `test_r7_h_pending_resume_ticket.py` and `test_cl_ui_1a_hitl_correlation.py`; these were **not run** for this dossier.

## 7. Dependencies, open decisions and release gate

- **Design gate:** client owners approve product route, compatibility inventory, UI terminal/WAITING representation and explicit deprecation policy.
- **Runtime gate:** isolated client WS Test Host with actual HITL and identity rotation, no unauthorized OS side effects; test with server AE/Capability after their own gates.
- **Rollback gate:** reversible routing with zero overlapping live tool dispatches. Do not remove `AgentEngine`, `LOCAL_OFFLINE` or Task APIs solely on this proposal.

## 8. Source and existing-owner contracts

- Source: `cl/src/ui/bridge.py`; `cl/src/core/client_runtime.py`; `realtime_client.py`; `capability_runtime.py`; `client_invocation_ledger.py`; `auth_session.py`; `agent_engine.py`.
- Existing owners: [APR runtime contract](../AGENT_PLATFORM_RUNTIME_CONTRACT.md), [ADR-001 legacy migration](../AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md).

**Delivery status:** design draft only. A positive document review never equals source implementation, verified runtime behavior, operator approval or production release.
