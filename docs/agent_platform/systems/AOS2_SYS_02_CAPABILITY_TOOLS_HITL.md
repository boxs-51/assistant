# SYS-02 — Capability Selection, Tool Dispatch, Client Execution & HITL (AOS-2 integration design)

| Field | Value |
| --- | --- |
| Artifact | AOS2-SYS-02-001 |
| Version / date | 0.1 / 2026-10-29 |
| Status | **PROPOSED / NOT FROZEN** — documentation only, no implementation/release authority |
| Baseline | Source inspected on local `main@858004fae17732f3b388383c28146c12b36ecdb9`; reverify exact HEAD before owner review |
| Owner | Capability/Tools/DCS and realtime Client Capability owners; AE for replay; Auth for grants |
| Relationship | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md), [Cross-System Tests](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md); [ADR-001](../AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md), [ADR-002](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md) |

## 1. As-is evidence and limits

- `se/src/runtimes/capability/runtime.py:CapabilityRuntime.execute_capability` resolves drivers and checks `AuthorizationService.is_allowed(identity, driver)`; the current `identity` may be an old snapshot. It manages CapabilityInvocation state, physical dispatch/reconciliation and an existing remote outcome model.
- `se/src/runtimes/agent/adapters/policy.py:RegistryAgentToolPolicy` checks visibility and policy against the supplied Identity; **not** a transactional current-grant reader.
- `se/src/runtimes/agent/adapters/tool.py:CapabilityToolExecutionAdapter` checks validation, budget and policy, and passes canonical `execution_id`/`invocation_id` to CapabilityRuntime.
- `se/src/runtimes/capability/policy.py` has `CapabilityRequestContext`, target-aware policy and connection availability. `remote_client_driver.py` emits `capability.invoke` via realtime.
- Client `cl/src/core/capability_runtime.py`, `capability_dispatcher.py`, `client_invocation_ledger.py` and `cl/src/ui/hitl.py` retain physical tool and approval responsibilities. These are not alternate Agent Loop controllers.

## 2. Responsibilities and trust/data ownership

| Object | Owner | Constraint |
| --- | --- | --- |
| CapabilityDefinition and implementation/catalog | Capability / Skill-publication owners | Logical `capability_id` never overwritten by provider alias |
| Tool visibility / target resolution | Capability / DCS policies | Visibility is not runtime authorization |
| Persisted invocation and outcome | Capability + AE-owned correlations | One attempt cannot be replayed as a second non-idempotent effect |
| User/owner grants and revocation | Auth / Capability-authorized store | Current revocation order must be honored; no snapshot grant escalation |
| Client remote invocation ledger | ClientRuntime | Match owner/connection generation, canonical fingerprint/id |
| HITL decision | Existing client UI / Capability contract | No auto-approval from model, hidden UI, or stale decision |

**Physical effect begins only after trusted server admission and any required human approval.** A user budget reserve or Agent ToolPolicy ALLOW is not sufficient permission.

## 3. Interfaces and lifecycle

| Interface | As-is | Proposed contract |
| --- | --- | --- |
| Agent → Capability | `CapabilityToolExecutionAdapter.execute` | One canonical invocation ID; no raw arbitrary tool bypass |
| Capability runtime | `execute_capability`, `continue_invocation` | Typed result/failure and canonical target / attempt authority |
| Remote transport | `RemoteClientDriver.execute` | Signed-in/owner-scoped `capability.invoke`; same connection generation |
| Client host | `CapabilityRuntime.handle_message` | Local execution exactly once per admitted invocation; durable result or retry-safe reconciliation |
| Tool name lowering | Provider tool alias contract | Request-scoped mapping only; never changes capability owner/ID |
| CR-02 fence | **Not implemented** | See ADR-002 §3.5.1: serial durable admission `L` vs grant/key revocation `R` |

A Tool result can be `SUCCESS`, typed pre-dispatch `DENIED/FAILED`, or existing durable `WAITING/UNKNOWN` for uncertain remote outcome; do not collapse all to successful completion.

## 4. Target behavior and integration sequence (not yet implemented)

