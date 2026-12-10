# B5 real Agent worker PID death and restart — 2026-12-10

Parent: a85be804; integration/personal-20261210 on E:/assistant-sync-20261210.

## Verification cut

- Test-only subprocess worker executes real R12-F3 committed Tool batch on an isolated file-backed SQLite database with the F2 marked renewable lease and its SQL-only runner authority.
- Worker A is a distinct Python PID, starts cold from the persisted R12 plan/activation identities, obtains the exact durable F3 result without a physical driver re-execution, announces readiness and is terminated with OS process kill. This is a real process death, not a caught Python exception.
- After A dies the execution is still RUNNING and bound to A's recovered owner. The fixture expires its SQL lease deterministically (does not wait for wall-clock TTL). R12-E takeover re-proves exact owner/generation/expiry, writes a new receipt/checkpoint and releases the slot once.
- R12-F1 rebuilds a new read-only plan; R12-F2 issues a new recovery claim/Task capacity and a fresh marked lease at generation +2 relative to A's original recovered lease. Worker B, a different cold-start Python PID, reconstructs the context from the same SQLite file and runs R12-F3 committed Tool reuse; no duplicated Tool effect or Task TOOL_CALL quota.
- The worker's serialized local plan/identity is only test input. No permission is granted by pickle: production R12-F3 independently checks SQL claim, lease, receipt, generation and TaskBudget.
- Concurrent duplicate R12-E recoverers are also checked, with exactly one RELEASE_EXECUTION reservation and no double capacity decrement. ABA generation and final CAS rollback have separate tests in B5-E/F2.

## Scope distinction / hold gates

- This proves two *server-side Agent worker* processes across OS death and a fresh restart. It does NOT claim that the Uvicorn Gateway itself was killed, or that a Tool send was interrupted mid-frame in the two-PID test. Physical localhost TCP/WebSocket dispatch is covered separately by B5-F3 real TCP E2E.
- PostgreSQL live parity, real Gateway PID crash during in-flight Tool send, grant epoch revoke/regrant and whole B3/B4 matrix remain unreleased. B4 HOLD, ENFORCED OFF, RELEASE HOLD.
- Original E:/assistant dirty working tree untouched. No merge, push or deploy.


## Final isolated verdict

- .test-runtime/b5-two-pid-final.xml — 3/3 PASS, 0 failure/error/skip (actual two PID kill/restart, concurrent duplicate recoverers, marked F2 reissue regression).
- Worker A OS PID 27336 terminated; independent worker B OS PID 33376 completed R12-F3 on the same persisted SQLite store at lease generation 6. These are test process identifiers, not production server PIDs.
