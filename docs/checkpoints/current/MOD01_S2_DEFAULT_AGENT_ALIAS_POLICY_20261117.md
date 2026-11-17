# MOD-01 S2 — Server-owned default Agent & compatibility alias policy

**Artifact:** MOD01-S2-ADR-001 / design v1.0
**Date:** 2026-11-17 (Asia/Ho_Chi_Minh)
**Inspected source baseline:** 3563cfa148f735ac96bf98b436253d1ac86b612b (MOD-01 S1 final)
**Branch:** design/mod01-s2-default-agent-alias-20261117
**Disposition:** S2_TECHNICAL_POLICY_SELECTED / CROSS_OWNER_FREEZE_PENDING / NO_RUNTIME_CHANGE
**Scope:** product-controlled AGENT Chat default selection and alias compatibility. Task UI handoff is future gated work; public Multi-Agent APIs are untouched.

This is a concrete design decision for S2, NOT a claim that AOS-2 ADR-001/002 has already been signed or that the policy is active. Operator/owner approval, RED-first tests and a separate implementation/cutover gate remain necessary.

Sources: [MOD-00 owner diagram](MOD00_AGENT_CAPABILITY_PERSISTENCE_ARCHITECTURE_20261117.md), [MOD-01 S1 accepted contract](MOD01_AGENT_SELECTION_ROUTING_RED_FIRST_20261117.md), [AOS-2 ADR-001](../../agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md), [AOS-2 ADR-002](../../agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md), [Owner freeze ledger](../../agent_platform/AOS_2_OWNER_REVIEW_AND_FREEZE_READINESS_20261029.md).

## 1. Existing runtime reality, explicitly separate from target

- [GatewayChatRequest](../../../se/src/domain/schemas/request.py) uses agent_enabled to choose AGENT/DIRECT and optional agent_id. Gateway forwards typed request to WorkflowRuntime.
- [AgentResolver](../../../se/src/runtimes/agent/resolver.py) currently selects explicit ID > request metadata.routing.default_agent_id > UNSPECIFIED. The metadata default is an **untrusted client value**, not server policy. S1 rejects malformed selectors and protects missing AgentRuntime, but when both selectors are absent S1 still falls back to DIRECT.
- [WorkflowRuntime](../../../se/src/runtimes/workflow/runtime.py) performs catalog permission-first only when catalog contains the selected definition; legacy lazy registry path needs a consistent target admission decision.
- [LocalSupportLoader](../../../se/src/runtimes/capability/local_support_loader.py) discovers checked-in server-side manifest paths, records catalog AGENT definitions and lazy loads the AgentRegistry. It also coexists with caller registration APIs.
- [Client UIBridge](../../../cl/src/ui/bridge.py) defaults to agent-coordinator, but Gateway Panel supports null selector labelled as fallback to chat_direct. This is CURRENT behavior, not proof of a server default.
- [ConfigSchema](../../../se/src/infrastructure/config/schemas.py) already contains immutable AgentSettings. The future policy belongs under this existing configuration/composition owner, not in a new registry, Agent engine or client-owned metadata.

### Baseline candidate

[Coordinator manifest](../../../agents/v1/coordinator/manifest.json) declares name agent-coordinator; SHA-256 at audit: f983334e88c701743dd28e8992d7158e1e4aeddf202816a7f96b9a4f68ca0456. It lists 13 possible tools (including terminal/file mutation), with empty required_scopes/required_permissions. These lists are **not executable grants**; capability grants, current entitlement, HITL and target admission remain separate enforced owners. The matching instruction content [instruction.md](../../../agents/v1/coordinator/instruction.md) has baseline SHA-256 6da8fb9b83c2060971d115471047c846725f4b7795a706a86f2c04f1cb603d4d. Both manifest and instruction bytes must be version-pinned for promotion. Candidate's approval for a deployment is still a separate owner gate.

## 2. Decisions fixed for S2 design v1

