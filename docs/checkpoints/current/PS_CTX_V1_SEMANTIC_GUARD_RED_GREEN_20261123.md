# PS_CTX_V1_SEMANTIC_GUARD_RED_GREEN — Personal-server V1 safety (2026-11-23)

**Status:** V1_SEMANTIC_GREEN / V2_REGRESSION_GREEN / GEMINI_SHAPE_RED_REMAINS / ENFORCED_OFF.
**Authority:** Owner approved minimal production edits to se/src/context/claim_evidence.py and se/src/context/manager.py, plus focused test adjustments; NO stage/commit/merge/push/deploy.
**Workspace:** E:\assistant; HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3; branch feature/mod01-s2-server-default-red-first.

## Input / before hashes
- Design: docs/checkpoints/current/PS_CTX_V1_SEMANTIC_GUARD_DESIGN_20261123.md SHA256 b40058d8ed397df4c1db00d42123e29846b5672dea53b786e23c974b03d939eb.
- manager.py old dirty hash d7cf291912defb5fe2f81fc0b22e4669a924f674e11e36e6afedcc8b1dee8213.
- claim_evidence.py old untracked hash 5899097c6277b435e5263379f869ab16edddd74c94da11f121e2f4f62c729a65.
- compaction.py untouched hash ba14fe6630b50f266b9ae0c3d790297ad7b07bc127a87ba28270263c5b4b5274.
- previous V1 RED file SHA256 abf64740beb82614bb2dbe4a5cdad584ab4ccfa4fc6806af0b5333d84fd37050, 8 FAIL / 6 PASS; source mismatch was factual (false SQLite/PostgreSQL decision accepted).

## Scope of patch (no source rewrite, no new architecture)
- claim_evidence.py: added mentioned_database_values(text), reuses existing _VALUE / _DATABASES; owner_database_decision and all V2 receipt validation unchanged.
- manager.py: introduced V1-scoped _v1_summary_supported; handles legacy generic KEY=VALUE guard, followed by strict whole-sentence third-person DB-decision grammar, source Owner-only single direct affirmative evidence, no corrections/repeated/ambiguous DB references.
- Applied V1 gate to exactly five paths: V1 new result before UoW commit; V1 matching fast return; V1 previous prefix reuse for incremental prompt; V1 Owner read; V1 verified compaction read.
- No V2 path modifications. No updates to compaction.py, SQL schema, Gemini Provider DTO, Gateway, main/kernel/lifecycle or authority fences.
- Conservative compatibility: non-database V1 summaries accepted as before; supported single-owner DB selection V1 accepted; ambiguous or novel DB wording fails closed. Does not claim verification of arbitrary natural-language V1 facts.

## Test evidence (mock / isolated only)
- Extended V1 test: se/tests/transport/test_ps_ctx_v1_prose_database_semantic_red.py; **32 PASSED / exit 0 / 2.18 s**. Includes prior 8 RED, controls, valid V1 replay, forbidden V1 reuse, incremental poisoned-prefix isolation, ambiguous/quoted/negative/multiple source/assistant-only cases. Test now targets ContextEngine._v1_summary_supported rather than generic compaction guard.
- V2 and SQLite integration: six suites including se/tests/integration/test_ps_summary_v2_sqlite.py; **49 PASSED / exit 0 / 32.40 s**.
- Owner scope test: se/tests/transport/test_ps_session_summary_owner_red.py; **4 PASSED / exit 0 / 2.91 s**.
- Provider logging/preflight tests: two suites; **11 PASSED / exit 0 / 1.17 s**.
- Native Gemini separate preexisting RED: se/tests/transport/test_ps_ctx_gemini_native_v2_boundary_red.py **5 FAIL / 4 PASS / exit 1** due unchanged GatewayMessage.content=list to summary str boundary; do NOT attribute to this V1 patch or claim Gemini QA GREEN. Uses MockTransport/fake credentials.
- One provisional command named absent se/tests/transport/test_ps_ctx_summary_sqlite_persistence.py (pytest exit 4); superseded by real SQLite integration above. No missing-file test counted as functional failure.

