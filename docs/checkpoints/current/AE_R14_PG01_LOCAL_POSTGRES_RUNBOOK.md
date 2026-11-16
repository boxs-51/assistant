# R14-PG-01 — isolated local PostgreSQL runbook (Windows)

**Status (2026-11-17):** LOCAL_POSTGRESQL_TESTED / 30_OF_30_PASS / STOP_READBACK_PASS
**Historical section:** §1 documents the earlier unavailable-backend state; §6 below contains the subsequently executed in-repo environment.
**Audit base:** audit/r14-pg01-red-first @ e1b56223f19f443f751b255484267eccb24c88f3.
**Date / timezone:** 2026-11-16 / Asia/Ho_Chi_Minh.
**Source:** [test fixture](../../../se/tests/integration/test_r14_pg01_postgres_races.py) and [read-only preflight](../../../tools/r14_pg01_preflight.py).

## 1. Proven Host inventory and authority

The Windows Host has Python 3.12 and the repository virtualenv, but no installed PostgreSQL service, pg_ctl, initdb, psql, Docker/Podman or asyncpg. WSL commands are discoverable but the distribution listing did not reveal a usable installed distribution. A package manager exists; **it was not invoked to install or update anything**.

Provisioning PostgreSQL, changing Windows services/firewall, modifying runtime dependencies, connecting to an existing database or downloading binaries requires separate authorization and verified source/integrity. This runbook is a design and preflight, not permission to execute changes.

## 2. Required isolated system design

- Use a newly provisioned, temporary **local PostgreSQL cluster** with binaries from a verified release, running under a non-administrative Windows account; cluster storage in a Git-ignored workspace-local path such as E:\assistant\.test-runtime\r14_pg01, never in tracked source directories.
- Local TCP only: listen on 127.0.0.1, port **55432** or another free port in **55000–55999**. Reject 5432, unspecified ports, remote DNS, tunnels and machine-wide PostgreSQL instances.
- Restrict pg_hba.conf to SCRAM-SHA-256 authentication for 127.0.0.1/32 and ::1/128. No trust authentication, external listener, inbound firewall exception or shared credentials.
- Keep **fsync=on, synchronous_commit=on, full_page_writes=on**: these are durability/race acceptance tests. For small fixture load, bound max_connections (e.g. 15) and shared_buffers (e.g. 32 MB), subject to startup measurement.
- Create an empty database named **r14_pg01_isolated**, owned by a dedicated login **r14_pg01_runner**. Role privileges: NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS. The role must own this DB to create/drop 24 test tables but have no other database access grants.
- Use separate strong secrets for cluster administrator and test role, injected from protected local secret storage into the specific test process; never write the password or full DSN to repo, process arguments, logs or terminal history.
- No SQL migrations, CREATE TABLE or DROP TABLE are allowed against any database other than this dedicated empty test DB.

## 3. Safe preflight and execution (not run against PostgreSQL yet)

After explicit authorization and verified local provisioning, check binary authenticity, Windows account, exact storage path, server binding, pg_hba and DB ownership manually. Configure only the test process environment, without disclosing the full DSN.

PowerShell commands to run **after** credentials have been injected by an approved secret-handling method:

~~~powershell
$env:R14_PG01_TEST_ENABLED = "1"
$env:R14_PG01_REQUIRE_BACKEND = "1"
# R14_PG01_TEST_DSN must already be injected securely.
# Expected structure: postgresql+asyncpg://r14_pg01_runner:<SECRET>@127.0.0.1:55432/r14_pg01_isolated
.\venv\Scripts\python.exe -B tools\r14_pg01_preflight.py --strict
.\venv\Scripts\python.exe -B -m pytest -q -ra -p no:cacheprovider se/tests/integration/test_r14_pg01_postgres_races.py
~~~

The preflight is **read-only**: it reports booleans for local binaries, asyncpg, DSN validity, opt-in and required-backend flag without printing credentials or contacting the DB. It exits 2 when blocked. READY_FOR_LOCAL_ATTESTATION is configuration readiness, **not** PostgreSQL PASS.