| Decision | Selected S2 contract | Reason |
|---|---|---|
| S2-D01 canonical product definition | Exactly one default definition ID: agent-coordinator **candidate** | Reuses checked-in manifest and existing server AgentRuntime; never a global Agent instance |
| S2-D02 source of authority | Immutable, operator-controlled server policy via existing ConfigSchema.agent and bootstrap; catalog + manifest provenance validation | Client request, model output and metadata cannot pick a privileged alternative |
| S2-D03 alias table | Version 1 allowlist is **empty** | No unreviewed migrations or alias-based privilege widening |
| S2-D04 future alias | Exact name -> same approved canonical definition only, versioned, server maintained; no chaining, wildcard, prefix or specialist remap | Alias is a compatibility spelling, not Agent delegation |
| S2-D05 no selector in AGENT mode | Resolve server default after cutover, never implicit DIRECT | Mode ownership must be explicit |
| S2-D06 explicit and metadata selectors | Both untrusted; normalize and validate **both**. Each supplied non-null selector must equal canonical or resolve through allowlist to canonical | Explicit priority is provenance only; conflicting lower-priority metadata must not silently redirect |
| S2-D07 requested DIRECT | agent_enabled=false remains explicit non-Agent compatibility; no default Agent resolution or capability grant inferred | Preserve current API until separately gated DIRECT tool-loop narrowing |
| S2-D08 public Multi-Agent endpoints | Keep get/list/register/session/task and specialist selectors AS-IS subject to their own guards; do not rewrite assigned_agent_id | Distinct compatibility surface requiring an external caller/deprecation decision |
| S2-D09 enforcement switch | Default deployment remains S1 legacy mode; operator-only ENFORCED mode after staged gates. No request-based opt-in | Migration must be deliberate, reversible for new traffic without double execution |
| S2-D10 runtime ownership | Reuse AgentResolver, WorkflowRuntime, AgentRegistry, LocalSupportLoader, Capability catalog, Auth and AgentRuntime; no second selector/loop/store | DRY, single reasoning authority |

S2 does **not** activate AIC AgentInstance IDs, AAT scheduling, TBO, or agent-private CTX memory. Server default identity is a definition selector, not a user, an execution ID, an instance ID or permission grant.

## 3. Suggested immutable policy shape (design-only, not existing schema)

~~~yaml
agent:
  selection_policy:              # PROPOSED addition to existing AgentSettings
    mode: LEGACY                 # default unchanged until signed rollout
    version: mod01-s2-v1
    canonical_agent_id: agent-coordinator
    canonical_manifest_sha256: f983334e88c701743dd28e8992d7158e1e4aeddf202816a7f96b9a4f68ca0456
    canonical_instruction_sha256: 6da8fb9b83c2060971d115471047c846725f4b7795a706a86f2c04f1cb603d4d
    aliases: {}                  # v1 approved list: EMPTY
    scope: PRODUCT_AGENT_CHAT    # does not rewrite public Multi-Agent API
~~~

This is not valid configuration for today's application: code to parse and enforce it does not exist. The pinned SHA pair is a **baseline source receipt**, not an evergreen hash across releases. Before enforcement, owner must approve the actual source digest/version deployed; if it differs, fail startup/preflight rather than silently accepting another manifest.

Validate the whole operator policy before serving ENFORCED requests: canonical manifest and instruction exist and match declared provenance and both digests; exactly one eligible registered definition; matching catalog kind AGENT and available implementation; no caller-owned duplicate shadows the approved system definition; alias keys are unique, nonempty, trimmed, exact-case, nonwildcard, do not conflict with registered specialist IDs, map directly to this canonical name and have no chain/cycle. Any invalid or missing policy is NOT a reason to fall back to legacy.

Immutable policy generation/revision is captured once at request admission and recorded for evidence. No hot partial alias reload: publish new revision atomically after validation; in-flight executions retain the already resolved canonical definition and existing AE lease/checkpoint authority.

## 4. Resolution and admission sequence for ENFORCED product AGENT

~~~mermaid
flowchart TD
  A["Gateway authenticated Chat request"] --> B{"agent_enabled?"}
  B -->|"false"| DIRECT["Retain explicit DIRECT compatibility"]
  B -->|"true"| P["Snapshot validated server policy generation"]
  P --> C{"Policy and canonical manifest ready?"}
  C -->|"no"| E503["503 default unavailable; terminal error"]
  C -->|"yes"| V["Validate both untrusted selectors"]
  V --> IV{"Invalid type/blank/routing structure?"}
  IV -->|"yes"| E400["400 invalid selector; no side effects"]
  IV -->|"no"| MATCH{"Every supplied selector maps to canonical?"}
  MATCH -->|"no"| E403["403 selector not approved; no fallback"]
  MATCH -->|"yes"| AUTH["Validate server-owned Identity and resource owner"]
  AUTH --> OWN{"Nonempty validated user_id and eligible?"}
  OWN -->|"no"| DENY["403 owner/authorization denial"]
  OWN -->|"yes"| CAT["Authorize current catalog definition BEFORE lazy registry load"]
  CAT --> READY{"Allowed and active?"}
  READY -->|"no"| DENY
  READY -->|"yes"| LOAD["Resolve approved AgentDefinition via existing registry"]
  LOAD --> LOOP["One AgentRuntime; existing Tool/Capability guards"]
