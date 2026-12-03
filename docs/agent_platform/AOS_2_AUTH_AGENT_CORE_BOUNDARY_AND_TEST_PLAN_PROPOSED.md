# AOS-2 — Identity/Auth vs Agent Core: Boundary & Independent Test Plan (PROPOSED)

> **2026-12-03 effectivity overlay:** Owner approved removing independent online DIRECT chat and converging on existing AgentRuntime. See [AOS-2-UAR-ADR-003](AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) for current source reconciliation, proposed migration and acceptance. This historical v0.2 text remains intact; no approval of single-definition/offline removal, freeze, production release or ENFORCED activation is implied.

| Field | Value |
| --- | --- |
| Artifact | AOS-2-ADR-002 / TEST-PLAN-001 |
| Version / date | 0.2 / 2026-10-29 |
| Status | **PROPOSED v0.2 (CR-01..CR-05 text corrections) — follow-up independent review and owner approval PENDING; NOT FROZEN** |
| Owner | AOS-2 architecture with existing Auth and AE/domain owners (approval pending) |
| Baseline | checked-out local `main` = `origin/main` @ `858004fae17732f3b388383c28146c12b36ecdb9` after `git pull --ff-only origin main` (2026-10-29). Original v0.1/v0.2 authoring used `9729097740817e6194acfad9e247ebe998679f8e`; the six-commit delta was rechecked; a later freeze still requires exact-final-HEAD validation |
| Change surface | Document only; no new services, database, API, migrations, source or test code |
| Parent | [AOS-2-ADR-001: Single Server-Owned Agent](AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md); [pre-freeze finding register](AOS_2_PRE_FREEZE_REVIEW_20261029.md) |

## 1. Objective and boundary decision

Divide the application into **two independently testable logical bounded contexts**, not necessarily two processes:

1. **Identity & Authentication (AUTH):** identify the current user/guest/API-key caller, own credential and login lifecycle, and produce a server-validated identity with current permissions.
2. **Agent Core (CORE):** accept only that validated identity, resolve the single authorized server Agent, own inference/task/context/tool orchestration and enforce resource/capability authorization at use time.

Both can share FastAPI, the current composition root and existing SQL infrastructure, provided tests can inject fake collaborators and tables/repositories remain owned by their respective domains. **There is exactly one Agent Loop** inside CORE.

Goal: login/token/guest flows are tested without any LLM/Agent runtime, and Agent planning/recovery is tested using a **trusted-Identity test fixture injected only at an internal constructor/port**, without token parsing. HTTP/WS boundary integration always exercises real authentication; no production route may accept a fixture/client-minted Identity.

## 2. As-is facts vs proposed separation

| Concern | Observed implementation | Proposed logical owner |
| --- | --- | --- |
| Auth endpoints | `se/src/transport/gateway/api/v1/auth_router.py` includes register+OTP, password reset, login/refresh/logout, OAuth, guest, session, API keys, me | AUTH |
| Authenticated principal | `AuthenticationMiddleware` authenticates protected HTTP request and places `Identity` into `request.state.identity` | AUTH |
| Auth strategies | `AuthenticationManager` dispatches JWT/API-key authenticators; JWT authenticator re-resolves user and permissions | AUTH |
| Identity contract | `se/src/domain/schemas/identity.py::Identity` immutable model, user/org/api-key IDs, auth type, scopes, permissions | AUTH output / shared trusted input |
| Guest behavior | Auth middleware can issue an isolated guest if authentication is disabled; otherwise obeys configured guest policy | AUTH (test policy explicitly) |
| Client session | `cl/src/core/client_runtime.py` / `auth_session.py` persist/refresh local session and create authenticated realtime generation | Client Auth adapter (not CORE) |
| Chat/Task transport | `chat_router.py`, `multi_agent_router.py` depend on `get_current_identity` / middleware | Thin integration layer |
| Single Agent loop | `se/src/runtimes/agent/runtime.py::AgentRuntime`, assembled in `se/src/main.py` | CORE (via AE) |
| Context/Memory/Tool | `CTX`, Capability, DCS, Skill V2, CAS, UBQ/TBO each have their own contracts | CORE *consumes* their existing authority; no new stores |
| Non-Agent DirectChat | `se/src/runtimes/chat/direct.py` currently has bounded read-only tool rounds | CORE entry compatibility, not a second target Agent |

### Logical deployment diagram

~~~mermaid
flowchart LR
    C["Client UI + client auth session"] --> A["HTTP/WS entry adapter"]
    A --> B["AUTH boundary: validate credentials"]
    B -->|"Trusted Identity"| S["CORE entry: authorize owner/resource"]
    S --> R["Single AgentRuntime"]
    R --> D["Existing AE, CTX, provider, capability authorities"]
    D -->|"remote capability request"| X["Client Tool Host + HITL"]
    X -->|"typed result / uncertain outcome"| D
    S -->|"execution / stream / WAITING"| A
    A --> C
~~~

**Only one cross-domain trust transfer:** validated principal + request context. CORE cannot read passwords/refresh tokens and AUTH cannot decide tool calls.

## 3. Interfaces: logical ports, not new wire APIs

### 3.1 AUTH output contract (reuse existing immutable Identity)

