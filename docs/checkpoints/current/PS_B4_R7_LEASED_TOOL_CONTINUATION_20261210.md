# B4/R7 leased Tool continuation — 2026-12-10

Base: d92bc086 (receipt gate). Branch: integration/personal-20261210.
B4 HOLD / ENFORCED OFF / RELEASE HOLD. Development only; no merge, push, deploy.

## RED-first and GREEN

- RED: valid saved ToolCall plus Task quota receipt hit RENEWABLE_RESUME_DISPATCH_NOT_YET_ENABLED.
- GREEN: leased ResumeClaim reuses existing R7 continue_invocations instead of creating a new logical R6 invocation or charging quota again.
- Before continuation, SQL checks consumed runner lease, grant, plan, iteration order, saved ToolCall, invocation revision/state/remote outcome, canonical request fingerprint, quota receipt and task-incarnation epoch.
- Before physical transport send, existing canonical continuation guard verifies R6 identities and current fresh Tool dispatch lease/grant/Task quota receipt. Lost receipt after pre-dispatch fails closed.
- Reuses COMMITTED slots in original order, promotes only committed R6 terminal result to model context, persists the checkpoint before calling on_ready ACK.
- Missing receipt and nonterminal outcome recover without ACK. Commited-only and legacy R7 path remain intact.

## Verified isolated tests

| JUnit in integration .test-runtime | Verdict |
|---|---|
| b4-r7-slice2-resume.xml | 6/6 PASS |
| b4-r7-slice2-legacy-r7.xml | 30/30 PASS |
| b4-r7-slice2-tool-loopback.xml | 7/7 PASS |

43/43 PASS, 0 FAIL/ERROR/SKIP on fixed source. All three Python files AST parse; git diff --check exit 0.

Not verified: full B3 SQLite/PG, leased resumed Tool real TCP E2E with process crash/restart, broader R07 acceptance. B4 remains HOLD.
Main E:/assistant unchanged; original git status SHA-256: 4c50563a75272ab7b726daafa25e08caeecfedff1bb2a4b4eb43ba8e4bb37473.
