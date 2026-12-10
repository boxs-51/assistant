# Personal Server R04/R05 Owner-HITL and WAL restore acceptance slice (2026-12-10)

Source under test: 8d686652e55a8860d7302ed3b1c130dbfc09a27d
Branch/worktree: integration/personal-20261210 / E:/assistant-sync-20261210.
Scope: single Owner, Desktop and localhost gateway, no multi-channel, no real provider credentials.

## Frozen-source scoped evidence
- .test-runtime/personal-p0-r04-hitl-approval.xml: **3/3 PASS** — actual Client/Gateway/Agent Tool with HITL approve and deny parameterization, plus mandatory callback fail-closed.
- .test-runtime/personal-p0-owner-history-sqlite-restart.xml: **3/3 PASS** — Owner login/connection and history after authentication, summary surviving SQLite restart without removing canonical messages.
- .test-runtime/personal-p0-r05-wal-backup-restore.xml: **3/3 PASS** — committed canonical SQLite WAL backup, restoration to isolated database, exclude uncommitted writes, tampered restore refused before target creation.
- Total **9/9 scoped PASS**, no failures, errors or skips; JUnit receipts are ignored runtime outputs under .test-runtime.

## Result and remaining gates
This extends previous frozen 12/12 scoped R01-R06 smoke, but is not full combined Personal acceptance. These are isolated mock/fixture workflows and do not prove all functions on the same running owner desktop instance or live Provider configuration. Full R01-R08 composed Owner WebView2 acceptance, provider live handling with explicitly permitted test credentials, MCP/HITL runtime, SQLite+Asset bundle restore and PG01/CR-02 cross-PID parity remain necessary. Existing broad B3/B4 FAIL/HOLD and Compensation Claim blockers are not waived.
Only documentation changes in this slice. B4 HOLD, ENFORCED OFF, RELEASE HOLD. No multi-channel, merge, push or deploy.

## PG01 read-only preflight (2026-12-10)
- Read-only: python -m tools.r14_pg01_preflight on source 8969a14a, status HOLD. asyncpg_installed=true; dedicated_loopback_dsn_valid=false, both backend/test opt-in flags false, pg_ctl/initdb/psql not present on PATH. database_contacted=false, ddl_executed=false, pg_race_tests_executed=false.
- PG01 cannot safely be run or reported PASS on the current host profile. Only use a verified isolated PostgreSQL backend and explicit test opt-in; never substitute default PG port or production credentials.
