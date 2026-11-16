# Agent Execution R8 — Evidence Reconciliation

## 0. Control and decision

| Field | Value |
|---|---|
| Phase | AE-R8: Normalized TaskBranch Persistence + Branch Context + FORK |
| Purpose | Historical evidence index and requirement traceability |
| Inventory Git | main@858004fae17732f3b388383c28146c12b36ecdb9 |
| Current-HEAD verification | NOT_REVALIDATED |
| Current exit decision | NOT_CERTIFIED / REVIEW_REQUIRED |
| Production, merge, release | NOT_AUTHORIZED by this record |

## 1. Objective, scope and authority

- Historical roadmap: [Agent Execution Roadmap v2](../../AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md).
- Goal: Introduce true Task branches after execution/resume safety is stable.
- Scope: evidence inventory, historical source claims, phase requirements and handoff.
- Excludes: production code, release approval, rerunning old tests and changes to old decisions.
- Authorization: checkpoint maintenance and preparatory audit only.

## 2. Acceptance criteria / invariants

| ID | Historical roadmap criterion | Current proof |
|---|---|---|
| R8-G1 | Fork is safe, isolated and durable. | NOT_REVALIDATED |

## 2a. Historical test obligations (not executed here)

| Group | Requirement | Current execution |
|---|---|---|
| Tests | - two branches run independently; | NOT_RUN in this pass |
| Tests | - branch-local message isolation; | NOT_RUN in this pass |
| Tests | - fork from unsafe checkpoint rejected; | NOT_RUN in this pass |
| Tests | - unknown side-effect blocks fork; | NOT_RUN in this pass |
| Tests | - TaskBudget limits enforced; | NOT_RUN in this pass |
| Tests | - original branch remains immutable after fork. | NOT_RUN in this pass |

## 3. Historical artifact evidence

All status and SHA fields are SOURCE-REPORTED. Line references are physical lines in preserved files.

| Artifact | Type | Strict status field and line | Claimed historical SHA and line |
|---|---|---|---|
| [R8_0_HEAD_AUDIT_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md](../../agent_execution_r8/R8_0_HEAD_AUDIT_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md) | CONTRACT_FREEZE | L9: **Status:** **AUDIT / CONTRACT FREEZE CANDIDATE — NO R8 IMPLEMENTATION YET** | L5: a55e4fd2a20ddccbd227e770d26fae72e33bc88e |
| [R8_A_COMPLETION.md](../../agent_execution_r8/R8_A_COMPLETION.md) | COMPLETION | L8: **Status:** **R8-A CLOSED / GREEN** | L5: bb20cd8a7a52792aab40d187c0a528578f9da5ac |
| [R8_A_EXACT_BOUNDARY_CONTRACT_FREEZE_92857439.md](../../agent_execution_r8/R8_A_EXACT_BOUNDARY_CONTRACT_FREEZE_92857439.md) | CONTRACT_FREEZE | L9: **Status:** FROZEN FOR IMPLEMENTATION | L5: 92857439c004992a07f240e6efd8c6c801def634 |
| [R8_B_COMPLETION.md](../../agent_execution_r8/R8_B_COMPLETION.md) | COMPLETION | L8: **Status:** **R8-B CLOSED / GREEN** | L6: afd19b4d82cd762e7e17efdc9b3192b2dba382ac |
| [R8_B_EXACT_BOUNDARY_CONTRACT_FREEZE_7B2442C1.md](../../agent_execution_r8/R8_B_EXACT_BOUNDARY_CONTRACT_FREEZE_7B2442C1.md) | CONTRACT_FREEZE | L9: **Status:** **CONTRACT FROZEN / NOT IMPLEMENTED** | L5: 7b2442c1c9608575c7452dc00a083f32cebfbee7 |
| [R8_C_COMPLETION.md](../../agent_execution_r8/R8_C_COMPLETION.md) | COMPLETION | L8: **Status:** **R8-C CLOSED / GREEN** | L6: d2282284e5384b4915bc02a8d9d61077b9a605da |
| [R8_C_EXACT_BOUNDARY_CONTRACT_FREEZE_832A8816.md](../../agent_execution_r8/R8_C_EXACT_BOUNDARY_CONTRACT_FREEZE_832A8816.md) | CONTRACT_FREEZE | L9: **Status:** **CONTRACT FROZEN / NOT IMPLEMENTED** | L5: 832a881695b5d38c14c05b0f2a7ea72317d8f1f3 |
| [R8_D_ATOMIC_FORK_CONSUME_CONTRACT_FREEZE_5D38D200.md](../../agent_execution_r8/R8_D_ATOMIC_FORK_CONSUME_CONTRACT_FREEZE_5D38D200.md) | CONTRACT_FREEZE | L10: **Status:** **CONTRACT FROZEN / NOT IMPLEMENTED** | L5: 5d38d200383646f1131a00acb3632922c82c144d |
| [R8_D_COMPLETION.md](../../agent_execution_r8/R8_D_COMPLETION.md) | COMPLETION | L7: **Status:** **R8-D CLOSED / GREEN** | L5: 1fa71f1001972565c2bc07efeb6e846ccbdf3ae7 |
| [R8_E_BRANCH_CONTEXT_RUNTIME_HANDOFF_CONTRACT_FREEZE_1FA71F10.md](../../agent_execution_r8/R8_E_BRANCH_CONTEXT_RUNTIME_HANDOFF_CONTRACT_FREEZE_1FA71F10.md) | CONTRACT_FREEZE | L10: **Status:** **CONTRACT FROZEN / NOT IMPLEMENTED** | L5: 1fa71f1001972565c2bc07efeb6e846ccbdf3ae7 |
| [R8_E_COMPLETION.md](../../agent_execution_r8/R8_E_COMPLETION.md) | COMPLETION | L9: **Status:** **R8-E0→E7 CLOSED / GREEN** | L6: 73a47b2c9f89a0bc86143a44a8218c1355acc645 |
| [R8_F_COMPLETION.md](../../agent_execution_r8/R8_F_COMPLETION.md) | COMPLETION | L10: **Status:** **R8-F0→F7 CLOSED / GREEN** | L6: a723337b7b3104beae4728c1b0f1f534c3de807f |
| [R8_F_EXECUTION_ACTIVATION_CONTROL_PLANE_CONTRACT_FREEZE_79A1CB3C.md](../../agent_execution_r8/R8_F_EXECUTION_ACTIVATION_CONTROL_PLANE_CONTRACT_FREEZE_79A1CB3C.md) | CONTRACT_FREEZE | L10: **Status:** **CONTRACT FROZEN / NOT IMPLEMENTED** | L5: 79a1cb3c8d91b4a29bbfbf5b1658048de061694a |
| [R8_G_COMPLETION.md](../../agent_execution_r8/R8_G_COMPLETION.md) | COMPLETION | L7: **Status:** **IMPLEMENTATION / EXIT-GATE EVIDENCE GREEN — FINAL CROSS-AUDIT PENDING** | L5: 0c519287769377fd9b5ce24acf66daf6919342b4 |
| [R8_G_EXIT_GATE_CONTRACT_FREEZE_0C519287.md](../../agent_execution_r8/R8_G_EXIT_GATE_CONTRACT_FREEZE_0C519287.md) | EXIT_GATE | L7: **Status:** **G0 FROZEN / NO PRODUCTION CODE** | L5: 0c519287769377fd9b5ce24acf66daf6919342b4 |

