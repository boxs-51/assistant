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


## 7. Windows profile A and deferred Linux WSL2 (2026-12-24)

### Windows elevation boundary
- Host terminal inherits the Host process token; Host status provides no elevation broker or alternate identity.
- Rechecked identity: DESKTOP-D2TE8OM\ADMIN; Administrators SID is deny-only; integrity is Medium (S-1-16-8192); WindowsPrincipal.IsInRole(Administrator)=false. Current process is NOT elevated.
- Administrator group membership alone is not elevation. Do not bypass UAC, manipulate tokens, change group membership or route privileged work through an unrelated process.
- An authorized operator must open PowerShell through normal local UAC consent (Start menu > PowerShell > Run as administrator, or Start-Process powershell -Verb RunAs from an interactive desktop). Verify identity, group attributes, integrity and Administrator role from that exact session. Current Computer Bridge terminal cannot attach to or inherit that elevated window.
- If a particular setup action requires elevation and no authorized elevated channel is available, hold only that action; continue offline checks and any valid standard-account path.

### Windows profile A: Administrator provisions, restricted runtime
- Prefer an existing approved standard local runtime account and owner-level provisioning. An Administrator may perform a specific account/ACL setup action only if that action cannot be done safely otherwise; this is not a prerequisite for all PG01 work. initdb and postgres.exe MUST execute as a dedicated restricted identity outside Administrators.
- Runtime identity gets only Modify on its fresh PG01 data directory and read/execute on verified binaries. Provisioning principal retains minimum setup/cleanup rights.
- Use a fresh Git-ignored .test-runtime directory; verify ACL inheritance and effective access. Never reuse an unverified cluster.
- Use protected credential prompting; never put passwords or DSNs in arguments, scripts, history or logs. No Windows service, stored-credential Scheduled Task, firewall exception, remote listener or runas /savecred.
- Bind 127.0.0.1 only; SCRAM-SHA-256; dedicated empty r14_pg01_* database; separate least-privilege test role; fsync, synchronous_commit and full_page_writes on; port 55000-55999.
- Record binary version/hash, runtime SID, cluster path, PID, port, ACL and redacted preflight receipt. Never stop unrelated services/processes.
- If policy prevents a restricted identity from running the bounded process, do not run PostgreSQL as Administrator; record blocker and remain HOLD.

### Linux WSL2 design only
- Target Ubuntu WSL2 as an independent future profile. Do not install WSL, enable optional features, create/download distro, install packages or run Linux PostgreSQL until separately authorized.
- When authorized, use dedicated non-root Linux PostgreSQL identity, fresh Linux-native data directory, loopback, SCRAM, isolated DB/role and separate receipts. Never share data directories with Windows.
- Require exact SHA/dependency/backend evidence and independent CR-02/R12 PASS, zero skips and cleanup proof on each OS. Cross-platform parity is not established by Windows-only tests.

Decision: Windows profile A selected; profile B (PostgreSQL as Administrator) rejected. WSL2 selected for future design but installation/execution deferred. PG01 remains HOLD pending a verified restricted runtime identity and isolated environment; elevated-token proof is not a blanket prerequisite.

## 8. Least-privilege continuation (2026-12-24)

Section 7 records the earlier Bridge token state; it does not make elevation a prerequisite for all PG01 work. The requirement is a dedicated PostgreSQL runtime identity outside Administrators and narrowly scoped data-directory access. Any privileged setup action is separate and bounded.

Current inventory at HEAD 59b5c3fe: asyncpg and PostgreSQL 18.7 binaries exist in .test-runtime/r14_pg01/pgsql/bin. Preflight uses shutil.which, so that directory must be added to the current process PATH for binary discovery; no machine-wide PATH change is needed. Mandatory-backend, opt-in and DSN are absent; no PG process, listener or fresh data directory exists. CodexSandboxOffline and CodexSandboxOnline are standard Users, but their ownership/logon suitability is unverified. The retained binary directory inherits BUILTIN\Users Write, so it is not trusted until a verified copy is staged with a narrow ACL.

Least-privilege sequence: (1) verify an approved existing standard account's SID, group membership and effective token; (2) stage vendor-verified binaries where BUILTIN\Users cannot write; (3) create a fresh ignored data directory owned by runtime identity and grant Modify only there; (4) run initdb/postgres as that identity, loopback-only, SCRAM, dedicated DB/role, durability on, port 55000-55999; (5) inject DSN securely, set mandatory flags, run all PG01 selectors with zero skips and capture hash/SID/ACL/server/cleanup receipts.

Do not send credentials in chat, create accounts or change ACLs without validating scope. If an existing standard identity cannot be launched through an authorized channel, stop at that boundary and request authority only for the exact missing operation. Never run PostgreSQL as Administrator or weaken ACLs.

Offline evidence: PG01 integration 24 PASS / 6 explicit PG-gated SKIP; preflight architecture 5 PASS. These are not real PostgreSQL acceptance. Elevation is optional and operation-specific; real PG01 remains HOLD pending verified identity, protected binaries, fresh cluster and secure DSN.

## 9. Historical Windows runtime-identity decision — approval withdrawn (2026-12-25)

The 2026-12-24 note recording approval for CodexSandboxOffline is superseded. The Owner subsequently withdrew that approval and paused PG01. Do not use CodexSandboxOffline or CodexSandboxOnline as a PostgreSQL runtime identity unless the Owner gives a new, explicit approval.

PG01Runtime was separately created as a standard local account (not a member of BUILTIN\\Administrators). Account creation is an observed fact only; it does not grant approval to use that account for PostgreSQL execution, provisioning, or ACL changes. Do not infer such authority.

PG01 remains HOLD. No PostgreSQL process, cluster, database, DSN, ACL change, or account change is authorized by this historical note. Resume only after the Owner explicitly reauthorizes the exact runtime identity and execution boundary, and the required isolated OS sandbox is available. Never run PostgreSQL as Administrator or bypass UAC.
