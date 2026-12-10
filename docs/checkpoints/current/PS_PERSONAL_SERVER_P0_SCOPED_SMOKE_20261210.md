# Personal server P0 scoped smoke (2026-12-10)

Candidate source: b353a17cd5335bc44f0abc8eb03168259e2d96e2
Integration branch/worktree: integration/personal-20261210 / E:/assistant-sync-20261210.
Scope: single Owner, Desktop, loopback Gateway, Agent, Tool, SQL persistence. Multi-channel deferred.

## Environment
Windows 10, Python 3.12.10 via E:/assistant/venv/Scripts/python.exe, stdlib SQLite 3.49.1.
Read-only Alembic heads check: 33e_personal_memory_state (head).
Isolated worktree, no live Owner credentials or production DB.

## R01-R08 scoped test matrix
- R01 startup/auth/loopback: .test-runtime/personal-p0-r01-startup.xml, 3/3 PASS. Authenticated loopback, no public/reload bind, one Owner per test DB.
- R02 Chat/Provider: .test-runtime/personal-p0-r02-chat-provider.xml, 3/3 PASS. UNKNOWN turn guard, normal terminal continuation, Gemini structured response.
- R03/R05/R06 cold restore/migration/Owner scope: .test-runtime/personal-p0-r03-r05-r06-cold.xml, 3/3 PASS. Cold Task+Session readback, Memory migration, Owner token not reused across ports.
- R03 Task admission: .test-runtime/personal-p0-r03-start-admission.xml, 2/2 PASS. Owner durable start; duplicate rejected while RUNNING.
- R04 physical Agent/Client: .test-runtime/personal-p0-r04-agent-tcp.xml, 1/1 PASS. Loopback TCP/WebSocket Agent Client path.
- Total **12/12 scoped P0 PASS**, zero failures/errors/skips. JUnit under ignored worktree .test-runtime, not bundled into Git commit.

## Recent committed production stability fixes
8716760b: Desktop client-ready R6 terminal reconciliation after Gateway restart, same R12-E/Task/attempt SQL authority, no double Tool dispatch.
b353a17c: remove raw WebSocket frames from logs, eliminate Windows cp1252 Unicode failure from optional ticket replay/WS validation logging.
Both are bounded-source patches. Neither proves full server acceptance or authorizes multi-channel.

## Open Personal acceptance / STOP gates
- Full composed R01-R08 at same SHA on representative Owner Desktop WebView2, provider (with authorized local configuration), MCP/HITL and persistence after real restart/restore.
- Complete B3/B4 broad regression and resolve outstanding Compensation Claim blockers. Isolated PG01, CR-02 grant revoke/regrant ABA and real multi-PID parity still NOT_RUN.
- Clean boot/readiness/shutdown, one Owner/one Gateway, database/asset restore bundle and Owner UAT receipt.
- Release remains HOLD until source-frozen acceptance is grounded. No inference from targeted PASS to full PASS.

B4 HOLD; ENFORCED OFF; RELEASE HOLD. No multi-channel, merge, push or deploy. Preserve E:/assistant main dirty state.