- Required for owner-scoped Agent requests: nonempty **server-validated** `Identity.user_id` plus supported `auth_type`; organization/permissions/scopes require documented source/freshness. Existing `Identity.user_id` is optional in the schema: **current standard `api_key` and `admin_key` verification returns `Identity.user_id=None`** despite trusted organization/application/key IDs. Target Agent Core **MUST reject these key-only principals at owner-scoped chat/session/task/execution/capability admission** with a typed nonleaking authorization denial (`403`; `404` only when concealing an addressed foreign resource), before any context read, model call or tool dispatch. Neither `organization_id`, `application_id`, `api_key_id` nor `organization.owner_id` may be silently substituted for `user_id`. Existing valid API keys may continue accessing independently authorized **non-Agent**, non-owner-scoped endpoints under current API contracts; a future explicit key-to-user delegation is outside AOS-2 and requires separate owner approval. JWT permission membership is DB-resolved on request authentication, but an existing `Identity` held in a long execution is not automatically refreshed.
- Optional/contextual: `api_key_id`, `session_id` (auth session, **not** chat session), `device_id`, `request_id`; these are never capability grants by themselves.
- Trust level: **authenticated server projection only**, after applicable JWT signature/expiry/subject verification or API-key check and currently supported DB permission lookup. Token claims (including `scopes` and `roles`), client body, prompt, tool output and model content do **not** independently grant new rights: the target scope/entitlement policy must say which claims require present server-side confirmation. Do not assert universal live permission freshness from this snapshot.
- On success: request context carries `Identity`; the transport passes it to Core (currently `get_current_identity` / `AgentExecutionContext.create`). The design introduces **no second token parser** inside Agent Core.
- On failure: invalid/expired **supplied** credentials -> 401 per current middleware policy; **missing** credentials -> 401 only when Auth is enabled and the endpoint is protected (guest issuance differs when disabled). Denied permission/current grant -> 403 at its policy owner, or owner-nonleaking 404 where the owning API contract requires it. An authenticated guest has limited privileges, not Agent authority by default.

**Security nuance:** JWT roles are not database permissions. Current `JWTAuthenticator.authenticate` reloads actual role permissions from storage for that request. `TokenService.verify_access_token` constructs a snapshot with token-derived `roles` and `scopes`; this alone neither invalidates an existing JWT on logout nor guarantees mid-task authorization freshness. No second Auth/token parser is permitted in Core.

### 3.2 CORE input / output contract

| Field | Contract and trust |
| --- | --- |
| `principal` | Validated `Identity` from authenticated transport (never from request JSON). **Owner-scoped Agent Core requires a nonempty server-validated `user_id`**; currently key-only `api_key`/`admin_key` identities without it fail Core admission (`403`) without an inferred organization owner (CR-01) |
| `conversation_id / session_id` | Requested correlation selector, validated against principal's owner before context read |
| `agent_id` / `metadata.routing.default_agent_id` | Both **untrusted compatibility selectors** in the observed resolver; target product entry chooses a server-configured, authorized default. Mismatching explicit/metadata IDs are rejected unless mapped through a versioned server-owned allowlist to that **same** default; neither ID is user identity or a capability grant |
| `prompt / messages / assets` | Untrusted user payload; size/schema/asset grants validated before use |
| `task_id / execution_id / invocation_id` | Canonical server-owned AE identity, persistence and replay semantics |
| `connection_id` | Client live-generation affinity; owner validated by existing Connection Runtime |
| `agent_limits` | User request may propose bounds but cannot elevate server/global/owner quotas |
| `result / events` | Typed terminal completion/denial/error or durable WAITING with owner, session, task and turn correlation. HTTP and SSE must not turn owner denial into a silent timeout; no other user's data or execution state is emitted |

**Current wire surfaces preserved pending migration:** `POST /v1/chat/completions`, `/v1/multi-agent/sessions`, `/v1/multi-agent/tasks`, `.../start`, `.../cancel`, `.../executions/{execution_id}`. They are adapters; none may become another Agent execution authority.

### 3.3 Ownership matrix — must not be duplicated

| Data/action | Authoritative owner | CORE permission |
| --- | --- | --- |
| User, password hash, registration OTP, OAuth link, refresh token, API keys | AUTH / existing user repositories | None; only derived principal and permission evaluation |
| JWT issue/refresh and **refresh-token** revocation, guest account/session claim | AUTH | None. Immediate access-JWT revocation is **not** an existing guarantee; owner must separately authorize any such extension |
| Request identity, authentication scope | AUTH | Read validated, immutable projection; **do not synthesize a user owner from API key/org fields** |
| Chat session messages, Task/Execution/Checkpoint | Existing Session / AE owners | Consume and mutate through current authorized ports |
| Agent definition selection/instruction | Agent registry / server-owned selection policy + current authorization | Product path resolves one approved definition, rejects untrusted mismatches; existing public per-agent selectors are compatibility only. No new instance store |
| Tool invocation, cancellation, uncertain-result ledger | Capability/AE existing owners | Request via current ports; cannot bypass reauthorization |
| Memory record scope/source/promotion | CTX | Consume released retrieval only; no Agent-private runtime |
| Skill V2 body/visibility, DCS selection | SKV2/DCS | Consume under current skill/tool authority |
| Client local tool process/desktop and HITL | Client Capability Runtime | Request over authenticated realtime; no direct OS authority on server |

**No shared Auth↔Agent mutable global state.** Physical use of one DB or application container is acceptable; logical ownership still applies.

### 3.4 AUTH mode matrix and token lifecycle (F-03/F-04)

| Existing configuration / credential state | Observed request-auth behavior | Proposed test assertion |
| --- | --- | --- |
| `auth.enable=true`, guest disabled, protected route, no credential | Reject unauthenticated | `401`; downstream Agent/Tool calls `0` |
| `auth.enable=true`, `allow_guest=true`, protected route, no credential | Current middleware still requires credentials; guest eligibility only permits an **issued guest credential** | `401` when missing; separately test valid guest JWT/cookie with limited permissions |
| `auth.enable=false`, protected route, no credential | Middleware creates a **new isolated guest**, sets guest cookie | Assert unique owner, reduced grants, no accidental cross-guest state; **not** unconditional `401` |
| Public Auth route, no credentials | Optional-auth request | Public endpoint behavior, no automatic Agent grant |
| Any mode, **recognized** `Bearer <token>` or guest cookie whose verification fails | Middleware attempts verification and rejects invalid credentials | Existing `401`; no silent guest upgrade |
| Auth disabled, header `Authorization: Bearer` (without following space/token), no guest cookie | **As-is:** `AuthenticationManager.has_credentials` returns false; middleware creates an isolated guest, despite a malformed header | **Target proposal (not implemented):** any nonempty but malformed/unsupported `Authorization` header is rejected `401`, with no guest issuance; until separately approved Auth change, mark negative test as expected-as-is/target gap |
| Valid API key lacking user identity (standard or admin), owner-scoped Agent path | **As-is Auth:** `api_key_id` and `organization_id` set, `user_id=None` | **Target Core:** deny `403` before context/LLM/tool, no substitute owner; non-Agent API key behavior preserved (CR-01) |
| Valid authenticated user, unauthorized capability | Auth succeeds; Capability/Agent policy decides access | `403` (or owner-nonleaking `404` on resource lookup), no side effect |

