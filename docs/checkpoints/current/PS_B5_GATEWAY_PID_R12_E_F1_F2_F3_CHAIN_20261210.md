# B5 Gateway PID crash / unified Task R12-E -> F1/F2/F3 gate (2026-12-10)

Base: cbe7cd2760e194ccb48939069ec1f3f9689d4a35
Branch: integration/personal-20261210; isolated E:/assistant-sync-20261210 worktree.

## RED-first unified Task + R6 scenario

- Reuses the existing B5 marked renewable Task and R7 durable ToolCall fixture, with a live (unexpired) renewable runner on dispatch.
- Uvicorn Gateway in an isolated OS PID resumes the exact R6 invocation via continue_invocation over real localhost WebSocket; same execution_id, tool_call_id, owner and canonical request fingerprint.
- Desktop executes the Tool once and durably writes terminal into ClientInvocationLedger. A test-only barrier blocks the terminal frame; Gateway OS PID is killed and its exit awaited.
- R6 invocation remains RUNNING / IN_FLIGHT. Test then expires the associated marked Task lease with existing isolated fixture and performs the actual R12-E atomic Task takeover.
- R12-E succeeds, creates a REF_BACKED recovery checkpoint, recovery fingerprint and receipt, releases one active Task execution without double-charging Tool quota. No separate synthetic Task or invocation is used.
- Original aspirational RED: F1 cannot build a recovery plan from this checkpoint: RECOVERY_RECONCILIATION_REQUIRED. This is the correct fail-closed result, not a production regression to work around.
- Final assertion pins this boundary: no committed ToolResult for the second Tool, no new recovered runner, no R6 terminal promotion and no additional budget mutation. F2/F3 must not proceed until canonical SQL reproof exists.

## Positive controls / exact evidence

- .test-runtime/b5-gateway-unified-e2e-tcp.xml: 3/3 PASS; real unified crash/R12-E/F1 HOLD, older R6-E physical PID crash, and working B5 F3 TCP dispatch.
- .test-runtime/b5-gateway-unified-f1f2f3-control.xml: 3/3 PASS; F1/F2/F3 each work with already proven recovery inputs.
- The two suites establish 6 scoped test executions, but do NOT prove successful F2/F3 on the same crashed invocation.
- Three pre-existing helper files were extended test-only: marked_expired_resume(expire=False) optional (default unchanged), Gateway worker b5_dispatch mode, and gateway_child optional owner identity from the canonical Task. New isolated E2E file contains cross-layer assertions.
- No production source changes. Main E:/assistant original dirty tree is preserved.

## Dependency to complete the original positive E2E

Authoritative R6 orphan takeover must be bound to the exact R12-E expired marked Task recovery receipt, R6 invocation + attempt revision, immutable checkpoint pending snapshot, and current grant/Task incarnation within one serializable SQL authority. A dead OS PID alone does NOT prove safe terminal promotion. Plan a separate stage to reconcile the Desktop terminal against the originating client and persist canonical COMMITTED AgentToolResult before read-only F1. Test duplicate gateway/recoverer, late old-terminal ABA, rollback, and isolated PostgreSQL before lifting HOLD.
Do not relax F1 RECOVERY_RECONCILIATION_REQUIRED or R6 WAITING gate, forge a receipt, or turn an in-test CAS into production authorization.

B4 HOLD. ENFORCED OFF. RELEASE HOLD. No merge, push or deploy.
