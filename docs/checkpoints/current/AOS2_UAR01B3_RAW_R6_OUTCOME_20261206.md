# UAR-01B3 — Raw R6 outcome and invocation identity
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: 9d1ec687
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [projection fencing](AOS2_UAR01B3_TASK_PROJECTION_FENCE_20261206.md).

## Scope
- Raw marked Task ToolCall insert shares R6 invocation-id serialization and rejects both existing invocation rows and prior ToolCall bindings. Recheck lease after invocation lock.
- Raw marked Task ToolResult insert/update requires unique durable ToolCall binding, exact execution/tool/capability identity, and R6 terminal state plus certain remote outcome (or local terminal state). Canonical result content and provenance metadata verified against locked R6 record; no fabricated promotion.
- Extract existing canonical terminal projection function unchanged to capability repository module and reuse in Store. Marked Task Store requires terminal state even for local results. Absent invocation may commit only explicitly tagged pre-dispatch failure, no success/output; this is internal agent denial contract, not independent proof of physical dispatch.
- Legacy/taskless paths retain existing behavior. No dispatch or runtime activation.

## Evidence
- RED 8a762174fa09bccd957435b3cb43af7c: 8 behavioral FAIL in 270.69s, exit 1; all expected authority denials absent.
- GREEN/regression 408004b37e49f58c7b017b6d5a0f65dd: 12 PASS in 627.40s, exit 0, output complete (8 new + 4 projection regression). Tunnel disconnect recovered without rerun..
- SQLite isolated SQL only. git diff --check PASS.
- Separate baseline c220a586b8931a85f11d7133e6855f0e: 5 behavioral FAIL in 203.78s, exit 1 (3 pending snapshot + 2 released resume receipt), reserved for subsequent slices.

## Open gates
- Pending checkpoint snapshot and released receipt reproof next. Older persisted committed results not retroactively repaired; no complete legacy writer parity or physical R6 dispatch proof. PostgreSQL lock/race parity, full runtime and full regression remain open.
- No push, merge, deploy, live migration, external provider or ENFORCED change.