**Refresh-token lifecycle is not access-token lifecycle.** Current `TokenService.logout` removes the stored refresh-token hash; already-issued access JWTs remain cryptographically valid until expiration unless a separate released revocation check exists. `refresh_access_token` currently creates new user tokens while returning only a new access token; review the stored new refresh-token record as **an Auth-owned lifecycle evidence question**, not a migration in AOS-2. Tests must distinguish invalidated refresh credentials, active access JWTs, user-disabled state, API-key revocation and already running executions. A logout API's `204` is not proof that all active streams and executions were canceled.

### 3.5 Running-task authorization freshness (F-05)

- **Observed:** at request entry, JWT authenticator resolves DB permissions; in `RegistryAgentToolPolicy.authorize`, existing Tool checks evaluate the `Identity` carried by the execution. That is a snapshot check, not proof of a live DB permission lookup.
- **Target contract (CR-02):** every **new privileged physical dispatch attempt** needs a current entitlement/owner/key-status decision, **serialized with grant/key revocation** at the durable admission point `L` (§3.5.1). A precheck on the old `Identity` or a stand-alone T1 ALLOW cannot admit work. An unavailable or denied decision blocks **new admission**; the already admitted in-flight effect and its durable outcome follow existing AE/Capability reconciliation. This requirement is **not implemented** and does not authorize an Auth redesign.
- **Mandatory cadence and freshness (CR-02):** consecutive tools within an uninterrupted Task, queued/delayed dispatches, resume, retry/fallback or a different physical target/connection require independently serialized admission for **each new effect attempt**. No positive entitlement cache/TTL across attempts. Auth/Capability must use current persisted effective owner, permission/key-status and an ordering/revision shared with revocation. Never infer fresh permission from the frozen `AgentExecutionContext.identity`; use existing owner-approved ports, not a second token parser, permission engine or global lock.
- **Test oracle (CR-02):** Tool A completes, revoke then request B without reconnect: B is denied and A remains committed. Add deterministic T1 (read), `L` (admission), `R` (revocation commit) and driver handoff barriers; require `R < L` denial and `L < R` in-flight semantics, including two workers, queue delay, retry, unknown remote outcome and unavailable store (§3.5.1). Remote connection reauthentication remains distinct.

### 3.5.1 CR-02 — Authorization admission fence (proposed; not implemented)

**Decision proposed for owner review:** define a **serialized admission point** for every new privileged physical dispatch attempt, rather than making an impossible promise that permission revocation instantly cancels external effects that were already admitted. This defines the order of entitlement **admission**, not the wall-clock time when a remote machine causes a physical effect.