When R14_PG01_REQUIRE_BACKEND=1, no absent backend may silently SKIP. Six PostgreSQL variants must execute with real transactions and conclude with zero skips. Do not bypass an admission failure by renaming an existing DB or weakening DSN restrictions.

## 4. In-test safety and race evidence

- Verify current_database matches DSN; inet_server_addr is loopback; current DB owner equals current test role; the role has no elevated rights.
- Refuse pre-existing relations, functions, custom schema/types/extensions. No server-wide modification.
- Hold a session-scoped pg_try_advisory_lock derived from dedicated DB name across DDL/test/cleanup; a second runner must fail rather than collide.
- Create/drop exactly the frozen 24-table Agent/Capability subset; foreign-key closure checked. DDL compilation is not a live database test.
- ADOPT scan-first must finish the actual CREATED-claim scan before CREATE attempts Task serialization lock. Missing barrier or timeout fails.
- Required receipts: transaction/row-lock order, Task revision, claim state/rejection code, CAS rollback, two ADOPT orderings, SQL version, exact Git HEAD and per-selector test results. Never log credentials.

## 5. Cleanup, rollback and blockers

If interrupted after schema creation, the fixture can leave test tables. The next run refuses a nonempty schema; inspect and retire **only** the dedicated ephemeral cluster under approved disposal. Do not weaken the empty-DB check to remove unknown objects.

After acceptance, shut down only the recorded temporary cluster, archive redacted evidence, then remove its ephemeral storage through approved cleanup. Never stop system PostgreSQL services or delete unverified directories.

**Current HOLD:** No server/driver/DSN present; six real PostgreSQL tests NOT_RUN. No production code, main branch, external DB or Host software was changed by this preparation.

## 6. Actual execution on current development repo (2026-11-17)

This replaces the historical NOT_AVAILABLE status above, without erasing earlier failed receipts.

- Python: E:\assistant\venv\Scripts\python.exe (3.12.10), asyncpg 0.31.0 installed in that venv with uv pip. No global Python changes.
- PostgreSQL 18.7 Windows x64 portable archive from the vendor's HTTPS release endpoint; downloaded ZIP SHA-256 verified against vendor .sha256 sidecar: ead0bbc27fb678fa24dcf86b738981323042abd073c744103bf7f3aed23f9a33.
- Extracted only bin/lib/share to Git-ignored .test-runtime/r14_pg01/pgsql (about 144 MiB). No system installer, Windows service or inbound firewall change.
- initdb created a fresh ephemeral cluster and random admin/test credentials in memory. Test role r14_pg01_runner owns r14_pg01_isolated, uses SCRAM, has no cluster-admin privileges. Port 55432, loopback only, shared_buffers=32MB, max_connections=15, fsync/synchronous_commit/full_page_writes=on.
- Local preflight ran as a module from repo root with R14_PG01_REQUIRE_BACKEND=1 and R14_PG01_TEST_ENABLED=1; exit code 0, all readiness flags true.
- First real PostgreSQL run: 25 passed / 5 failed, caused by inherited SQLite fixture FK flush order and a unit-test expectation of SKIP under required-backend mode; these were fixed in test files only.
- After fixture correction: 30 passed / 0 skipped in 38.89s. Repeat clean fresh-cluster run: 30 passed / 0 skipped in 8.79s. No changes in se/src.
- Slow fsync during shutdown once exceeded a 30s pg_ctl wait, but the server log proved it shut down. The controlled rerun increased stop timeout to 90s and verified pg_ctl status afterward; job exit 0 and POSTGRES_STOP_READBACK_PASS.
- Three scoped SQLite R9-H selectors rerun after helper change: 3 passed in 41.28s.
- Cleanup: test server stopped, port verified free, ephemeral cluster data (~67.6 MiB) and download ZIP (~371.5 MiB) removed. Kept server-only binaries and redacted pytest receipt under ignored .test-runtime for direct reruns.
- Full restart + Agent HITL + K1/K2 composition and complete CI matrix remain outside this PG-01 slice.

[Detailed exact-backend receipt](AE_R14_PG01_REAL_PG_20261117.md).
