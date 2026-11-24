# MOD-01 S2 FIX-02 — Phase P1 RED baseline (mixed LEGACY/Durable Message writes)

**Artifact:** MOD01-S2-FIX02-P1-RED-EVIDENCE-20261118 / v1.0
**Date/timezone:** 2026-11-18 / Asia/Ho_Chi_Minh
**Audited/unchanged Git HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**State:** P1_SQLITE_RED_PROVEN / COMPATIBILITY_CONTROLS_GREEN / PG_CROSS_VERSION_HOLD / PRODUCTION_UNCHANGED / ENFORCED_OFF
**Authority:** User explicitly requested test-only Phase P1 implementation and baseline RED evidence. This is not approval for writer, schema, migration, ENFORCED, Main Host, merge/push or release changes.
**Baseline design:** MOD01_S2_D0_FROZEN_CONTRACT_20261118.md; MOD01_S2_FIX02_MIXED_WRITER_RED_FIRST_PLAN_20261118.md.

## 1. Scope, trace and changes

Traced Gateway -> Workflow admission -> SessionRuntime -> CanonicalMessageService -> TurnReceiptRepository and SessionRepository.add_message -> SQL Message/AssetRefs. Legacy request and output do not mandatory-check ChatTurnReceipt; SessionRepository increments next_message_sequence before INSERT. Direct ORM writes bypass application checks. No production code was changed.

One **new test-only** file:
- se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py
- SHA-256: dc795534afd291b44d5e04c5d1be3e50e9dde6620ad83827807cddec0bae2e18
- Reuses _database, _Uow, _seed_asset and _image from existing test_f4_message_asset_integration.py, current CanonicalMessageService and SQL models; no shadow persistence/fixture.
- 9 pytest cases: five intentional RED oracles (R00/R01/R04/R05/R08), four compatibility controls (R03/R10/R11/R12).
- Synthetic SQLite in-memory engine, one running code version, sequential writes: this proves baseline SQL invariant violations but is NOT an old-worker binary or real PostgreSQL lock/trigger/multi-process acceptance.

## 2. Fresh exact-source test receipts

Environment: Windows Host computer-bridge Main, workspace assistant; repository venv/Scripts/python.exe, pytest with -B, -p no:cacheprovider, --tb=short; no PostgreSQL S2 DSN, migrations, external Providers or Main Host reconfiguration.

**Full RED selector**:
`venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py`
- Result: **5 FAILED, 4 PASSED, exit 1 (EXPECTED RED)**; final run 4.16 s.
- Raw local receipt (ignored, not staged): `.test-runtime/mod01_s2_fix02_p1/red_baseline_dc123e92.txt`
- Receipt SHA-256: `588316c8715d8d6b5eaae7cf599bb8c87b6edd4f1e55cfa2e5beaa9459adf7e4`
- All five failures are assertion mismatches AFTER real SQLite UoW writes; no import/fixture crash and no expected PASS was misclassified as RED.

| Case | Verified baseline violation | Expected FIX-02 invariant | Result |
|---|---|---|---|
| R00 | A committed Durable request followed by LEGACY request persisted 2 same-turn Messages vs expected 1 | Legacy writer denied when receipt exists | RED / assertion |
| R01 | Durable request + valid final then LEGACY Assistant persisted 3 same-turn Messages vs expected 2 | Untracked legacy final cannot duplicate slot/Message | RED / assertion |
| R04 | Direct ORM INSERT bypassing SessionRepository inserted second same-turn Message | Database-level fence rejects raw INSERT | RED / assertion |
| R05 | Direct SQLAlchemy UPDATE reclassified other-turn legacy Message to durable turn | Database blocks identity reclassification | RED / assertion |
| R08 | In one actual LEGACY request/asset transaction, readback (sequence, messages, receipts, refs, file_revision) was (2,2,1,1,1), expected (1,1,1,0,0) | Rejected competing write rolls back sequence, Message, AssetRef and revision atomically | RED / assertion |

