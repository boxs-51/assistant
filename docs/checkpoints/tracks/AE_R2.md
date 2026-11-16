# Agent Execution R2 — Evidence Reconciliation

## 0. Control and decision

| Field | Value |
|---|---|
| Phase | AE-R2: Durable AgentExecution Authority + Revision/CAS |
| Purpose | Historical evidence index and requirement traceability |
| Inventory Git | main@858004fae17732f3b388383c28146c12b36ecdb9 |
| Current-HEAD verification | NOT_REVALIDATED |
| Current exit decision | NOT_CERTIFIED / REVIEW_REQUIRED |
| Production, merge, release | NOT_AUTHORIZED by this record |

## 1. Objective, scope and authority

- Historical roadmap: [Agent Execution Roadmap v2](../../AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md).
- Goal: Make AgentRuntime the authoritative execution lifecycle owner and make transitions multi-worker safe.
- Scope: evidence inventory, historical source claims, phase requirements and handoff.
- Excludes: production code, release approval, rerunning old tests and changes to old decisions.
- Authorization: checkpoint maintenance and preparatory audit only.

## 2. Acceptance criteria / invariants

| ID | Historical roadmap criterion | Current proof |
|---|---|---|
| R2-G1 | 1 AgentRuntime.execute | NOT_REVALIDATED |
| R2-G2 | = | NOT_REVALIDATED |
| R2-G3 | 1 AgentExecution record | NOT_REVALIDATED |
| R2-G4 | and all lifecycle mutations are CAS-safe. | NOT_REVALIDATED |

## 2a. Historical test obligations (not executed here)

| Group | Requirement | Current execution |
|---|---|---|
| Tests | - duplicate execution creation rejected; | NOT_RUN in this pass |
| Tests | - resume same execution exactly once; | NOT_RUN in this pass |
| Tests | - stale revision rejected; | NOT_RUN in this pass |
| Tests | - two resume requests: one winner; | NOT_RUN in this pass |
| Tests | - terminal execution cannot become RUNNING; | NOT_RUN in this pass |
| Tests | - durable record always exists before checkpoint/iteration writes. | NOT_RUN in this pass |

## 3. Historical artifact evidence

All status and SHA fields are SOURCE-REPORTED. Line references are physical lines in preserved files.

| Artifact | Type | Strict status field and line | Claimed historical SHA and line |
|---|---|---|---|
| [R2_COMPLETION.md](../../agent_execution_r0_r2/R2_COMPLETION.md) | COMPLETION | L3: Trạng thái: **COMPLETE** | NOT_EXTRACTED (inventory HEAD is NOT source baseline) |
| [R2.1_STABILIZATION_V1_PREAPPLY_REVIEW.md](../../agent_execution_r2.1/R2.1_STABILIZATION_V1_PREAPPLY_REVIEW.md) | REVIEW | L480: APPLY STATUS: | L4: e5f7898667556b120261663d8c6d712ddb16363d |

## 4. Historical test/CI evidence

| Artifact | Source-reported test / run excerpt with line | Evidence classification |
|---|---|---|
| [R2_COMPLETION.md](../../agent_execution_r0_r2/R2_COMPLETION.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |
| [R2.1_STABILIZATION_V1_PREAPPLY_REVIEW.md](../../agent_execution_r2.1/R2.1_STABILIZATION_V1_PREAPPLY_REVIEW.md) | NOT_EXTRACTED; read full source | NO_TEST_SUMMARY_EXTRACTED; NOT_RERUN |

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

- Next: [R3](AE_R3.md).
- Previous: [R1](AE_R1.md).
- Root workflow: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).
