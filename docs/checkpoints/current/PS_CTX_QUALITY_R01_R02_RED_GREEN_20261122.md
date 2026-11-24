# Personal Server — Context quality R01/R02 RED→GREEN (2026-11-22)

Repo E:\assistant, branch feature/mod01-s2-server-default-red-first, HEAD dc123e92; main remains 6a542f45. Scope personal-server-first, ENFORCED OFF. Owner authorized minimal changes to existing context/summary and OpenAI adapter after RED tests. No commit/stage/merge/push/deploy, no new migrations/tables, no personal DB or keys.

## Work completed
- R01 OPENAI_NATIVE_METADATA: se/src/provider/openai/converters/chats/request.py now removes each message's internal metadata from the deep-copied outbound Chat Completions payload; top-level metadata was already removed. Shared converter is used by nonstream and SSE OpenAIChats; tool calls/results and original Gateway data remain untouched.
- R02 SUMMARY_SOURCE_FACT_CONFLICT: se/src/context/compaction.py shares summary_facts_supported(), a deterministic source-backed verifier for explicitly marked uppercase KEY=VALUE claims. For a claimed key, original canonical source must contain exactly one matching normalized value; missing or conflicting values fail closed. This runs before summary injection; no SQL row rewrite or silent false fact promotion. Free-form natural language cannot be fully semantically verified by this rule.
- se/src/context/manager.py reuses the same guard against canonical decoded Message rows: rejects contradictory generated summary before SQL commit, invalidates inaccurate summary-cache replay and incremental reuse, refuses receipt to compaction if claimed facts conflict, and returns {"status":"UNVERIFIED"} from Owner GET instead of an invalid summary. Non-text-only summary generation is now explicitly unsupported (ValueError) rather than unverified text as evidence. Canonical Message rows and source digest untouched.

## RED-first proof
Initial audit two tests FAILED. Added tool/user/system/assistant metadata leak test FAILED; new structured-fact mismatch, missing-source and conflicting-source tests 3 FAILED/1 PASS. Added three negative SQL repository tests for generation, replay and read: 3 FAILED/4 PASS before production fix. After minimal source changes, 19/19 relevant behavioral tests PASS. OpenAI normal+stream adapter and tool schema with context quality matrix: 65 PASS, exit 0. Real isolated SQLite QA (synthetic Owner) initial test fixture lacked parent User and failed PRAGMA foreign_key_check; fixed only fixture, rerun 1 PASS, exit 0, 36.41s. Shows wrong LLM summary cannot commit; valid summary persists/reloads; external mutation of cached summary yields UNVERIFIED; regeneration correct; 2 original Message rows intact; integrity and FK checks clean.

## Final scoped acceptance and residual limitations
Final full selected regression (19 specified QA/provider/context/Personal HTTP/SQLite test files): **137 passed, 2 non-blocking Starlette/Argon2 deprecation warnings, exit code 0, 103.32 seconds**, NO deselection. Both previously RED audited tests now GREEN in full suite.
Separate real SQLite summary-fidelity test: **1 passed, exit 0, 36.41 seconds** after fixing fixture FK parent; tests wrong summary not persisted, corrected summary survived restart, modified persisted summary becomes UNVERIFIED, regeneration succeeds, two original Messages retained, PRAGMA integrity_check=ok and foreign_key_check empty. Original incorrect test fixture (missing User parent) failed foreign_key_check and was fixed only in synthetic QA.
Separate Provider PTC3b tool/capability eligibility: **37 passed, exit 0**. Initial conversion+quality+provider schema suite: **65 passed, exit 0** (partially overlaps broad run); targeted RED-remediation contract after changes: **19 passed, exit 0**.

Known safety and design boundaries: KEY=VALUE fact verification is deliberately narrow; ordinary freeform prose, inference, negation, context-dependent revisions, and hallucinated statements without explicit keyed claims are NOT certified. Conflicting canonical keyed facts cause summary fallback; user corrections require separate source-aware versioning. Non-text/Tool-containing Session summary generation now refuses unsupported evidence rows; ordinary Chat remains operational with old-turn compaction fallback. Summary metadata is removed from OpenAI message wire but retained on server-side request. Actual remote OpenAI responses and LLM semantic scores were not tested. Existing long-context ~quadratic latency and unrelated SSE G1 RED remain separate HOLD. ENFORCED OFF, no merge/push/deploy.

## Pinned file receipts (SHA256)
- se/src/context/compaction.py: ba14fe6630b50f266b9ae0c3d790297ad7b07bc127a87ba28270263c5b4b5274
- se/src/context/manager.py: 78c75e45a7161ce079c72de963ce9007220b20520860ded41812d5c5aa85fc9c
- se/src/provider/openai/converters/chats/request.py: 507ea4538234e6bf53b00c2ef10ea0446795d5fad514f370ed6ceb1bb067811c
- se/tests/transport/test_ps_context_quality_wire_red.py: 5d91662b2132734210492d5a88c050480515403824f16186e2252982e2471088
- se/tests/transport/test_ps_summary_fact_source_red.py: 23150b353fca7a732671eaa6c9b8a4c2016d6c574e771abb8956a3001cbf3e56
- se/tests/integration/test_ps_summary_semantic_sqlite.py: 10d38143aec4f6a2a4b371cd7fec5aaa195c4cd423bdf47b745d1055e497ee39