~~~

The security boundary is AUTH-owned validated Identity, **never** user_id, organization owner, scopes or default_agent_id supplied by request JSON. For owner-scoped Agent admission, a key-only Identity with no validated user_id is denied even when valid for non-Agent APIs. Catalog absence or disabled/superseded canonical definition denies before registry lazy load. Selecting the Agent does not bypass per-Tool current grants or the still-unproven CR-02 durable L/R entitlement admission fence.

Parsing semantics: omitted/null selector means absent; a supplied non-null empty/whitespace/nonstring selector is malformed (S1 contract). Explicit and metadata selectors are both normalized by trimming whitespace and compared **case-sensitively**. If both are present, both must resolve to the same canonical ID; only then EXPLICIT wins as attribution/provenance. Unknown/mismatching identifiers do not trigger a catalog lookup by attacker-controlled name.

## 5. Failure contract and compatibility changes at cutover

| Condition | Target error/status | Requirement |
|---|---|---|
| Invalid explicit/metadata value or malformed routing object | AGENT_INVALID_SELECTOR / 400 | Typed nonretryable, no raw selector echo |
| Selected name mismatches canonical or approved alias; selector conflict | AGENT_SELECTOR_NOT_APPROVED / 403 | Same nonleaking outward code for unknown and mismatching names |
| Owner-scoped Agent receives validated Identity without user_id | AGENT_OWNER_REQUIRED / 403 | No inferred owner from API key/organization |
| Known selected default denied by current permission | AGENT_NOT_PERMITTED / 403 | Check before lazy load/inference/tool |
| Server default manifest/config/catalog/implementation missing or tampered | AGENT_DEFAULT_UNAVAILABLE / 503 | Fail closed, operationally retryable only after config repair |
| AgentRuntime missing | AGENT_RUNTIME_UNAVAILABLE / 503 | Already implemented in S1 |
| Request AGENT has neither selector and valid policy | none; select canonical | **Intentional cutover** from S1 AGENT_FALLBACK |
| Explicit DIRECT (agent_enabled=false) | keep current DIRECT contract | No implicit Agent escalation or forced Agent selection |

Before the HTTP/SSE stream opens, return typed HTTP error where possible. If stream already started, publish exactly one correlated terminal failure with code/domain/retryable and one DONE; never hang while waiting for model or silently output a DIRECT response. Do not leak unknown IDs, manifest paths, token contents, user metadata, alias policy internals or cross-owner data. Response may expose canonical agent_id and policy version only after successful admission to that owner.

In CURRENT S1, unknown selected names return AGENT_NOT_FOUND/404 and no selector triggers AGENT_FALLBACK. ENFORCED's selector-not-approved/403 and no-selector canonical routing are intentional API behavior changes: require versioned client acceptance, documented migration and rollback.

## 6. Alias lifecycle, compatibility and rollback

- **v1 aliases = empty.** Do not pre-add invented aliases such as agent-default, old-agent, reviewer or researcher. Any future alias row must include migration owner, source client evidence, version, expiration/removal gate, exact canonical target, and tests proving grant equivalence.
- Alias keys cannot collide with another existing Agent definition, including agent-command-reviewer and agent-web-researcher. A specialized definition remains a specialized public API selector; product Chat does not silently remap it to coordinator or authorize it.
- Client UI: in ENFORCED, label null option as "Use server default Agent" and present effective approved ID from authenticated server-owned discovery, not from a hardcoded client assumption. Explicit DIRECT remains a separate, intentionally selected mode; LOCAL_OFFLINE remains compatible until separately deprecated.
- Product UI Task path must eventually use same canonical choice and existing Task/Execution lifecycle, but **do not** rewrite persisted assigned_agent_id in public /v1/multi-agent endpoints in this slice.
- Rollout: LEGACY (current S1) -> opt-in isolated ENFORCED test lane -> owner-reviewed enablement for new requests. No dual dispatch. Record policy revision per request and keep stable across task/resume.
- Rollback: stop admitting new ENFORCED requests; drain or explicitly settle in-flight outcomes using existing AE ownership; restore LEGACY **only through operator revision switch**, not automatically on a denied request or misconfiguration. Do not roll back by replaying tools, rewriting Task IDs or reverting SQL schema (none is proposed).