## 4. Historical test/CI evidence

| Artifact | Source-reported test / run excerpt with line | Evidence classification |
|---|---|---|
| [R8_0_HEAD_AUDIT_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md](../../agent_execution_r8/R8_0_HEAD_AUDIT_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md) | L68: Linux: 791 passed, 1 skipped, 14 warnings; L69: Windows client: 68 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_A_COMPLETION.md](../../agent_execution_r8/R8_A_COMPLETION.md) | L134: 40 passed; L141: 801 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_A_EXACT_BOUNDARY_CONTRACT_FREEZE_92857439.md](../../agent_execution_r8/R8_A_EXACT_BOUNDARY_CONTRACT_FREEZE_92857439.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R8_B_COMPLETION.md](../../agent_execution_r8/R8_B_COMPLETION.md) | L387: 40 passed in 1.36s; L394: 819 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_B_EXACT_BOUNDARY_CONTRACT_FREEZE_7B2442C1.md](../../agent_execution_r8/R8_B_EXACT_BOUNDARY_CONTRACT_FREEZE_7B2442C1.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R8_C_COMPLETION.md](../../agent_execution_r8/R8_C_COMPLETION.md) | L294: 846 passed; L318: 40 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_C_EXACT_BOUNDARY_CONTRACT_FREEZE_832A8816.md](../../agent_execution_r8/R8_C_EXACT_BOUNDARY_CONTRACT_FREEZE_832A8816.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R8_D_ATOMIC_FORK_CONSUME_CONTRACT_FREEZE_5D38D200.md](../../agent_execution_r8/R8_D_ATOMIC_FORK_CONSUME_CONTRACT_FREEZE_5D38D200.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R8_D_COMPLETION.md](../../agent_execution_r8/R8_D_COMPLETION.md) | L73: 25 passed, 4 warnings in 6.27s; L93: 879 passed, 1 skipped, 40 warnings in 80.70s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_E_BRANCH_CONTEXT_RUNTIME_HANDOFF_CONTRACT_FREEZE_1FA71F10.md](../../agent_execution_r8/R8_E_BRANCH_CONTEXT_RUNTIME_HANDOFF_CONTRACT_FREEZE_1FA71F10.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R8_E_COMPLETION.md](../../agent_execution_r8/R8_E_COMPLETION.md) | L185: 73 passed, 17 warnings in 15.96s; L209: 891 passed, 1 skipped, 43 warnings in 94.09s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_F_COMPLETION.md](../../agent_execution_r8/R8_F_COMPLETION.md) | L313: 934 passed, 1 skipped, 43 warnings in 104.98s; L325: 68 passed in 8.12s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_F_EXECUTION_ACTIVATION_CONTROL_PLANE_CONTRACT_FREEZE_79A1CB3C.md](../../agent_execution_r8/R8_F_EXECUTION_ACTIVATION_CONTROL_PLANE_CONTRACT_FREEZE_79A1CB3C.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R8_G_COMPLETION.md](../../agent_execution_r8/R8_G_COMPLETION.md) | L381: tests: 141 passed, 31 warnings in 36.56s; L395: tests: 945 passed, 1 skipped, 43 warnings in 103.01s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R8_G_EXIT_GATE_CONTRACT_FREEZE_0C519287.md](../../agent_execution_r8/R8_G_EXIT_GATE_CONTRACT_FREEZE_0C519287.md) | L58: 934 passed, 1 skipped, 43 warnings; L61: 68 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |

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

- Next: [R9](AE_R9.md).
- Previous: [R7](AE_R7.md).
- Root workflow: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).
