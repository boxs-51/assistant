# Agent Execution R6 — Evidence Reconciliation

## 0. Control and decision

| Field | Value |
|---|---|
| Phase | AE-R6: Remote Invocation Reconciliation / Idempotency |
| Purpose | Historical evidence index and requirement traceability |
| Inventory Git | main@858004fae17732f3b388383c28146c12b36ecdb9 |
| Current-HEAD verification | NOT_REVALIDATED |
| Current exit decision | NOT_CERTIFIED / REVIEW_REQUIRED |
| Production, merge, release | NOT_AUTHORIZED by this record |

## 1. Objective, scope and authority

- Historical roadmap: [Agent Execution Roadmap v2](../../AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md).
- Goal: Solve remote side-effect ambiguity before general continuation and branching.
- Scope: evidence inventory, historical source claims, phase requirements and handoff.
- Excludes: production code, release approval, rerunning old tests and changes to old decisions.
- Authorization: checkpoint maintenance and preparatory audit only.

## 2. Acceptance criteria / invariants

| ID | Historical roadmap criterion | Current proof |
|---|---|---|
| R6-G1 | No automatic duplicate side effect after connection loss. | NOT_REVALIDATED |

## 2a. Historical test obligations (not executed here)

| Group | Requirement | Current execution |
|---|---|---|
| Tests | - disconnect before dispatch; | NOT_RUN in this pass |
| Tests | - disconnect during tool; | NOT_RUN in this pass |
| Tests | - side effect finished/result lost; | NOT_RUN in this pass |
| Tests | - same-process reconnect; | NOT_RUN in this pass |
| Tests | - CL process restart; | NOT_RUN in this pass |
| Tests | - idempotent replay; | NOT_RUN in this pass |
| Tests | - deduplicated replay; | NOT_RUN in this pass |
| Tests | - non-idempotent unknown outcome blocked. | NOT_RUN in this pass |

## 3. Historical artifact evidence

All status and SHA fields are SOURCE-REPORTED. Line references are physical lines in preserved files.

| Artifact | Type | Strict status field and line | Claimed historical SHA and line |
|---|---|---|---|
| [R6_A_COMPLETION.md](../../agent_execution_r6/R6_A_COMPLETION.md) | COMPLETION | L3: **Status:** COMPLETE | L5: 6770ab09badf4c3f7ab3ccb0abab1bd065047eb3 |
| [R6_A_EXIT_GATE.md](../../agent_execution_r6/R6_A_EXIT_GATE.md) | EXIT_GATE | L5: **Status:** COMPLETE | L3: 6b3ff6bb0edfedb985401fa86ea7a9924e3cf73d |
| [R6_B_COMPLETION.md](../../agent_execution_r6/R6_B_COMPLETION.md) | COMPLETION | L3: **Status:** COMPLETE | L5: 35b885fbe95d0bfebeddcaef9b200fd74b9f0031 |
| [R6_B_EXIT_GATE.md](../../agent_execution_r6/R6_B_EXIT_GATE.md) | EXIT_GATE | L7: **Status:** COMPLETE | L3: 6770ab09badf4c3f7ab3ccb0abab1bd065047eb3 |
| [R6_C_COMPLETION.md](../../agent_execution_r6/R6_C_COMPLETION.md) | COMPLETION | L3: **Status:** COMPLETE | L5: 43ce4c66f39501e4cc38c748177a63c9ad32613c |
| [R6_C_EXIT_GATE.md](../../agent_execution_r6/R6_C_EXIT_GATE.md) | EXIT_GATE | L7: **Status:** COMPLETE | L3: 35b885fbe95d0bfebeddcaef9b200fd74b9f0031 |
| [R6_COMPLETION.md](../../agent_execution_r6/R6_COMPLETION.md) | COMPLETION | L3: **Status:** COMPLETE | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R6_D_COMPLETION.md](../../agent_execution_r6/R6_D_COMPLETION.md) | COMPLETION | L3: **Status:** COMPLETE | L5: bc91a1987d49af63e175d6b01ed468594631ad1a |
| [R6_D_EXIT_GATE.md](../../agent_execution_r6/R6_D_EXIT_GATE.md) | EXIT_GATE | L7: **Status:** COMPLETE | L3: 43ce4c66f39501e4cc38c748177a63c9ad32613c |
| [R6_E0_ASYNC_FUTURE_OWNERSHIP_EXIT_GATE.md](../../agent_execution_r6/R6_E0_ASYNC_FUTURE_OWNERSHIP_EXIT_GATE.md) | EXIT_GATE | L5: **Status:** COMPLETE | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R6_E0_COMPLETION.md](../../agent_execution_r6/R6_E0_COMPLETION.md) | COMPLETION | L3: **Status:** COMPLETE | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R6_E1_E11_CANONICAL_REAL_TCP_HARNESS.md](../../agent_execution_r6/R6_E1_E11_CANONICAL_REAL_TCP_HARNESS.md) | OTHER_HISTORICAL | L7: **Status:** COMPLETE | L3: 92e0b1a485c15076e39080135d8d34f48bf835fb |
| [R6_E_COMPLETION.md](../../agent_execution_r6/R6_E_COMPLETION.md) | COMPLETION | L3: **Status:** COMPLETE | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R6_E_EXIT_GATE.md](../../agent_execution_r6/R6_E_EXIT_GATE.md) | EXIT_GATE | L7: **Status:** COMPLETE | L3: bc91a1987d49af63e175d6b01ed468594631ad1a |
| [R6_E_LATE_TERMINAL_RECONCILIATION_NAMESPACE_FIX.md](../../agent_execution_r6/R6_E_LATE_TERMINAL_RECONCILIATION_NAMESPACE_FIX.md) | OTHER_HISTORICAL | L3: **Status:** COMPLETE | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R6_REMOTE_RECONCILIATION_AUDIT_CONTRACT_FREEZE_6b3ff6b.md](../../agent_execution_r6/R6_REMOTE_RECONCILIATION_AUDIT_CONTRACT_FREEZE_6b3ff6b.md) | CONTRACT_FREEZE | NOT_EXTRACTED (check original title/body) | L4: 6b3ff6bb0edfedb985401fa86ea7a9924e3cf73d |

