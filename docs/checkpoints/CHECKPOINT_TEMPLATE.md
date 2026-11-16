# Checkpoint Template

## 0. Control
| Field | Value |
|---|---|
| Track / ID | `<TRACK>`/`<ID>` |
| Document status | DRAFT / CURRENT / SUPERSEDED / HISTORICAL |
| Decision | PASS / PASS_WITH_LIMITATIONS / HOLD / BLOCKED / NOT_RUN |
| Repository / branch | `<repo>` / `<branch>` |
| Reviewed HEAD | `<full SHA>` |
| Upstream | `<equal / ahead / behind / diverged / unknown>` |
| Review date / timezone | YYYY-MM-DD with IANA timezone; include ISO-8601 offset timestamp when observed, never invent time |
| Supersedes / superseded by | `<path or NONE>` |

## 1. Executive decision
What is proven, what is not proven, and why. Never infer PASS.

## 2. Objective and scope
### In scope
- ...
### Out of scope
- ...

## 3. Authority
| Area | State | Evidence / approver |
|---|---|---|
| Audit | ... | ... |
| Implementation | ... | ... |
| Test execution | ... | ... |
| Independent review | ... | ... |
| Merge | ... | ... |
| Release | ... | ... |

Missing approval is not approval.

## 4. Git baseline
Branch, HEAD, upstream, staged/unstaged/untracked changes. Identify pre-existing user changes.

## 5. Changes
| Change | Path | Commit | State |
|---|---|---|---|
| ... | ... | ... | ... |

## 6. Invariants
| ID | Invariant | Owner | Evidence | Status | Limitation |
|---|---|---|---|---|---|
| ... | ... | ... | ... | PASS / FAIL / NOT_RUN / UNKNOWN | ... |

## 7. Test and CI evidence
| Command / selector | Environment | Source SHA | Run/job | Result | FRESH / INHERITED |
|---|---|---|---|---|---|
| ... | ... | ... | ... | ... | ... |

Distinguish unit, component, integration, real backend, real transport, restart, multi-worker and production-like evidence.

## 8. Findings and risks
| ID | Severity | Finding | Impact | Required action | State |
|---|---|---|---|---|---|
| ... | P0/P1/P2/P3 | ... | ... | ... | OPEN / CLOSED / DEFERRED |

## 9. Exit decision
Required, passed, failed and not-run gates; limitations; overall decision.

## 10. Remaining work
| Priority | Action | Owner | Dependency | Completion evidence |
|---|---|---|---|---|
| ... | ... | ... | ... | ... |

## 11. Integrity and references
Source docs, tests, CI run IDs, commit SHAs and hashes.

## 12. Change log
| Date | Change | Reason |
|---|---|---|
| ... | ... | ... |
