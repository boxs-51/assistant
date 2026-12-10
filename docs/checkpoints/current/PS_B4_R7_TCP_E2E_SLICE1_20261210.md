# B4/R7 leased Resume — localhost TCP E2E, slice 1 (2026-12-10)

Parent: acc9b631897d642a7f18eafc43bb71f1cb92e86e
Branch: integration/personal-20261210; independent worktree E:/assistant-sync-20261210.

## RED -> GREEN

- Initial RED reached real Uvicorn and WebSocket Client registration, but continuation failed CAPABILITY_CONTINUATION_ATTEMPT_CONFLICT before dispatch because synthetic R6 attempt=1 lacked a durable historical attempt row.
- Root cause was test-fixture provenance, not production behavior. Added the TERMINAL failed historical attempt in the isolated SQLite fixture, matching R6 lifecycle requirements; no production source edited.
- GREEN: leased ResumeClaim continues the same invocation through actual localhost TCP/WebSocket and ClientInvocationLedger. Client Tool executes exactly once. R6 terminal COMMITTED, ordered ToolResults and checkpoint are durable before on_ready ACK, with unchanged Task quota.
- The existing R6 test helper supports an optional session_id (defaults to original SESSION_ID), so the new isolated Task session binds the live connection.
- JUnit: .test-runtime/b4-r7-tcp-slice1.xml -> 3/3 PASS, 0 FAIL/ERROR/SKIP (leased TCP plus existing R6-E reconnect and process-generation restart tests).

## Boundaries

- Separate leased Resume crash/restart fault injection still pending; R6-E restart regression alone is not leased R7 restart proof.
- B4 HOLD, ENFORCED OFF, RELEASE HOLD; no merge/push/deploy.
- Original E:/assistant dirty tree SHA-256 preserved at 4c50563a75272ab7b726daafa25e08caeecfedff1bb2a4b4eb43ba8e4bb37473.