**Compatibility control selector:**
`venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02_mixed_writer_contract.py -k control`
- Result: **4 PASSED, 5 deselected, exit 0, 3.39 s**.
- Local receipt: `.test-runtime/mod01_s2_fix02_p1/controls_dc123e92.txt`; SHA-256 `0e5cdc0ff6e4ebae9af8930bc0b8fc81759774eae14d7982bab12d467a068edf`.
- R03 LEGACY first -> Durable collision rollback; R10 LEGACY multiple Messages one turn; R11 Durable initial 2 Messages and one final; R12 unrelated LEGACY turn coexists in same Session.

**Existing Durable Writer regression:**
`venv/Scripts/python.exe -B -m pytest -q --tb=short -p no:cacheprovider se/tests/architecture/test_mod01_s2_fix02c_durable_writer.py`
- Result: **20 PASSED, exit 0, 41.53 s** (fresh targeted run).
- Local receipt: `.test-runtime/mod01_s2_fix02_p1/prior_durable_dc123e92.txt`; SHA-256 `ac0f50a7c56d05feb6afecc0a1943ebd6258cb295e574faf802b811369668c73`.

All test receipts record the exact repository SHA, selector, exit status and output. Failure exit=1 is expected for P1 RED and MUST NOT be called all-green.

## 3. Risk, coverage and postponed gates

- R00/R01 use currently checked-out LEGACY code path, NOT a separate immutable pre-upgrade binary. PostgreSQL trigger row-lock order and mixed-version two OS processes cannot be certified from SQLite or from these tests.
- R04 is a direct ORM INSERT, R05 a direct UPDATE; candidate database fence MUST cover both. A trigger only on INSERT is insufficient.
- R08 readback demonstrates existing successful unintended LEGACY Message+Asset writes; it does NOT demonstrate rollback success. A later candidate must reject the transaction then prove zero leftovers with fresh independent DB readback.
- Mandatory next proofs: real approved isolated S2 PostgreSQL Test DB; two worker processes and different SQL connections with old/new pinned SHA; both orderings and lock contention; trigger/marker migration compatibility, failed-transaction cleanup, postgres SQLSTATE, p95 impact and rollback.
- CR-02 policy revoke-vs-commit, HTTP attempt idempotency, execution identity, postcommit terminal and transactional outbox remain separate HOLDs.
- No test bypass of security grants, migration guards, old test oracles, database isolation or approved rollout; no production writer or migration changed.

## 4. Protected repository hygiene

At task entry exactly six pre-existing dirty documents were SHA-pinned. No modifications to:
- CHECK_POINT_ACTION.md (Git blob 6c4ee842e9724e48f67ee8fff55983c259f23d37)
- docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md (0c49efc6a09e97f58744bd794df1e9cd8f29f1e)
- docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ACTION_20261118.md (c729fd00e0a3cb3f0139128125957a804899789a)
- docs/checkpoints/current/MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ADR_20261118.md (0099ff742029c46f9b87c5b8201dac6bcd5ef471)
- docs/checkpoints/current/MOD01_S2_D0_FROZEN_CONTRACT_20261118.md (58e9c04e90251caf7d83d513a27a7c69bcbea3f7)
- docs/checkpoints/current/MOD01_S2_FIX02_MIXED_WRITER_RED_FIRST_PLAN_20261118.md (27f9914ffc76af16c0aa84714650f2867341c1cb)

Only the new pytest file and this new checkpoint document appear as additional untracked files. No source/32a or 32b migration, config, Main/Test Host, staging, commit, push or merge touched.

## 5. Exit and next handoff

**Phase P1 disposition:** P1_RED_BASELINE_CAPTURED_WITH_COMPAT_GREEN. This proves the missing mixed-mode SQL fence on the current code and preserves expected legitimate multi-Message behavior. It does not certify PostgreSQL or complete FIX-02. Before P2 GREEN, require explicit authorized source/migration scope, pinned PostgreSQL Test readiness, SQL cross-version barriers and independent review. Keep ENFORCED OFF.
