# AOS-2 — Single Server-Owned Agent: Target Architecture (PROPOSED)

> **2026-12-03 effectivity overlay:** Owner approved removing independent online DIRECT chat and converging on existing AgentRuntime. See [AOS-2-UAR-ADR-003](AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) for current source reconciliation, proposed migration and acceptance. This historical v0.2 text remains intact; no approval of single-definition/offline removal, freeze, production release or ENFORCED activation is implied.

| Field | Value |
| --- | --- |
| Artifact | AOS-2-ADR-001 |
| Version / date | 0.2 / 2026-10-29 |
| Status | **PROPOSED v0.2 (CR-01..CR-05 text corrections) — follow-up independent review / owner approval PENDING; NOT FROZEN** |
| Owner | AOS-2 / Agent-only convergence (proposed owner alignment; not an authorization claim) |
| Baseline | **checked-out** local `main` = `origin/main` @ `858004fae17732f3b388383c28146c12b36ecdb9` after `git pull --ff-only origin main` (2026-10-29); original design audit used `9729097740817e6194acfad9e247ebe998679f8e` and the six-commit delta was rechecked. Freeze must still verify its final target HEAD |
| Change surface | This document only; no runtime, API, storage, migration, CI, or deployment change |
| Approval / evidence | Owner approval pending; static source audit only, no E2E in this documentation task |
| Companion | [AOS-2-ADR-002: Auth / Agent Core boundary and independent tests](AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md); [pre-freeze findings F-01..F-09](AOS_2_PRE_FREEZE_REVIEW_20261029.md) |

## 1. Decision sought and precise meaning

**Decision proposal:** One canonical **server-owned Agent reasoning/execution authority** implemented by the existing `se/src/runtimes/agent/runtime.py::AgentRuntime`. The client is a presentation, authentication-session, realtime-transport, capability-execution and HITL host, **not** an independent ReAct/LLM-to-tools controller.

"One Agent" means **one logical assistant role/definition and one canonical Agent Loop implementation** used across chat and tasks; it does **not** mean:
- one global conversation shared between users, one singleton execution record, or a one-task-at-a-time bottleneck;
- eliminating authenticated per-user ownership, task concurrency, durable checkpoints, or specialized Skills;
- inventing a persistent per-user `agent_instance_id`. Stable AgentInstance identity is a separate, currently unactivated AIC ownership concern.

**Target default Agent policy (F-01):** the server, not a user-supplied request field, selects one **approved AgentDefinition** for the application's Agent path from a server-owned configuration/registration policy. Existing `agent-coordinator` (`agents/v1/coordinator/manifest.json`) is a **candidate** only; deployment approval and tool grants are separate. Current `AgentResolver` selects explicit `agent_id` and request `metadata.routing.default_agent_id`: these are **observed compatibility selectors, not trusted target defaults**. At cutover, an untrusted selector that differs from the server-approved definition MUST be rejected with a typed non-retryable selection/authorization error unless an explicitly versioned **server-maintained compatibility alias allowlist** maps it to the same approved definition. Mapping MUST NOT elevate capability grants or create a second Agent. All catalog and legacy-registry definitions require identity-scoped eligibility and authorization before execution; unresolved/denied default fails closed, without Direct or client-loop fallback. No new Agent-instance table, global session or token changes are implied.

**Cardinality and API rule (F-02):** the **product-controlled Agent path** has one configured logical Agent role/definition and one `AgentRuntime` loop authority, but maintains any number of independently owner-scoped sessions, tasks, tool invocations and executions. Existing public multi-Agent creation, explicit-selector and task-assignment APIs remain **compatibility surfaces** until a separately approved caller inventory and deprecation gate; they are neither silently removed nor a mandate to create additional autonomous loops. Whether external specialist definitions remain available outside the product default is a **compatibility decision**, not an identity grant. Skills are capabilities of the approved Agent, never a shadow Agent Loop.

**Scope:** AOS-2 convergence design for the `assistant` repository, not a rewrite of AE, Context/Memory, Provider, Skill V2, Capability, User Budget, CAS, AIC, or Auth. No additional server process or new Agent engine is authorized.

## 2. Evidence: as-is implementation, not the target

