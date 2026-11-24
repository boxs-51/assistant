# PS_CTX_V1_SEMANTIC_GUARD — Design-only safety gate (2026-11-23)

**Status:** DESIGN_PROPOSED / V1_SEMANTIC_RED_CONFIRMED / PRODUCTION_HOLD.
**Scope:** single-owner personal server, no general memory/agent architecture expansion.
**Workspace:** E:\assistant; branch feature/mod01-s2-server-default-red-first; HEAD dc123e92.
**Authority:** documentation, discovery and tests only. No production source changes, no stage/commit/merge/push/deploy, ENFORCED OFF; no external Provider calls.

## Baseline, evidence and reason for change
- RED source: `se/tests/transport/test_ps_ctx_v1_prose_database_semantic_red.py`, SHA256 `abf64740beb82614bb2dbe4a5cdad584ab4ccfa4fc6806af0b5333d84fd37050`.
- RED expected: 8 failing safety oracles, 6 passing controls, for both Owner SQLite -> false PostgreSQL and Owner PostgreSQL -> false SQLite.
- `summary_facts_supported` in `se/src/context/compaction.py` extracts only `KEY=VALUE`; free-form `Người dùng đã chọn PostgreSQL` against an Owner SQLite row returns True.
- `ContextEngine.summarize_session` persists false V1 as `summary_v1` on fake UoW; `read_session_summary` exposes it, and `get_verified_compaction_summary` returns a VerifiedSessionSummary, despite intact source digest. SQL identity is not semantic truth.
- Current source SHA256: manager.py `d7cf291912defb5fe2f81fc0b22e4669a924f674e11e36e6afedcc8b1dee8213`; compaction.py `ba14fe6630b50f266b9ae0c3d790297ad7b07bc127a87ba28270263c5b4b5274`; claim_evidence.py `5899097c6277b435e5263379f869ab16edddd74c94da11f121e2f4f62c729a65`.

## Critical contract split (ADR PS-CTX-V1-SEM-01, PROPOSED)
**Choose a V1-scoped semantic gate, not a global change to `summary_facts_supported`.** The generic structured guard is also called by `_verified_summary_candidate` in compaction for **V2-generated verified evidence renderings**, e.g. `storage.database: SQLite`. Globally rejecting DB text there can break V2 compaction after correction; V2 provenance must remain under `validate_candidate_v2` + `verify_stored_v2`.

Proposed smallest safe source slice once explicitly authorized:
1. `se/src/context/claim_evidence.py`: expose a narrowly named read-only `mentioned_database_values(text)` helper using *existing* `_VALUE` regex and `_DATABASES`, not a duplicate database parser. Reuse existing `owner_database_decision(text)` to recognize canonical Owner *first-person* choice.
2. `se/src/context/manager.py`: add one V1-only method `_v1_summary_supported(summary, source_pairs)`, composed of unchanged `summary_facts_supported`, database-value detection, bounded third-person V1 summary grammar, and canonical user evidence comparison. No SQL migration or schema change.
3. **Do not modify** `se/src/context/compaction.py`, the V2 validator, GatewayMessage schema, Gemini Provider, or generic compaction trust construction. No promotion of V1 to V2.

### Proposed V1 acceptance policy (fail-closed for database decision slot)
- If generic structured guard rejects summary, reject as today.
- If summary does not refer to SQLite/PostgreSQL decision, retain existing V1 behavior, including simple legacy prose and `KEY=VALUE` validation. This is *not* a general guarantee of arbitrary free-form semantic faithfulness.
- If summary mentions SQLite/PostgreSQL, accept only one unambiguous bounded **affirmative third-person Owner decision** (e.g. `Người dùng đã chọn SQLite cho dữ liệu hội thoại.`) with exactly one database value. Reject negation, uncertainty, hypothetical, quoted, conflicting, compound, or unknown phrasing rather than infer meaning. Do not authorize an arbitrary string just because it contains the correct database name.
- Canonical source must contain one explicit positive Owner statement recognized by `owner_database_decision`, with the same database, and no other Owner statement referencing either DB (including subsequent correction/withdrawal/negation). Assistant/tool text never grants Owner authority.
- A session containing Owner revisions or ambiguous multiple DB references must use **evidence-backed V2** for database decisions. This is a conservative backward-compatibility trade-off, not full natural-language reasoning.
- Reject before `uow.commit()`, without deleting/rewriting canonical Messages or existing session metadata. Already stored bad V1 remains in database but is not exposed as valid, used for prompt compaction, or reused as previous summary. Regeneration can produce a safe receipt only.

