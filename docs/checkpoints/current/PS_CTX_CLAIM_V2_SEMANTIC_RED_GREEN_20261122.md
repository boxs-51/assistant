# PS Context Claim V2 — Semantic Corrections RED→GREEN (2026-11-22)

Workspace: E:\assistant; branch `feature/mod01-s2-server-default-red-first`; HEAD `dc123e92`. Owner-approved targeted implementation. Personal-server-first, ENFORCED OFF. No migration, stage, commit, merge, push or deploy.

## Root-cause trace
- `ContextEngine.get_verified_compaction_summary` resolves trusted SQL Session/Message provenance → `invalidating_later_correction` → `owner_database_decision` → `VerifiedSessionSummary` → `compact_model_context`.
- `ContextEngine.summarize_session` → `validate_candidate_v2` → `owner_database_decision` for both canonical User Message and selected evidence quote → storage in existing `Session.metadata_json`, with SQL source digest recheck.
- Old `owner_database_decision` recognized keyword "Tôi quyết định" even when followed by "không dùng SQLite", treated quoted third-party decisions as Owner authority, missed "Tôi đổi ý, chọn PostgreSQL".
- Old `invalidating_later_correction` only invalidated when a later affirmative carried a recognized correction keyword; an independent later "Tôi đã chọn PostgreSQL" left the older SQLite summary in the prompt.

## Minimal changes
1. `se/src/context/claim_evidence.py`: add bounded quote-span removal and explicit non-decision markers, reject direct negative database selection as an ACTIVE claim, recognize "Tôi đổi ý", and reconcile subsequent user decisions/explicit refusals with the last Owner decision in the verified canonical prefix. New unsupported/ambiguous phrasing still remains outside ontology.
2. `se/src/context/manager.py`: pass `covered_rows=covered` to the existing read-only post-watermark guard; no changes to SQL writes, schema, Provider, Agent, lifecycle or Main Host.
3. Added `se/tests/transport/test_ps_ctx_claim_semantic_guard_extra_red.py` only; the four existing RED tests were not modified. The added tests check negative and quoted variants, negative revocation, same-value reaffirmation, evidence-backed colloquial correction and no-write for unsupported claims.

## RED-first evidence
- Original four documented tests: **4 FAIL before source fix, exit 1**, covering negative selection false positive, quoted example false positive, colloquial correction missed, post-watermark distinct choice missed.
- Additional 8 initial tests before fix: **4 FAIL, 4 PASS, exit 1**. Negative revocation and two quoted-negative cases RED; unchanged affirmation baseline PASS.
- After minimal source changes, original and expanded scoped contract matrix: **48 PASS, exit 0**. No tests deselected.

## SQLite/Tool integration acceptance
- Isolated real SQLite V2 restart/tampered evidence/recreate/new correction test `se/tests/integration/test_ps_summary_v2_sqlite.py` passed.
- Tool/Capability eligibility test `se/tests/providers/test_ptc3b_tool_capability_eligibility.py` passed.
- Combined execution: **38 PASSED, exit code 0, 38.39s**. No personal database accessed, no schema migration; test data are synthetic.

## Compatibility and limits
- `summary_v1` remains readable; `summary_v2` evidence/sequence/source hash validation remains unchanged except semantic Owner statement recognition and post-watermark guard.
- New guard is deliberately bounded to Vietnamese direct Owner SQLite/PostgreSQL choice, negation and quoted examples. This is not universal language understanding; unsupported syntax remains outside automatic fact promotion. Only canonical SQL User rows can authorize a claim; an older unrelated system or assistant statement does not gain authority.
- Model QA localhost is still unavailable from the previous checkpoint; these acceptance tests do NOT measure actual model answer correctness or production LLM traffic. No model download/start/network remote calls performed.

## Full scoped regression
- Context/summary/Provider/Owner HTTP/SQLite/Personal Server/Tool adapter tests across 26 selected test files: **186 PASSED, 5 SKIPPED, 2 dependency deprecation warnings, exit code 0, elapsed 120.92s**. All 4 previously RED cases now GREEN and no further failures detected. All 5 skips are intentional real-local-LLM tests because no approved reachable chat model is available; they were not counted as successes.
- Other isolated acceptance: 38 PASSED in 38.39s (SQLite V2 1 + Tool/Capability eligibility 37), exit 0. The original 48-test semantic contract matrix also passed independently.
- Neither the entire repository test tree nor a real remote/localhost model semantic-accuracy benchmark was run. Live quality remains a distinct HOLD, not masked by deterministic fixture success.

## Release and compatibility
Two edited source paths only: `se/src/context/claim_evidence.py` and the small existing callsite in `se/src/context/manager.py`. No changed SQL schema, migration, kernel/main, Provider, Client, Agent or deployment configuration. Original RED test file unchanged; additional RED-first QA test file untracked. Existing dirty files retained. ENFORCED OFF; stage, commit, merge, push, deploy NOT performed. Conservative narrow Vietnamese ontology, not complete negation/quotation analysis for arbitrary language.

## Pinned file SHA256 after acceptance
- se/src/context/claim_evidence.py: 5899097c6277b435e5263379f869ab16edddd74c94da11f121e2f4f62c729a65
- se/src/context/manager.py: d7cf291912defb5fe2f81fc0b22e4669a924f674e11e36e6afedcc8b1dee8213
- se/tests/transport/test_ps_ctx_claim_natural_language_gaps_red.py: d46584465f969f1815df02fcc63884bd31ac1f0877ecefe04dd0d294bb564df2
- se/tests/transport/test_ps_ctx_claim_semantic_guard_extra_red.py: f04e477db83b24f8ff66c9d91d36ee049f2a7890d22e4b83640c9352048cc17e
- se/src/context/compaction.py: ba14fe6630b50f266b9ae0c3d790297ad7b07bc127a87ba28270263c5b4b5274
- se/src/provider/openai/converters/chats/request.py: 507ea4538234e6bf53b00c2ef10ea0446795d5fad514f370ed6ceb1bb067811c
- se/src/main.py: 1e3707c9b84dc25c11c75d847f1e618aa9a36075a0dda8645b8876b30fce5600
- se/src/kernel/kernel.py: 7748f0b4e03fd624d9a1ef2658bc54f6d5665757e53c3dec362107bdd796055d
- se/src/kernel/lifecycle.py: 7376773f31b5ca7b2acd088ae2c1eb380c95dbb2399f6c1aa757a3e093390473
