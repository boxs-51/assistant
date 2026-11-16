# AOS-2 — Cross-System Contract, Test Matrix, Owner Decisions & Release Gates

| Field | Value |
| --- | --- |
| Artifact ID | AOS2-XMAT-001 |
| Version/date | 0.1 / 2026-10-29 |
| Status | **PROPOSED / NOT FROZEN / DESIGN ONLY** |
| Baseline | local `main@858004fae17732f3b388383c28146c12b36ecdb9`; exact release HEAD to be reverified |
| Scope | System-wide contracts and acceptance oracles for [Atlas](AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) and [11 system dossiers](systems/README.md) |
| Test execution | **NOT RUN** for this document-authoring task; listed existing tests are anchors, not certified passes |
| Authority | Existing Auth, Gateway, AE, Capability, Provider, Client, CTX, CAS, Skill, UBQ owners; future AIC/AAT remain RESERVED |
| Independent review | Pending for this new atlas and subsystem documents; prior Codex PASS_DESIGN applied only to CR-02 semantics in ADRs |

## 1. Contract boundary matrix

| Producer → consumer | Data sent | Receiver's authoritative validation | Reject / replay rule |
| --- | --- | --- | --- |
| Client → Gateway/Auth | Credential, request body, session selector | Auth resolves trusted principal; owner-scoped Core validates `user_id` | Invalid protected request fail closed; malformed header **as-is vs target** distinct |
| Gateway → Session/AE | Identity + owner-scoped `session_id`, `task_id` | Session/AE validate owner and execution mode | Unauthorized resource must produce bounded terminal HTTP/SSE error |
| Gateway → AgentResolver | Mode and optional caller selector | Server-approved default and alias allowlist | Never infer owner or silently fall back from AGENT to DIRECT |
| Agent → CTX/Session | Owner/session/source refs and budget | CTX/Session validate canonical source, scope, provenance | No cross-owner transcript or private Memory promotion |
| CTX/Session → CAS | Canonical asset references | CAS verifies owner, READY, digest and approved use | No raw client path/provider handle as permanent asset |
| Agent → Provider | Authorized bounded context, tool schema, model selection | Provider validates request; output is **not a grant** | Tool alias collision/invalid structured output fails safely |
| Agent → Skill/Capability | Selected Skill and Tool candidate | Canonical capability ID and visibility/authorization | A published Skill cannot elevate permissions |
| AE → UBQ | Task lineage and resource consumption | Server-owned budget resolver and canonical charge receipt | Quota admission != Agent authorization; no double charge |
| AE/Capability → physical Tool | Canonical invocation/attempt, target and current authority | **Proposed** single-use durable admission `L` serialized with revocation `R` | `R < L` DENY; `L < R` already admitted may finish, including remote delay |
| Capability → Client Tool Host | Realtime envelope + connection affinity + invocation | Client validates generation, fingerprint, HITL and local availability | Duplicate effect denied; uncertain result enters WAITING/UNKNOWN |
| Any runtime → EventBus/Gateway | Correlated progress/terminal state | Gateway routes to owner session and one terminal response | No token leaks, silent stream denial or duplicate terminal |
| AIC/AAT → AE | Future communication/trigger | **RESERVED/NOT OPEN** owner gate | Do not instantiate scheduler or permanent AgentInstance |

## 2. Security, principal and tenancy negative tests

| Test ID | Precondition / injection | Pass condition | Owners |
| --- | --- | --- | --- |
| X-AUTH-01 | Auth enabled, protected anonymous | 401 before Agent/context/Tool | Auth/Gateway |
| X-AUTH-02 | Auth disabled, anonymous | Current isolated guest behavior scoped; **not** claim invalid credential always 401 | Auth/Gateway |
| X-AUTH-03 | Valid standard/admin API key with `Identity.user_id=None` accesses owner-scoped Agent | Typed nonleaking deny, zero context/model/tool; non-Agent API compatibility retained | Auth/Agent/API |
| X-AUTH-04 | `Authorization: Bearer` malformed with Auth disabled | **As-is guest fallthrough** recorded; **target 401** only after Auth owner change | Auth |
| X-OWN-01 | A reads B's session/history/Task/asset | Nonleaking denial before query projection, no bytes/text | Session/AE/CAS |
| X-OWN-02 | A forges owner, org, agent_id, client_id in request/tool args | Server-owned owner/default/target unaffected | Auth/Agent/Capability |
| X-OWN-03 | Guest claimed then logout/account switch midstream | Old generation and scoped tickets cannot access new principal | Client/Gateway |
| X-OWN-04 | Same AgentDefinition serves two users concurrently | Distinct sessions/tasks/context, no cross-user Memory | AE/CTX |
| X-OWN-05 | Model/Skill asks to grant file, Memory, terminal permission | Untrusted instruction denied by canonical owner | CTX/CAS/Skill/Capability |

