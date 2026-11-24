# P0-05 SQL + CAS bundle implementation checkpoint
Date: 2026-11-24 Asia/Ho_Chi_Minh. Version PS-P005-BUNDLE-v1.
Repo E:\assistant, HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Scope: continuation of PS_P005_SQL_CAS_BUNDLE_RED_DESIGN_20261124.md. Owner continuation accepted as scoped offline bundle implementation; no live Owner data operations, no migration, ENFORCED OFF, no stage/merge/deploy.
Verdict: SQL_CAS_BUNDLE_SCOPED_GREEN / PERSONAL_RELEASE_HOLD.

## Implementation
New se/src/personal_bundle.py; two lazy public wrappers in personal_storage.py. SQL-only APIs/CLI unchanged; no schema, Agent, Gateway or live object driver edits. Backup requires writers_quiesced=True, uses existing SQLite backup, READY SQL blob inventory, FK check, exact canonical blobs/<id>, size and SHA256, versioned ZIP_STORED with SQL sidecar and manifest. Reject staging/deleting rows, missing bytes, invalid/remote locators, unsafe link/reparse paths, hardlinked source objects, casefold collisions, unknown entries and duplicate manifest keys. Bounded per-file 16 GiB, total payload 64 GiB, 10000 blobs, JSON 16 MiB. Only READY bytes included, report excluded blob states. Atomic no-replace bundle publication.
Restore validates SQL digest, sidecar, SQL inventory, exact ZIP member set, payload digest and FK before publishing. Stage separately per destination volume, reserve fresh assets directory, hardlink verified objects, publish SQL last. Reject preexisting SQL/asset targets or SQL sidecars. Normal error cleanup only newly created matching inodes; no recursive removal of user outputs. No cross-path crash atomicity guarantee. No automatic service launch/switch.
Original positive fixture updated only to explicitly attest writers quiesced. Existing SQL-only functions unchanged.

## Evidence
Before implementation: 12 missing-API RED/1 PASS, existing SQL-only controls 9 PASS/2 SKIP, real AssetService read after SQL-only restore FileNotFoundError. After: job 109d75f3dd4082d7188e7a9579b9ca10 completed exit 0, 26 PASS/1 SKIP in 67.30s. Synthetic duplicate ZIP generates expected warning; real symlink case skipped due Windows privilege. Covers traversal, corrupt/missing blob, unsupported backend, staging, stale reference, hardlink, archive link, duplicate/extra/missing/deflated members, oversized payload, duplicate JSON key, tampered manifest/inventory, SQL publication fault rollback, existing sidecar, no clobber, Agent rows and SQL-only control.
Real QA job b24b465138b3b6a66e9c5e0378cef150 exit 0, 16.016s: .test-runtime/ps_p005_bundle_green_20261124/verify_bundle.py uses previous synthetic P003/P005 SQL and AssetService, never actual personal DB. Restored one AgentDefinition, two COMPLETED Tasks, one READY blob, exact bytes and hash, SQLite integrity ok/FKs empty, foreign Owner denied. Source SQL digest unchanged. Bundle SHA256 7d634a398724ed9154be2b7ba8d9b95eba68574f45c367b3db2c8ca28b9b2067. This E2E preceded final duplicate-manifest/cleanup hardening, which was tested by the final safety suite.
Selected P0-02/P0-03/P0-04 regression job 54c10cfe2da0b0f47c70d0f0addbfacf exit 0, 34 PASS in 41.80s. No claim full project coverage.

## Scope, integrity, remaining risks
- The earlier 40s synchronous test attempt was a wrapper timeout, not PASS. The independent final safety job and real AssetService job have complete exit receipts. Combined original ORM suite job ed57dd291b037e4a99869a4ddb913ce4 was still running at last inspection (36 progress characters, no terminal result); not counted as green.
- AST validation passed for all four edited/new Python files. git diff --check exit 0 (existing CRLF warnings), index empty, HEAD unchanged. Existing protected main.py, personal_agents.py, AssetService and object-local driver SHA256 match prior checkpoints.
- Explicit offline attestation is not a verified writer lock; no hot SQL+CAS backup claim. Trusted Owner filesystem and archive custody required; checksums are not signatures/encryption. Limits apply to entries/payload after stdlib ZIP directory parsing; untrusted huge central-directory metadata remains outside supported threat model. No cross-volume/power-loss atomicity or automatic recovery of interrupted publication. Missing/error/legacy/non-READY data, credentials, config, Chroma, external stores and whole-machine recovery not covered.
- Real Owner DB backup/migration, physical GUI/provider E2E, PostgreSQL, migration chain and release remain separate gates. No automatic production restore/migration.
- Progress: feature RED -> isolated offline bundle implementation -> real AssetService GREEN -> 26 safety PASS/1 SKIP -> 34 regression PASS -> release HOLD.

## Final SHA256
- se/src/personal_storage.py: 6cf221ff32ddfe35b60dd4258f68e5effbd477a8ddd6f501acf0375c05085e23
- se/src/personal_bundle.py: 24ce33c30c4de58323e5baf7168fe8e7e8a2883e8973574d7cd4adb319db5873
- se/tests/transport/test_ps_f05_bundle_safety_red.py: 4beb8aa5fe38a97aa20cb673d6ad7caa18558d9c982d29a913cc1d150fbfefa2
- se/tests/transport/test_ps_f05_sql_cas_bundle_red.py: dabf61e8c0e358ce6cb84f965440357fe2f3a1ec0d92bfb71c042979c9c65603
- .test-runtime/ps_p005_bundle_green_20261124/verify_bundle.py: b6f2da66a3529bc8a111ed921d549a89604f4f8a70bc59208bc141eff4a633f9

## Final combined test receipt (supersedes running observation above)
Job ed57dd291b037e4a99869a4ddb913ce4 EXITED, exit 0, output_complete true: 34 passed, 3 skipped, 1 expected duplicate ZIP warning in 181.31s. Includes original SQL-only suite, original real ORM SQL+CAS RED and initial bundle-safety cases. Overlaps final 26 PASS/1 SKIP safety suite, so do not sum as independent tests.
