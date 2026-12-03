# AOS-2 — Session Goal, Tool Risk Scanner and HITL V2
ID: AOS-2-ADR-004 | Version 1.0 | 2026-12-03 (+07)
Owner: Personal AI Server | Author: development architecture assistant
Baseline: d4c8017940ff4e9454ea87053b54f52da12264e6
Status: OWNER-APPROVED DESIGN DIRECTION / DOCS ONLY / detailed implementation and independent review pending / RELEASE HOLD / ENFORCED OFF.

## 1. Decision and scope
Owner requested persistent Session Goals with acceptance criteria and direct Agent/User CRUD; advisory scanning of Agent Tool calls with concise description, detailed description and risk, using Session/User restrictions; three user-selected HITL confirmation modes. Owner explicitly approved the proposed design and requested this ADR, architecture, roadmap and checkpoint update. This is the development target, not current behavior or release authorization. [ADR-003](AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) remains the online convergence baseline. Reuse existing AgentRuntime, CapabilityRuntime, ContextBuilder, SQL UoW and Client HITL. No second Agent loop, new microservice, external framework or broad rewrite. Existing Task/Goal distinction, legacy compatibility and offline scope remain intact. [Development authority](../checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md) still applies.

## 2. AS-IS source observations
| ID | Source at baseline | Observation |
|---|---|---|
| GRH-A01 | cl/src/hitl/risk_analyzer.py:4-10 | Metadata/regex classifier, fallback MEDIUM; constitution stored but not used in evaluation |
| GRH-A02 | cl/src/hitl/hitl_manager.py:12-22 | LOW and MEDIUM auto-pass; not new three-level policy |
| GRH-A03 | cl/src/core/local_capability_executor.py:38-67 | Local schema check, scanner, consent, dispatch |
| GRH-A04 | cl/src/core/tool_executor.py:250-265,350 | Legacy separate risk and mid-call confirmation |
| GRH-A05 | cl/src/ui/hitl.py:27-48,83-120 | ID-bound pending response, timeout/cancel |
| GRH-A06 | se/src/runtimes/agent/tool_execution/coordinator.py:46,114-160 | Batch/retry/duplicate fingerprint coordination |
| GRH-A07 | se/src/runtimes/capability/contracts/definition.py:35-40,75-95; capability/runtime.py:1414 | Typed effects, scopes, idempotency and dispatch boundary |
| GRH-A08 | se/src/infrastructure/storage/services/personal_memory_read.py:169-174; agent/contracts/context.py:59 | Owner/revision-scoped selection precedent; optional Task |
| GRH-A09 | tracked se/src and cl/src Python literal scan | zero goal_id and acceptance_criteria references; not proof against differently named functionality |

Static observations only, no fresh runtime test. Re-audit all direct, nested, internal, MCP, remote and offline call sites before consolidation. Existing client scanner is reusable behavior, not a server-wide approval authority.

