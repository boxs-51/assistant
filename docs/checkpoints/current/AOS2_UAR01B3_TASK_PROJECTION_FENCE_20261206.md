# UAR-01B3 — Task projection and raw writer lease fencing
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: b1414715fb01a8138853487d60d5217e0e4759dc
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [exact receipt](AOS2_UAR01B3_EXACT_RESUME_RECEIPT_20261206.md).

## Scope
- RenewableTaskLease.projection_fence(execution_id) binds explicit execution id and canonical full marker. Repository validates canonical identity and locks Task/budget/branch/execution using existing renewable lease authority. Taskless pair fence remains unchanged. Root marker unchanged.
- Store routes projection-only methods (context/checkpoint, iteration, ToolCall, ToolResult/promotion) through this scoped guard; raw repository validates actual parent. Lifecycle CAS stays on old separate gate and rejects Task projection fences. WAITING staging uses execution-bound projection fence.
- Task raw ToolResult must match durable ToolCall identity; ToolCall arguments and COMMITTED result immutable. Raw context cannot replace lease or legacy continuation. No capacity/revision changes on projections, no dispatch.
- Shared test fixtures accept task id for two executions with identical worker/generation. No new runtime path.

## Evidence
- Initial RED 8fa7a53f4230a40adf5fc9012c84767c: 3 FAIL in 102.53s, exit 1 (Retry, delegated Fork, Aggregate; taskless-only fence shape).
- Initial GREEN 192cb3d227728e0b3f292db78cf15a40: 3 PASS in 42.09s, exit 0.
- Raw controls 8955eac45f9a2c3bc5d074ed7bcf97dd: 4 FAIL, 1 PASS in 170.64s; 3 behavioral RED (foreign result, arguments mutation, committed result mutation), one fixture AttributeError (nonexistent Store.load_tool_call, corrected to repository read, not counted RED); stale generation PASS.
- Final controls b6eb8bd0e74597fd6d1de7f648f35766: timed_out at 300.093s, exit 1, output complete: 6 explicit PASS (all 5 controls + Retry); Fork/Aggregate not complete. No FAIL before timeout..
- Root/R6 promotion and regression 51dd5f44edff1435fbf49fde1713e68d: 8 PASS in 274.52s, exit 0, output complete: root/R6 promotion, 3 taskless projection, root WAITING, delegated WAITING rollback, 2 descendant resume controls..
- Final source AST 9/9; SQLite isolated SQL; git diff --check PASS. Separate Fork/Aggregate rerun a4884a21a5694328165af786aae6d112: 2 PASS in 81.08s, exit 0, output complete. Final coverage: 8/8 projection/controls across completed cases and split rerun, plus 8/8 root/regression. 9 new + 7 regression PASS; 6 behavioral RED→GREEN, fixture failure excluded..

## Open gates
- This slice fences listed projection writers by execution/lease and immutable result identity, not complete raw R6 outcome authority. Raw initial/provisional result promotion still needs independent canonical terminal outcome proof, invocation-id binding parity, checkpoint pending snapshot staging/revision and invocation identity validation, legacy transcript binding audit. Released historical resume receipt reproof also open.
- Owned runtime handoff must supply Task projection_fence rather than taskless pair, while keeping separate finish/resume authority. Full runtime/physical Provider/transport/PostgreSQL and broader legacy regression unverified. B3 PARTIAL; B4/B5 HOLD.
- No push, merge, deploy, migration, external Provider or ENFORCED change.
