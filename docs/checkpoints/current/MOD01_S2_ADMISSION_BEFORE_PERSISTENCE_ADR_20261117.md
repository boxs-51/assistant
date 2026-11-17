# MOD-01 S2 — Ordered Chat Admission Before Session Persistence

**Artifact:** MOD01-S2-ADMISSION-ADR-20261117 / v1.0
**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Source HEAD:** 121b0355580a1ad4c5d8a368f4b2b43765f8a82e
**Branch:** feature/mod01-s2-server-default-red-first
**Disposition:** ARCHITECTURE_PROPOSED / IMPLEMENTATION_HOLD / ENFORCED_OFF
**Authority:** Design-only. No production source, release, merge, deployment, DB or configuration change is approved. Preserve both pre-existing R14 dirty documents.

References: MOD00_AGENT_CAPABILITY_PERSISTENCE_ARCHITECTURE_20261117.md; MOD01_S2_DEFAULT_AGENT_ALIAS_POLICY_20261117.md; MOD01_S2_INDEPENDENT_AUTH_GATEWAY_AUDIT_20261117.md.

## 1. Goal and exact invariant

For ENFORCED product AGENT Chat, any rejection due to invalid selector, missing owner, unavailable/unauthorized canonical Agent or unsupported server policy MUST occur before a Session, Message or asset reference is written. No Context build, inference, Tool dispatch, or silent DIRECT downgrade follows a denied admission.

Do not confuse an initial admission denial (zero business mutations) with a revocation or provider failure AFTER a successful Session commit; later failures may preserve the already accepted user message. Event queue bookkeeping and sanitized security telemetry are not business mutations. Capability CR-02 durable revoke/commit linearization remains HOLD.

Out of scope: public Multi-Agent APIs, client LOCAL_OFFLINE, DIRECT tool semantics, Auth token parser, TaskBudget, Agent checkpoint/resume, frontend policy discovery, SQL migration, production ENFORCED enablement.

## 2. Source-verified AS-IS and root cause

- Auth middleware writes trusted connection.state.identity; Gateway chat_router uses this Identity and validated GatewayChatRequest, then publishes transport.event.request_received.
- EventBus._dispatch_event_task dispatches handlers concurrently. Adding a sibling subscriber does not enforce sequential admission and persistence.
- SessionRuntime currently subscribes to transport.event.request_received. Its _on_request_received calls CanonicalMessageService.persist_request_messages, which creates Session, Message and asset references under one SQL UoW and commits.
- Only after commit does SessionRuntime publish session.event.loaded. ContextRuntime loads owner-scoped context and publishes context.event.built; WorkflowRuntime._execute_agent then calls AgentResolver.select_product, LocalSupportLoader.verify_product_agent and AuthorizationService.is_allowed.
- SessionRuntime catches MessageAccessDeniedError and silently returns; Gateway nonstream Future or SSE subscriber may wait until timeout.
- Independent audit at 3443e257: three RED oracles for unsupported policy version, persistence-before-admission and missing terminal owner denial. One fake-UoW positive repro confirmed a commit for an unapproved selector. Current 105-test regression PASS is not proof of these cases.

## 3. Selected architecture: ordered single-ingress admission

1. Keep Gateway as authenticated transport/DTO and connection-affinity owner. It publishes the existing request_received event once, carrying trusted server Identity, session and turn correlation.
2. WorkflowRuntime becomes the SOLE Chat subscriber for transport.event.request_received and handles admission BEFORE persistence. SessionRuntime unsubscribes from this event.
3. Workflow reuses the EXISTING AgentResolver.select_product, canonical loader SHA/provenance verifier, capability catalog, current AuthorizationService and AgentRuntime availability. No second selector, registry, Agent loop or permission engine.
4. On ENFORCED rejection, Workflow emits one typed provider.failed with matching session_id and turn_id and stops; it emits no Session command. DIRECT/LEGACY passthrough retains its route semantics.
5. Only when admitted, Workflow publishes an INTERNAL chat.command.persist_admitted event. SessionRuntime subscribes to this command, verifies trusted admission binding and current permission as needed through the SAME shared admission owner (no independent business policy), then calls the existing CanonicalMessageService to commit.
6. CanonicalMessageService remains SQL owner for existing Session ownership checks and the atomic Session/Message/asset write. Foreign-owner denial rolls back and emits one correlated sanitized terminal failure. Successful commit emits session.event.loaded.
7. ContextRuntime runs unchanged. WorkflowRuntime receives context.event.built, uses the same admitted canonical selection/policy generation, rechecks current authorization/provenance before AgentRuntime dispatch, and NEVER silently switches to DIRECT under ENFORCED.

