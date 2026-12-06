# UAR-01B3 - Isolated PostgreSQL renewable SQL parity
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base 12a28394; production source 8a3f88b8; test commit a9b75b7a.
## Scope and reuse
Test-only real PostgreSQL parity of existing B3 root admission race and root WAITING/ResumeClaim replay, rollback, competing claim contracts. Reuse _postgres_store (R14-PG01 exclusive advisory lock, loopback DSN, restricted DB owner, empty DB, frozen DDL subset) and existing B3 contract test bodies; seed two required Session rows. No production SQL or configuration changes; no SQLite fallback. PostgreSQL tests require explicit opt-in/required backend and are separate from 194 SQLite cases.
## Evidence
- Job fb2e913054bfca82ab97853b41b207b0, exit 0, output complete, PostgreSQL 18.7 Windows, local 127.0.0.1:55432, dedicated r14_pg01_runner / r14_pg01_isolated, fresh data_b3 cluster. Canonical preflight exit 0, all checks true. 4 collected, 4 passed in 9.95s, no skips; root_race, resume_replay, resume_rollback, resume_race. First run GREEN, no behavioral RED, no production fix needed.
- Reused previously verified portable binaries and existing ignored run_pg.py runner with only dedicated data/log/password-file/receipt/test-selector paths changed in ignored run_b3_pg.py. Original runner unchanged. No global install, external DB, live migration or production credentials.
- POSTGRES_STOP_READBACK_PASS, independent pg_ctl status exit 3, port free, temporary password file absent, owned ephemeral cluster removed. Redacted receipt .test-runtime/r14_pg01/b3_pg_pytest_sanitized.txt SHA256 5cfad13d9b0fef853bc330ef8db25ffa135520888e5d0c32ed327a2fc8fb3c83. No running jobs.
## Remaining
Scoped SQL parity only. PostgreSQL post-commit result grant/Owner/Session and scope-backed epoch races, broader lock-order evidence, actual transport/queue egress revocation, other terminal states, full current-source SQLite regression remain OPEN. 191/191 frozen SQLite at 6d88ea44; current production source 8a3f88b8 has 9/194 SQLite PASS (185 not rerun), plus 4/4 PG scoped PASS. B3 PARTIAL; no activation, provider, push/merge/deploy; B4 HOLD, ENFORCED OFF.