## Exact V1 callsite replacement and version boundary
Only V1 paths in `se/src/context/manager.py` call the V1 gate:
1. `summarize_session` newly generated prose V1 before preparing metadata and commit (~line 532).
2. `summarize_session` matching already-stored V1 fast-return (~line 431) so bad legacy data does not bypass inference.
3. `summarize_session` previous V1 incremental prompt eligibility (~line 445), so unsafe prior text cannot contaminate new batches.
4. `read_session_summary` version-1 read (~line 366) -> return `{"status":"UNVERIFIED"}` on mismatch; preserve source/Owner/digest checks and status precedence.
5. `get_verified_compaction_summary` version-1 branch (~line 325) -> `None` on mismatch, never construct untrusted VerifiedSessionSummary.

Do **not** add this V1 gate on `get_verified_compaction_summary` version-2 branch (which runs `verify_stored_v2` and `render_verified_claims`) or inside `_verified_summary_candidate` (generic V2 projection). Leave `summary_facts_supported` unmodified as a legacy structured guard.

## Alternatives / backward-compatibility analysis
A. Disable all V1: safest for DB slot but breaks existing private-server summaries and unrelated concise prose. Reject.
B. Patch `summary_facts_supported` globally: superficially converts 2 direct unit RED, but breaks or burdens verified-V2 compaction and conflates evidence levels. Reject.
C. Broad regex to accept any summary containing the same database name: fast but fails negation, quoted text, unknown semantics and dual DBs. Reject.
**D. Chosen:** V1-only strict known Owner-choice grammar and conservative canonical-source evidence; retain neutral V1 and do not touch V2 validator. Small localized patch, no migrations or new architecture.

Expected reductions in V1 availability: unknown phrasing, discussions that mention both DBs, repeated Owner database statements, corrections and withdrawals become unverified even if factually correct. Users can regenerate via a V2 model response; this design does not automatically force a Provider to output V2 and never silently upgrades a V1 receipt.
An existing `summary_v1` metadata record is not deleted. No direct non-ContextEngine SQL metadata readers were identified by scoped source search, but production validation should recheck whole-workspace paths.

## RED→GREEN and regression gate
- Original `test_ps_ctx_v1_prose_database_semantic_red.py`: 8 RED / 6 PASS. Six V1 integration RED cases (generation, read, compaction; both DB directions) should GREEN unchanged. Two direct `summary_facts_supported` RED tests intentionally target the wrong abstraction for a version-specific fix: **repoint** them to the new V1 gate with equivalent assertions as part of separately approved test revision, instead of weakening V2 safety; extend positive controls to V1 gate.
- Add focused cases: corrected Owner choice, revoked/no decision, assistant-only false choice, quoted/hypothetical decisions, negated summary, compound conflicting prose, neutral V1 compatibility, same-value canonical assertion, idempotent invalid old V1 skip, incremental prior-summary poison skip.
- Confirm exact Owner ACL/404, stale digest, unchanged canonical SQL Messages and `uow.commits == 0` on errors. Do not convert read-time V1 rejection into a write or session migration.
- Existing V2 evidence test, `verify_stored_v2`, compaction injection after SQLite restart and after Owner correction must remain GREEN. Stage release independently from tests, and retain Gemini content-shape boundary RED until separately authorized.

## Fresh QA receipt (pre-implementation, 2026-11-23)
- `venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=line se/tests/transport/test_ps_ctx_v1_prose_database_semantic_red.py`: **8 FAILED / 6 PASSED**, exit 1, 10.07 s test run. Failures are intentionally the semantic/transaction/read/compaction contract oracles (not environmental failures).
- `venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/integration/test_ps_summary_v2_sqlite.py se/tests/transport/test_ps_ctx_claim_evidence_v2_red.py`: **13 PASSED**, exit 0, 43.44 s test run. No full production E2E, PostgreSQL or real Provider verification.
- Prior scoped provider/claim regression: **59 PASSED** in last approved test-only turn; not rerun here.
- Source mutations: NONE. Red test file unchanged; no additional V1 test creation this turn. Created only this design checkpoint. All earlier dirty diffs preserved.

## Risk, rollback, and approval
- HIGH: mistaking a source digest for semantic faithfulness; all V1 trust paths must share one restrictive gate.
- HIGH: applying V1 rules globally would disable valid V2 verified compaction; retain version-specific guard.
- MEDIUM: false-negative rejection of unusual but valid Owner prose; prefer conservative V1 rejection over false positive; offer V2 for supported evidence.
- MEDIUM: regex-based claim extraction cannot verify arbitrary natural-language meaning. This narrowly protects one audited `storage.database` slot, not all V1 model text.
- MEDIUM: existing invalid V1 stored in SQL remains available to any future direct metadata reader; no silent destructive cleanup within this patch. Future new consumers must go through verified summary APIs.
- Rollback (after future authorization only): revert just newly added V1 gate hunks; leave dirty Context/ChatGrantEpochAuthority source, V2 validators, data/migrations intact.
- **Next authority:** owner must separately approve exact production source slice, test realignment and regression. No implementation/merge/deploy authorized by this design.