~~~mermaid
sequenceDiagram
  participant Agent as AgentRuntime
  participant Policy as Capability Policy
  participant Auth as Grant Authority
  participant Store as Invocation Ledger
  participant Client as Client Tool Host
  Agent->>Policy: resolve canonical capability and target
  Policy->>Auth: fresh entitlements
  Auth->>Store: serialized single-use dispatch admission L
  Note over Auth,Store: Revocation R before L means deny
  Store-->>Policy: admitted attempt or denied
  Policy->>Client: capability.invoke only if admitted
  Client-->>Store: result or uncertain outcome
  Store-->>Agent: durable correlated result
~~~

The diagram is **TARGET**, not current source behavior. Admission `L` must be atomically ordered against all relevant owner/grant/key revocations `R` across workers. If `L < R`, the *already admitted attempt* may finish after revoke; a newly retried/fallback attempt requires a new `L`. A read-only replay of a durably terminal matching invocation is not a new dispatch. A true promise of no physical effect after revocation would need a separate device-side handshake, **out of scope**.

## 5. Failure, security, compatibility and rollback

- Invalid capability ID/arguments, no registered implementation, target mismatch or wrong generation: typed pre-dispatch failure with **zero remote invocation envelopes**.
- Deny / missing current grants: no physical effect; fail closed even when UI still shows an old tool.
- Store/race: lost ordering proof, stale grant revision, conflicting ID/fingerprint, two competing workers: no new effect; preserve canonical denial / existing WAITING and idempotency semantics.
- Client disconnect after possible physical execution: do not auto-retry non-idempotent tool. Reconcile remote outcome through existing AE/Capability tickets.
- HITL cancellation or denial: no bypass; explicit user consent applies to the specific invocation context.
- Rollback: adapter-level strategy / feature-gated admission, not migration that forgets committed invocation history; never dual-run old and new tool dispatch pipelines.

## 6. Verification matrix — to implement only after approval

| ID | Requirement |
| --- | --- |
| CAP-01 | Visibility != authorization: forged tool metadata/model call cannot make hidden/unauthorized capability executable |
| CAP-02 | Semantic target, owner, physical connection generation and client affinity, including stale/foreign connection |
| CAP-03 | Approval required: HITL reject/timeout/cancel prevents effect; approved invocation executes once |
| CAP-04 | Deterministic `R < L` deny and `L < R` already-in-flight semantics; force interleaving across two workers |
| CAP-05 | Queue delay and every new retry/fallback/target change demand fresh `L`; previous receipt cannot authorize new attempt |
| CAP-06 | Drop connection after effect; outcome UNKNOWN leads WAITING; duplicate invocation fingerprint resolves without duplicate physical call |
| CAP-07 | Client replay, old generation and mismatching invocation ID: reject; successful read-only terminal replay allowed |
| CAP-08 | No bypass by direct capability/tool API, MCP alias, Skill publication or dynamic registry update |
| CAP-09 | SQL backend parity and durable restart for the admission order, **not assumed by existing repository tests** |

## 7. Handoff, dependencies and release gates

- **HOLD:** Auth/Capability/AE owners must agree on a *real* atomic ordering domain and how it relates to current CapabilityInvocation transition/storage and grant mutation. ADR-002 `PASS_DESIGN` is not implementation proof.
- **Dependencies:** [Capability sandbox contract](../../capability_runtime/AGENT_ONLY_CAPABILITY_SANDBOX_CAS_CONTRACT_REFREEZE.md), [UBQ quota](../../user_budget_quota/USER_RESOURCE_BUDGET_TIMEOUT_REFREEZE.md), client ledger/HITL, AE-R14.
- **Evidence:** no release until tests with true multiworker/revocation and remote disconnect succeed. Avoid new engine, Auth token parser, global permission mutex or hidden host operations.

## 8. Source / governing documents

- Source: `se/src/runtimes/capability/runtime.py`, `policy.py`, `registry.py`, `drivers/remote_client_driver.py`, `se/src/runtimes/agent/adapters/tool.py`, `adapters/policy.py`, `cl/src/core/capability_runtime.py`, `cl/src/core/client_invocation_ledger.py`.
- Contract: [ADR-002 §3.5.1](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md); [CR-02 Codex PASS_DESIGN](../AOS_2_CODEX_REVIEW_CR02_ADMISSION_FENCE_20261029.md).

**Non-claim:** these diagrams, acceptance oracles and API candidates do not demonstrate runtime implementation, owner approval, successful E2E, Git merge or production release.
