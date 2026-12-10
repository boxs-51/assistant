# B4/R7 — lease expiry at physical Tool send seam (2026-12-10)

Parent commit: 6f36d593b87ee3962ebf13034b54931be5d0e7c1.
Branch: integration/personal-20261210.

## Safety regression

- RED-first scope: pre-dispatch succeeds with valid R6 ToolCall and Task quota receipt, then current SQL execution lease expires before physical continuation send.
- The existing canonical_dispatch_guard must reject with LEASED_RESUME_TOOL_AUTHORITY_LOST; no physical Tool dispatch, no on_ready ACK, no extra Tool quota.
- Uses the isolated SQLite lineage/resume fixture, real DurableAgentStore lease check, and the existing continuation guard passed by AgentRuntime.
- Test verdict: 7/7 PASS in .test-runtime/b4-r7-slice3-lease-expiry.xml; 0 failure/error/skip.
- Source and runtime changes: none in this slice; test-only regression and this checkpoint.

## Remaining hold gates

- Full R7 real TCP resumed Tool continuation, process restart/crash and PostgreSQL parity are not yet confirmed in this slice.
- B4 HOLD / ENFORCED OFF / RELEASE HOLD. No merge, push or deploy.
- Original E:/assistant working tree preserved.