## 3. Conceptual target
```mermaid
flowchart TD
 U[User / Client] --> G[Gateway / trusted Identity]
 G --> A[AgentRuntime]
 G --> GS[GoalService]
 A --> GS
 GS --> C[ContextBuilder: active Goal snapshot]
 C --> A
 A --> T[ToolExecutionCoordinator]
 T --> V[Validate and resolve target]
 V --> R[Tool Risk Scanner: advisory only]
 P[User / Session restrictions and HITL policy] --> R
 R --> H[HITL V2 consent]
 P --> H
 U --> H
 H --> B[CapabilityRuntime: fresh authority]
 B --> D[Server / Client / MCP dispatch]
 D --> A
 GS --> S[Existing SQL UoW]
 R --> S
 H --> S
 B --> S
```
GoalService owns goal lifecycle; Context projects a bounded revision snapshot, not canonical truth. Scanner produces a report only; HITL interprets Owner consent; CapabilityRuntime/host retain hard checks and effect ownership. SQL persists Goal, evidence, policy, report and approval provenance. Agent cannot convert tool output/prompt text into authority. Non-tool user operations retain their existing authorization.
## 4. Goal System (requirements G01-G08)
- G01: Session-scoped durable Goals, multiple allowed; explicit active selection/priority when several are active. Survive restart, compaction, multiple turns, taskless and Task executions. No implicit perpetual background loop.
- G02: Fields: goal_id, owner_user_id (trusted), session_id, title, objective, status, revision, created_by actor, timestamps, constraints, acceptance_criteria (stable criterion ID, description, state, evidence refs). Optional task/execution links; Goal is not Task, Memory or prompt.
- G03: Lifecycle DRAFT -> ACTIVE -> VERIFYING -> COMPLETED; ACTIVE <-> PAUSED; CANCELLED and soft DELETED terminal, explicit authorized reopen for completed/cancelled subject to lifecycle design. Failed verification returns ACTIVE. Delete hides live Goal, keeps audit and evidence; do not cascade destructive deletion or silently cancel tasks.
- G04: Shared GoalService for User HTTP and Agent capability adapters. Owner/session scoped authorization, expected revision/CAS, idempotency and typed not-found/conflict errors; no foreign read/write, no caller-supplied Owner authority.
- G05: User and Agent may create/read/edit/delete/complete/reopen within granted scope. Agent cannot erase user constraints, fabricate evidence, silently weaken acceptance criteria or redefine an Owner-approved objective to claim success. User-approved change authority and actor provenance enforced; exact field-level rule in detailed design.
- G06: Evidence references verified existing turn, invocation, execution, artifact or user attestation; distinguish reported vs verified. Completion checks every required criterion at current revision; modifications invalidate affected verification, never auto-complete from model text.
- G07: ContextBuilder loads bounded active Goal/revision/criteria/progress; refresh on next turn and defined safe points; stale mutation fails. Goal content is data, not higher-priority instructions or capability grant.
- G08: Persist using existing SQL UoW and scoped repositories; SQLite first, PG compatible. No new datastore. Additive isolated migration only after phase design; no live migration.

### Proposed API surface (names subject to contract review)
| User HTTP | Agent capability |
|---|---|
| POST /sessions/{id}/goals | goal.create |
| GET /sessions/{id}/goals | goal.list |
| GET /goals/{id} | goal.get |
| PATCH /goals/{id} | goal.update |
| DELETE /goals/{id} | goal.delete |
| POST /goals/{id}/evidence | goal.add_evidence |
| POST /goals/{id}/complete | goal.complete |
| POST /goals/{id}/reopen | goal.reopen |

Both use same service and authorization; Agent mutations are Tool calls subject to scanner/HITL. User direct CRUD is not an Agent Tool call. Pagination, field lengths, revision schema and exact table design pending.
## 5. Advisory Tool Risk Scanner (S01-S07)
- S01: Scan every proposed Agent Tool call, including batch members, nested Agent/Skill/MCP calls and retries where effective target/args/authority changes. Validate/resolve safely before scan; invalid or unauthorized calls are denied by existing policy, not Scanner. Record invalid proposal with available risk information without dispatch. No recursive scanning loop for scanner itself.
- S02: Input: normalized typed arguments, capability ID/version/effects/idempotency, resolved target, invocation/execution/turn, active Goal, owner/session restriction revision and bounded relevant context. Treat metadata and model/tool text as untrusted.
- S03: Output: assessment_id, invocation_id, summary (short), description (detail), risk_level LOW/MEDIUM/HIGH/CRITICAL/UNKNOWN, risk_factors, affected_resources, matched_restrictions, confidence, assessment_status, policy/context/target fingerprints and analyzer version. No allow/deny/approved field or execute/mutate method.
- S04: Hybrid: reuse RiskAnalyzer heuristics as baseline, deterministic schema/effect/target/argument analysis first; context-aware matching; optional bounded semantic analysis only when necessary. No additional inference for ordinary deterministic cases. Unknown/timeout yields explicit UNKNOWN/incomplete report; do not claim LOW or silently skip logging.
- S05: Read-only is not automatically LOW (secrets, external transfer); nested/compound/dynamic actions are uncertain until understood. Detect user restrictions and explain conflicts, not enforce them via scanner. Assess actual resolved operation, not name alone.
- S06: Minimize/redact sensitive data in report/log/UI and any optional semantic inference; no secrets or private raw context sent externally without existing authorization. No Tool capabilities in semantic analyzer.
- S07: Bind report to canonical invocation fingerprint, tool version, resolved target, restriction and policy revisions. Reuse report only for identical current inputs. Re-scan changes; preserve immutable audit with bounded retention and authorized retrieval. Scanner never blocks/grants/executes or changes arguments.

