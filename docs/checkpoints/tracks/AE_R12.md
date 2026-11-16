# Agent Execution R12 — Evidence Reconciliation

## 0. Control and decision

| Field | Value |
|---|---|
| Phase | AE-R12: Crash Recovery / Execution Lease |
| Purpose | Historical evidence index and requirement traceability |
| Inventory Git | main@858004fae17732f3b388383c28146c12b36ecdb9 |
| Current-HEAD verification | NOT_REVALIDATED |
| Current exit decision | NOT_CERTIFIED / REVIEW_REQUIRED |
| Production, merge, release | NOT_AUTHORIZED by this record |

## 1. Objective, scope and authority

- Historical roadmap: [Agent Execution Roadmap v2](../../AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md).
- Goal: Recover stale RUNNING executions safely.
- Scope: evidence inventory, historical source claims, phase requirements and handoff.
- Excludes: production code, release approval, rerunning old tests and changes to old decisions.
- Authorization: checkpoint maintenance and preparatory audit only.

## 2. Acceptance criteria / invariants

| ID | Historical roadmap criterion | Current proof |
|---|---|---|
| R12-G1 | Server crash cannot leave zombie RUNNING execution indefinitely. | NOT_REVALIDATED |

## 2a. Historical test obligations (not executed here)

| Group | Requirement | Current execution |
|---|---|---|
| Tests | - kill worker during provider call; | NOT_RUN in this pass |
| Tests | - kill worker during remote invocation; | NOT_RUN in this pass |
| Tests | - restart with WAITING execution; | NOT_RUN in this pass |
| Tests | - competing recovery workers; | NOT_RUN in this pass |
| Tests | - recovery vs user resume race; | NOT_RUN in this pass |
| Tests | - no duplicate resume. | NOT_RUN in this pass |

## 3. Historical artifact evidence

All status and SHA fields are SOURCE-REPORTED. Line references are physical lines in preserved files.

| Artifact | Type | Strict status field and line | Claimed historical SHA and line |
|---|---|---|---|
| [R12_A_HEAD_AUDIT_CRASH_RECOVERY_LEASE_CONTRACT_FREEZE_6228734A.md](../../agent_execution_r12/R12_A_HEAD_AUDIT_CRASH_RECOVERY_LEASE_CONTRACT_FREEZE_6228734A.md) | CONTRACT_FREEZE | NOT_EXTRACTED (check original title/body) | L5: 6228734ae7a380719bb14fa520e3307c5330aa31 |
| [R12_B_DURABLE_OWNER_LEASE_FENCE_REPRESENTATION.md](../../agent_execution_r12/R12_B_DURABLE_OWNER_LEASE_FENCE_REPRESENTATION.md) | OTHER_HISTORICAL | NOT_EXTRACTED (check original title/body) | L4: 6ca8d1a39aef28479b8ae45b5174e4f77a2ead12 |
| [R12_C_ATOMIC_EXECUTION_LEASE_AUTHORITY.md](../../agent_execution_r12/R12_C_ATOMIC_EXECUTION_LEASE_AUTHORITY.md) | OTHER_HISTORICAL | NOT_EXTRACTED (check original title/body) | L4: 90fcd08dd41689f6593cbbc732bd7c69010af65a |
| [R12_D1_BOUNDED_EXPIRED_OWNED_OBSERVATION.md](../../agent_execution_r12/R12_D1_BOUNDED_EXPIRED_OWNED_OBSERVATION.md) | OTHER_HISTORICAL | NOT_EXTRACTED (check original title/body) | L4: b4234a5db79f09dbe50d591b1346293132640f44 |
| [R12_D2A_STALE_LEASE_SCAN_INDEX.md](../../agent_execution_r12/R12_D2A_STALE_LEASE_SCAN_INDEX.md) | OTHER_HISTORICAL | NOT_EXTRACTED (check original title/body) | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R12_D2B_BOUNDED_STALE_LEASE_SWEEP.md](../../agent_execution_r12/R12_D2B_BOUNDED_STALE_LEASE_SWEEP.md) | OTHER_HISTORICAL | NOT_EXTRACTED (check original title/body) | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R12_E_ATOMIC_RECOVERY_OWNERSHIP.md](../../agent_execution_r12/R12_E_ATOMIC_RECOVERY_OWNERSHIP.md) | OTHER_HISTORICAL | NOT_EXTRACTED (check original title/body) | L3: 92afb23270705c8fc1afbf58599b9d70182ac607 |
| [R12_F0_RECOVERY_RECONCILIATION_ACTIVATION_CONTRACT_FREEZE_AC1707EF.md](../../agent_execution_r12/R12_F0_RECOVERY_RECONCILIATION_ACTIVATION_CONTRACT_FREEZE_AC1707EF.md) | CONTRACT_FREEZE | NOT_EXTRACTED (check original title/body) | L3: ac1707ef0e94ca80f9cf517d0d3c4714c3568aff |
| [R12_G0_RESTART_MULTIWORKER_RECOVERY_RESUME_RACE_CONTRACT_FREEZE_BA2B33CC.md](../../agent_execution_r12/R12_G0_RESTART_MULTIWORKER_RECOVERY_RESUME_RACE_CONTRACT_FREEZE_BA2B33CC.md) | CONTRACT_FREEZE | NOT_EXTRACTED (check original title/body) | L4: ba2b33ccb2bb1aed167f7ee6eff8f70f7d8db1bc |
| [R12_H0_FULL_FAULT_EXIT_MATRIX_FREEZE_522B543E.md](../../agent_execution_r12/R12_H0_FULL_FAULT_EXIT_MATRIX_FREEZE_522B543E.md) | EXIT_GATE | L11: Status: ACTIVE REFRESH / H0-20 CLOSED BY CANONICAL H1-A / FINAL PENDING | L6: 522b543e66f309085729e57a2248258b7c4f2599 |
| [R12_H1A_STALE_RUNNING_EVACUATION_CONTRACT_683C614F.md](../../agent_execution_r12/R12_H1A_STALE_RUNNING_EVACUATION_CONTRACT_683C614F.md) | CONTRACT_FREEZE | L11: Status: CANDIDATE / ZERO-PRODUCTION / PRODUCTION PRE-CLAIM REQUIRED | L7: 683c614f20c7ce1dbf0e9736008eeac33f1c97b1 |

