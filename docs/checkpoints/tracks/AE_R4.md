# Agent Execution R4 — Evidence Reconciliation

## 0. Control and decision

| Field | Value |
|---|---|
| Phase | AE-R4: Active Budget / Wait TTL / Deadline Hierarchy |
| Purpose | Historical evidence index and requirement traceability |
| Inventory Git | main@858004fae17732f3b388383c28146c12b36ecdb9 |
| Current-HEAD verification | NOT_REVALIDATED |
| Current exit decision | NOT_CERTIFIED / REVIEW_REQUIRED |
| Production, merge, release | NOT_AUTHORIZED by this record |

## 1. Objective, scope and authority

- Historical roadmap: [Agent Execution Roadmap v2](../../AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md).
- Goal: Make WAITING compatible with durable continuation.
- Scope: evidence inventory, historical source claims, phase requirements and handoff.
- Excludes: production code, release approval, rerunning old tests and changes to old decisions.
- Authorization: checkpoint maintenance and preparatory audit only.

## 2. Acceptance criteria / invariants

| ID | Historical roadmap criterion | Current proof |
|---|---|---|
| R4-G1 | No conflict exists between durable waiting and timeout semantics. | NOT_REVALIDATED |

## 2a. Historical test obligations (not executed here)

| Group | Requirement | Current execution |
|---|---|---|
| Tests | - active budget freezes while WAITING; | NOT_RUN in this pass |
| Tests | - wait TTL expires correctly; | NOT_RUN in this pass |
| Tests | - LONG_RUNNING Agent not killed by tool timeout; | NOT_RUN in this pass |
| Tests | - child budget never exceeds parent; | NOT_RUN in this pass |
| Tests | - process restart reconstructs remaining budget; | NOT_RUN in this pass |
| Tests | - short provider backoff stays RUNNING. | NOT_RUN in this pass |

## 3. Historical artifact evidence

All status and SHA fields are SOURCE-REPORTED. Line references are physical lines in preserved files.

| Artifact | Type | Strict status field and line | Claimed historical SHA and line |
|---|---|---|---|
| [R4_A1_REPRESENTATION_v1_REVIEW.md](../../agent_execution_r4/R4_A1_REPRESENTATION_v1_REVIEW.md) | REVIEW | NOT_EXTRACTED (check original title/body) | L3: 5619e99830c92ceadebae1cfa3df028624437995 |
| [R4_A2_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r4/R4_A2_EXACT_CALLSITE_AUDIT.md) | AUDIT | NOT_EXTRACTED (check original title/body) | L3: 5619e99830c92ceadebae1cfa3df028624437995 |
| [R4_ACTIVE_BUDGET_WAIT_TTL_CONTRACT_FREEZE.md](../../agent_execution_r4/R4_ACTIVE_BUDGET_WAIT_TTL_CONTRACT_FREEZE.md) | CONTRACT_FREEZE | NOT_EXTRACTED (check original title/body) | L5: 5619e99830c92ceadebae1cfa3df028624437995 |
| [R4_ACTIVE_BUDGET_WAIT_TTL_DEADLINE_AUDIT.md](../../agent_execution_r4/R4_ACTIVE_BUDGET_WAIT_TTL_DEADLINE_AUDIT.md) | AUDIT | NOT_EXTRACTED (check original title/body) | L5: 782a3fe64ad740875a4489d2676d29b01cb6178c |
| [R4_COMPLETION.md](../../agent_execution_r4/R4_COMPLETION.md) | COMPLETION | L6: **Status:** `COMPLETE` | L5: 90065c730c33ab3261063183570278d4ea13a424 |
| [R4_COMPLETION_PATCH_MANIFEST.md](../../agent_execution_r4/R4_COMPLETION_PATCH_MANIFEST.md) | COMPLETION | NOT_EXTRACTED (check original title/body) | L4: 91ffb7052c5927a65c9b3bdd4cc847d50a64f29d |
| [R4_EXIT_GATE.md](../../agent_execution_r4/R4_EXIT_GATE.md) | EXIT_GATE | L5: **Status:** `COMPLETE` | L3: 91ffb7052c5927a65c9b3bdd4cc847d50a64f29d |
| [R4_FINAL_AUDIT_AND_COMPLETION_PLAN.md](../../agent_execution_r4/R4_FINAL_AUDIT_AND_COMPLETION_PLAN.md) | COMPLETION | NOT_EXTRACTED (check original title/body) | L4: 91ffb7052c5927a65c9b3bdd4cc847d50a64f29d |

## 4. Historical test/CI evidence

| Artifact | Source-reported test / run excerpt with line | Evidence classification |
|---|---|---|
| [R4_A1_REPRESENTATION_v1_REVIEW.md](../../agent_execution_r4/R4_A1_REPRESENTATION_v1_REVIEW.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R4_A2_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r4/R4_A2_EXACT_CALLSITE_AUDIT.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R4_ACTIVE_BUDGET_WAIT_TTL_CONTRACT_FREEZE.md](../../agent_execution_r4/R4_ACTIVE_BUDGET_WAIT_TTL_CONTRACT_FREEZE.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R4_ACTIVE_BUDGET_WAIT_TTL_DEADLINE_AUDIT.md](../../agent_execution_r4/R4_ACTIVE_BUDGET_WAIT_TTL_DEADLINE_AUDIT.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R4_COMPLETION.md](../../agent_execution_r4/R4_COMPLETION.md) | L78: R4 focused captured command 40 passed, 1 warning; L79: Cross-phase regression 96 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R4_COMPLETION_PATCH_MANIFEST.md](../../agent_execution_r4/R4_COMPLETION_PATCH_MANIFEST.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R4_EXIT_GATE.md](../../agent_execution_r4/R4_EXIT_GATE.md) | L95: 40 passed, 1 warning in 6.37s; L98: 96 passed in 31.23s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R4_FINAL_AUDIT_AND_COMPLETION_PLAN.md](../../agent_execution_r4/R4_FINAL_AUDIT_AND_COMPLETION_PLAN.md) | L35: R4-B2 architecture 6 passed; L36: R4-B2 restart SQLite 3 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |

## 5. Current gates and outstanding evidence

| Gate | State | Required proof |
|---|---|---|
| Source inventory | INVENTORIED | Source links and line references above |
| Contract-to-code parity | NOT_REVALIDATED | Trace current callers, models, migrations and APIs |
| Focused RED-first tests | NOT_RUN | Exact selectors and assertions, recorded against current SHA |
| Real-backend / restart / race | NOT_RUN | Applicable durable SQL, multiworker, transport |
| Exact-HEAD Linux and Windows CI | NOT_RUN | Per-job run IDs, SHA and results |
| Independent acceptance | NOT_RUN | External review and unresolved HOLDs |
| Merge/release | NOT_AUTHORIZED | Explicit owner grant and applicable gates |

**Decision: NOT_CERTIFIED / REVIEW_REQUIRED.** Historical GREEN or completion does not grant current PASS.

## 6. Risk and handoff

- A source status can describe a proposal, sub-slice, repair or final gate; inspect the exact claimed scope before reuse.
- Missing SHA or test fields above mean NOT_EXTRACTED, not necessarily absent from historical source.
- Next: reconcile each gate against current code, focused tests, real backend and approval.
- 2026-11-16: regenerated evidence index, preserved original sources.

- Next: [R5](AE_R5.md).
- Previous: [R3](AE_R3.md).
- Root workflow: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).
