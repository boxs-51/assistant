# Agent Execution R3 — Evidence Reconciliation

## 0. Control and decision

| Field | Value |
|---|---|
| Phase | AE-R3: Execution Lineage |
| Purpose | Historical evidence index and requirement traceability |
| Inventory Git | main@858004fae17732f3b388383c28146c12b36ecdb9 |
| Current-HEAD verification | NOT_REVALIDATED |
| Current exit decision | NOT_CERTIFIED / REVIEW_REQUIRED |
| Production, merge, release | NOT_AUTHORIZED by this record |

## 1. Objective, scope and authority

- Historical roadmap: [Agent Execution Roadmap v2](../../AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md).
- Goal: Separate delegation, retry and fork ancestry.
- Scope: evidence inventory, historical source claims, phase requirements and handoff.
- Excludes: production code, release approval, rerunning old tests and changes to old decisions.
- Authorization: checkpoint maintenance and preparatory audit only.

## 2. Acceptance criteria / invariants

| ID | Historical roadmap criterion | Current proof |
|---|---|---|
| R3-G1 | Execution graph is semantically unambiguous. | NOT_REVALIDATED |

## 2a. Historical test obligations (not executed here)

| Group | Requirement | Current execution |
|---|---|---|
| Tests | - parent/child iteration IDs never collide; | NOT_RUN in this pass |
| Tests | - child checkpoints do not overwrite parent; | NOT_RUN in this pass |
| Tests | - retry does not appear as child delegation; | NOT_RUN in this pass |
| Tests | - fork does not appear as delegation; | NOT_RUN in this pass |
| Tests | - correlation/session/trace propagate correctly. | NOT_RUN in this pass |

## 3. Historical artifact evidence

All status and SHA fields are SOURCE-REPORTED. Line references are physical lines in preserved files.

| Artifact | Type | Strict status field and line | Claimed historical SHA and line |
|---|---|---|---|
| [R3_A1_A3_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r3/R3_A1_A3_EXACT_CALLSITE_AUDIT.md) | AUDIT | NOT_EXTRACTED (check original title/body) | L4: 6099e6ac0226beb14efbade00dc58e5045eee742 |
| [R3_B1_B3_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r3/R3_B1_B3_EXACT_CALLSITE_AUDIT.md) | AUDIT | NOT_EXTRACTED (check original title/body) | L4: d9f0cb389a9def61db8b56dc0b52f6c2960d27d7 |
| [R3_C1_C3_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r3/R3_C1_C3_EXACT_CALLSITE_AUDIT.md) | AUDIT | NOT_EXTRACTED (check original title/body) | L4: d9f0cb389a9def61db8b56dc0b52f6c2960d27d7 |
| [R3_COMPLETION.md](../../agent_execution_r3/R3_COMPLETION.md) | COMPLETION | L3: Trạng thái: **COMPLETE** | L5: 782a3fe64ad740875a4489d2676d29b01cb6178c |
| [R3_D0_D1_D3_v1_REVIEW.md](../../agent_execution_r3/R3_D0_D1_D3_v1_REVIEW.md) | REVIEW | NOT_EXTRACTED (check original title/body) | L4: 340d035b837d8c52d9cf26bff9db9f2678ece964 |
| [R3_EXECUTION_LINEAGE_CONTRACT_FREEZE_V2.md](../../agent_execution_r3/R3_EXECUTION_LINEAGE_CONTRACT_FREEZE_V2.md) | CONTRACT_FREEZE | L905: **Status:** ready for final architecture review; no implementation has been performed. | L4: e5f7898667556b120261663d8c6d712ddb16363d |
| [R3_EXIT_GATE.md](../../agent_execution_r3/R3_EXIT_GATE.md) | EXIT_GATE | L4: **Status:** **COMPLETE — all D0→D3 gates green on 2026-09-20.** | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R3_IMPLEMENTATION_PATCH_PLAN_A1_D3.md](../../agent_execution_r3/R3_IMPLEMENTATION_PATCH_PLAN_A1_D3.md) | PLAN | L8: **Status:** **COMPLETE — A1→D3 EXIT GATE PASS** | L4: e5f7898667556b120261663d8c6d712ddb16363d |

## 4. Historical test/CI evidence

| Artifact | Source-reported test / run excerpt with line | Evidence classification |
|---|---|---|
| [R3_A1_A3_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r3/R3_A1_A3_EXACT_CALLSITE_AUDIT.md) | L12: - focused R2.1: 16 passed;; L13: - full `se/tests + tools + cl/tests`: 471 passed; | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R3_B1_B3_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r3/R3_B1_B3_EXACT_CALLSITE_AUDIT.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R3_C1_C3_EXACT_CALLSITE_AUDIT.md](../../agent_execution_r3/R3_C1_C3_EXACT_CALLSITE_AUDIT.md) | L6: **Observed local gate from user:** B focused `7/7`, compatibility `38/38`, A `3/3`, R0–R2 `9/9`, full regression `481 passed` | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R3_COMPLETION.md](../../agent_execution_r3/R3_COMPLETION.md) | L124: D0/D1 contract 6 passed; L125: D2 real SQLite durable graph 1 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R3_D0_D1_D3_v1_REVIEW.md](../../agent_execution_r3/R3_D0_D1_D3_v1_REVIEW.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R3_EXECUTION_LINEAGE_CONTRACT_FREEZE_V2.md](../../agent_execution_r3/R3_EXECUTION_LINEAGE_CONTRACT_FREEZE_V2.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R3_EXIT_GATE.md](../../agent_execution_r3/R3_EXIT_GATE.md) | L126: 6 passed; L129: 1 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R3_IMPLEMENTATION_PATCH_PLAN_A1_D3.md](../../agent_execution_r3/R3_IMPLEMENTATION_PATCH_PLAN_A1_D3.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |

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

- Next: [R4](AE_R4.md).
- Previous: [R2](AE_R2.md).
- Root workflow: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).