## 4. Historical test/CI evidence

| Artifact | Source-reported test / run excerpt with line | Evidence classification |
|---|---|---|
| [R6_A_COMPLETION.md](../../agent_execution_r6/R6_A_COMPLETION.md) | L89: 12 passed; L97: 608 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_A_EXIT_GATE.md](../../agent_execution_r6/R6_A_EXIT_GATE.md) | L68: 12 passed, 2 warnings in 12.21s; L71: 608 passed, 1 failed, 9 warnings in 117.44s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_B_COMPLETION.md](../../agent_execution_r6/R6_B_COMPLETION.md) | L61: 39 passed; L72: 1 passed in 6.56s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_B_EXIT_GATE.md](../../agent_execution_r6/R6_B_EXIT_GATE.md) | L116: 39 passed; L130: 1 passed in 6.56s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_C_COMPLETION.md](../../agent_execution_r6/R6_C_COMPLETION.md) | L76: 6 passed in 1.44s; L79: 41 passed in 3.99s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_C_EXIT_GATE.md](../../agent_execution_r6/R6_C_EXIT_GATE.md) | L126: 6 passed in 1.44s; L129: 41 passed in 3.99s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_COMPLETION.md](../../agent_execution_r6/R6_COMPLETION.md) | L58: 26 passed; L62: 12 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_D_COMPLETION.md](../../agent_execution_r6/R6_D_COMPLETION.md) | L146: 9 passed in 1.49s; L149: 31 passed in 4.96s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_D_EXIT_GATE.md](../../agent_execution_r6/R6_D_EXIT_GATE.md) | L147: 9 passed in 1.49s; L150: 31 passed in 4.96s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_E0_ASYNC_FUTURE_OWNERSHIP_EXIT_GATE.md](../../agent_execution_r6/R6_E0_ASYNC_FUTURE_OWNERSHIP_EXIT_GATE.md) | L163: 5 passed in 0.68s; L166: 33 passed in 2.72s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_E0_COMPLETION.md](../../agent_execution_r6/R6_E0_COMPLETION.md) | L82: 5 passed in 0.68s; L83: 33 passed in 2.72s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_E1_E11_CANONICAL_REAL_TCP_HARNESS.md](../../agent_execution_r6/R6_E1_E11_CANONICAL_REAL_TCP_HARNESS.md) | L161: 12 passed in 4.86s; L164: 50 passed in 6.65s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_E_COMPLETION.md](../../agent_execution_r6/R6_E_COMPLETION.md) | L66: 12 passed in 4.86s; L69: 50 passed in 6.65s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_E_EXIT_GATE.md](../../agent_execution_r6/R6_E_EXIT_GATE.md) | L79: dedicated E0: 5 passed; L80: focused transport/R6: 33 passed | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_E_LATE_TERMINAL_RECONCILIATION_NAMESPACE_FIX.md](../../agent_execution_r6/R6_E_LATE_TERMINAL_RECONCILIATION_NAMESPACE_FIX.md) | L134: 26 passed in 2.59s; L135: repeated: 26 passed in 2.54s | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R6_REMOTE_RECONCILIATION_AUDIT_CONTRACT_FREEZE_6b3ff6b.md](../../agent_execution_r6/R6_REMOTE_RECONCILIATION_AUDIT_CONTRACT_FREEZE_6b3ff6b.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |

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

- Next: [R7](AE_R7.md).
- Previous: [R5](AE_R5.md).
- Root workflow: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).