### Restrictions
User-scope persistent preferences plus Session-scope constraints; authenticated Owner confirms create/update/delete. Agent may propose, not silently authorize or override. Context extraction is advisory until confirmed. Versioned structured restrictions, provenance and priority; show conflicts and source references. Both scopes visible; session rule cannot silently weaken a user rule. Advisory restriction mismatch raises risk (at least MEDIUM proposed) and explains conflict; no automatic denial by scanner. Actual mandatory grants/security rules remain separate, enforced by existing authority. Exact conflict representation and policy precedence to be tested in UAR-02B.
## 6. HITL V2 (H01-H08)
Owner-selected policy controls confirmation only; no expansion of Tool access. Level 2 is approved design default for new V2 settings, not a silent migration of existing grants. Level 3 is explicit opt-in, scoped and revocable. Agent cannot set or escalate mode. User/session precedence must be explicit; session overrides cannot silently widen a user-level consent scope.

| Risk | L1 ALWAYS_ASK | L2 RISK_BASED | L3 AUTO_APPROVE |
|---|---|---|---|
| LOW | ASK | AUTO | AUTO |
| MEDIUM | ASK | ASK | AUTO |
| HIGH | ASK | ASK | AUTO |
| CRITICAL | ASK | ASK | AUTO |
| UNKNOWN/incomplete | ASK | ASK | AUTO |
| Scanner report/audit | YES | YES | YES |

AUTO means no per-call risk-based confirmation, not bypassing auth, schema, target, budget, sandbox, provider/host security or explicitly required independent consent. A valid active grant is required. Level 3 still displays/records risk and allows user cancellation; not a blanket grant. Restrictions designated advisory do not silently become a hard block in L3. If a user explicitly sets mandatory confirmation, it belongs to separate consent/authority settings, not scanner.

- H01: One server-owned consent decision contract for online Agent calls; reuse client HITLManager/UI as presentation and authenticated local-host enforcement. Avoid duplicate dialogs for the same consent. Existing local safety guard and mid-action confirmation retained where independently required.
- H02: Record manual approval/rejection or pre-authorized decision with actor, scope, policy revision, timestamp and expiry; never attribute auto decision to a fresh click.
- H03: Approval binds exact owner/session/execution/invocation, canonical args fingerprint, tool version, target, assessment ID, policy/grant revision. Mismatch or changed inputs require fresh assessment/consent as applicable.
- H04: Missing UI, silence, timeout, cancel, disconnect never interpreted as approval for ASK. Reuse durable WAITING/checkpoint/lease, no unbounded lock; authenticated reconnect response only for matching pending request.
- H05: Immediately before dispatch revalidate actual capability authorization, grant freshness, target, approval and cancellation; no time-of-check bypass. Revoked consent denies dispatch through consent/authority, not scanner.
- H06: Duplicate approval/response/replay idempotent; no repeated side effects. Uncertain effect reconciled through existing InvocationStore/recovery, not blind retry.
- H07: UI shows short description, detailed expandable action, risk factors, restriction matches, target, mode and current decision. Render untrusted text safely; redact secrets; use approval ID and cancellation existing controls.
- H08: Preserve offline compatibility and existing hard guards. Migrate online call sites with parity tests; no lower legacy confirmation threshold until explicit V2 configuration. User can revoke/change settings; future calls use current revision, pending grants invalidated as appropriate. No retroactive claim that a completed effect was cancelled.
## 7. Roadmap integration and acceptance
Parent UAR stages remain; next UAR-01 unchanged. Goal and restriction contracts enter context stages, scanner and consent enter capability stages. UAR-02 and UAR-03 parents retain all ADR-003 parity work; their subphases are not substitutes.

