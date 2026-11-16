# SYS-06 — Context Discovery, Session History & Memory Authority (AOS-2 integration design)

| Field | Value |
| --- | --- |
| Artifact | AOS2-SYS-06-001 |
| Version / date | 0.1 / 2026-10-29 |
| Status | **PROPOSED / NOT FROZEN** — no implementation or release permission |
| Evidence | Source and owner-document inspection on local `main@858004fae17732f3b388383c28146c12b36ecdb9`; E2E not rerun |
| Owner | CTX Issue #15 / Session, Memory promotion and source authority owners |
| Parent | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) · [Cross-system gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) · [ADR-001](../AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md) · [ADR-002](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md) |

## 1. AS-IS source evidence

- `se/src/context/manager.py:ContextEngine.load_context` loads owner-scoped session context and includes a persisted owner-wide session search path. `se/src/runtimes/context/runtime.py:ContextRuntime` consumes context build events.
- `se/src/context/{access,discovery,discovery_collection,search,source_adapters,source_identity}.py` define source identity, discovery and authorization projections.
- `se/src/context/memory.py` defines `MemoryRecord` identity/integrity and repository contracts; `memory_promotion.py` implements trusted promotion primitives/reservations/admission APIs. Existence of source and tests **does not prove** all proposed scopes are production-enabled.
- `se/src/runtimes/session/runtime.py` owns Session message persistence and emits context-loading flows.
- `docs/context_future/CTX_USER_AGENT_MEMORY_SCOPE_ROADMAP.md` explicitly reserves future user-wide personalization and Agent-private Memory scopes as `RESERVED / NOT OPEN`; AOS-2 must **not** advertise their release.

## 2. Boundary / data and decision ownership

| Object | Canonical authority | Boundary |
| --- | --- | --- |
| Session transcript/message | Session/AE transcript owner | CTX references, never duplicates canonical writer |
| Source digest/ref | CTX source identity/access | Always bind to server-validated owner/source version |
| Owner-wide search | CTX/Session query authority | No cross-user/organization search leakage |
| `MemoryRecord` | CTX Memory owner | Immutable ID/content integrity and explicit admission |
| Memory promotion intent/reservation | CTX owner | Tool/model text alone does not mint memory authority |
| Agent-private Memory | **CTX Issue #15 / CTX-F5** (boundary CTX-F5-3L); **AIC-0-P1** is the durable AgentInstance identity prerequisite | **NOT RELEASED**; no production AGENT_PRIVATE read, model visibility, migration or implicit Agent identity |
| Asset/text provenance | CAS and Tool-response source authority | Preserve source/version; no silent raw provider handle as Memory |

An ordinary `agent_id` or AE `owner_instance_id` is not a stable per-user AgentInstance memory scope.

## 3. Interfaces and integration sequence

**Existing:** `ContextEngine.load_context(session_id, identity)` and ContextRuntime build/dispatch, authorization/source lookup, owner-wide session discovery, optional promotion primitives. Data may include session text, attachments, authorized media references and tool-response payloads where source authority permits.

**Proposed AOS-2 context envelope:** server-derived `owner_user_id`, canonical `session_id`, source ID/version/hash, access decision, content-size/model token budget, provenance, selected scopes and omission reason. This is an **interface concept**; do not change CTX schema via this dossier.

**Contract with Agent:** Agent requests *authorized* context and receives a bounded projection; generated answer/tool results cannot directly write user profile facts or Agent-private Memory. Promotion is a distinct owner-approved transaction with purpose, proof and replay handling.

## 4. TARGET contract (proposed only)

~~~mermaid
sequenceDiagram
  participant AR as AgentRuntime
  participant CT as CTX Context Engine
  participant SS as Session Store
  participant CAS as Asset Source Authority
  participant M as Memory Admission
  AR->>CT: owner+session+requested scope
  CT->>SS: load owned transcript/source refs
  CT->>CAS: validate asset provenance and access
  CAS-->>CT: authorized references
  CT-->>AR: bounded context with source provenance
  Note over AR,M: Model text cannot mint promotion reservation
  AR-->>M: proposed memory evidence only via owner-approved handoff