## 4. Historical test/CI evidence

| Artifact | Source-reported test / run excerpt with line | Evidence classification |
|---|---|---|
| [R12_A_HEAD_AUDIT_CRASH_RECOVERY_LEASE_CONTRACT_FREEZE_6228734A.md](../../agent_execution_r12/R12_A_HEAD_AUDIT_CRASH_RECOVERY_LEASE_CONTRACT_FREEZE_6228734A.md) | L6: **Entry health:** Architecture #1383 GREEN/GREEN | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R12_B_DURABLE_OWNER_LEASE_FENCE_REPRESENTATION.md](../../agent_execution_r12/R12_B_DURABLE_OWNER_LEASE_FENCE_REPRESENTATION.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R12_C_ATOMIC_EXECUTION_LEASE_AUTHORITY.md](../../agent_execution_r12/R12_C_ATOMIC_EXECUTION_LEASE_AUTHORITY.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R12_D1_BOUNDED_EXPIRED_OWNED_OBSERVATION.md](../../agent_execution_r12/R12_D1_BOUNDED_EXPIRED_OWNED_OBSERVATION.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R12_D2A_STALE_LEASE_SCAN_INDEX.md](../../agent_execution_r12/R12_D2A_STALE_LEASE_SCAN_INDEX.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R12_D2B_BOUNDED_STALE_LEASE_SWEEP.md](../../agent_execution_r12/R12_D2B_BOUNDED_STALE_LEASE_SWEEP.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R12_E_ATOMIC_RECOVERY_OWNERSHIP.md](../../agent_execution_r12/R12_E_ATOMIC_RECOVERY_OWNERSHIP.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R12_F0_RECOVERY_RECONCILIATION_ACTIVATION_CONTRACT_FREEZE_AC1707EF.md](../../agent_execution_r12/R12_F0_RECOVERY_RECONCILIATION_ACTIVATION_CONTRACT_FREEZE_AC1707EF.md) | L16: UBQ-2 post-merge Architecture #1647 = GREEN/GREEN | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R12_G0_RESTART_MULTIWORKER_RECOVERY_RESUME_RACE_CONTRACT_FREEZE_BA2B33CC.md](../../agent_execution_r12/R12_G0_RESTART_MULTIWORKER_RECOVERY_RESUME_RACE_CONTRACT_FREEZE_BA2B33CC.md) | L25: Architecture #1963 is GREEN/GREEN. | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R12_H0_FULL_FAULT_EXIT_MATRIX_FREEZE_522B543E.md](../../agent_execution_r12/R12_H0_FULL_FAULT_EXIT_MATRIX_FREEZE_522B543E.md) | L55:  /  H0-19  /  Linux + Windows full Architecture  /  PASS / PRIOR EXACT-HEAD CI / REFRESH REQUIRED  /  Architecture #2046 / run `37205039948` is GREEN/GR...; L102: and startup evacuation seam; Architecture #2092 / run `37224467909` is GREEN/GREEN. | INHERITED_SOURCE_CLAIM; NOT_RERUN |
| [R12_H1A_STALE_RUNNING_EVACUATION_CONTRACT_683C614F.md](../../agent_execution_r12/R12_H1A_STALE_RUNNING_EVACUATION_CONTRACT_683C614F.md) | L8: Baseline health: Architecture #2053 / run `37207794150` GREEN/GREEN; L417: 2. Architecture Linux + Windows is GREEN/GREEN on the exact candidate HEAD; | INHERITED_SOURCE_CLAIM; NOT_RERUN |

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

- Next: [R13](AE_R13.md).
- Previous: [R11](AE_R11.md).
- Root workflow: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).