| Evidence | Current behavior | Relevance |
| --- | --- | --- |
| `cl/src/main.py:19-35` | Constructs `ClientRuntime`, `AgentEngine` and `UIBridge` | Client loop is instantiated |
| `cl/src/ui/bridge.py:622-758` | `ONLINE_AGENT` dispatches via `ClientRuntime.chat`; `LOCAL_OFFLINE` runs `AgentEngine.run_agent_session` | Two client chat paths still exist |
| `cl/src/core/agent_engine.py:53-408` | Own ReAct steps, LLM calls, tool parsing/fallback, parallel local tool execution | Legacy autonomous client loop |
| `cl/src/ui/web/js/components/gatewayPanel.js:118-125` | Current panel sets model/provider/agent flag/agent ID, but not `execution_mode` | LOCAL_OFFLINE is compatible in Python bridge, not a normal current panel selection |
| `se/src/domain/schemas/request.py:33-54` | `agent_enabled` selects AGENT vs DIRECT | HTTP chat compatibility contract |
| `se/src/runtimes/workflow/runtime.py:133-179,272-379`; `se/src/runtimes/agent/resolver.py:48-80` | AGENT selection currently accepts request explicit ID/metadata default; with none, can fall back to Direct | **Current compatibility, not approved target selection authority** |
| `se/src/runtimes/chat/direct.py:35-140` | Direct mode has **its own bounded inference/tool loop** with read-only capability profile | Must narrow/route this to achieve one autonomous loop |
| `cl/src/ui/bridge.py:328-367` | Gateway Panel creates/starts/cancels server Agent tasks | UI background task path |
| `se/src/transport/gateway/api/v1/multi_agent_router.py:209-246,389-436` | Existing Task API | Public compatibility surface |
| `se/src/main.py:1213-1282,1304-1422` | Builds AgentRuntime and binds Coordinator executor to `AgentRuntime.execute` | Both server entry paths converge at AgentRuntime |
| `se/src/runtimes/agent/runtime.py:2517-2559,2639-2668` | Durable inference checkpoint, tool invocation, finalization | Reuse existing AE engine |
| `cl/src/core/client_runtime.py:168-213,743-763` | Identity/session bootstrap, connection/realtime capability registration, waiting-result transport | Keep as client capability host |

Source of truth remains the exact implementation and existing owning contracts. This document does not certify runtime behavior on a newer branch.

## 3. Target runtime boundary

~~~mermaid
flowchart TD
    UI["Client UI: chat, tasks, settings, approval"] --> CL["ClientRuntime: auth session, SSE/WS, resume"]
    CL --> G["Gateway: authenticated entry points"]
    G --> AUTH["AUTH/IDENTITY boundary (ADR-002)"]
    AUTH --> P["Validated Identity + request context"]
    P --> CORE["ONE server AgentRuntime: canonical Agent Loop"]
    CORE <--> PROV["Provider inference/routing"]
    CORE <--> CTX["Context + Memory authority (CTX)"]
    CORE --> DCS["Agent definition / Skill V2 / DCS selection"]
    CORE <--> TASK["AE Task, DurableStore, Budget, checkpoints, recovery"]
    CORE --> CAP["Capability runtime + authorization"]
    CAP --> ST["Server-side capabilities"]
    CAP --> WS["Existing realtime remote invocation"]
    WS --> CLTOOL["Client capability host: Tool/MCP/desktop + HITL"]
    CLTOOL --> WS
    CORE --> OUT["Gateway response, agent events, task status"]
    OUT --> UI
~~~

**No new agent process or alternative agent-controller service.** Gateway is a transport/orchestration adapter, not a second reasoning loop. Auth is a logical bounded context, not a mandatory separate deployable; ADR-002 defines its independent tests.

## 4. Hard architectural invariants