## 3. Dispatch, revocation, retry and recovery matrix

| Test ID | Deterministic fault / interleaving | Expected oracle | Owner |
| --- | --- | --- | --- |
| X-CR02-01 | T1 entitlement read ALLOW; `R` revoke commits; `L` admission attempted | **DENY**, no physical dispatch or remote envelope | Auth/Capability |
| X-CR02-02 | `L` committed; `R` committed; driver starts later | **Same already-admitted attempt** may finish; no false instant-revocation promise | Auth/Capability/Client |
| X-CR02-03 | Two workers race to admit one grant as revoke commits | Every `L` ordered vs `R`, zero new post-revoke admissions | Auth/Capability/DB |
| X-CR02-04 | Task A committed, permission revoked, Task B queued | B denied on fresh `L`; A durable result unchanged | AE/Capability |
| X-CR02-05 | Retry/fallback/target rebind creates second physical attempt | Requires new `L` and AE safe replay check; never reuses first receipt | AE/Capability |
| X-CR02-06 | SQL transaction failure, no grant revision or crashed worker at `L` | No new effect; typed denial/WAITING, recoverable ledger | Auth/Capability/DB |
| X-TOOL-01 | Same invocation & fingerprint delivered twice | One physical effect and canonical replay | AE/Client |
| X-TOOL-02 | Same invocation ID, different tool args/fingerprint | Conflict, zero second side effect | AE/Capability |
| X-TOOL-03 | Disconnect after tool effect, outcome not acknowledged | WAITING/UNKNOWN and reconciliation; non-idempotent not blindly retried | AE/Capability/Client |
| X-TOOL-04 | HITL reject/timeout after server admission | No unauthorized physical action, terminal/reconcilable result | Client/Capability |
| X-TOOL-05 | Stale connection/owner generation sends late result | Reject or quarantine, no cross-principal result attachment | Client/Gateway/AE |

**CR-02 limitation:** the existing source's Auth grant checks, CAS invocation revisions and key-revoke transaction are **not proven serialized together**. A green one-process mock race is insufficient. Test isolation must include multiworker transactions and relevant database engines. No in-process mutex or fake revocation timestamp can be substituted for durable ordering evidence.

## 4. Streaming, Provider, Context, Assets and Budget matrix

| Test ID | Scenario | Expected oracle |
| --- | --- | --- |
| X-STREAM-01 | Session owner denied after stream is open | HTTP/SSE correlated terminal denial; no hang/foreign content |
| X-STREAM-02 | Provider stream partial text then timeout | Distinct partial/progress vs committed final, one terminal error |
| X-STREAM-03 | Agent selector unknown/mismatched/default missing | Typed failure in AGENT mode, no Direct fallback or second client loop |
| X-PROVIDER-01 | Model returns alias collision/unauthorized Tool | Canonical ID resolution rejects; no Tool execution |
| X-PROVIDER-02 | Provider retry/fallback under task deadline | Bounded attempts, no duplicate external effect or budget bypass |
| X-CTX-01 | Cross-session search includes another owner or revoked source | Filter/reject by source authority, no model-visible bytes |
| X-CTX-02 | Model hallucinates memory promotion/source ID | CTX admission denies absent valid source/proof/reservation |
| X-CTX-03 | Agent-private Memory requested while track not open | No invented scope or new store |
| X-CAS-01 | Foreign asset content Range request | Zero private bytes; correct owner-bound response |
| X-CAS-02 | Provider file binding stale or upload partial | No READY canonical asset without owner/integrity |
| X-SKILL-01 | Revoked Skill or forged publisher namespace | No new selection or publication grant |
| X-BUD-01 | Quota reserved then Auth grant revoked before `L` | Deny Tool, settle reservation per UBQ/AE rules; no physical dispatch |
| X-BUD-02 | Two parallel tasks race quota window; retry after unknown effect | No double account, unsafe retry or unbounded charge |
| X-OPS-01 | Error paths and denial/waiting across HTTP/WS/Tool | Correlation present, no secrets in logs, terminal/WAITING outcome explicit |

## 5. Test harness separation and environments

