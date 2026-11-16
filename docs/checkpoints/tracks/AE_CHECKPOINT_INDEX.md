# Agent Execution — Evidence Checkpoint Index

## Current entry and decision

- [R14 current reconciliation](../current/AE_R14_HEAD_RECONCILIATION_858004FA.md): overall HOLD / NOT_CERTIFIED, regardless of passing individual selectors.
- [Project development audit](../current/PROJECT_DEVELOPMENT_READINESS_AUDIT_858004FA.md): scoped code syntax and local Windows tests; full gates still HOLD.
- [Root task and history ledger](../../../CHECK_POINT_ACTION.md): current approved work, process and next tasks.

## Phase index R14 → R0

| Phase | Evidence reconciliation | Historical sources | Current-HEAD proof | Exit decision |
|---|---|---:|---|---|
| R14 | [AE-R14](AE_R14.md) | 2 | NOT_REVALIDATED (except individually documented selectors) | HOLD / NOT_CERTIFIED |
| R13 | [AE-R13](AE_R13.md) | 2 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R12 | [AE-R12](AE_R12.md) | 11 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R11 | [AE-R11](AE_R11.md) | 15 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R10 | [AE-R10](AE_R10.md) | 2 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R9 | [AE-R9](AE_R9.md) | 15 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R8 | [AE-R8](AE_R8.md) | 15 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R7 | [AE-R7](AE_R7.md) | 15 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R6 | [AE-R6](AE_R6.md) | 16 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R5 | [AE-R5](AE_R5.md) | 16 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R4 | [AE-R4](AE_R4.md) | 8 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R3 | [AE-R3](AE_R3.md) | 8 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R2 | [AE-R2](AE_R2.md) | 2 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R1 | [AE-R1](AE_R1.md) | 1 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |
| R0 | [AE-R0](AE_R0.md) | 2 | NOT_REVALIDATED (except individually documented selectors) | NOT_CERTIFIED / REVIEW_REQUIRED |

## Terminology and source boundaries

- Historical source claims are scoped to their own SHA; green or completion labels do not certify checked-out HEAD.
- NOT_REVALIDATED means comprehensive verification was not performed. A selected test can pass without satisfying a whole phase gate.
- NOT_CERTIFIED / REVIEW_REQUIRED is a gate decision, not a newly discovered defect.
- R0 has one checkpoint and one shared R0–R2 implementation plan; R2 contains the separate R2.1 pre-apply review.
- Each artifact record has an explicit historical status field if discoverable, a source-line reference, and evidence classification.
- Missing extracted SHA or test receipts must be checked in original source before treating them as absent.
- Regenerate phase indexes through [phase_evidence_builder.py](../phase_evidence_builder.py), then audit links and inspect the Git diff. Never overwrite historical source files.

## Coverage / execution

- Inventory: main@858004fae17732f3b388383c28146c12b36ecdb9; origin/main matched during audit.
- Historical Markdown corpus: 130 distinct files / 15 phases.
- Fresh source syntax audit: 1,016 of 1,016 tracked Python files AST parsed without error.
- Focused local venv selectors: R9-H 1 PASS; R14-D meta 1 PASS (not full integration proof).
- Full phase tests/CI, real PostgreSQL, restart and multiworker gates: NOT_RUN in this pass.
- The documentation files are not yet committed; tracked release provenance is HOLD.

## Policy and methods

- [Checkpoint README](../README.md) — interpretation, lifecycle and evidence rules.
- [Checkpoint Template](../CHECKPOINT_TEMPLATE.md) — future exact-HEAD records.
