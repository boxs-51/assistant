# AOS-2 — System Architecture Atlas & Integration Contract (PROPOSED)

| Field | Value |
| --- | --- |
| Artifact ID | AOS2-ATLAS-001 |
| Version/date | 0.1 / 2026-10-29 |
| Status | **PROPOSED / NOT FROZEN / no implementation or release authority** |
| Scope | Architecture documentation for existing adjacent subsystems and AOS-2 integration boundaries; source observation + target obligations kept separate |
| Baseline | Local `main` / `origin/main` tracked at `858004fae17732f3b388383c28146c12b36ecdb9` when authored; validate again before approving |
| Primary decisions | [AOS-2 ADR-001](AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md) and [ADR-002](AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md), including proposed CR-02 `L/R` admission ordering |
| Governing rule | **No ownership transfer** from Auth, AE, Capability, CTX, CAS, Skill V2, UBQ/TBO, Provider or client track through this atlas |
| Evidence level | Read-only repository/source and owner-document inspection; no integration E2E or owner signatures |
| Documentation home | [Subsystem dossiers](systems/README.md), [repository-wide index](../PROJECT_DOCUMENTATION_INDEX.md) |

**2026-12-03 effectivity overlay:** [ADR-003](AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) and [ADR-004](AOS_2_GOAL_RISK_HITL_V2.md) record the Owner-approved online convergence and Goal/Risk/HITL V2 design extensions. GoalService owns durable session objectives, Context projects them; advisory Scanner reports only, HITL owns consent, CapabilityRuntime retains authority. Historic Atlas remains proposed, not frozen; no runtime ownership transfer or release implied.

## 1. Architecture decision and scope

AOS-2's product objective is **one server-controlled Agent reasoning loop** for conversational and task execution. It is not a proposal to combine all services, use a single global session, introduce a new storage system, or delete existing compatibility APIs. The Auth/Core split is a **logical, independently testable boundary within the server**; the client remains a secure physical tool/UI/HITL host. Capability authorization, AE durable state, Context/Memory, CAS assets, Skill publication, quota and Provider calls remain distinct owners.

The atlas describes **how these existing domains interact** with AOS-2. An existing feature is `AS_IS` only when anchored by checked-out code; a contract may be `TRACK_CONTRACT`, `PROPOSED`, `RESERVED` or `HOLD`, and cannot be promoted to released merely by being cited here. The existing AE-R14 final production exit remains **HOLD / NOT CERTIFIED**. Some old documents refer to withdrawn Policy #85; such statements are historical, not active instructions.

## 2. Conceptual system map (target direction, not a deployed topology)

~~~mermaid
flowchart TB
  UI["Client UI / UIBridge"] --> CC["ClientRuntime / AuthSession"]
  CC --> GW["Gateway: HTTP SSE WS"]
  GW --> AU["Existing AUTH / Identity"]
  AU --> RT["Server AgentRuntime / Coordinator"]
  RT --> CTX["CTX / session context"]
  RT --> PB["Provider runtime / model adapters"]
  RT --> AE["AE execution / checkpoint / recovery"]
  RT --> CAP["Capability dispatch / DCS / policies"]
  CAP --> UBQ["UBQ tool / user quota"]
  CAP --> RC["Realtime transport"]
  RC --> CH["Client Capability Host / HITL"]
  RT --> SK["Skill publication / allowed definitions"]
  CTX --> CAS["CAS-owned asset references"]
  PB --> CAS
  RT --> OBS["Events / traces / metrics"]
  GW --> OBS
  AE --> OBS
~~~

**Trust boundaries:** the model does not choose a principal, tenant, policy grant, target host or server default Agent. A user-provided `agent_id` is a compatibility hint only. Client tool claims/HTTP metadata are untrusted until validated by their owner. No model output can grant Memory visibility, asset ownership, quota credit or tool privileges.

## 3. Domain map and governing documents