- **SSA-01 — Single loop:** only the server `AgentRuntime` decides whether/which tool to call, performs iterative LLM reasoning, and decides Agent completion. All app-Agent entry points converge here.
- **SSA-02 — One logical default (F-01/F-02):** server policy resolves exactly one approved default AgentDefinition for product Chat/Task. Client-provided `agent_id` and `metadata.routing.default_agent_id` are untrusted compatibility selectors: require exact match or an explicit server-owned alias-to-same-definition mapping; otherwise reject. Both catalog and legacy registry paths MUST authorize the authenticated owner. Agent Profile/Skill selection grants no new Agent identity or authority.
- **SSA-03 — Explicit non-Agent inference (F-02):** product Chat/Task requiring Tool use routes to `AgentRuntime`. A deliberately retained DIRECT API is non-Agent **tool-free one-shot inference** at target; its current read-only tool rounds must be inventoried and gated before narrowing, without breaking compatibility callers prematurely. A Direct completion must never be silently substituted for a failed AGENT request.
- **SSA-04 — Client is not a brain:** local Tools/MCP/UIA/desktop/approval stay on the client as capabilities, but their *selection* and conversation iteration are server-owned.
- **SSA-05 — Identity and tenancy (CR-01):** user/organization authority is derived by server Auth, never from model/client metadata. **Owner-scoped Agent Core requires a nonempty server-verified `Identity.user_id`.** Current standard/admin API-key Auth yields legitimate `Identity` with `user_id=None`, despite valid `api_key_id`/organization/application: **deny (`403`) owner-scoped Agent admission before context/LLM/tools**; do not guess user identity from `organization_id`, `application_id`, `api_key_id`, `organization.owner_id` or a client hint. Non-Agent endpoints keep their existing independently authorized API-key contracts. Session, task, memory, asset, capability and connection access must validate the authorized owner and current grants.
- **SSA-06 — Remote side effects:** pre-invocation authorization, canonical invocation/attempt IDs, durable checkpoint, outcome reconciliation and uncertain-outcome WAITING are retained. **Do not equate server admission time with remote physical-effect time**: a pre-revocation admitted attempt might execute later after revocation; later *new* attempts are denied under SSA-08. Disconnect/UNKNOWN never justifies a blind new physical attempt with non-idempotent side effects.
- **SSA-07 — Per-user concurrency:** many independently owner-scoped sessions and executions may run; no cross-user transcript, cache or private memory by default. One logical Agent does not imply one process-wide mutable transcript.
- **SSA-08 — Live capability authority (F-05/CR-02):** DCS/schema/target-affinity/HITL checks remain mandatory. A frozen `Identity` is not a fresh grant. **Before each new privileged physical dispatch attempt**, require a current Auth/Capability entitlement check plus **single-use durable admission `L` serialized with the same grant/key revocation order `R`** (ADR-002 §3.5.1). **`R < L`: deny** the new attempt; **`L < R`: only the already-admitted bound attempt may finish**, including a delayed remote effect; revocation prevents new *admissions*, not magically undoing in-flight external actions. An earlier T1 ALLOW is insufficient. Retrying/rebinding a fresh side-effecting attempt requires new admission and AE reconciliation. This is **proposed/unimplemented**, not proof that existing capability state transitions are atomic or permission to create a new Auth engine.
- **SSA-09 — Existing authority:** Provider, AE, TBO/UBQ, Capability/Tools, CTX, SKV2, CAS, AIC, AAT retain their own ownership and release gates. AOS-2 consumes their released interfaces.
- **SSA-10 — Observability:** each request correlates principal, conversation/session, task/execution, iteration, invocation and connection generation without logging secrets/token payloads.
- **SSA-11 — Safe failure (F-06):** missing/unauthorized default Agent, denied owner access, expired credential, unavailable store or ambiguous side effect must fail closed with typed correlated failure or durable WAITING. A denied chat session must produce a terminal error event for both HTTP and SSE, **not return silently and wait for gateway timeout**. For AGENT-mode failures, no silent shift to client ReAct or DirectChat. Never infer an implemented HTTP status from an unverified route.
- **SSA-12 — No premature deletion:** retire legacy only after its unique behaviors are mapped, tests are green and an explicit release gate authorizes the cutover.
- **SSA-13 — Auth lifecycle (F-03/F-04/CR-04):** protected anonymous requests give `401` when Auth is enabled; disabled Auth currently issues an isolated guest. A **recognized** credential that fails verification returns `401`. A malformed/unsupported nonempty `Authorization` header (e.g. `Bearer` without a following space) currently can be treated as **absent** and create a guest with Auth disabled; **target** rejects such explicit malformed credentials before guest creation, subject to separate Auth owner approval. Logout revokes refresh-token storage, **not necessarily an existing access JWT**. New privileged effects are governed by the per-dispatch recheck in SSA-08; see ADR-002's as-is/target matrix.
- **SSA-14 — Documentation authority (F-08/F-09):** design-draft acceptance is distinct from contract freeze, implementation, test-green and production certification. Revalidate against the final target HEAD and secure independent owner approval; the AE-R14 HOLD remains independent.

