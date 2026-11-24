# PERSONAL SERVER STABILITY — PS-F05 SQLite + First Owner, 2026-11-20

Version: PS-STAB-01/v1.0
Repo: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)
Task: Continue toward a stable one-Owner personal server, do not broaden architecture.
Verdict: New operational functions PASS_WITH_LIMITATIONS; overall server NOT_RELEASE_READY.
Controls: preserve all prior dirty files, ENFORCED OFF, no commit/stage/merge/push/deploy/Host change.

## Baseline

Pre-change .test-runtime/ps_stability_20261120/baseline.json, SHA256 a82e97c7c35b4c28bc56faa0e4e331ef34228f92aeb04ca9bba3fb9361c5c6e1.
128 initial Git porcelain paths pinned SHA256; all existing regular-file bytes and status paths verified unchanged. New test/operation modules only:
- se/src/personal_storage.py: SHA256 f4dda67a4db767e710a4f18d7375de79a6e291cff95da9854de67a54d4ece652
- se/src/personal_owner.py: SHA256 25891611e633379b291f7c5ad847cbefa88aec0badb0d6bb6939b5ef519e3933
- se/tests/transport/test_ps_f05_personal_storage.py: SHA256 dc36ff6a9fc7d2459451eb35ab70f46ba57a586bb7b8f5685e85a8c0238dafb7
- se/tests/transport/test_ps_personal_owner_bootstrap.py: SHA256 c5c1e7c580371f0161ecf7485d44e365803ab25a9650b58c1d115aad4177c8fa

## PS-F05 online backup/fresh restore

Optional CLI (examples; NOT run against actual Owner data):
  venv\Scripts\python.exe -B -m se.src.personal_storage backup --source "E:\assistant\data\gateway_storage.db" --output "E:\private_backup\personal.sqlite"
  venv\Scripts\python.exe -B -m se.src.personal_storage restore --source "E:\private_backup\personal.sqlite" --output "E:\assistant\data\recovered-new.sqlite"

Backup uses SQLite native online backup against read-only source, preserving committed WAL snapshot; verifies PRAGMA integrity_check and table presence for users, sessions, messages, agent_tasks, agent_tool_calls, agent_tool_results. Manifest includes SHA256, database byte length, row counts and UTC timestamp; NO message bodies or secrets. Backup or restore NEVER overwrites an existing destination, uses same-filesystem staging plus atomic no-clobber hard links. Restore checks manifest hash/size/schema/counts before publication. Existing or dangling destination symlink is rejected before path resolution. Nothing runs automatically on app startup.

PS-F05 original first RED: missing functionality, red_single receipt SHA256 ccad70852df0e3412378f631912e3581cd591d873a4721835ef614f75b35defb. Later security-specific behavioral RED: two deterministic symlink guards fail before code fix, receipt symlink_deterministic_red.txt SHA256 c77cb8ceb8013a3bdb2e7febdf3da2d30a8e9cb00fc1a7841bf98c34ceab23e4. Corrected NEW module path validation only. Test harness previously needed explicit SQLite connection close on Windows; test-only correction, no production-source changes.

Final PS-F05: 10 PASS, 2 SKIP (physical symlink fixture creation unavailable on this Windows host). Receipt .test-runtime/ps_stability_20261120/ps05_green_final.txt SHA256 4f0d4c3112253fd91ed11fb40fac00c822719dfb457dcd76fac8738abc86044e. Deterministic symlink negative oracles PASS; do not misrepresent these as real Windows symlink tests.

This is ONLY SQLite pages, not object-local assets, Chroma index, TLS/key/config secrets. Manifest is not cryptographically signed; checksum detects accidental modification, not malicious replacement of both manifest and file. Store snapshots in Owner-only encrypted locations. Restore target MUST be fresh; operator deliberately switches DB after stopping app.

## First Owner local bootstrap

New CLI (use ONLY with server stopped and an EXISTING schema-ready personal SQLite file):
  venv\Scripts\python.exe -B -m se.src.personal_owner --database "E:\assistant\data\gateway_storage.db"

