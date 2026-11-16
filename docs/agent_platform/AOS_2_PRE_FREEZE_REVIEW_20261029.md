# AOS-2 — Pre-freeze independent design review (2026-10-29)

| Field | Value |
| --- | --- |
| Review ID | AOS-2-REVIEW-001 |
| State | **HOLD — contract freeze NOT approved or performed** |
| Artifact under review | `AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md` SHA256 `0137640e696c9441706261368e945588108607485583101d51ee5682ec99e5f3` |
| Artifact under review | `AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md` SHA256 `979334c986d6387faba6d302eed984cc265d0689b168c3bb8a56609895daa146` |
| Source baseline | local `main` `9729097740817e6194acfad9e247ebe998679f8e`, 6 commits behind `origin/main`; no pull or commit |
| Scope | Read-only source and contract consistency review, bounded existing test runs; no source/runtime/DB/API/migration changes |
| Owner / approval | Architecture review recommendation only; final owner approval pending |
| Exit interpretation | AOS-2 design target coherent; **not** fit to freeze without disposition of findings below. Historic AE-R14 production HOLD is independent. |

## 1. Findings ordered by severity and authority

**F-01 / P0 / OPEN — Server-owned default Agent selection is not yet a precise trust contract**

- Evidence: ADR-001 `23,73,82,90-91` and ADR-002 `146,178` claim a server-resolved single authorized default. Current `se/src/runtimes/agent/resolver.py:48-64` chooses an explicit `agent_id` or `metadata.routing.default_agent_id` received from the request. `cl/src/ui/bridge.py:81-83,697-701` sets the client default `agent-coordinator`. `se/src/runtimes/workflow/runtime.py:289-321` conditionally checks registered catalog definitions before resolution. Existing `se/tests/architecture/test_aos1_agent_resolution.py` proves explicit and metadata-supplied default behavior.
- Architectural risk: a caller-influenced default selector is not equivalent to a server policy selecting exactly one Agent. Current non-catalog registry Agent authorizations need an explicit separate proof; do not infer a complete authorization bypass solely from this static path.
- **Disposition needed before freeze:** define immutable server-side default selection authority, eligibility and version/config source; explicit selector policy (reject, alias or bounded compatibility); permission check for catalog and legacy registry entries; typed fail-closed errors. Define which values are compatibility inputs, never principal authority. Add tests for fake metadata, cross-user selected agent, invalid/missing canonical default, API clients using explicit IDs.
- Owner: AOS-2 / Agent registration / authorization. **No code change in this review.**

**F-02 / P1 / OPEN — Meaning of "one Agent" must be frozen at the API surface**

- Evidence: ADR-001 `16-23,90,94` requires one logical role and one server loop while keeping public `/v1/multi-agent/*` routes; `se/src/transport/gateway/api/v1/multi_agent_router.py:153-249` allows agent membership/assignment; `cl/src/ui/web/js/components/gatewayPanel.js:311-355` allows creating/choosing Agents; `se/src/runtimes/chat/direct.py:35-140` runs bounded read-only tool rounds.
- **Disposition:** define "one canonical decision loop per app" vs "one allowed AgentDefinition per owner", supported status for existing user-created/third-party Agent APIs, and exact scope of tool-free DIRECT. One global shared user session or global memory is forbidden. List which endpoints remain compatibility only, which have hard target rejection, and rollback conditions. Do not delete Coordinator's Task/recovery machinery.
- Owner: AOS-2 + API/Skill owners.

**F-03 / P1 / OPEN — AUTH negative cases assume always-on authentication**

- Evidence: ADR-002 `128,170,191` expects 401 for anonymous protected requests. Current `se/src/transport/gateway/authentication/middleware.py:49-66` issues a valid isolated guest if `auth.enable=False`; `se/src/infrastructure/config/schemas.py:43-65` includes explicit enable/allow_guest switches. Existing `test_auth_disabled_creates_isolated_guest_and_public_login_is_optional_auth` covers this.
- **Disposition:** define an AUTH configuration matrix: (enabled/no guest), (enabled/guest allowed), (disabled/isolated guest), valid/invalid supplied token; test 401 only where policy requires a credential, and test 403 for insufficient grants. Require owner/user identity even for guest-created sessions.
- Owner: Auth / test author.

**F-04 / P1 / OPEN — Logout and access-token revocation semantics are overstated**