| ID | System dossier | Canonical current owner / evidence | Target AOS-2 boundary |
| --- | --- | --- | --- |
| SYS-01 | [Gateway & Session](systems/AOS2_SYS_01_GATEWAY_SESSION.md) | `chat_router.py`, `events_router.py`, Session/Workflow runtime | Admission, correlation, terminal HTTP/SSE/WS behavior |
| SYS-02 | [Capability, Tools & HITL](systems/AOS2_SYS_02_CAPABILITY_TOOLS_HITL.md) | Capability runtime, DCS/policies, client remote invoker | Only tool authority; CR-02 `L/R` fence remains proposal |
| SYS-03 | [Agent Execution & Recovery](systems/AOS2_SYS_03_AGENT_EXECUTION.md) | `AgentRuntime`, `MultiAgentCoordinator`, AE-R* | One brain, many durable owner-scoped executions |
| SYS-04 | [Client Runtime/UI](systems/AOS2_SYS_04_CLIENT_RUNTIME_UI.md) | `ClientRuntime`, `UIBridge`, existing local AgentEngine | Presentation and remote tool host; staged loop retirement |
| SYS-05 | [Providers & Inference](systems/AOS2_SYS_05_PROVIDER_INFERENCE.md) | ProviderRuntime/adapters, PTC, structured output | Typed requests, tools lowering and streaming, not a second loop |
| SYS-06 | [Context & Memory](systems/AOS2_SYS_06_CONTEXT_MEMORY.md) | CTX engine/promotion owner and Session | Owned evidence retrieval; no unreleased Agent-private memory |
| SYS-07 | [Skills & Publication](systems/AOS2_SYS_07_SKILLS_PUBLICATION.md) | Skill V2, Capability publication and manifests | Skills advise/extend the Agent, cannot create another authority |
| SYS-08 | [Assets & Files](systems/AOS2_SYS_08_ASSETS_FILES.md) | CAS/AssetService, /v1/assets and files proxy | Canonical asset ownership, secure references; no shadow store |
| SYS-09 | [Budget & Task Orchestration](systems/AOS2_SYS_09_BUDGET_ORCHESTRATION.md) | UBQ + AE TaskBudget; TBO reserved | Distinct user resource ceiling and task lifecycle accounting |
| SYS-10 | [Observability & Operations](systems/AOS2_SYS_10_OBSERVABILITY_OPERATIONS.md) | EventBus, runtime kernel, health and telemetry | Correlated trace, audit, errors and rollback evidence |
| SYS-11 | [Reserved AIC / Automation](systems/AOS2_SYS_11_AIC_AUTOMATION_RESERVED.md) | AIC/AAT roadmap **RESERVED/NOT OPEN** | Negative-space interface; no new deployed subsystem |

[Cross-system contract, sequence and release verification](AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) is the primary integration-test matrix.

## 4. Identity and IDs — never interchangeable

| Identifier | Authority / purpose | Must not be used as |
| --- | --- | --- |
| `user_id` | Server validated Auth principal for owner-scoped Agent Core | Unverified body field or display name |
| `organization_id` / `api_key_id` | Auth scope, organization and key provenance; can inform **separate** UBQ resolver | Silently derived Agent owner `user_id` |
| `agent_id` | AgentDefinition selector | Durable user-owned AgentInstance |
| `agent_instance_id` | Future AIC identity contract, reserved unless independently released | Existing agent selection, AE lease |
| `owner_instance_id` | AE execution ownership lease | User/Agent instance identity |
| `session_id` | Session/Conversation owner and history | Auth session or physical WS generation |
| `task_id` / `execution_id` | AE task and specific execution lineage | Cross-owner permission |
| `invocation_id` / `attempt_id` | Logical tool invocation and physical dispatch attempt | Permission grant without current admission |
| `client_id` / `connection_id` | Installed host and currently authenticated connection generation | Durable user owner or sole grant |
| `asset_id` / `memory_id` | CAS or CTX managed resource key | File path, general tool permission |

**Known cross-track distinction:** UBQ budget-owner resolution may explicitly map a *standard* API key through a trusted application/organization owner for quota accounting, while AOS-2 **owner-scoped Agent Core admission** rejects key-only `Identity.user_id=None` unless a separately authorized delegation exists. This is not a contradiction: **quota owner is not Agent resource authorization**; the two checks must both pass if the operation uses both.

