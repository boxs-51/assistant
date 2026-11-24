# P0-05 personal SQL + CAS backup/restore — RED-first design
Date: 2026-11-24 Asia/Ho_Chi_Minh. Version PS-P005-BUNDLE-RED-01.
Repo E:\assistant; personal-server-first. Source HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Status: BUNDLE_FEATURE_RED / SQL_ONLY_CONTROL_GREEN / PRODUCTION_PATCH_HOLD.
Authority: continuation discovery, synthetic QA and test-only design. The prior checkpoint PERSONAL_SERVER_P0_FUNCTIONAL_CONTINUATION_20261123.md explicitly holds production backup/archive changes for separate Owner approval. No real DB, secret or service modifications, ENFORCED OFF, no stage/commit/merge/deploy.

## Trace and evidence
Previous P0-03 scoped GREEN checkpoint PS_P003_HTTP_AGENT_DURABLE_RED_GREEN_20261124.md introduces durable Owner AgentDefinition and additive 33a migration, not applied to real Owner DB.
Current personal_storage.py snapshot SQL-only: SQLite read-only URI + backup API + integrity/core table counts + SHA256 sidecar + staged hard-link no-overwrite. Restore validates digest/counts, copies verified pages to fresh destination. Keep this contract unchanged.
AssetService.ingest_stream creates STAGING blob/file in SQL, writes object-local bytes to blobs/<blob_id>, then finalizes SQL READY. open_content checks Owner, file/blob READY and opens object_key through LocalObjectStorageDriver. SQL and bytes have different write lifecycles; SQL integrity alone cannot prove usable media.
Existing FileBlobRecord includes backend, bucket, key, state, size, SHA256. FileAssetRecord has Owner FK, blob FK and READY state. READY file references must point to verified READY blobs.
Fresh direct QA .test-runtime/ps_p005_sql_cas_20261124/sql_only_real_control.py copies only prior synthetic P003 SQLite, uses actual AssetService and SqlAlchemyUnitOfWork, ingests new synthetic bytes and reads them, backs up and restores SQL. Exit 0: 1 Owner AgentDefinition, 2 COMPLETED Tasks, 1 READY blob; integrity ok, FK check empty, get_asset READY but open_content FileNotFoundError on fresh CAS. No real configuration imported.
New tests se/tests/transport/test_ps_f05_bundle_safety_red.py: 12 failed, 1 passed in 8.72s, exit 1. All 12 failures at missing bundle API assertion, NOT independent verified traversal/security defects. Includes future offline attestation, malformed path, missing/changed bytes, backend, staging, stale reference, Agent rows, no clobber and symlink tests. SQL-only control PASS.
Existing SQL-only targeted regression: 9 PASS, 2 SKIP in 5.22s, exit 0; OS symlink fixtures skipped on Windows. Full ORM control above independently exercised real schema. Initial combined pytest -k command failed at Windows quoting before collection; corrected with explicit node IDs.

## Proposed offline bundle contract (production approval required)
Keep existing SQL-only APIs/CLI unchanged. Add backup_personal_bundle(database, assets_root, destination, *, writers_quiesced=False) and restore_personal_bundle(bundle, destination_db, destination_assets). Require explicit True attestation: operator must stop server, GC and all other writers. Attestation is not independent proof of quiescence. No auto-stop or hot SQL+CAS snapshot claim.
Reuse existing SQL snapshot, readonly, SHA256 and fresh-publish helpers. Use ZIP_STORED archive staged on destination volume and atomic hard-link no-overwrite publish. Layout: database.sqlite, database.sqlite.manifest.json (existing SQL sidecar), bundle.manifest.json (PS_SQL_CAS_BUNDLE_V1; SQL hash/size, recorded Alembic revision if present, sorted blob ID/key/size/SHA256 records), exact blobs/<blob_id> members. No extra/duplicate members, path traversal, casefold aliases, Windows device paths, links or reparse points. Stream bounded copies; never extractall. Hashes check integrity, not authenticity against a malicious archive author. Owner-controlled restricted storage required; no encryption claim.
SQL snapshot defines inventory: check FK integrity, READY file -> READY blob, copy ALL READY file_blobs including retained roots. Backend object-local, NULL bucket, nonnegative size, canonical lowercase SHA256, safe ID and exact key blobs/<blob_id>. Reject reserved Windows names and reparse/junction/symlink components. Reject STAGING/DELETING rows. Preserve terminal/non-READY metadata but report excluded bytes; no claim those missing/error/legacy/quarantined bytes were restored. Ignore unrelated files and .tmp.

Restore validates exact members, manifest and SQL inventory independently, size/digests, schema/FKs, then stages all payloads. Reject existing/overlapping/linked destinations. Reserve fresh asset directory, populate only verified assets, publish SQL last via existing fresh hard link. Clean only newly created owned outputs on normal failure; no destructive cleanup of preexisting data. Two paths cannot be jointly atomic across crash or volumes. A crash before SQL publish may leave fresh assets requiring inspection; do not claim power-loss atomicity. Success only after both paths and independent readback validated. Prefer single fresh recovery root operationally.
Preserve SQL revision; no migration, boot or automatic switch to restored DB. Config/secrets, Chroma, client caches, external object stores and complete machine recovery are separate scope.

## Gated implementation
1. Owner approves offline contract and source scope: personal_storage.py or one narrowly factored helper, tests/checkpoint; no server runtime/schema changes.
2. Turn missing API RED into GREEN. Prior positive fixture must explicitly pass writers_quiesced=True. Preserve SQL-only behavior.
3. Add duplicate/extra ZIP member, tampered object/manifest, SQL mismatch, traversal, oversized entry and injected copy/publish fault tests. Real Windows reparse/junction tests where supported; skip is not PASS.
4. Real synthetic P003 SQL copy with AssetService upload, full restore and authorized content readback, foreign Owner denied; AgentDefinition and both Tasks intact, independent byte/hash/FK checks. No real Owner DB.
5. P0 regression and final hashes/checkpoint. Production migration, ENFORCED and release remain HOLD.

## Evidence hashes and progress ledger
- se\tests\transport\test_ps_f05_bundle_safety_red.py: e72894747d7af767426597e08761b6cb77f5d36bffb275dac890da895c38bc47
- .test-runtime\ps_p005_sql_cas_20261124\sql_only_real_control.py: aeb019481bf27de67b209afad4f38edd2ac8aaa3c63499084fcdbadb6bfa1f7d
- se\src\personal_storage.py: f4dda67a4db767e710a4f18d7375de79a6e291cff95da9854de67a54d4ece652
- se\src\infrastructure\storage\drivers\object_local\driver.py: 81f6ed20b4d05d033732d19c38c064eaa2390af978aa9d14db20f6cc9e4e216e
- se\src\application\assets\service.py: 6883099b9a60d44fc0c937b5368f94d6e66eeb038fea51800e32b681a05bfb6d

Progress: traced SQL/CAS split -> 12 contract RED and 1 SQL control PASS -> 9 existing PASS/2 SKIP -> real P003 synthetic SQL-only control confirms missing content -> scoped bundle design HOLD at production approval. No production source edits.
