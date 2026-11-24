# Project Checkpoint System

**Status:** CURRENT DOCUMENTATION STANDARD
**Repository:** `boxs-51/assistant`

## Active personal-server track
[Roadmap](current/PS_COMPLETE_V1_ROADMAP_20261124.md) | [PS-00 custody](current/PS_COMPLETE_V1_PS00_BASELINE_20261124.md) | [work ledger](../../CHECK_POINT_ACTION.md). Local commits per slice; historical R14 evidence retains its pins.

## Source-of-truth order
1. User's current task and explicit approval.
2. Exact checked-out Git state and current source/configuration/tests.
3. Current owner-approved subsystem contract.
4. Executable test/CI evidence tied to an exact source SHA.
5. Historical checkpoint documents for decision history only.

A filename containing FINAL, FREEZE, PASS or COMPLETE does not establish current approval.

## Directory structure
```text
docs/checkpoints/
  README.md
  CHECKPOINT_TEMPLATE.md
  current/<TRACK>_HEAD_RECONCILIATION_<SHORT_SHA>.md
  tracks/AE_CHECKPOINT_INDEX.md
  tracks/AE_R0.md ... AE_R14.md
  phase_evidence_builder.py
  verify_checkpoint_docs.py
  current/DOCUMENTATION_REMEDIATION_AUDIT_<SHORT_SHA>.md
  current/PROJECT_DEVELOPMENT_READINESS_AUDIT_<SHORT_SHA>.md
```
Existing phase evidence under `docs/agent_execution_r0_r2/` through `docs/agent_execution_r14/` remains in place. Do not mass-move or rewrite historical files without dependency review.

## Required checkpoint sections
1. Document identity and exact Git baseline.
2. Objective, scope and non-scope.
3. Authority and approvals.
4. Git/working-tree state.
5. Changes and source paths.
6. Invariant/requirement matrix.
7. Test and CI evidence tied to exact SHA.
8. Findings, risks and unresolved gaps.
9. Explicit exit decision.
10. Remaining work and handoff.
11. Integrity references and change log.

## Canonical status vocabulary
| Status | Meaning |
|---|---|
| `PASS` | All required gates passed with reviewable evidence. |
| `PASS_WITH_LIMITATIONS` | Scoped gates passed; explicit limitations remain. |
| `HOLD` | Evidence or approval is incomplete. |
| `BLOCKED` | A known defect or failed required gate prevents progress. |
| `NOT_RUN` | Required check has not been executed. |
| `SUPERSEDED` | Replaced by a newer checkpoint; retained for history. |
| `HISTORICAL` | Valid only for its recorded baseline and time. |

Track implementation, tests, review, merge and release as separate states. Missing evidence is NOT_RUN or UNKNOWN, never PASS.

## Evidence rules
Every test/CI row identifies exact source SHA, command/selector, environment/backend, run/job ID, result/exit code, evidence type (FRESH or INHERITED) and limitations. A commit containing a fix is not proof that it passes. Test-file presence is not proof of execution. Aggregate CI is not per-test proof without per-test results.

## Pinned source snapshot after documentation-only commits

A historical phase overlay records the source SHA inspected, not the latest documentation commit. The verifier accepts a pinned ancestor SHA only while protected production/test paths are unchanged. If source, migrations, runtime config or tests drift, it fails and demands an exact-current-HEAD audit; historical test receipts must never be promoted to fresh certification.

## Immutability and supersession
- Preserve historical results and Git history.
- Do not rewrite old PASS/HOLD outcomes to fit current expectations.
- Create a new current-HEAD reconciliation when the reviewed SHA changes materially.
- Keep implementation, merge and release authority explicit and separate.
- Never reactivate retired policy by copying historical wording.

## Phase evidence normalization

The 15 generated phase pages are evidence reconciliation indexes, not implementation completion certificates. Regeneration reads the historical roadmap and 130 preserved source documents; reports include source-line pins and distinguish source-reported CI from fresh execution. Use phase_evidence_builder.py, then validate generated links and source coverage before any Git staging.

Current proof (whether a test ran) and final phase exit (whether all gates passed) are separate. R14 has a scoped SQLite PASS but remains HOLD / NOT_CERTIFIED. Missing per-artifact extraction is NOT_EXTRACTED, not proof of absence.

## Current entry point
[AE-R14 → R0 normalized navigation index](tracks/AE_CHECKPOINT_INDEX.md) provides phase-by-phase source inventory and historical-status interpretation. These overlays do not re-certify old phase outcomes.

[AE-R14 current-HEAD reconciliation](current/AE_R14_HEAD_RECONCILIATION_858004FA.md) is the first normalized report for the inspected HEAD.
