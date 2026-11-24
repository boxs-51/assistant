# Personal Server — Claim Evidence V2 Context/Local-LLM QA (2026-11-22)
Status: STRUCTURAL_PASS / SEMANTIC_RED / LOCAL_LLM_NOT_RUN
Workspace: E:\assistant; branch feature/mod01-s2-server-default-red-first; HEAD dc123e92, main 6a542f45.
Scope: design and run QA only, synthetic conversations; no production changes, credentials, remote API calls, migration, stage/commit/merge/deploy. ENFORCED OFF.

## 1. Goal and architecture
Owner asks to measure real conversational recall, User correction, contradictions and safe abstention through Claim Evidence V2, preferably using an explicitly permitted local QA model. Tested:
Canonical synthetic Message -> ContextEngine.summarize_session -> SQL-owned summary_v2 claim evidence -> get_verified_compaction_summary -> compact_model_context -> model-visible prompt -> existing OllamaChats.prepare_request -> local model inference (only if available).
ContextEngine currently emits a plain-language V1 summarization prompt by default; V2 is only used when a selected model returns validated version=2 JSON. This is NOT an automatic V2 production feature.

## 2. Actual local-model discovery
- Exact loopback Ollama GET http://127.0.0.1:11434/api/tags: unreachable.
- Exact loopback LM Studio GET http://127.0.0.1:1234/v1/models: unreachable.
- ollama, llama-server, llama-cli, lmstudio executables: not found on PATH.
- llama_cpp, transformers, torch, onnxruntime, ctransformers, ollama, sentence_transformers Python import specs: unavailable.
- No inference model installed, downloaded, started or remotely accessed as part of QA. The unavailable endpoints do NOT prove no model exists elsewhere on Windows, only no model was found through these registered runtimes.
- Result: 5 actual-local-model cases SKIPPED (exit code 0), 0 live LLM answers scored; DO NOT present as 0% or 100% accuracy.

## 3. Grounded execution evidence
A. NEW se/tests/transport/test_ps_ctx_claim_multiturn_qa.py: **15 PASSED, exit 0**, 3.08 s. Valid Owner direct-choice phrasings (SQLite/PostgreSQL), explicit correction, question/hypothetical/quoted rejection, multi-turn correction with superseded claim, canonical Message retention, source digest revocation on edits, foreign-owner access rejection, old-prefix invalidation and model-visible compact projection, Ollama payload metadata exclusion.
B. Scoped regression (six existing/new files, including 15 above, 12 V2 RED→GREEN originals, and V2 green contract): **48 PASSED, exit 0**, 2.09 s. Source remains unmodified from previous GREEN.
C. NEW se/tests/transport/test_ps_ctx_claim_natural_language_gaps_red.py: **4 FAILED, exit 1**, 2.08 s, genuine semantic RED:
- NEGATION_FALSE_AFFIRMATIVE: 'Tôi quyết định không dùng SQLite.' is incorrectly recognized as an affirmative SQLite choice.
- QUOTATION_FALSE_AFFIRMATIVE: "'Tôi chọn PostgreSQL' chỉ là ví dụ, không phải quyết định." is incorrectly recognized as an Owner decision.
- PARAPHRASED_CORRECTION_MISSED: 'Tôi đổi ý, chọn PostgreSQL.' is not recognized as correction.
- NEW_CHOICE_DOES_NOT_REVOKE_OLD_PREFIX: a later 'Tôi đã chọn PostgreSQL.' leaves the old verified SQLite prefix available because invalidating_later_correction() only checks an explicit correction token.
D. NEW se/tests/transport/test_ps_ctx_claim_local_llm_qa.py: **5 SKIPPED, exit 0**, 4.14 s, all skipped because no reachable Ollama chat model. 4 guarded live answer scenarios: previously committed SQLite, explicit Owner correction to PostgreSQL, hypothetical does not change decision, no evidence => abstain; 1 native summary v2 generation scenario. This test is explicitly opt-in (PS_CTX_LOCAL_LLM_QA=1), uses exact loopback only with HTTP redirects and proxy env disabled, and reuses the existing OllamaChats adapter rather than writing a new provider implementation.

## 4. Interpretation
Claim Evidence V2 validates server-owned source sequences/hashes and retains current User/system/tool context under the supported syntax. It is NOT a general natural-language entailment engine. Two REDs are false positives (negation and quote), which may promote unsupported facts; two are missed corrections, one of which allows a stale receipt to be projected into a later turn. Since no local model was available, no empirical answer accuracy, factual recall rate or LLM latency were obtained. Fake model candidates were used only for deterministic source/compaction QA and never counted as real LLM results.

## 5. Next release gate (not executed)
P0-SEM-01: RED-first harden Owner decision parsing for negative assertions and non-authoritative quotations; require explicit evidence of a positive decision before issuing an ACTIVE v2 claim.
P0-SEM-02: handle colloquial corrections and ANY later contradictory affirmative Owner decision as an invalidation of an earlier summarized slot, even if no explicit 'đính chính' token. Revalidate source chronology before replaying receipt. Unknown/mixed cases must fall back without claiming current truth.
P1-LOCAL-LLM: make an explicitly selected local Ollama chat model available at 127.0.0.1:11434. Then manually opt in by running in E:\assistant:
  cmd /c "set PS_CTX_LOCAL_LLM_QA=1&&venv\Scripts\python.exe -B -m pytest -q -rs -s -p no:cacheprovider se/tests/transport/test_ps_ctx_claim_local_llm_qa.py"
Optionally set PS_CTX_LOCAL_MODEL_NAME to the exact installed model. No automatic download/start/config mutation is in scope.
For LOCAL_GREEN: all five local scenarios must execute (no skips), model return the correct factual decision or abstention, and default summary-generation path must produce claim-backed v2, not just a prose v1. Measure end-to-end per-case latency and no foreign metadata leak. To generalize language performance, increase synthetic sample size and languages after P0 failure removal. No local LLM benchmark certification until run.

## 6. Integrity and release disposition
Only three test-only files plus this checkpoint were created during the QA; no production modification, migration, feature activation, merge, push or deployment. ENFORCED OFF. Preserve dirty ChatGrantEpochAuthority and all P0 local changes. Project branch HEAD remains dc123e92; previous GREEN checkpoint remains separate. Disposition: STRUCTURAL_SCOPED_GREEN / FOUR_SEMANTIC_RED / LIVE_MODEL_BLOCKED.

## 7. Source/test SHA256 receipts
- se/tests/transport/test_ps_ctx_claim_multiturn_qa.py: 2d29b376eca7d4fbc727a777f09c56d27cf66b4a4b32ee0360c65cca55ee0bec
- se/tests/transport/test_ps_ctx_claim_natural_language_gaps_red.py: d46584465f969f1815df02fcc63884bd31ac1f0877ecefe04dd0d294bb564df2
- se/tests/transport/test_ps_ctx_claim_local_llm_qa.py: 2dfe0347480b8293be69f515501a611ba5708d74c49176b90d36d3602da72192
- se/src/context/claim_evidence.py: 39056cd8c6650071bb569b90b3bf32999579cd2d514c99502d71259ef86b64e1
- se/src/context/manager.py: 361c63248ba97629e5942e097b578661634d1b850e49b5054bc6f9a29a30b2a9
