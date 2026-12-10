# Personal Server Windows WebSocket Unicode/log privacy guard (2026-12-10)

Parent: 8716760b13649dd8b9e5f177873a846f0d39f21b
Branch/worktree: integration/personal-20261210 / E:/assistant-sync-20261210

## Real P0 failure and RED-first root cause
Personal owner Desktop may send Unicode (Vietnamese) capability descriptors, prompts and metadata over the loopback WebSocket. The WebSocket receiver logged the ENTIRE raw inbound frame before JSON validation: logger.info("data tu ws", data=data). On Windows subprocess stdout using cp1252, this raises UnicodeEncodeError and tears down a registered WebSocket. It also logs owner content and arguments, violating data minimization.

A second real failure occurred after removing raw frames: the minimal isolated B5 Gateway test database intentionally lacks legacy sessions table. R7-H waiting-ticket replay correctly catches the SQL error as optional, but logger.exception dumps a Unicode traceback to cp1252, causing another UnicodeEncodeError and poisoning the already-ACKed connection.

RED evidence:
- TestClient Unicode capability description + cp1252 log guard failed with UnicodeEncodeError at events_router raw-frame logger.
- Actual two-PID B5 auto client-ready E2E failed in the R7-H catch/traceback logger on Windows default subprocess encoding until error logging was contained.

## Minimal fix
- No raw inbound frame logging, no Owner prompt, Tool arguments, or capability metadata in Gateway logs. Keep message validation, ACK, Resume and R6 unchanged.
- R7-H optional waiting-ticket replay and WebSocket validation errors now emit ASCII error class names only, rather than exception text/tracebacks. Client receives its protocol error separately.
- B5 client-ready discovery/probe failures also emit typed status only, so absence of terminal evidence does not cause logger failure. Missing ledger still remains fail-closed.
- Removed the test worker's temporary stdout UTF-8 workaround. Physical Gateway worker tests run under Windows process stdout default encoding again.

## Acceptance
- .test-runtime/personal-windows-ws-log-guard.xml: 3/3 PASS: Unicode capability registration, optional R7-H SQL replay error, ordinary registration.
- .test-runtime/personal-windows-stdout-cp1252-two-pid.xml: 2/2 PASS: real Gateway PID auto B5 R6 reconcile and missing client terminal fail-closed.
- .test-runtime/personal-windows-r7j-restart.xml: **1/1 PASS**, real TCP R7-J restart regression.
- Frozen source total **6/6 PASS**, 0 FAIL/ERROR/SKIP across the three JUnit suites; one harmless transport warning.

## Boundary
No changes to authenticated connection or SQL takeover authority. This is a P0 Desktop/Gateway Windows reliability and privacy fix, not evidence of complete Personal acceptance R01-R08. Multi-channel deferred. PG01 parity/CR-02/large-server regression and Owner UAT remain HOLD. B4 HOLD, ENFORCED OFF, RELEASE HOLD. No merge, push or deploy. Original E:/assistant dirty tree stays untouched.