### Risk and mitigations

| Risk | Severity | Mitigation |
|---|---|---|
| User expects no selector -> DIRECT; ENFORCED now runs Agent | HIGH compatibility | Versioned policy rollout and UI label change, client caller inventory |
| Coordinator tools include file.write/terminal.run | HIGH security | No implied grants from manifest/alias; current Capability/HITL checks and CR-02 independent gate |
| Existing registry/caller-defined Agent bypasses catalog authorization | HIGH security | Reject absent/disabled catalog definition, bind approved system provenance before lazy load |
| Key-only identity has no user_id | HIGH owner | 403 pre-model/context, no org owner substitution |
| Stream already open when authorization fails | HIGH reliability | Correlated terminal SSE vs silent timeout; HTTP nonstream parity |
| Alias collisions across definitions; policy config edited live | MED/HIGH | Validate full immutable config before publish; no chain, wildcard or hot half-reload |
| Client LOCAL_OFFLINE and Multi-Agent compatibility | MED/HIGH | Keep public surfaces and rollback, separate migration/deprecation stage |
| Per-request extra lookups | MED performance | O(1) immutable alias matching; reuse current catalog/authorization ports, benchmark focused path |

## 7. Design choices considered

1. Use the client-supplied metadata default as authority: REJECTED (untrusted, changes Agent identity).
2. Hardcode agent-coordinator into WorkflowRuntime: REJECTED (no owner-approved deployment control/version and poor rollback).
3. One immutable server-owned candidate with empty alias set, reuse existing AgentResolver/registry, explicit ENFORCED gate: **SELECTED**.
4. Introduce a new Agent registry, separate service, persistent AgentInstance or migrate all public endpoints: REJECTED for S2 (duplicate owners and excessive risk).

## 8. RED-first implementation plan and acceptance

| Step | Operation | Test/exit gate |
|---|---|---|
| S2-0 | Owner reviews D00-01/D00-02 and this contract, signs canonical manifest SHA, policy version and product Chat scope | S2 design approval only; AOS-2 wider freeze remains separate |
| S2-1 | RED contract tests for selector decisions, errors, aliases, malformed/default, unauthorized/ownerless, stream/nonstream | [Scenario matrix](MOD01_S2_SELECTION_ACCEPTANCE_MATRIX_20261117.csv), all RED for absent behavior |
| S2-2 | Extend existing immutable ConfigSchema.agent with typed policy, fail-fast validation; wire via current composition root | No new global singleton/parser, no fallback on config error |
| S2-3 | Reuse AgentResolver for both selectors, server canonical and alias lookups; migrate WorkflowRuntime via existing ports | No second Agent loop; permission before lazy load, no API request-granted default |
| S2-4 | Reuse Gateway event/response mapping; update Client UI label/discovery only for ENFORCED | HTTP/SSE terminal failures, explicit DIRECT/LOCAL_OFFLINE parity |
| S2-5 | Focused contract/negative tests, latency/SQL baseline, then isolated end-to-end; only later combined restart/multiworker | No hidden tool effect, current owner, no unresolved CR-02 release bypass |
| S2-6 | Independently audit exact commit; operator enables policy for new traffic after gates | Immutable generation readback and controlled rollback; Main untouched until separate authorization |

### HOLD / independent gates

- D00-01 design choice is now concrete for review; **operator acceptance of candidate SHA and runtime enablement remains pending**. D00-02 compatibility/deprecation decisions remain separate.
- AOS-2 ADR-001/002, Auth key-only owner denial, Gateway terminal error semantics, Capability CR-02 grant ordering, R14 final release evidence and external consumer parity are **NOT automatically closed** by this S2 design.
- This design does not change source, run an integration campaign or claim production acceptance. Client-facing cutover and any default permission elevation require their own explicit approval.

[Action checkpoint](MOD01_S2_POLICY_ACTION_20261117.md) | [41-case oracle matrix](MOD01_S2_SELECTION_ACCEPTANCE_MATRIX_20261117.csv) | [Reproducible matrix generator](../../../tools/generate_mod01_s2_oracles.py) | [S1 RED-first report](MOD01_AGENT_SELECTION_ROUTING_RED_FIRST_20261117.md).