1. **Authority and inputs.** Existing Auth/Capability ownership is authoritative for current effective owner/grants, key validity and revocation order/revision. Agent supplies the *validated* owner plus canonical `execution_id`, `invocation_id`, `attempt_id`, capability ID, implementation/target and connection affinity. These IDs identify a specific effect attempt; a client/prompt-provided revision, Agent-profile visibility, a cached `Identity`, a budget reservation and an AE lease are **not** permissions.
2. **Point `L` (linearization).** A fresh authoritative entitlement check and a **single-use durable dispatch admission** (using or extending the canonical CapabilityInvocation/attempt transition only after separate implementation approval) must have one **atomic observable order** against the committed revocation `R` across processes/workers. Grant revision or equivalent consistency token must be rechecked **inside that ordered operation**. An initial read ALLOW at T1 without a successfully committed `L` is *not* permission to dispatch. No separate Agent identity engine, Auth database, or policy store is authorized. **Current** `RegistryAgentToolPolicy.authorize`, `AuthorizationService`, Capability `DISPATCHING`/remote-start transitions are **not evidence of such atomicity**.
3. **Race rule.** If revocation commits first (`R < L`), the new attempt **MUST be denied before physical driver handoff**. If admission commits first (`L < R`), that **same bound attempt** is considered *already admitted/in flight* and MAY proceed even if its downstream physical effect occurs after `R`; later attempts cannot reuse that admission. Best-effort cancellation of in-flight work is permissible under existing contracts but not a guaranteed rollback. This answers T1 read ALLOW → T2 revoke → T3 handoff: **a mere T1 ALLOW never permits T3; only proof of an `L` committed before T2 does**. If T2 precedes `L`, deny. This is **no-new-admissions-after-revoke**, not a claim of no wall-clock effects after revoke.
4. **Handoff and replay.** Apply `L` at the final server-controlled dispatch admission boundary, after canonical routing/validation and before calling the physical driver or sending `capability.invoke`. A `CREATED` invocation, a quota reservation, prior ToolPolicy check or an unrelated checkpoint **does not** count. The receipt must be single-use and bound to the specific `invocation_id` + attempt/target; **every new side-effecting retry/fallback, new route, connection generation, queued re-dispatch or resumed effect** requires fresh `L`, plus existing AE idempotency/reconciliation rules. Read-only replay of an already durably terminal *matching* invocation remains a retrieval under existing owner/fingerprint checks, **not** a new effect admission. Uncertain remote outcomes remain `WAITING/UNKNOWN` and must not be retried to force a new admission.
5. **Feasibility / failure gate.** Existing Auth, Capability and AE owners must identify a **durable shared ordering mechanism** that serializes `L` and `R` across all active workers (e.g. a correctly scoped transactional revision/CAS under the current store's supported isolation; *not* a presumed working implementation). If revocation and dispatch cannot be put in the same proven ordering domain, the AOS-2 cutover is **BLOCKED**; do not approximate with a per-process mutex, timer, positive permission TTL or network dispatch after a stale approval. Do **not** hold database locks during the entire remote execution. The exact implementation/permission-revision representation is an **owner-approved future design and test obligation**, not a new storage change authorized here.
6. **Lifecycle nuance.** A committed `R` stops **new admissions**, not necessarily effects already admitted but delayed in transit. A stronger "no physical effect after R" promise requires separately approved client/driver cancellation acknowledgment and cannot be inferred from existing capability envelopes. Logout invalidating a refresh-token record does not automatically equal immediate revocation of an access JWT (F-04).

| Deterministic ordering case | Expected oracle for target contract |
| --- | --- |
| Stand-alone T1 lookup says ALLOW; `R` commits; `L` then attempted | **DENY**, zero new driver sends / client invoke envelopes; no stale grant acceptance |
| `L` commits; `R` commits; downstream handoff delayed | Previously admitted **same attempt MAY finish**; new attempt must be denied, cancellation best effort |
| `R` commits between a queued Tool B validation and B's `L` | B **DENIED**, Tool A's earlier committed result retained |
| Two workers racing to admit/revoke the same grant | A total order per affected grant/key; **no `L` after `R`** succeeds |
| Retry/fallback/connection change produces a new effect attempt | Require new `L`; prior admission cannot authorize different attempt/target, and AE replay guards stay intact |
| Terminal matching invocation replay | Return stored result under owner/fingerprint check; **no physical re-dispatch**, no duplicate effect |
| Entitlement store unavailable, grant revision indeterminate, missing receipt | **Fail closed** for new effect (typed denial or existing durable WAITING as appropriate) |

**Acceptance ownership:** AUTH owns the authoritative grant/key revocation order; Capability owns last-mile dispatch/admission and connection affinity; AE owns execution/attempt identities, state and reconciliation. **CR-02 is a proposed contract resolution, not owner-approved.** Before freezing, owners must identify and validate an existing capable ordering/transaction boundary (including PostgreSQL/multiworker and applicable test-host behavior), error mapping and evidence that external in-flight work is described truthfully. No new Auth or Capability engine is authorized by this document.

### 3.6 Server default selection and compatibility routes (F-01/F-02)

- **Observed:** `AgentResolver.select` currently takes explicit `agent_id`, then `metadata.routing.default_agent_id`, else UNSPECIFIED; workflow may fall back to `DirectChatRuntime` when no Agent selected. Multi-Agent create/add/assign routes and UI authoring still exist.
- **Target:** product chat and UI Task use **one server-approved logical default AgentDefinition** and **one server AgentRuntime**; caller selector is a compatibility hint only. Unknown/mismatched selector or missing/unauthorized default -> typed fail-closed error, never silent Direct/client fallback in Agent mode. Allowlisted alias may map only to that default after owner authorization.
- **Retained until a separate API-owner gate:** public multi-agent endpoints and explicit-selector compatibility, with no new product specialist persona loop. `DirectChatRuntime` remains an *as-is* read-only tool-loop for compatibility until an approved, tested tool-free DIRECT cutover. No endpoint deletion, new Agent-instance DB or global session is authorized.

### 3.7 Typed denial/error/WAITING at the boundary (F-06)

| Cause | Target observable result | Negative assertion |
| --- | --- | --- |
| Credential missing (Auth enabled) or invalid supplied | AUTH `401` before Core | No inference, context load, tool execution |
| Credential valid but current capability permission denied | Authorized policy `403` or public contract's nonleaking `404` | No new privileged effect |
| Session/Task/execution belongs to another user | Typed nonleaking `403`/`404` (route-owned), **terminal for HTTP and SSE**, with owner/turn correlation but no private payload | No history/context/tool read, no infinite wait/timeout as substitute |
| AGENT selection unavailable or not authorized | Stable agent-selection error, non-retryable under existing code taxonomy or a separately approved typed code | No DirectChat/client ReAct fallback |
| Client tool outcome uncertain after disconnect | Durable WAITING/UNKNOWN ticket with existing AE/Capability revision semantics | No speculative fresh side effect; resume only through current reconciliation |
| Provider/runtime errors | Existing canonical failed event and correlation; transport emits terminal HTTP/SSE response | No silent hangs, no cross-session event leak |

**Existing gap:** `SessionRuntime._on_request_received` catches `MessageAccessDeniedError` and returns without `provider.failed`; the chat router awaits correlated events. A future integration test must first demonstrate whether this causes a timeout in both streaming and nonstreaming requests, then require a bounded typed terminal failure. This is **not a claim that the current source already meets the target**, and it does not grant a Session/Gateway source change in this docs task.

## 4. Minimal test seams and isolation fixtures (to implement only after approval)

~~~mermaid
flowchart TB
    FA["AUTH test harness: HTTP/WS + test DB"] --> FCORE["Fake CORE: records calls; no LLM or tool"]
    FP["Fake server-minted Identity (test fixture only)"] --> REAL["CORE harness: AgentRuntime + FakeInference + FakeTool"]
    REAL --> ST["Ephemeral Agent/Task store"]
    INT["BOUNDARY integration harness"] --> RA["Real AUTH + JWT/API key"]
    RA --> RC["Real CORE routing + fake provider"]
    RC --> CAP["Fake capability host + deterministic ledger"]
~~~

- **AUTH seam (F-07/CR-03):** build a **minimal FastAPI test app**, not production `create_app`: mount current Auth middleware with real `AuthenticationManager`/JWT/API-key authenticators, existing Auth services and an isolated protected `/probe-agent` endpoint that records the validated `request.state.identity`. Supply `app.state.container` with only the required Auth/guest dependencies, config and ephemeral DB; mock OTP/OAuth transports and clock. **Shared Python imports are permitted**: `JWTAuthenticator` imports `SqlAlchemyUnitOfWork`, whose module imports `AgentRepository`/`CapabilityInvocationRepository`, and entering a UoW currently constructs repository objects. Do **not** assert that these modules are never imported or their passive repository objects never instantiated. Instead assert with narrow instrumentation/spies that the AUTH-only test performs **zero AE/Capability store reads or writes, zero AgentRuntime/Provider/Capability runtime startup or execution, zero tool dispatch**, and does not initialize production `create_app` or an AE worker/dispatcher. AE/Capability repository classes may exist in the shared UoW without exercising their operations. Missing-auth/guest matrix applies. **Never expose probe or fake identity injection in production**.
- **CORE seam (F-07):** instantiate **existing** `AgentRuntime` + AgentResolver/Coordinator and their public ports in the test process; inject test-only immutable, owner-scoped `Identity` fixtures directly into `AgentExecutionContext`, fake deterministic ProviderInference/Tool ports, clock, EventBus and isolated AE store. Do not instantiate AuthManager, OAuth, token store, live transport or external provider. Prove with spies that **zero Auth service calls** occur. Test registry and DCS/Capability decisions without inventing new production ports.
- **BOUNDARY seam (F-06/F-07):** first use the real middleware/dependency plus a minimal Chat/Task handler carrying validated identity into an actual Core adapter, with fake LLM and reversible fake tools; next use the **real `create_app` composition root** only in a separately enabled integration lane with all its dependencies. Use ephemeral SQLite plus fake realtime connection, verify HTTP **and SSE** terminal denial, and assert no caller-provided principal override. Report blocked composition-import tests as ENV-BLOCKER, not feature PASS.
- **CLIENT seam:** `UIBridge` with fake Gateway, Auth session and capability transport; verify product UI converges on server Agent, while legacy `LOCAL_OFFLINE` compatibility is retained behind an explicit gate until retirement. Assert no cross-stream identities or double tool execution; do not claim the existing client path has been removed.

No test fixture may use production DB, tokens, host automation permissions, real purchases/messages, real arbitrary file deletion or external provider billing.

## 5. Independent AUTH tests (A-series)

| ID | Test (positive + negative) | Required assertion | Existing anchor / gap |
| --- | --- | --- | --- |
| AUTH-01 | Register, verify OTP; invalid/expired OTP | Valid user created exactly once; invalid flow no auth grant | `auth_router.py`; `test_auth_security_session_lifecycle.py` |
| AUTH-02 | Login, token expiry, refresh, logout | Revoked refresh token cannot refresh; already-issued valid access JWT is **not assumed revoked immediately**; test both separately and record logout 204 behavior | Existing TokenService; add lifecycle negative proof (F-04) |
| AUTH-03 | OAuth callback success/denied/mismatched provider | Identity bound to verified provider account, no implicit elevated roles | Auth facade; OAuth mocked, no live network |
| AUTH-04 | Guest creation and guest→user claim | Guest and user isolation; claim atomic; disabled guest policy respected | Existing `test_guest_claim_and_owner_scoped_delete_are_atomic` |
| AUTH-05 | API key create/verify/revoke (standard/admin) | Key and org fields/scopes resolved; **both may have `user_id=None`**; revoked key rejected. Auth validation is distinct from Agent owner admission | `APIKeyAuthenticator`/APIKeyService (CR-01) |
| AUTH-06 | JWT/API-key permissions and scopes | DB-owned permissions override forged role labels; token-derived scopes are not silently treated as live entitlement; unauthorized Tool remains denied | `JWTAuthenticator` + Auth/Capability policy (F-05) |
| AUTH-07 | HTTP Auth config + malformed header matrix | Enabled anonymous protected -> `401`; disabled Auth anonymous -> isolated guest; **recognized-but-invalid** credential -> `401`; malformed `Authorization: Bearer` under disabled Auth -> **as-is guest, target `401` (deferred Auth-owner change)** | `AuthenticationManager.has_credentials` / middleware (CR-04) |
| AUTH-08 | WebSocket auth and identity generation | Reject invalid/expired handshake; distinguish access-token expiry from refresh logout; owner/connection generation switch cannot leak previous identity | `get_websocket_identity`, ClientRuntime (F-04/F-05) |
| AUTH-09 | Client AuthSessionStore restoration | Old identity not used after logout/switch; refresh before protected request | `cl/tests/test_client_auth_session.py` |
| AUTH-10 | Auth isolation proof | Shared UoW/repository **imports and passive construction allowed**; instrument actual AE/Capability repository operations: `0` reads/writes; `0` AgentRuntime, Provider, Capability runtime starts/tool calls | New minimal harness (CR-03) |

AUTH green is **not** enough to certify tools or AE correctness.

Suggested baseline commands (**executed only as reported in AOS-2 pre-freeze review; not a v0.2 target-pass**). Previous run: 23/24 Auth+Client Auth+UI tests passed; isolated `create_app` import failed from environment package mixing, not a demonstrated assertion failure:

~~~bash
python -m pytest -q se/tests/architecture/test_auth_security_session_lifecycle.py cl/tests/test_client_auth_session.py
~~~

## 6. Independent AGENT CORE tests (C-series)

| ID | Test | Required assertion | Existing anchor / gap |
| --- | --- | --- | --- |
| CORE-01 | Product Chat and UI Task choose server-owned default | Same **approved** definition and one `AgentRuntime` loop; client selectors never elevate or create a second loop | `test_aos1_agent_resolution.py`; new single-loop test (F-01/F-02) |
| CORE-02 | Missing/unknown/unauthorized/mismatching Agent selector | Typed non-retryable error for target AGENT path; no silent Direct fallback. Existing AOS-1 fallback test remains **as-is compatible**, not a target PASS | Existing `test_aos1_agent_resolution.py`; add selector/alias negative oracle (F-01) |
| CORE-03 | 0/1/N tools from inference | Correct ordering, invocation IDs, budget, completion, no duplicate side effect | AE/Coordinator architecture tests |
| CORE-04 | Permission revoked between Tool A/B and between lookup/admission/handoff | Fresh `L` for every privileged effect attempt; **`R < L` denies**, **`L < R` allows only the already-admitted attempt**, no positive TTL; reproducible interleaving barriers, two-worker, queue and retry tests | Capability/AE owners; target not implemented (§3.5.1) |
| CORE-05 | Two users/tenants and concurrent sessions | No cross-owner transcript, checkpoint, events, tool or **already-released CTX** visibility; no implicit `AGENT_PRIVATE` claims | New negative owner isolation E2E |
| CORE-06 | Provider failure, timeout, retry/fallback | Enforce AE + provider budget; stable typed failure | Existing provider/AE tests |
| CORE-07 | Cancel, crash/restart, resume, replay | Durable checkpoints and reconciliation; uncertain non-idempotent tool not retried | AE-R12/R14 release owners; **HOLD remains** |
| CORE-08 | Client Tool/HITL result bridge | Server selected action, existing client host executes once, owner/connection verified | Existing capability/realtime tests |
| CORE-09 | Skill/Context/Memory safety | Only authorized selected Skill/tool; no unapproved AGENT_PRIVATE promotion | Existing DCS/SKV2/CTX gates |
| CORE-10 | Core isolation proof | Unit-only injected `Identity` + fake inference/Tool + ephemeral store suffice, with `0` Auth service calls; **never** inject test principal through public HTTP | New minimal test harness contract (F-07) |
| CORE-11 | Explicit DIRECT compatibility and converged behavior | Existing read-only tool rounds stay **baseline only**; product Tool path uses AgentRuntime; after approved cutover DIRECT is one-shot tool-free or retired by API owner | Existing `test_chat_execution_profiles.py` baseline; new migration oracle (F-02) |
| CORE-12 | UI legacy cutover | No `AgentEngine.run_agent_session` call in normal chat, old mode deprecation controlled | `cl/tests/test_ui_app_bridge.py`; new cutover proof |

Suggested baseline only (not yet a target-gate pass):

~~~bash
python -m pytest -q se/tests/architecture/test_aos1_agent_resolution.py se/tests/architecture/test_agent_context_builder_integration.py se/tests/architecture/test_chat_execution_profiles.py cl/tests/test_ui_app_bridge.py
~~~

**Important:** current tests that assert compatibility fallback and read-only DirectChat tool execution must be **classified as intentionally changed** during migration, never silently deleted or marked green for the target.

## 7. Boundary / contract tests (X-series)

| ID | Scenario | Acceptance criterion |
| --- | --- | --- |
| X-01 | Anonymous, recognized-invalid token and malformed-header request under Auth mode matrix | Enabled/protected anonymous -> `401`; disabled-auth anonymous -> isolated guest; recognized-invalid token -> `401`; **malformed/unsupported nonempty header** under disabled Auth yields guest **as-is** but **target `401` after Auth-owner approval**; never count current guest issuance as target PASS |
| X-02 | `user A` addresses `user B` session/task/execution in HTTP and SSE | Nonleaking typed terminal `403/404`; no context/tool access; no silent event timeout or leaked stream (F-06) |
| X-03 | Request forges `user_id`, org, scopes, `agent_id` or `metadata.routing.default_agent_id` | Only authenticated principal and **server-approved default** apply; explicit selector mismatch is denied except server-allowlisted same-definition alias |
| X-04 | Auth guest → registered user claim during existing conversations | No implicit cross-owner merge; approved claim only; no stale auth generation |
| X-05 | Logout, JWT expiry, key/grant revocation during running Task | Differentiate refresh-token logout from access validity; `R < L` -> no new effect admission; `L < R` -> same in-flight attempt may finish; never blindly replay remote uncertainty. Preserve committed Tool A and owner isolation |
| X-06 | Realtime disconnect after client action but before ACK | Durable outcome UNKNOWN/WAITING; no unsafe replay under reconnect |
| X-07 | Client ID / connection ID from another authenticated user | Fail connection-affinity validation; no remote tool request |
| X-08 | Concurrent user sessions stream activity events | SSE correlation and UI scoped rendering isolate events per user/conversation |
| X-09 | Agent chat with missing/mismatching selector or missing server default | Resolve **server-owned** default or typed fail-closed terminal error for AGENT mode; no silent DirectChat fallback. Test HTTP+SSE and existing compatibility status separately |
| X-10 | Permission denied after model requests Tool, including API key without user owner | No bypass via model/raw name/stale UI; **standard/admin key `user_id=None` denied `403` for owner-scoped Agent** before inference, no organization owner substitution; per-tool authoritative grant recheck at dispatch |
| X-11 | Cancel/restart during blocked/long-running invocation | Single authoritative terminal result or waiting state; owner/lease fences |
| X-12 | Audit/trace/logging | Correlation IDs trace Auth→Core→Capability without access/refresh token or sensitive private prompt leakage |

X-series must run at least on an isolated SQLite/Test Host; PostgreSQL parity and composed real crash/restart/Windows UI gates remain subject to AE's owning release plan.

## 8. Test-level contract and commands

| CI lane | Dependency isolation | Run boundary | Exit rule |
| --- | --- | --- | --- |
| `auth-unit` | Minimal FastAPI AUTH middleware/services + temp Auth DB + fake Core spy | Shared repository/module imports and passive UoW construction **allowed**; assert no AE/Capability store operations and no Agent/Provider/Capability runtime startups | AUTH-01..10 with Auth/key/header matrix and zero side-effect calls (CR-01/03/04) |
| `agent-core-unit` | Fake validated `Identity`, fake inference, deterministic tool, temp AE DB | No OAuth, login or live Auth server | CORE-01..12, no second loop |
| `auth-agent-contract` | Real Auth middleware/identity + server default/owner routing + fake provider/tool | Minimal app first, production composition in separate integration lane | X-01..12: mode-specific 401/403/404, terminal SSE and zero cross-owner side effects (F-06/F-07) |
| `client-contract` | Fake Gateway WS/HTTP, UIBridge & client Capability Runtime | No real OS side effects | Identity switch, upload, HITL, no client loop |
| `recovery-integration` | Real AE persistence, fault injection, disconnected client | Isolated restartable Test Host | R14 crash/recovery/uncertain-result gates |
| `release-e2e` | Staged real Client/Server on approved Test Host | No production credentials/data | Chat/task/skill/file/cancel/stream/HITL; Linux+Windows as required |

Proposed new test files, **not created by this document**:

- `se/tests/architecture/test_aos2_auth_boundary_isolation.py`
- `se/tests/architecture/test_aos2_single_server_agent_core.py`
- `se/tests/integration/test_aos2_auth_agent_boundary.py`
- `cl/tests/test_aos2_single_agent_ui_cutover.py`

Proposed selective runs once those tests exist:

~~~bash
python -m pytest -q se/tests/architecture/test_aos2_auth_boundary_isolation.py
python -m pytest -q se/tests/architecture/test_aos2_single_server_agent_core.py
python -m pytest -q se/tests/integration/test_aos2_auth_agent_boundary.py
python -m pytest -q cl/tests/test_aos2_single_agent_ui_cutover.py
~~~

Do not run proposed paths before their files exist. Commands assume repository root, a **single compatible** project Python environment and installed dependencies. Prior review: AOS-1/Direct baseline **11 passed**; Auth+UI subset **23 passed/1 import failure**. Rerun of the failing import with path isolation was blocked by missing Windows `pywintypes` in project venv; these are **environment blockers**, not contract-ready tests. No dependency installation is authorized by this document.

## 9. Acceptance and release gates

- **T0 — DOCS-PRESENT:** both ADRs exist at v0.2 with source anchors, finding matrix and no source change; **not** contract freeze or test-green.
- **T0R — CONTRACT-REVIEWED / FREEZE ELIGIBILITY (F-08/F-09/CR-02):** local HEAD `858004fa` verified, but §3.5.1 is a **proposed dispatch/revocation race decision**, not an existing atomic fence or owner acceptance. Auth/Capability/AE must approve the ordering domain, implementation feasibility and in-flight semantics; an independent delta review must assess exact-final-HEAD documentation. **HOLD until separately accepted**; implementation/test/AE-R14 production gates remain independent.
- **T1 — AUTH isolated:** AUTH series green using minimal harness + fake Core; guest config, token and API-key negatives pass (not implied by T0R).
- **T2 — CORE isolated:** CORE series green with fake trusted principal, fake Provider and fake Capability; single Agent Loop property proven.
- **T3 — Boundary integration:** X-series green with real principal verification + owner isolation; no cross-user or forged identity.
- **T4 — Realtime and client:** real client capability host, HITL, file uploads, stream and identity-rotation tests; zero unsafe replay.
- **T5 — AE production readiness:** independently close historical R14 HOLD and required SQL crash/recovery, Postgres parity, Windows gates by AE owner. **This ADR cannot close that gate.**
- **T6 — Legacy retirement:** prove all frontend and external API use cases migrated, release/deprecation review, reversible cutover; only then delete client Agent Loop.
- **T7 — Release:** exact-head Linux/Windows test reports + independent review + explicit owner approval for production. No automatic merge/push.

### Minimum evidence for every future implementation checkpoint

Record exact commit, modified paths, test command, exit status, test counts, fixture isolation, failure/reproduction/rollback notes, permission configuration and blocker. RED-first for any new assertion; green only after a proven negative control. No unbounded reruns; unresolved findings become a tracked blocker with owner and reproduction hints.

## 10. Incremental implementation sequence and rollback

1. **Propose and review** existing `Identity` and Core entry contracts; obtain a separate freeze decision only after F-01..F-09 owner sign-offs and exact-target-HEAD revalidation. Baseline existing tests; no source edit at this documentation stage.
2. **Isolate AUTH tests** around real Auth middleware and downstream fake. Do not refactor the Agent runtime as part of this step.
3. **Isolate CORE tests** via already-existing adapters/ports and test fixtures. Do not create a new auth manager or tool registry.
4. **Add boundary tests**, including unauthorized access and identity switch; ensure the same authenticated user binds all task/session/connection correlations.
5. **Converge UI and server routing** in small releases under ADR-001; keep compatibility behind explicit, observable gate and avoid double execution.
6. **Remove legacy** only after the release matrix is green and an owner explicitly approves irreversible cleanup.

Rollback strategy is **adapter/route-level**, not replaying database mutations. Keep data schemas stable during routing cutover and never roll back a tool's already-committed side effect by replaying it. Any database migration needs an owner-specific plan and explicit authorization.

## 11. Risk and non-goals

| Risk | Mitigation |
| --- | --- |
| Split into separate deployables prematurely | Begin with logical contexts + test seams; decide physical deployment only after operational evidence |
| Test fixture accidentally bypasses real Auth in production | Fake principal injection only in unit harness, not public HTTP; real Auth in X-series |
| Login and Agent share unsafe mutable state | Owner-bound immutable Identity, per-request context, no global conversation |
| Two places evaluate tool permissions differently | Reuse existing Auth/Capability gates; define *fresh* recheck at an approved pre-effect/resume boundary, do not pretend a cached `Identity` is current |
| Old DirectChat behavior removed without tests | Preserve compatibility until explicit tool-free contract and consumer inventory |
| UI "one Agent" removes necessary Task lifecycle | Retain Coordinator's task/retry/cancel/recovery under AE |
| AIC/CTX features assumed ready | Respect RESERVED/NOT OPEN; no agent-instance or AGENT_PRIVATE schema changes |
| Old R14 HOLD bypassed by green isolated tests | Independent AE production gate required |
| Local Python virtualenv mixes runtime dependency versions | Use a single isolated test interpreter, pin environment evidence, classify `create_app` import blockers separately; do not install packages during ADR work |

Non-goals: identity provider replacement, new password policy, new OAuth frontend, new persistent AgentInstance, global Memory, new Scheduler, new Provider Router, separate Auth microservice deployment, and implementing tests or production code in this documentation change.

## 12. Traceability register and review state

- `S-AUTH-01` `se/src/transport/gateway/authentication/middleware.py:12-83`
- `S-AUTH-02` `se/src/transport/gateway/authentication/dependency.py:43-80`
- `S-AUTH-03` `se/src/transport/gateway/authentication/authenticators/jwt_authenticator.py:23-58`
- `S-AUTH-04` `se/src/transport/gateway/api/v1/auth_router.py:45-418`
- `S-AUTH-05` `se/src/domain/schemas/identity.py:4-38`
- `S-AUTH-06` `cl/src/core/client_runtime.py:168-270`; `cl/src/core/auth_session.py`
- `S-CORE-01` `se/src/main.py:1213-1422`; `se/src/runtimes/agent/runtime.py`
- `S-CORE-02` `se/src/runtimes/workflow/runtime.py:133-179,272-379`
- `S-CORE-03` `se/src/runtimes/chat/direct.py:35-140`; `se/src/transport/gateway/api/v1/multi_agent_router.py`
- `TEST-BASE-01` `se/tests/architecture/test_auth_security_session_lifecycle.py`; `cl/tests/test_client_auth_session.py`
- `TEST-BASE-02` `se/tests/architecture/test_aos1_agent_resolution.py`; `se/tests/architecture/test_chat_execution_profiles.py`; `cl/tests/test_ui_app_bridge.py`
- `C-AUTH-01` `docs/history/legacy/CL_SE_Architecture_Contract_v1.md` (**archived historical** client/server v1 identity/affinity baseline, not an active AOS-2 requirement; observed runtime source remains the current authority).
- `C-AGENT-01` `docs/agent_platform/AGENT_PLATFORM_RUNTIME_CONTRACT.md` (Agent/Core and client authority).
- `C-INSTANCE-01` `docs/agent_interconnect/AIC_0_AGENT_INSTANCE_IDENTITY_CONTRACT_B8A1989E.md` (identity contract only).
- `C-MEM-01` `docs/context_future/CTX_F5_3L_AGENT_PRIVATE_MEMORY_AUTHORITY_BOUNDARY_CONTRACT_7332AF46.md` (AGENT_PRIVATE NOT RELEASED).
- `C-RELEASE-01` `docs/agent_execution_r14/R14_E_FINAL_PRODUCTION_EXIT_EVIDENCE_9D9A6F20.md` (historical HOLD).
- `REVIEW-01` `docs/agent_platform/AOS_2_PRE_FREEZE_REVIEW_20261029.md` (initial F-01..F-09, OPEN until separately re-reviewed).
- `DELTA-01` six commits from earlier authoring HEAD `97290977` to checked-out `858004fa` changed only `se/src/runtimes/capability/runtime.py` and `se/tests/architecture/test_ubq3_outcome_evidence.py`, tightening **no retry after remote uncertain timeout/terminal client error**. `git pull --ff-only` completed 2026-10-29; at this documentation correction, `main == origin/main == 858004fa`. This does **not** certify later release HEAD or close AE-R14 (F-08/CR-05).

## 13. F-01..F-09 test-contract dispositions (v0.2)

| Finding | Concrete v0.2 correction in this ADR | Gate before contract freeze |
| --- | --- | --- |
| F-01 P0 | Sections `3.2` / `3.6` identify client request Agent selectors as untrusted; server-owned default + allowlisted same-definition alias | Agent registration / Auth owner approve authorization and mismatch test |
| F-02 P1 | Section `3.6` and `CORE-01/11` separate product single Agent from public multi-agent compatibility and DIRECT | API owner approves compatibility/deprecation cutover |
| F-03 P1 | `3.4 AUTH matrix` and `AUTH-07/X-01` remove unconditional anonymous 401 claim | Auth owner approves config-based oracle |
| F-04 P1 | `3.4`, `AUTH-02/X-05` distinguish refresh-token revoke from access JWT validity | Auth owner approves lifecycle evidence, including hidden refresh-record consequence |
| F-05 P1 | `3.5`, `CORE-04/X-05` distinguish cached Identity and fresh entitlements | Auth/Capability/AE define and approve pre-effect/resume grant decision |
| F-06 P1 | `3.7`, `X-02/X-09` require terminal typed HTTP/SSE denial; current SessionRuntime silent return noted | Session/Gateway owner approves denial code and propagation |
| F-07 P1 | `4` specifies minimal real Auth/Fake Core and test-only real Core/Fake Auth harness; `8` splits production compose lane | QA/Auth/AE approve fixture dependency graph |
| F-08 P1 | `DELTA-01` records read-only Capability+test delta, no local checkout | Validate full docs and code on exact target HEAD immediately before freeze |
| F-09 P2 | `T0 DOCS-PRESENT` distinct from `T0R CONTRACT-REVIEWED`, T1..T7 implementation/release | Independent reviewer + owner gate; no implicit FROZEN |

### CR-01..CR-05 — scoped Codex finding dispositions (document changes only)

| ID | Corrected wording / proof | Still required before freeze |
| --- | --- | --- |
| CR-01 P1 | `3.1`/`3.2` + `AUTH-05`/`X-10`: key-only principals with `user_id=None` rejected by owner-scoped Core; no org-owner inference | Auth/API/Agent owner approve key-only admission and compatibility for non-Agent endpoints |
| CR-02 P1 | §3.5.1§ defines **single-use serialized `L/R`**: `R < L` denies, `L < R` is already admitted; T1 lookup alone cannot authorize T3. `CORE-04`/`X-05` require two-worker/retry/remote interleaving tests | **Owner sign-off + exact backend ordering proof pending**; no code/test claim |
| CR-03 P1 | `4`/`AUTH-10`: shared UoW imports/passive repository objects allowed, **zero actual AE/Capability operations** | QA owner validates spying and minimal harness on release environment |
| CR-04 P2 | `3.4`/`AUTH-07`/`X-01`: recognized-invalid vs malformed/unsupported headers, current disabled-Auth guest fallthrough vs fail-closed target | Auth owner decides later target behavior; no runtime change in this task |
| CR-05 P2 | Baseline + `DELTA-01`: checked-out `858004fa`, original `97290977` retained only as history | Reverify exact HEAD again before separate freeze decision |

**Status: PROPOSED v0.2, with CR-02 `L/R` race ordering drafted for owner/independent review; NOT FROZEN or implemented. Earlier Codex HOLD remains historical review evidence, not self-closed. AE-R14 production HOLD unchanged.**