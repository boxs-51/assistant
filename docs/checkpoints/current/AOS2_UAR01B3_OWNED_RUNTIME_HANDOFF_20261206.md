# UAR-01B3 — Owned Task runtime handoff (internal runner)
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: c25794da
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [released resume reproof](AOS2_UAR01B3_RELEASED_RESUME_REPROOF_20261206.md).

## Scope
- Explicit renewable_lease plus durable revision in AgentRuntime.execute; never derive runner grant from row read. Require configured internal owner, full execution/Task/Branch/lineage and locked durable principal/session/agent/correlation/revision match. Reject unfenced marked preclaimed execution.
- Reuse AgentExecutionSupervisor.run reservation/start/drain and per-runtime in-flight execution/generation guard. Full Task projection fence for iterations/checkpoint, heartbeat read and renewal. Terminal/WAITING/cancel/failure routes through existing shielded TaskBudgetService.finish_task_scoped_execution with renewable lease and delegated accounting.
- Heartbeat stops cooperatively after successful loop, drains in-flight renewal before final check. Preserve taskless contract. Reject pending resume tools and initial tool results; fresh tool dispatch remains HOLD. Main/Gateway unchanged.

## Evidence
- RED 806ef1cf387674f11e00d3885ee45c81: 7 FAIL in 76.04s, exit 1; execute lacks renewable_lease keyword.
- Intermediate ade68333959dd1e686476492cc878e9c: 4 PASS, 3 FAIL in 92.81s; heartbeat cancellation interrupted SQLite renewal (final lease check database locked), expiry fixture naive timestamp. Fixed cooperative normal stop and timezone-aware expiry.
- GREEN 619e47d2c76c367cc9cd0406784a45cf: 7 PASS in 109.63s, exit 0, complete. Retry, delegated Fork, Aggregate completion; cancel, lease loss, duplicate, failure. Exact delegated release, expired lease remains RUNNING with unchanged capacity; supervisor drains.
- Controls b8a8e82f73d899de2bf0c1edc9bb0096: 2 PASS in 44.90s, exit 0; wrong execution/branch/agent/session/revision/generation/owner, missing lease and pending tool denied before loop; fresh requested tool fails without dispatch.
- Regression 1416d4ebbd6d1927f9a5e4c3f10ab987: 14 PASS in 51.85s, exit 0. All output complete, 23 distinct PASS. SQLite isolated, synthetic inference only.

## Open gates
Internal active runner slice, not end-to-end activation. Reserve-before-activation/start failure and cancellation before runner enters, root admission runtime path, ResumeClaim preparation/pre-ACK/pending continuation, full inference/usage accounting fencing and exact context seed binding remain open. Duplicate guard is process-local (same runtime, same/different supervisors), not a durable single-use handoff grant across independent runtimes with shared owner identity. PostgreSQL, full legacy regression, physical provider, recovery and event publication authority unverified. No Main/Gateway changes, push/merge/deploy/migration/external provider or ENFORCED activation. Next: owned pre-start handoff and inference/usage fencing, then B4/B5.