## 5. Entry-point decision table (target versus observed)

| Surface | Current | Target contract |
| --- | --- | --- |
| Primary Chat UI | `submit_prompt` ONLINE_AGENT by default; optionally LOCAL_OFFLINE | Always server Agent mode; stable owner-scoped conversation. No local Agent decision loop |
| Gateway Panel Run Agent | Create `/v1/multi-agent/sessions` + Task + Start | Product flow selects server-approved Agent; preserve assigned-agent and public API compatibility until external-consumer gate, never spawn a separate loop |
| `/v1/chat/completions` with `agent_enabled=true` | Request selector can be explicit/metadata; no selection may fall back to Direct | Target server config selects exactly one approved default. Untrusted mismatch/unknown/denied -> typed error; no silent Direct fallback |
| `/v1/chat/completions` with `agent_enabled=false` | DirectChat has read-only tool rounds | If retained, explicitly **tool-free non-Agent** inference only; otherwise route user-facing tasks to AgentRuntime |
| `LOCAL_OFFLINE` | Client ReAct loop; still calls Gateway when not mocked | Deprecated compatibility: do not add features, then remove after coverage |
| Client Tool invocation | Current local ToolExecutor and client Capability Runtime exist | AgentRuntime -> Capability Runtime -> existing remote-client invoker; local HITL stays |
| Multi-Agent creation / assignment | Public APIs and mutable agent registry exist | Product UI exposes one Agent; public create/assign routes stay compatibility until caller audit, explicit policy and non-destructive deprecation |

The route/API deprecation schedule requires an owner decision and external caller inventory. This proposal does not delete HTTP endpoints.

## 6. KEEP / ADAPT / RETIRE (no duplicate engines)

| Decision | Existing owner | Action |
| --- | --- | --- |
| KEEP | `AgentRuntime`, `AgentExecutionSupervisor`, `DurableAgentStore` | Single durable reasoning/commit authority |
| KEEP | `MultiAgentCoordinator` | Reuse Task lifecycle, concurrency, fork/retry/cancel/recovery machinery even if "MultiAgent" name remains |
| KEEP | Provider Runtime/Registry/Router | Central inference, budget, fallback, retry |
| KEEP | `ClientRuntime` / client `CapabilityRuntime` / realtime | Authenticated client host, registration, dispatch, HITL, resume; never add second WebSocket ledger |
| KEEP | Server Capability Runtime and authorization policy | Trust boundary for tool calls and remote target |
| KEEP | CTX/Skill V2/DCS, CAS, UBQ/TBO, AIC contracts | Consume canonical interfaces when released; no shadow stores |
| ADAPT | `UIBridge.submit_prompt`, Gateway Panel, `/v1/chat/completions` | Make Agent path unambiguous; preserve SSE/task state and server-side identity |
| ADAPT | `DirectChatRuntime` | Remove independent tool planning from user-facing Agent path; preserve only explicit non-Agent completion where approved |
| RETIRE *after gate* | `cl/src/core/agent_engine.py` ReAct and `LOCAL_OFFLINE` branch | Remove decision loop, not underlying client tool host, HITL or file upload |
| REVIEW, not automatic removal | `GatewayLLMClient.sync_registry` and client Skill activation | Check external callers and Skill V2 metadata/publishing owner first |
| FREEZE new authoring | multi-persona Agent UI | Single default Agent configuration; specialist behaviors through Skills/capability scopes, not more Agent brains |

## 7. Ownership, identity, memory and external dependencies