~~~

Design requirements:
1. **Read/write separation:** context retrieval has no side effect on canonical Session/Memory; promotion uses explicit CTX authority and atomic/replay semantics only when that track is released.
2. **Source lineage:** stable source ID, owner, content digest/version, type, access status and revocation state; ensure historical evidence does not grant current access.
3. **Context budgets:** bound tokens/length and source count using existing context/UBQ or Provider policies, not unlimited cross-session concatenation.
4. **Privacy:** no AGENT_PRIVATE claims until separately released; same definition across users creates **no shared user Memory**.
5. **Deletion/revocation:** future retrieval checks source access/revisions; already committed transcript and Memory lifecycle follow their canonical owners, not AOS-2 local cache.

## 5. Security, failures, rollback and compatibility

- Foreign session/memory/source: reject without revealing content or existence (route-dependent nonleaking code), no provider/model projection.
- Deleted/expired asset or stale source hash: omit/deny according to CTX source state, never hydrate from an unauthorized external provider cache.
- Unverified promotion proof or changed source version: no MemoryRecord write; preserve prior committed record and idempotent replay.
- Search timeout or unavailable index: fail safely / return scoped partial results only if existing contract allows; never silently search all tenants.
- Rollback: disable optional discovery/promotion adapters; canonical Session, CAS and CTX repositories persist unchanged.

## 6. Verification / negative oracles

| ID | Verification |
| --- | --- |
| CTX-01 | Two owners, one shared agent definition: no cross-owner transcript/search/context |
| CTX-02 | Source ID/version/hash change, deleted or revoked source: future projection denied/updated |
| CTX-03 | Tool-response payload source has valid promotion proof; forged model content denied |
| CTX-04 | Promotion reservation duplicate/replay/transaction rollback preserves immutable MemoryRecord |
| CTX-05 | Bounded context projection with model token limit and provider failure |
| CTX-06 | Cross-session owner-wide search stays owner-scoped after guest claim and session mutation |
| CTX-07 | `AGENT_PRIVATE` and inferred-user-profile feature absent unless owner release separately proven |
| CTX-08 | Context/Session integration does not create a second transcript writer |

Existing `se/tests/architecture/test_ctx_f*` and `se/tests/integration/test_ctx_f*` form a historical proof inventory, not a new green test report.

## 7. Dependencies, open decisions and release gate

- **Dependencies:** owner-scoped Agent/Core admission, Session identity, CAS source refs, CTX Memory/Promotion authority, Provider context budget.
- **Reserved/not open:** per-Agent Memory and user habit inference from `CTX_USER_AGENT_MEMORY_SCOPE_ROADMAP.md`; do not add store or pretend activated.
- **Validation:** source-auth tests, snapshot deletion tests, promotion atomicity and two-owner E2E. Release state follows CTX owner; AOS-2 design cannot transfer it.

## 8. Source and existing-owner contracts

- Code: `se/src/context/manager.py`, `memory.py`, `memory_promotion.py`, `access.py`, `source_identity.py`, `se/src/runtimes/context/runtime.py`, `se/src/runtimes/session/runtime.py`.
- Docs: [CTX owner scope roadmap (CTX-F5 vs CTX-F6)](../../context_future/CTX_USER_AGENT_MEMORY_SCOPE_ROADMAP.md), [CTX-F5-3L Agent-private boundary — NOT RELEASED](../../context_future/CTX_F5_3L_AGENT_PRIVATE_MEMORY_AUTHORITY_BOUNDARY_CONTRACT_7332AF46.md), [AOS-2 Auth/Core](../AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md).

**Delivery status:** design draft only. A positive document review never equals source implementation, verified runtime behavior, operator approval or production release.