## Final integrity
- se/src/context/manager.py SHA256 06c038542bc3f7de4015338eea2d24b11f40edd41f71300da3a0649fbe384a0d.
- se/src/context/claim_evidence.py SHA256 64e5af1248a5e81225c5ab92c4b781562fbbe35dee18d1897478d54535d51841.
- se/tests/transport/test_ps_ctx_v1_prose_database_semantic_red.py SHA256 f41b9e1e5c03cd7367a90872d0bfd76dc7a8566847af7fdd274bf804bca7c919.
- se/src/context/compaction.py unchanged SHA256 ba14fe6630b50f266b9ae0c3d790297ad7b07bc127a87ba28270263c5b4b5274.
- Git stage empty, HEAD unchanged, git diff --check exit 0 (preexisting LF/CRLF warnings), all prior dirty worktree files preserved.

## Remaining HOLD / limitations
- No actual authenticated Gemini egress. Gemini shape fix is a separate unapproved patch, still RED.
- V1 with no SQLite/PostgreSQL decision retains generic limited structured-fact checking; no general semantic provenance claimed.
- Existing poisoned V1 metadata is not deleted or migrated. Verified API paths decline it; direct future SQL metadata readers must not trust it.
- No cross-provider production E2E, PostgreSQL E2E, or deployment authorized in this turn.


## 2026-11-23 continuation QA addendum — fixture contract reconciliation

**Scope:** test-only follow-up on Owner-approved V1 semantic guard; no additional production modification or architecture change. Same workspace/branch/HEAD; ENFORCED OFF; no stage, commit, merge, push, deploy or live Provider invocation.

- Fresh pre-adjustment V1 test: test_ps_ctx_v1_prose_database_semantic_red.py: **32 PASS**. Independent broadened 6-suite V1/V2 run revealed **3 FAIL / 26 PASS**, localized to legacy V1 fixtures rather than V2 claim validators: the SQLite integration fixture assumed bare CONFIRMED_DB=SQLite was an unambiguous first-person Owner choice, and the provenance fixture claimed an Owner SQLite choice absent from canonical source.
- Modified only test fixtures, keeping assertions for rejection before SQL commit, SQLite reopen/canonical Messages, source digest, ACL, append/edit invalidation and replay. se/tests/integration/test_ps_summary_semantic_sqlite.py now uses first-person canonical Owner choice plus bounded third-person model summary. se/tests/transport/test_ps_verified_summary_source_red.py now uses a matching canonical Owner statement.
- Added a regression control to se/tests/transport/test_ps_ctx_v1_prose_database_semantic_red.py: the generic KEY=VALUE checker may accept bare CONFIRMED_DB=SQLite, while the V1 Owner-decision guard must reject it without explicit canonical first-person evidence. This intentional conservative V1 limitation is not a general-purpose KEY=VALUE parser regression.
- Focused affected fixture suites: **5 PASS / exit 0 / 54.22s**.
- Fresh final combined QA across eight suites (test_ps_ctx_v1_prose_database_semantic_red.py, test_ps_summary_v2_sqlite.py, test_ps_summary_semantic_sqlite.py, test_ps_ctx_claim_evidence_v2_red.py, test_ps_ctx_claim_evidence_v2_green_contract.py, test_ps_summary_compact_provenance_red.py, test_ps_verified_summary_source_red.py, test_ps_session_summary_owner_red.py): **66 PASS / exit 0 / 86.58s**. Command uses venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=line.
- Current test SHA256: V1 transport d50abcd12618d7401432baece6052a082d3613cf49ed13acb748d76b87bc14a2; SQLite semantic bcf986bbb64b9be377ca63dcbe5e60de6c924ee890efb7d95c368e3c573d9e00; provenance c602c487b3bbe5eab5fe583f567735141416c41a4df332356c8db092fda68d98.
- Production verified unchanged versus this checkpoint: manager 06c038542bc3f7de4015338eea2d24b11f40edd41f71300da3a0649fbe384a0d; claim_evidence 64e5af1248a5e81225c5ab92c4b781562fbbe35dee18d1897478d54535d51841; compaction ba14fe6630b50f266b9ae0c3d790297ad7b07bc127a87ba28270263c5b4b5274.
- git diff --check: exit 0 (pre-existing Git LF/CRLF warnings only). Git staging area empty. Earlier unrelated dirty files were not reset, staged or committed.
- Remaining HOLD: Gemini native content list -> summary str shape remains RED/unmodified. No real Provider or PostgreSQL E2E and no production release authorization. V1 acceptance remains intentionally narrow; arbitrary prose or bare DB markers lack semantic Owner proof.