- Auth ownership: `se/src/transport/gateway/authentication/**` + existing Auth services; Agent Core consumes server-validated `Identity` (ADR-002). Key-only identities without validated `user_id` fail owner-scoped Agent admission, while non-Agent key usage remains separately governed. Refresh-token revoke is distinct from access-JWT expiry. **Current-grant decision plus atomic per-attempt `L/R` admission fence** belongs to existing Auth/Capability/AE owners; no new Auth engine, second permission store or remote cancellation guarantee follows. Malformed Authorization under disabled Auth remains an as-is guest-fallthrough versus separately approved target.
- AE ownership: Task/Execution/Iteration/Checkpoint/Lease, replay, cancellation, resume, uncertain tool outcomes. `AgentExecution.owner_instance_id` is an AE lease owner, **not** an AgentInstance.
- Agent selection: existing `AgentRegistry` and `agent_id` are definition selectors. They are not persistent per-user Agent-instance IDs. No schema/migration to invent such an ID here.
- Context/Memory: `CTX` controls source search, promotion, scopes, retention, replay, and model-visible context. Do not equate one logical Agent with a global cross-user memory pool. `AGENT_PRIVATE` runtime is not currently released.
- Client trust: `client_id` identifies installation, `connection_id` a live realtime generation, `session_id` a conversation, `execution_id` an AE execution, `user_id` the authenticated owner. Never substitute one for another.
- Automation and specialist runtime profiles remain future separately gated features; they are not new Agent Loop owners.

## 8. Migration plan (proposed; each stage separately authorized)

| Stage | Scope | Required exit evidence | Rollback |
| --- | --- | --- | --- |
| AOS2-D0 | Design and read-only baseline diff, clarify default Agent, compatibility, Auth and failure seams | F-01..F-09 addressed in v0.2; independent review + owner disposition; exact target HEAD verified before **separate freeze decision** | Revise documents; remain PROPOSED |
| AOS2-P1 | Server-owned default/explicit selector policy + fail-closed no-agent and owner denial; preserve stream/session | Unit + HTTP/SSE negative contracts, current-grant policy, same-/cross-owner isolation and Direct compatibility tests | Controlled adapter-only switch; never dual-dispatch an in-flight execution |
| AOS2-P2 | Gateway Panel Agent Task -> canonical Agent; remove new multi-persona affordances | Task create/start/poll/cancel/restart E2E; existing external clients tested | Restore old presentation/API adapter, not durable state |
| AOS2-P3 | Move legacy LOCAL_OFFLINE capabilities to existing client Capability Host path | Real client tool/HITL, upload/attachments, slash commands, latency and disconnect/reconcile checks | Keep compatibility mode temporarily; never dual-execute a tool |
| AOS2-P4 | Narrow tool-using DirectChat and remove client ReAct after passing proof | No callsites, no lost use cases, single-loop architecture assertion, security negative tests | Revert cutover; no schema rollback implied |
| AOS2-P5 | Deprecate redundant UI/API surfaces without destructive removal | Consumer inventory, docs, observable usage, release review | Restore compatibility surface |

**Do not automatically skip to P4.** Do not change Auth schemas, CTX memory classes, AIC instance identity, AE recovery store, TaskBudget, or physical capability drivers as side effects of this migration.

## 9. Failure scenarios and non-functional gates