## 5. Main flows and atomicity

1. Client restores authentication, opens HTTP/WS and sends request. Gateway validates auth state; in disabled-Auth deployments, an anonymous protected request may receive an isolated guest **as-is**, not an automatically user-granted Agent identity.
2. Owner-scoped routing verifies principal and session/task resource ownership. Product Agent path resolves a **server-approved default AgentDefinition**; compatibility selectors do not grant another Agent loop.
3. Context/Asset access fetches only authorized source refs; Skills are capability instructions/metadata, not identity or runtime engines.
4. One server AgentRuntime owns iterative inference and tool choices. Provider runtimes stream normalized outputs and must not independently plan tool invocations.
5. AE persists execution/checkpoints and reserves budgets under canonical owners. Capability resolves a canonical tool and target, validates DCS/policy and dispatches to server or authenticated client host.
6. **Proposed CR-02:** every new physical side-effecting attempt requires current grant validation plus a single-use durable dispatch admission `L`, serialized with revocation `R`; `R < L` denies, `L < R` is already admitted. Current source **does not prove** this mechanism. Remote effects can occur after `R` if the attempt was already admitted.
7. Realtime ClientRuntime correlates execution/invocation/connection generation and HITL; uncertain results enter existing WAITING/reconciliation rather than unsafe replay.
8. Gateway emits bounded terminal HTTP/SSE state; denial must not disappear in a silently completed SessionRuntime handler. The target terminal stream contract needs implementation evidence.

## 6. Cross-boundary failure policy

- **Deny by default** for missing trusted owner, unauthorized data, unavailable current grant authority, unregistered Agent default, incompatible tool target and wrong connection generation.
- **Never claim exact real HTTP statuses for unverified runtime behavior.** Expected target 401/403/404 or typed terminal error is a contract to test on the real gateway.
- **Crash/retry:** AE owns durable checkpoint and replay fences; Capability owns physical attempt/outcome; Client retains a deduplicated invocation ledger. Do not create two independent retry loops.
- **Logout/switch:** invalidate client generation, fence streams, distinguish revoked refresh token from still-valid access JWT. Later privileged dispatch checks current authorized grants.
- **Privacy:** reject cross-user asset, transcript, context, hidden tool or event projection; audit correlation IDs, not tokens or private message bodies.
- **Resource exhaustion:** UBQ handles renewable user ceilings; AE TaskBudget handles bounded task resource lifecycle; TBO/AAT are not implicitly opened.

## 7. Change contract and acceptance gates

| Gate | Evidence / owner | Status at documentation authoring |
| --- | --- | --- |
| D0 Source & document reconciliation | Each SYS spec source anchor, owner doc and exact HEAD | This atlas + SYS drafts; no independent acceptance |
| D1 Auth/Core architecture | ADR-001/002, scoped owner decisions and threat model | **PROPOSED**, prior CR-02 `PASS_DESIGN` only |
| D2 Gateway/Capability/AE contracts | HTTP/SSE, `L/R` atomicity, replay and user ownership | Owner sign-off and implementation **PENDING** |
| D3 System contract tests | [cross-system matrix](AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) isolated units, negative and cross-boundary E2E | **NOT RUN** for this document creation |
| D4 Client compatibility cutover | No double Agent loops, no duplicate side effect, rollback | Not authorized |
| D5 AE production exit | Exact-head AE-R14 evidence and platform gates | **HOLD**, independent of AOS-2 |
| D6 Final freeze and release | Independent review, owner approvals, exact repository revision and CI/host proof | **NOT GRANTED** |

**Implementation discipline:** no new tables, permission engines, Provider API rewrites, Memory promotion, automatic schedulers, client loop removal or permanent AgentInstances are authorized by these documents. Every system dossier is **PROPOSED** and contributes only testable target obligations. Preserve historical files and associated owner contracts at their existing locations.
