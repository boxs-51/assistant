# SYS-11 — Reserved Agent Interconnect & Automation Boundaries

| Field | Value |
| --- | --- |
| ID | AOS2-SYS-11 / v0.1 / 2026-10-29 |
| Status | **RESERVED / NOT OPEN** for AIC/AAT features; this integration note is PROPOSED only |
| Owner | Future AIC and AAT owners; AE/CTX/CAS/Capability maintain independent current authority |
| Code baseline | Local main 858004fae17732f3b388383c28146c12b36ecdb9 |
| Parent | [System Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md), [Cross-System Gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) |

## 1. Present versus planned state

[Agent Interconnect roadmap](../../agent_interconnect/AIC_ROADMAP.md) and [Automation roadmap](../../agent_automation/AAT_ROADMAP.md) explicitly state RESERVED / NOT OPEN; neither is authorization to introduce production AgentInstance, messaging channel, scheduler or automation runner.

The AOS-2 product target is **one logical server Agent**, with many concurrent user-scoped sessions/tasks; it does not require persistent agent_instance_id. Existing agent_id is a definition selector. AE owner_instance_id is an execution lease. Client installation/connection IDs are transport identities. These IDs **must not be conflated**.

## 2. Future owner and trust interfaces (candidate only)

| Candidate object | Proposed owner | Non-goal |
| --- | --- | --- |
| Durable agent_instance_id and lifecycle | AIC | No implicit new DB row for every current AgentDefinition |
| Agent-to-Agent message and result correlation | AIC | No direct arbitrary cross-user delivery |
| Invite/communication grant | AIC/Auth | Not derived from model-provided recipient name |
| Automation schedule/trigger/idempotency | AAT | No hidden background execution in normal Chat |
| Task activation from accepted occurrence | Existing AE | No parallel Task execution engine |
| Per-user automation resource ceiling | UBQ | No unlimited scheduled resource use |
| Agent-private Memory or Asset grant | CTX/CAS reserved | No agent_instance_id fabricated from execution ID |

A future communication request would carry trusted sender/receiver user/instance IDs, envelope version, idempotency key, permissions, expiration and bounded payload; exact DTO is reserved for the relevant owner. A triggered action would create a canonical AE Task only through independently authorized admission, after Auth/Capability/UBQ controls.

## 3. Reserved lifecycle and failure design

**AIC conceptual:** discover permitted recipient → verify invitation/owner permissions → enqueue durable message → correlate ack/result → dedupe on retry. If recipient unavailable or owner changed, hold/reject; do not silently reroute to different user/Agent. Multi-Agent public API compatibility **does not** prove stable interconnect identity exists.

**AAT conceptual:** owner defines trigger with scope/limit → validate schedule and grants → persist occurrence identity → one canonical AE activation per accepted occurrence → record completion/expiry. Duplicate wakeups or worker restart must not create duplicate Tasks, Tool side effects or quota consumption.

**Security:** cross-tenant communication must fail closed; model instructions cannot register permanent timers or auto-grant tools. No trigger can bypass CR-02 dispatch admission, AE idempotency or Context/CAS ownership.

## 4. Negative tests — explicit NOT_OPEN guards

| ID | Test / acceptance |
| --- | --- |
| FUT-01 | Current product Chat does not require agent_instance_id for ordinary session/task |
| FUT-02 | Agent definition name cannot be treated as verified instance identity |
| FUT-03 | owner_instance_id (AE lease) never granted AIC/CTX/CAS user-private authority |
| FUT-04 | User A cannot address user B through future Agent messaging without explicit trusted grant |
| FUT-05 | Duplicate scheduled occurrence/restart would admit at most one AE Task if AAT is eventually released |
| FUT-06 | No production route/worker/scheduler/memory scope inferred solely from a roadmap document |

No runtime tests for unimplemented AIC/AAT can be reported green. Contract-only negative architecture assertions and future test plans are permitted; actual release paths require dedicated owner claim.

## 5. Verification scope and truthful status

**Current verification:** design consistency and negative `NOT OPEN` conditions only. No AIC messaging E2E, scheduler execution or owner-approved AgentInstance persistence can be claimed from this document. If a future implementation opens a stage, the acceptance suite must cover multiple-user isolation, durable duplicate-delivery fences, exact owner invitation, retries after crash and budget-aware Task activation before any production release.

## 5. Dependency / approval / rollback

AIC requires canonical instance identity/authorization, ownership-aware messaging, CTX and CAS scope decisions and separate migration proof. AAT requires durable owner occurrence identity, AE task activation, UBQ budgets, typed retry/expiry and operator approval. Both remain **NOT OPEN** until specifically authorized; nothing in AOS-2 may create a shadow second Agent Loop, timer service or cross-user Memory. Owner runbooks, migrations and cleanup are outside this documentation stage.