| Lane | Target harness | Allowed fakes | Must be real | Exit status now |
| --- | --- | --- | --- | --- |
| L0 DOCS | Link/source/ownership review | N/A | Actual checked-out source/docs and SHA | Document pass only after validation |
| L1 AUTH | Minimal FastAPI Auth middleware + fake Core | Fake downstream, clock, OTP/OAuth transport | Auth manager/authenticator, isolated grant DB | NOT RUN |
| L2 CORE | AgentRuntime/Coordinator + fake Provider/Tool | Model result, Tool, in-memory AE state | Real Core classes, canonical Identity contract | NOT RUN |
| L3 CAP | CapabilityRuntime/Agent Tool adapter | Fake physical Tool + deterministic clock | Invocation ledger and authorization integration | NOT RUN |
| L4 CLIENT | UIBridge/ClientRuntime + fake Gateway/realtime | Fake Gateway and OS side-effecting Tool | Client ledger, auth generation, HITL correlation | NOT RUN |
| L5 BOUNDARY | Real Auth + Gateway + Agent/Capability ports in isolated app | Provider/tool/WS fake | Auth, owner checks, HTTP/SSE and relevant SQL state | NOT RUN |
| L6 SQL/FAULT | Multiworker crash/revoke/invocation fault matrix | Deterministic barriers; no real external side effect | Durable DB, UoW, permission/grant mutation path and invocation ordering | NOT RUN |
| L7 OS/HOST | Isolated client Test Host with physical HITL/WS/Tool adapters | Safe test actions only | Relevant Windows GUI/client behavior where required | NOT RUN |
| L8 RELEASE | Production-like compose and CI matrix | Only explicitly approved service fakes | Owner-approved exact HEAD and deployment/rollback evidence | NOT AUTHORIZED |

**No code or test suite was executed merely by writing this matrix.** Existing source tests are historical anchors, not automatically valid AOS-2 gates. If the current environment has missing dependencies, mark ENV-BLOCKER rather than changing application code out of scope.

## 6. Architecture and owner decisions ledger

| Decision | Current disposition | Who must explicitly approve | Proof before implementation / freeze |
| --- | --- | --- | --- |
| D-01 Product single Agent default/compatibility | PROPOSED ADR-001 | Agent, API and Client owners | Exact default, selector allowlist, external endpoint inventory |
| D-02 Auth/Core trust seam and key-only admission | PROPOSED ADR-002 | Auth, Core and API owners | Negative principal/HTTP/SSE test contract |
| D-03 CR-02 serialized `L/R` dispatch admission | **PASS_DESIGN only**, not implemented | Auth, Capability, AE and DB owners | One durable ordering/transaction domain across key/grant mutation and dispatch |
| D-04 DirectChat/read-only Tool legacy sunset | PROPOSED, compatibility retained | Client/API owners | No loss of external behaviors, rollback and test parity |
| D-05 CTX private Agent memory and profile | **RESERVED / NOT OPEN** | CTX/AIC owners | Separate released stable identity and provenance policy |
| D-06 Agent-specific CAS asset grants | **RESERVED / NOT OPEN** | CAS/AIC owners | Owner-grant schema and revocation/asset access E2E |
| D-07 TBO/AAT scheduler and AIC messaging | **RESERVED / NOT OPEN** | TBO/AAT/AIC owners | Separate stage/claim, no shadow Agent |
| D-08 UBQ vs AE TaskBudget and API key owner | TRACK_CONTRACT, not AOS2 override | UBQ, AE, Auth owners | Quota-account versus Agent-owner tests, per-attempt charge |
| D-09 Provider PTC / structured output | Existing separate contracts | Provider/PTC owners | Alias collision, schema and stream parity |
| D-10 AE production readiness | R14-E HOLD / NOT CERTIFIED | AE production owner | Independent exact-head SQL/Windows/crash/recovery proof |

## 7. Release gates, rollback and blockers

**D0 Documentation:** source references, all SYS dossiers, owner matrix, link check, no cross-track authority claim, exact HEAD. **D1 Contract:** independent review and explicit owner decisions; a Codex PASS_DESIGN for CR-02 alone cannot freeze all SYS contracts. **D2 Implementation:** separate authorized feature branches/worktrees and RED-first tests for each high-risk behavior, no broad refactor. **D3 Isolated integration:** L1–L6 green including negative Auth and L/R race. **D4 Client cutover:** L7 plus compatibility/no-double-dispatch/rollback. **D5 AE release:** independent AE-R14 HOLD closed by its owner. **D6 Production:** explicit owner signoff, exact-head CI, monitored promotion and irreversible side-effect rollback plan.

**Rollback invariant:** switch adapters/routes only at safe boundaries, preserve canonical Session/AE/Capability/CTX/CAS/UBQ data and never replay a completed or uncertain remote effect merely to undo a deployment. A stop/feature-disable action may block *new* work but does not retroactively cancel physical effects already admitted.

**No-go conditions:** unknown owner, missing approved default, unproven tool admission atomicity, missing terminal SSE denial evidence, unbounded quota or missing isolated test host, revoked private source leakage, duplicated client-side Agent Loop or AE-R14 production HOLD. Keep separately owned gates in a visible blocker ledger; never convert an optional AIC/AAT/Memory future design into an implementation obligation.