Flow: Auth -> Gateway -> Workflow admission -> {DENY: provider.failed OR ACCEPT: internal persist command} -> Session UoW -> Context -> Workflow execution current-grant check -> AgentRuntime.

~~~mermaid
flowchart TD
  A["Auth + Gateway request"] --> B["Workflow ingress admission"]
  B --> C{"ENFORCED AGENT?"}
  C -->|yes| D["Check selector, owner, policy, manifest, catalog"]
  C -->|DIRECT / LEGACY| E["Preserve compatibility"]
  D --> F{"Allowed?"}
  F -->|no| X["Correlated terminal provider.failed; no DB write"]
  F -->|yes| G["Internal chat.command.persist_admitted"]
  E --> G
  G --> H["Session validates binding, checks ownership in UoW"]
  H --> I{"Owner/write checks"}
  I -->|deny| Y["Rollback + sanitized terminal failure"]
  I -->|allow| J["Commit Session, Message, asset refs"]
  J --> K["Session loaded -> Context -> Workflow"]
  K --> L["Recheck current grants; approved Agent only"]
  L --> M["AgentRuntime"]
~~~

Important: do NOT subscribe Session and Workflow to the same original ingress event; EventBus does not offer a barrier between siblings.

### Trust and binding

An admitted marker from request JSON, metadata, an arbitrary internal event or client-specified policy revision NEVER confers authority. Conceptual immutable server-only decision contains execution mode, effective canonical Agent ID, selector source, trusted identity owner, session_id, turn_id, request digest, approved policy version/revision and source provenance. Bind it to the exact request; discard on missing/mismatched/stale generation. If the event/DLQ serialization cannot securely preserve the decision, use a small internal bounded admission port instead of a serializable or reusable bearer token. A defensive Session revalidation calls the same authoritative code, never clones selector rules.

The source S2-FIX-01 unknown-policy-version gate is a prerequisite. Version v1 allows only agent-coordinator, empty aliases and pinned manifest/instruction. No arbitrary version string can select a specialist.

## 4. Module owner matrix

| Owner | Write/read contract | Current source to reuse |
|---|---|---|
| Gateway/Auth | Validate DTO/identity/affinity; correlate HTTP/SSE terminal response. No Agent permission logic fork. | authentication/middleware.py, chat_router.py |
| Workflow/Agent | Sole route/admission decision; server policy snapshot and recheck; single AgentRuntime | runtimes/workflow/runtime.py, runtimes/agent/resolver.py |
| Capability | Manifest/instruction pin, catalog/implementation/current permission | local_support_loader.py, AuthorizationService.is_allowed |
| Session | Consume only admitted command; validate binding; preserve SQL Session owner guard; emit loaded/failure | runtimes/session/runtime.py |
| SQL and assets | Atomic Session/Message/asset-reference mutation, rollback | application/messages/service.py, repositories/chat_data/sessions.py |
| Context | Read persisted owner-scoped history, no admission authority | runtimes/context/runtime.py, context/manager.py |

## 5. Transaction and concurrency guarantees