| Scenario | Expected ownership/behavior |
| --- | --- |
| Expired access token during chat/task | New HTTP/WS admissions validate credentials; a running execution must re-resolve **current** entitlement immediately before every new privileged Tool dispatch including without reconnect, while committed results retain AE replay fences. Existing access JWT expiry is distinct from logout refresh revocation |
| User A supplies user B's session/task/asset | Owner check denies before inference/context/tool and sends a **bounded terminal HTTP/SSE error**, without waiting for unrelated event timeout |
| Valid standard/admin API key has no `user_id` for an owner-scoped Agent request | Auth may accept the key for other endpoints; Agent Core denies `403` without silently using organization owner or starting inference/tools (CR-01) |
| Privilege revoked between consecutive tool calls in an uninterrupted Task | Serialized dispatch-admission `L` with revocation commit `R`: if `R < L`, new Tool B denied; if `L < R`, **only that admitted attempt** may finish, potentially after revocation. Earlier committed Tool A remains; verify queued/retried attempts independently (ADR-002 §3.5.1) |
| Malformed `Authorization: Bearer` header with Auth disabled | **As-is:** header not recognized, guest may be issued. **Target:** `401` for an explicitly malformed header, only after Auth-owner approval; see ADR-002 (CR-04) |
| Agent definition missing/not permitted | Typed failure; **no** DirectChat or local loop fallback |
| Remote tool executed, response/connection lost | Existing AE+Capability reconciliation; durable WAITING or safe idempotent recovery, no unsafe repeated side effect |
| User logs out or switches identity while stream active | Client generation invalidation + owner-bound event fencing must prevent cross-user projection. Current logout revokes refresh token only; do not claim immediate access-JWT cancellation without a released revocation path |
| Provider timeout/fallback | Existing Provider policy and AE time budget; do not create client fallback loop |
| Crash after tool checkpoint | AE recovery gates (R14) control production readiness, not this ADR |
| Memory/Skill grant revoked | Subsequent read/execution rechecks current authority; stale UI metadata is not authorization |

Release gates require separate **Auth-only**, **Agent-only**, **boundary integration**, **client real-tool**, **crash/restart** and **Windows UI** evidence. ADR-002 supplies the isolated test matrix. Existing historical `docs/agent_execution_r14/R14_E_FINAL_PRODUCTION_EXIT_EVIDENCE_9D9A6F20.md` records `R14_E_FINAL_EXIT=HOLD`; this document does not override it.

## 10. Alternatives and trade-offs

1. **Keep both client and server ReAct:** minimal migration effort, but two separate decision authorities, different memory/retry/observability semantics. **Rejected as the target**.
2. **Replace the whole stack with a new Hermes-like Agent engine:** theoretical unification, but duplicates mature AE, Provider, Capability, SKV2 and CTX. **Rejected**.
3. **Create a new Auth microservice plus new Agent service immediately:** independent deployment but high operational/security/migration cost; existing system already injects server `Identity` and ports. **Not justified**. Use logical bounded contexts and independent test harnesses first.
4. **Reuse current server AgentRuntime and reduce other loops:** smallest coherent change, reuses durable recovery and tool security. **Preferred**, conditional on compatibility and R14 gates.

## 11. Explicit non-goals, assumptions and limitations

- Not a design for multi-Agent communication, automatic scheduling, extra tool execution engines, a new identity table, automatic memory promotion, or Agent-private Memory.
- No assumption that all existing UI controls and API consumers can be removed. P0-A static audit did not run E2E.
- No claim that the default Agent is already configured correctly in every environment.
- No new release authority. **v0.2 is a proposed correction, not a frozen contract or certified remediation.** An independent reviewer must verify each finding disposition, exact target HEAD and owning authority before `FROZEN`. Implementation is blocked until separately authorized stages and gates.
- Auth/Agent split is initially **logical**, not a physical database or deployment split.

## 12. Source/authority register

- `S01` `cl/src/main.py`; `cl/src/ui/bridge.py`; `cl/src/ui/web/js/app.js`; `cl/src/ui/web/js/components/gatewayPanel.js`.
- `S02` `cl/src/core/agent_engine.py`; `cl/src/core/client_runtime.py`; `cl/src/core/capability_runtime.py`; `cl/src/core/gateway_client.py`.
- `S03` `se/src/transport/gateway/api/v1/chat_router.py`; `se/src/runtimes/workflow/runtime.py`; `se/src/runtimes/chat/direct.py`.
- `S04` `se/src/transport/gateway/api/v1/multi_agent_router.py`; `se/src/main.py`; `se/src/runtimes/agent/runtime.py`; `se/src/runtimes/agent/coordinator.py`.
- `C01` `docs/agent_platform/AGENT_PLATFORM_RUNTIME_CONTRACT.md` (`12A.3`: legacy client AgentEngine; AOS-2 ownership).
- `C02` `docs/agent_interconnect/AIC_0_AGENT_INSTANCE_IDENTITY_CONTRACT_B8A1989E.md` (contract only; production identity not released).
- `C03` `docs/context_future/CTX_F5_3L_AGENT_PRIVATE_MEMORY_AUTHORITY_BOUNDARY_CONTRACT_7332AF46.md` (AGENT_PRIVATE not released).
- `G01` `docs/agent_execution_r14/R14_E_FINAL_PRODUCTION_EXIT_EVIDENCE_9D9A6F20.md` (historical HOLD on inspected main).
- `R01` `docs/agent_platform/AOS_2_PRE_FREEZE_REVIEW_20261029.md` (F-01..F-09 review evidence; original OPEN statuses remain historic until an independent re-review).
- `R02` earlier pre-pull authoring `main@97290977` compared by read-only diff to `origin/main@858004fa`: six commits changed only `se/src/runtimes/capability/runtime.py` and `se/tests/architecture/test_ubq3_outcome_evidence.py`, clamping remote retry hints after terminal errors or uncertain remote timeouts. **`git pull --ff-only` subsequently fast-forwarded local `main` to `858004fa` on 2026-10-29**; inspected local and origin now match. These changes support SSA-06, not proof of new Auth/Agent policy. Revalidate exact target HEAD at freeze (CR-05).