- Evidence: ADR-002 `123,174` and ADR-001 `143` imply explicit revocation handling. `se/src/transport/gateway/authentication/services/token_service.py:113-117` deletes the stored *refresh-token* hash; `119-146` validates access JWT claims statelessly. `se/src/transport/gateway/api/v1/auth_router.py:171-186` describes refresh revocation, and returns 204 even if logout throws. Also, `token_service.py:87-111` calls `create_user_tokens` on refresh, which persists a new refresh-token hash while returning only an access token; review lifecycle/cleanup separately.
- **Disposition:** specify refresh-token invalidation separately from access JWT expiration, user account disablement, API key revocation, owner-bound active stream/task invalidation, and possible future access-token revocation list. Do not promise immediate invalidation absent a concrete revocation gate. Add negative tests for old access token after logout, repeated refreshes, and 204-on-failure observability; classify any implementation finding under Auth ownership.
- Owner: Auth.

**F-05 / P1 / OPEN — In-flight permission freshness is not yet a proved contract**

- Evidence: ADR-001 `79,146` and ADR-002 `174` say execution-time/current-grant revalidation. `se/src/runtimes/agent/adapters/policy.py:48-80` checks an `Identity` supplied by the runtime, and `se/src/application/policy/authorization.py:16-45` evaluates the identity's permissions/scopes; no documented Auth→Core refresh/revocation boundary for an *already running* execution was found in this audit.
- **Disposition:** distinguish rechecking a selected Tool against a cached identity from reloading current DB grants. Define if/when a long task must reauthenticate/re-resolve permissions (per invocation, at resume, on revocation event or policy-defined TTL), without holding a raw refresh token in Core. Require tests for a mid-task privilege change, API-key revocation and reconnection.
- Owner: Auth/Capability/AE.

**F-06 / P1 / OPEN — Owner-denial HTTP/SSE result requires explicit integration test**

- Evidence: ADR-002 `170-181` requires 403/404 with zero context leakage. `se/src/runtimes/session/runtime.py:95-111` catches `MessageAccessDeniedError` and returns without publishing `provider.failed`; the Chat gateway awaits a correlated event (`se/src/transport/gateway/api/v1/chat_router.py:235-315,465-595`).
- **Disposition:** assert a bounded typed denial, not indefinite SSE waiting or timeout, while preserving no cross-owner context or side effects. Owner-denial semantics must be shared by chat and Task entry adapters and return a non-leaking status. Do not infer an already-fixed HTTP status from current source.
- Owner: Session/Gateway/Auth-boundary.

**F-07 / P1 / OPEN — Isolation harness mechanics not fully specified**

- Evidence: ADR-002 `111-114,186-210` proposes an AUTH-only FastAPI harness and CORE-only fake identity. Current `se/src/main.py` composes Auth, provider, storage, MCP and Agent together; importing `create_app` requires runtime dependencies. A standalone AUTH test must prove it does not silently instantiate or require the complete Agent/Provider runtime.
- **Disposition:** specify minimal actual-auth FastAPI router/middleware test app with fake Core downstream, and Core constructors using existing ports and test-only Identity. Define which auth routes require DB, which need fake OAuth/OTP/clock, and which boundary tests *must* exercise real `create_app`. No second AuthManager or Agent engine.
- Owner: QA/Auth/AOS-2.

**F-08 / P1 / OPEN — Source-baseline revalidation before contract freeze**

- Evidence: local `main` `9729097` behind `origin/main` by six commits. Read-only `git diff --stat HEAD origin/main` showed changes in `se/src/runtimes/capability/runtime.py` and `se/tests/architecture/test_ubq3_outcome_evidence.py`. This is an existing invocation/timeout surface relevant to the architecture.
- **Disposition:** review exact latest target HEAD (and reviewed diff) before status becomes FROZEN; recalculate source links and hashes. Do not pull/merge/rebase implicitly during design review.
- Owner: AOS-2 doc owner and AE/Capability owner.

**F-09 / P2 / OPEN — Test evidence and freeze gate need separate statuses**

- Evidence: ADR-002 `216-223` gives T0 docs PASS criteria; T1-T7 are future unimplemented features. Existing test anchor paths are present but new AOS-2 test filenames do not exist.
- **Disposition:** distinguish `DOCS-PRESENT` vs `CONTRACT-REVIEWED` vs `IMPLEMENTATION-READY` vs `PRODUCTION-READY`. Do not promote T0 to contract freeze; require a checklist with each P0/P1 disposition, owner sign-off, exact-head revision and changed-test mapping.
- Owner: Docs/release gate.