- Initial ENFORCED denial -> 0 calls to persistence, 0 Session/Message/asset writes, 0 Context loads and 0 Agent/Tool executions. Publishing typed terminal event is allowed.
- Session ownership MUST be checked in the same UoW that writes messages. Prechecking in Gateway or Workflow alone is insufficient for concurrent guest claims, deletes and foreign owners.
- Revalidate policy revision/request fingerprint/owner binding immediately before writing. If revision or binding has changed, fail closed. Never trust request-supplied Identity fields or admitted booleans.
- Recheck permission and implementation before model/Tool dispatch. A revoked grant after commit blocks execution; existing legitimately committed user input may remain. Never claim zero writes for a post-commit revocation.
- EventBus asynchronous event_id and process-local cache are not durable exactly-once proofs. Test duplicate request delivery/turn_id, session sequence and outbox behavior before claiming replay safety; avoid adding another persistent store in this slice.
- Per-request SHA-256 and registry reads may add latency; measure CPU/file I/O and p95/p99 before optimizing. LocalSupportLoader locking does not by itself protect against external file swap between verification and load.
- Network vs internal terminal: nonstream raises structured HTTP failure; SSE yields one error frame and one DONE if stream already open. Optionally run the SAME admission function before constructing StreamingResponse to return HTTP 4xx early; that optimization is not the authoritative persistence fence.
- Foreign Session error proposal: SESSION_NOT_ACCESSIBLE, HTTP 404, retryable false, generic outward text, no echoed session ID, owner name or raw SQL exception. Legacy silent-denial change is a compatibility gate; ENFORCED must terminate deterministically.
- Keep Gateway malformed-selector 422 vs AgentResolver 400 contract mismatch open for an explicit client/version decision (IA-04).

## 6. Alternatives and rationale

| Option | Main issue | Decision |
|---|---|---|
| Gateway-only admission | internal events bypass it; policy can change before Session | NOT SUFFICIENT |
| Separate admission subscriber alongside Session | EventBus handlers execute concurrently | REJECT |
| Reimplement Agent authorization in Session | duplicates business owner and policy | REJECT |
| Workflow sole ingress -> admitted Session command -> existing SQL owner | ordering is explicit; no extra Agent engine | SELECTED / PROPOSED |
| Rewrite Chat/Session/Context into one monolith | breaks MOD-00 responsibility boundaries | REJECT |

## 7. RED-first plan and acceptance gates

**Precondition S2-FIX-01:** reject any unknown ENFORCED policy version before bootstrap, keep v1 coordinator-only. Exact RED IA-01 must become GREEN.

**S2-FIX-02A:** RED tests for event subscription order and zero Session Message asset service calls on malformed/unknown/conflicting selector, key-only owner, denied catalog, missing runtime, wrong SHA, forged admission marker and missing trusted envelope. Also test DIRECT/LEGACY paths unchanged.

**S2-FIX-02B:** change only Workflow + Session event wiring and shared admission method. One original ingress subscriber, one admitted persist command; successful admitted canonical Agent produces exactly one message commit, one session.loaded, one Context build and one AgentRuntime execution. No new Agent registry or DB migration.

**S2-FIX-03:** fail-closed foreign-owner branch with sanitized correlated provider.failed; no data leak, no silent response timeout. Test HTTP nonstream/SSE one terminal, one DONE, cancellation/unsubscribe, disconnected client and double-event race. Legacy compatibility tests are explicit gates.

**S2-FIX-02C:** revalidation/TOCTOU and concurrency: guest claim vs Session write, policy revision/change, grant revoke before/after commit, source swap, duplicated event ID/turn, restart/replay, throughput and file SHA overhead. Post-admission and CR-02 semantics explicitly differentiated.

**Exit evidence:** RED->GREEN scoped unit tests, source-owner audit, real in-process EventBus + Session/Context integration, isolated ASGI HTTP/SSE with trusted Identity, SQLite transaction rollback, PostgreSQL foreign-owner/concurrent acceptance and exact-commit regression. UI, multiworker, AOS-2 approvals and production ENFORCED remain HOLD; do not revive R14 recovery as an incidental scope expansion.

## 8. Risk, rollback and handoff

Changes when separately authorized: runtimes/workflow/runtime.py, runtimes/session/runtime.py and focused tests; optional Gateway early preflight and small in-memory admission contract; S2-FIX-01 config schema prerequisite. Initially leave CanonicalMessageService and SQL unchanged. Risks: new event sequencing, broker retries/duplicate writes, stream terminal parity, consumed internal decision provenance, latency from repeated SHA, legacy compatibility and in-flight policy drift.

Rollback: maintain LEGACY default, preserve existing Task/Agent state, drain or explicitly settle in-flight events, revert only internal new admission wiring under controlled release. Never auto-replay Agent Tool effects or fall back from a denied ENFORCED request to DIRECT.

**Owner decision needed:** approve ordered single-subscriber admission pattern, generic foreign-session status and exact scope of S2-FIX-02 implementation. This ADR alone is not implementation approval.