## 13. F-01..F-09 corrective dispositions (v0.2; no freeze)

| Finding | Corrected contract in ADR-001 | Required approval/evidence before freeze |
| --- | --- | --- |
| F-01 P0 | `Target default Agent policy`, `SSA-02`, Agent chat selector table | AOS-2 and Agent registration/authorization approve server-owned selector; mismatch/denial tests |
| F-02 P1 | `Cardinality and API rule`, `SSA-03`, public API compatibility table | Owner chooses product-only vs external API deprecation scope; Direct compatibility inventoried |
| F-03 P1 | `SSA-13`, AUTH-owned mode-dependent guest semantics | Auth owner approves mode matrix in ADR-002 |
| F-04 P1 | `SSA-13` and logout/failure wording distinguish refresh vs access token | Auth owner confirms current lifecycle semantics and specific negative tests |
| F-05 P1 | `SSA-08` defines snapshot versus current permission and privileged recheck boundary | Auth/Capability/AE approve exact revalidation time and fail-closed behavior |
| F-06 P1 | `SSA-11`, owner-denial failure table | Session/Gateway owner approves typed correlated terminal SSE/HTTP contract |
| F-07 P1 | ADR-002 isolation harness; no new module owner here | QA/Auth/AE approve test app construction |
| F-08 P1 | `R02` reviewed six remote commits without checkout; no altered architecture ownership | Revalidate against **exact final target HEAD**, independently check changes and hashes |
| F-09 P2 | `SSA-14` and separate design/release states | Independent reviewer and owner accept this v0.2; R14 production gate unaffected |

### CR-01..CR-05 corrective mapping (after Codex review; still PROPOSED)

| Codex finding | ADR-001 corrective contract | Corresponding ADR-002 oracle / remaining authority |
| --- | --- | --- |
| CR-01 P1 | `SSA-05` + API-key denial scenario: **user_id required for owner-scoped Agent**, no org owner inference | `3.1`/`3.2` + `AUTH-05`/`X-10`; Auth/API owner must approve compatibility |
| CR-02 P1 | `SSA-08` + failure matrix adopt proposed **serialized dispatch-admission fence**: `R < L` deny, `L < R` already-admitted attempt may finish, T1 ALLOW alone invalid | ADR-002 §3.5.1 and `CORE-04`/`X-05` specify ordering tests; Auth/Capability/AE owner sign-off and implementation proof **pending** |
| CR-03 P1 | No new harness direction in ADR-001; test seam delegated to ADR-002 | `4`/`AUTH-10` allow shared import/passive UoW objects, assert no AE operations |
| CR-04 P2 | `SSA-13` distinguishes current malformed-header guest fallthrough from proposed fail-closed target | `3.4`/`AUTH-07`/`X-01`; separate Auth owner approval required |
| CR-05 P2 | Baseline and `R02` reflect checked-out `858004fa` | ADR-002 baseline and project index corrected; future final-HEAD check required |

**Review status: PROPOSED v0.2; CR-02 admission/revocation race ordering proposed for independent/owner review, NOT independently CLOSED, NOT FROZEN, NOT implemented. AE-R14 HOLD remains independent.**