## 2. Bounded test evidence — not an AOS-2 release test

Tests were executed on the Windows owner workspace using the installed `venv/Lib/site-packages` through registered Python, with `-B` and `-p no:cacheprovider`; no external provider and no new test source.

| Run | Command intent / paths | Actual result | Interpretation |
| --- | --- | --- | --- |
| E1 | System Python, two architecture test files | 2 collection errors: missing `structlog` | Wrong bare Python environment |
| E2 | Venv site packages added: `test_aos1_agent_resolution.py` + `test_chat_execution_profiles.py` | **11 passed** | Existing Agent/DIRECT compatibility baseline passed; NOT target single-Agent test |
| E3 | Venv site packages added: `test_auth_security_session_lifecycle.py` + `cl/tests/test_client_auth_session.py` + `cl/tests/test_ui_app_bridge.py` | **23 passed, 1 failed** | Failure during `create_app` import: incompatible mixed OpenTelemetry package versions (host venv and project venv); not an Auth assertion failure |
| E4 | Bound-retry for one failed test with host-venv path filtered | **1 failed** | Now blocked during import `mcp` on missing Windows `pywintypes`. No further retries; **ENV-BLOCKER** |

No package install, runtime source edit, host setup or dependency upgrade performed. The 1 failure is **not** classified as a proven product defect, nor as a successful suite. Passing baselines do not close AUTH/CORE/X new contract gates.

## 3. Freeze decision checklist

- [x] Two proposed ADRs exist, and requested architecture is coherent (one server-owned Agent Loop, logical Auth/Core isolation).
- [x] Existing runtime and ownership contracts inspected; no new engine/store proposed.
- [x] Current direct/chat/Task/client entrypoints compared against ADRs.
- [x] Existing tests sampled with recorded passing/blocked outcomes.
- [ ] F-01 canonical default selector, authorization and error semantics resolved.
- [ ] F-02 strict single-Agent target/compatibility decision recorded.
- [ ] F-03/Auth-mode negative cases corrected.
- [ ] F-04 token lifecycle/revocation wording corrected.
- [ ] F-05 current-permission/revalidation semantics fixed in contract.
- [ ] F-06 typed owner-denial boundary specified.
- [ ] F-07 isolated harness construction specified.
- [ ] F-08 target HEAD and Capability diff re-reviewed.
- [ ] F-09 doc freeze vs implementation/release status separated.
- [ ] Independent Auth/AE/Capability and owner approvals as applicable.
- [ ] Both ADRs revised with tracked finding dispositions and SHA256 rechecked.

**Decision: HOLD.** The current two ADRs remain **PROPOSED**, unchanged. This review does NOT approve merge, commit, source edits, runtime migration, automated tests against Main Host, or production release. AE-R14 prior HOLD remains independently binding.

## 4. Smallest useful next action

Produce revised `v0.2` text of ADR-001/002 **only** for F-01..F-09, preserving owners and all compatibility gates; attach this review as decision evidence. Do not expand to Memory/AgentInstance/schema/Provider redesign. Recheck at latest target HEAD, then run a bounded second review. Only after all blocking contract findings are closed and approvals are recorded may the document status be changed to FROZEN.

### Evidence register
- AOS-2 target drafts: `docs/agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md` and `docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md`.
- Existing owners: `docs/agent_platform/AGENT_PLATFORM_RUNTIME_CONTRACT.md` `12A.3`; `docs/agent_interconnect/AIC_0_AGENT_INSTANCE_IDENTITY_CONTRACT_B8A1989E.md`; `docs/context_future/CTX_F5_3L_AGENT_PRIVATE_MEMORY_AUTHORITY_BOUNDARY_CONTRACT_7332AF46.md`.
- AE historical gate: `docs/agent_execution_r14/R14_E_FINAL_PRODUCTION_EXIT_EVIDENCE_9D9A6F20.md` `R14_E_FINAL_EXIT=HOLD`.
- Source: `se/src/runtimes/agent/resolver.py`, `se/src/runtimes/workflow/runtime.py`, `se/src/runtimes/chat/direct.py`, `se/src/runtimes/agent/adapters/policy.py`, `se/src/runtimes/session/runtime.py`, `se/src/transport/gateway/authentication/middleware.py`, `se/src/transport/gateway/authentication/services/token_service.py`, `se/src/main.py`, `cl/src/ui/bridge.py`.