The console asks Owner email, name, password (via getpass), confirmation, does not accept --password in shell args, refuses noninteractive stdin. Uses existing Argon2 hasher, UserRepository, OrganizationRepository, MemberRepository and canonical SqlAlchemyUnitOfWork to create exactly one User + Personal Workspace organization + admin Member transactionally. BEGIN IMMEDIATE serializes concurrent bootstrap attempts, refuses database missing/schema invalid, and fails closed when any user or organization already exists. Password 12-256 chars, no password/email/token in return receipt.

Initial structural RED missing personal_owner module: owner_red.txt SHA256 9a08f7e629de7a5a24f83f044b54503014a291ec013b6917c241a73adeaf0e31. Initial test fixture synthetic .invalid email rejected by existing EmailStr; corrected fixture to example.com. Final owner tests 5/5 PASS with one nonblocking Argon2 packaging deprecation warning. owner_green_v2.txt SHA256 59a1f8226b2d5d353b20624459411a76487b78fee864f6ffe34bf8ac7bab0aad.

No actual Owner was created or modified. New DB schemas in QA were created from registered real SQLAlchemy models only in isolated temporary SQLite.

## Genuine Auth + backup + restored Auth E2E

QA script .test-runtime/ps_stability_20261120/owner_backup_e2e_v2.py, synthetic generated secrets and local SQLite. Runs actual personal FastAPI create_app lifecycle, AuthMiddleware, LoginService, Argon2/JWT, canonical SQL. No override of Auth dependencies. Provider Mock, no external network.

Observed before backup: health 200, ready 200; guest 403; wrong-password login 401; correct login 200; /v1/auth/me with token 200. Backup occurs while TestClient app is running. Restore into new SQLite file. New FastAPI lifespan using restored SQLite again: ready 200, guest 403, wrong password 401, correct Owner login 200, /v1/auth/me 200; independent SQLite integrity_check=ok and users=1.

Final E2E status exit 0. Log owner_backup_e2e_v2_run.txt SHA256 bfb6d93979704681a76d74954e3f8674a7aa2663014464bad3bbfd59c506f543. Structured receipt stability_login_backup_restore_v2_receipt.json SHA256 ba5992f7b33aa7c364542370eb8c2cc66be746a08da5e615baa955b9cabbb612. Receipt excludes secret/password/token. This is actual ASGI application and SQL, not an external OS Uvicorn process or real personal Owner DB.

## Regression receipts

Server scoped: 42/42 PASS, 1 Argon2 deprecation warning, test selections PS-F05 initial 8 tests, First Owner, PS-F01 bootstrap/readiness, PS-F03 Task GET, Phase4 Agent. personal_server_stability_regression.txt SHA256 e3cfc6ea8702d3c22d6987ce953816f02f56cd0b9cc90a48a280e0132c9aa4d5. It preceded the final symlink-only security change; final PS-F05 tests and subsequent real E2E were rerun on final source.
Client scoped: 39/39 PASS with PS-F02 personal chat and PS-F04 HITL architecture coverage. personal_server_client_regression.txt SHA256 364a226f118984920dad22d95f1ac853043465b6954eac77dae1fcadab005974.
Previous PS-F04 real TCP/WebSocket HIGH-risk Tool HITL approval/denial persisted SQL is established by its checkpoint, not re-run in this slice.

## Current HOLD / next priorities

P1 AUTH: se/src/transport/gateway/authentication/services/registration_service.py::initiate_registration logs OTP code=otp. No verified private delivery mechanism for generic registration. This is OPEN and must be fixed or the registration route disabled in personal profile before production. Local first Owner CLI avoids the OTP pathway but does not disable the old route.
P1 FIRST-RUN: canonical schema migration/first database provisioning not tested automatically. No migration executed in production; QA used Base.metadata.create_all only.
P1 STARTUP FAILURE: mid-startup rollback/cleanup inside prior dirty se/src/main.py is not proven; normal shutdown has tests.
P1 PROVIDER: actual external LLM credentials and previously observed offline Mock Provider timeout not fully diagnosed.
P1 BACKUP SCOPE: assets/Chroma/config/secrets not backed up. No encryption, scheduled backup or multi-file atomic snapshot.
P1 GUI: physical desktop HITL/Owner onboarding/Client input NOT_RUN; advanced SSE recovery, hard-kill and multi-process exactly-once HOLD.

No ENFORCED activation, multi-user, production DB operation, merge, commit or Main update.
Verdict: PS-STAB-01 functions implemented and tested, but release remains HOLD pending above minimum safety gates.
