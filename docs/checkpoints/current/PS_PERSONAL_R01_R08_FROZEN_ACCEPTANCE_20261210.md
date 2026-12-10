# Personal Server R01-R08 — frozen-source scoped acceptance

Date: 2026-12-10 (+07), DEVELOPMENT.
Candidate parent source: 2e7b01c155d0525ec762a71369a7c4798c6570aa
Source tree: 8a29a13e69da4e3be4497ad0b1643283dcbc83c0
Integration branch/worktree: integration/personal-20261210 / E:/assistant-sync-20261210.
Original E:/assistant source/dirty worktree is preserved, with SHA256 check against backup original-status.sha256.

## Environment and discipline
OS Windows 10 10.0.19045; E:/assistant/venv/Scripts/python.exe 3.12.10; SQLite 3.49.1; Alembic head 33e_personal_memory_state.
Bounded serial pytest selectors (1-3 cases per invocation), isolated fixtures, no production credentials, no production deployment. JUnit receipts in ignored .test-runtime, not bundled into the Git commit. Before changes candidate worktree was clean.
No behavioral RED was observed in this selection; production source remains frozen and unchanged.

## Current source R01-R08 verdict matrix
| Gate | Scoped verdict | JUnit receipt (all zero FAIL/ERROR/SKIP) | Still missing for FINAL acceptance |
|---|---|---|---|
| R01 startup/readiness/Owner | 3/3 PASS | r01-composed-bootstrap-2e7b01c1.xml | Same-SHA real Desktop WebView2 Owner login/logout and strict full boot/shutdown |
| R02 chat/Provider/SSE | 3/3 PASS | r02-composed-sse-disconnect-2e7b01c1.xml | Live configured Provider chat/stream, end-to-end canonical SQL turn readback |
| R03 Agent/Task | 1/1 PASS | r03-composed-agent-restart-resume-2e7b01c1.xml | Full B3 lease/CAS/Compensation parity and CR-02 ABA |
| R04 Tool/Skill/MCP/HITL | 2/2 PASS | r04-composed-websocket-hitl-2e7b01c1.xml | MCP real stdio/Owner read/deny/revoke in one composed Owner session |
| R05 SQL/CAS restore | 2/2 PASS | r05-composed-sql-cas-bundle-2e7b01c1.xml | One continuous composed Owner chat/Task/Asset restore across real restart |
| R06 Context/Memory | 2/2 PASS | r06-composed-owner-memory-summary-2e7b01c1.xml | Full provider+Owner WebView2 compaction/revoke/regrant UX |
| R07 candidate / regression | 5/5 PASS | r07-personal-cross-module-regression-2e7b01c1.xml and r07-personal-signed-http-task-2e7b01c1.xml | Full Server/Client test matrix and historic unresolved failures, PostgreSQL isolated parity |
| R08 traceability | checkpoint written | Current source SHA/tree, JUnit paths, gates and repo dirty-hash evidence | Reviewer acceptance, same-SHA full U01-U15 and GA01-GA14 verdicts |

**Total 18/18 selected tests PASS** on the exact frozen parent source. This is explicitly NOT full R01-R08 acceptance, not a release verdict, and not a claim that all previous failures were resolved.
Two R06 test warnings and one R01 warning were non-fatal; see JUnit/stdout. No skipped tests in the scoped matrix.

## Release/implementation gates
1. Personal one-owner full composed acceptance: WebView2 Client -> auth -> Provider chat/SSE -> Task -> Tool/HITL -> SQL+CAS -> restart -> restore -> Memory/correction, on one fixed SHA.
2. Source-frozen broad Client/Server/B3/B4 tests; correlate previous 48 broad R07 failures and outstanding Compensation Claim blockers rather than assuming they disappeared.
3. PostgreSQL PG01/HOLD: missing dedicated isolated DSN, explicit test opt-in and local pg_ctl/initdb/psql per read-only preflight; do not contact shared/production PostgreSQL. CR-02 grant revoke/regrant ABA still requires proof.
4. B4 HOLD, ENFORCED OFF, RELEASE HOLD, no multi-channel, merge, push or deploy. Source is still personal-server-first.