| Slice | Scope | Dependencies / exit |
|---|---|---|
| UAR-02A | GoalService, CRUD, evidence, durable context | UAR-01 and base UAR-02; GA01-GA04 |
| UAR-02B | User/Session restrictions and versioned projection | UAR-02 context; GA07 |
| UAR-03A | Advisory scanner shared contract/callers | UAR-01, UAR-02A/B contract; GA05-GA09 |
| UAR-03B | HITL V2 policy and UI/host integration | UAR-03A; GA10-GA12 |
| UAR-03C | Durable approval/replay/cancel/reconnect | UAR-03B; GA13-GA14 |
| UAR-04..07 | Canonical turn, cutover, Client, remove DIRECT | All affected parity gates; no bypass |
| UAR-08 | Exact candidate composed acceptance | U01-U15 plus GA01-GA14 |

| ID | RED-first acceptance oracle (not run) |
|---|---|
| GA01 | Goal survives restart and context compaction; no background loop |
| GA02 | User/Agent CRUD scoped; cross-owner/session denial; soft-delete history |
| GA03 | Revision conflicts and stale context do not lose edits |
| GA04 | Completion needs current criterion evidence; reject fabricated/stale evidence |
| GA05 | Each proposed Tool call has report, including batch/nested/retry coverage |
| GA06 | Summary/detail/risk and uncertainty; deterministic and semantic fallback |
| GA07 | Both restriction scopes, provenance/revocation; Agent cannot self-authorize |
| GA08 | Scanner has no dispatch/decision capability; privacy and injection controls |
| GA09 | Fingerprint mismatch re-scans; no duplicate or bypass in batch |
| GA10 | 3x5 mode/risk matrix incl UNKNOWN, default L2 and explicit L3 scope |
| GA11 | Exact invocation/args/target/version-bound consent; changed args invalid |
| GA12 | User-only policy change; revocation, independent mandatory checks in L3 |
| GA13 | Timeout/cancel/disconnect/reconnect and stale/double response |
| GA14 | Resume/retry uncertain outcome and no duplicated external side effects |

Use isolated SQLite and deterministic fake provider/tool fixtures first, signed HTTP/SSE, TCP/WS, race/replay and adversarial input. Preserve U01-U15 and Task regressions. Existing PS goals unchanged. Quantify latency and report retention in phase design; no runtime PASS asserted.
## 8. Alternatives, failure modes and review
Chosen: durable GoalService rather than prompt-only goals (compaction loses authority); shared advisory scanner rather than block-capable classifier (user owns consent); three modes over existing lifecycle rather than second approval engine. Goal evidence remains distinct from progress narrative. No graph framework or autonomous planner required.
Risk: overbroad L3 grants, prompt injection, inconsistent remote target, lost approvals, secret egress, semantic cost and stale goal revisions. Mitigations above are design obligations, not verified controls. Each slice RED-first, local commit/checkpoint, isolated rollback; do not replay unknown effects or destructively revert durable schema. If parity fails, keep existing restricted compatibility behavior; no second online inference loop fallback. Detailed schema, route prefix, retention, mode precedence, grant lifetime, scanner placement and independent review remain open until phase gates.

Research references from prior design discussion (not newly fetched in this documentation task): [OpenAI Agents SDK HITL](https://openai.github.io/openai-agents-python/human_in_the_loop/), [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [MCP Tool annotations](https://modelcontextprotocol.io/specification/2025-06-18/server/tools), [OWASP MCP Security](https://cheatsheetseries.owasp.org/cheatsheets/MCP_Security_Cheat_Sheet.html). Patterns only: explicit approval, durable pause/resume, untrusted metadata and exact consent binding. No dependency added, no external evidence of local implementation.

[ADR-004 checkpoint](../checkpoints/current/AOS2_ADR004_GOAL_RISK_HITL_20261203.md) | [PS roadmap](../checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md).
