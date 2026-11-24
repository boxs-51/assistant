# Personal Server — Context quality multi-scenario audit — 2026-11-22

Repo E:\assistant. Branch feature/mod01-s2-server-default-red-first HEAD dc123e92, local main 6a542f45. Personal-server-first / ENFORCED OFF. Scope: acceptance testing and evidence; no production patch, no secrets, no external Provider calls, no stage/commit/merge/push/deploy.

## Measurement definition
This audit separates (1) STRUCTURAL CONTEXT PRESERVATION (policy/current/tool messages + provenance) from (2) TRUE SEMANTIC MODEL RECALL. The latter cannot be proven by an existing fixed-reply Mock Provider. Synthetic summaries are exact/contradictory test inputs; no LLM truth guarantee is assumed.

New test-only se/tests/transport/test_ps_context_quality_matrix.py; 33 QA cases covering:
- Model context_window 512, 1024, 2048, 4096, 16384, and 32768; latest oversized prompt rejected instead of silently truncated.
- Multilingual Vietnamese, English, Chinese, emoji with supplied faithful summary.
- Session and Owner isolation, modified SQL prefix, missing summary, oversized Tool schemas.
- Source summary as assistant untrusted data, not system role; current User/policy/tool-call pair stays.
- Trigger boundaries 84% versus 86%; output reserve effects; no model limits => fail closed.
- Five old decisions hidden deep in long history: 0/5 remain in pruned prompt without a summary, 5/5 remain with a deliberately accurate summary. This measures prompt retention, NOT model answer accuracy.
- Performance: 40 turns ~5.7ms, 200 turns ~122.3ms, 500 turns ~694.1ms, 1000 turns ~2771.5ms on current Windows QA. Repeated repricing of suffixes in compact_model_context suggests near-quadratic scaling, latency risk for long personal sessions.

## Two independent RED findings
R-01 OPENAI_NATIVE_METADATA: RequestChats.adapt_chat_request retains internal message.metadata (including summary provenance) as a message field instead of removing/re-mapping it; test test_summary_provenance_metadata_not_forwarded_in_openai_chat_message FAILS. No live OpenAI API call; possible invalid provider payload and unwanted source metadata export.
R-02 SUMMARY_SEMANTIC_FIDELITY: a synthetic summary falsely says CONFIRMED_DB=PostgreSQL although canonical user/assistant messages say CONFIRMED_DB=SQLite. Correct-shaped owner+session+digest receipt is still injected. Test test_contradictory_summary_is_not_promoted_as_source_truth FAILS. SHA256 verifies source rows, NOT factual faithfulness of generated summary. Structural prompt-injection labeling is not a proof that a live model ignores harmful instructions.

## Non-failing limitation
Existing summary/compact HTTP TestClient exercises components but does not score real LLM recall. Previous combined new HTTP E2E creation was blocked by platform safety check; no bypass was attempted. No external inference tokens, multimodal pixel/image budget or live Desktop visual testing. Summary generation remains on demand/event-driven, not triggered automatically by the 85% context threshold. Real semantic quality remains unverified.

## Final exit evidence and release disposition
Full quality matrix: **31 PASS, 2 FAIL, exit 1**. Failing test identities are exact:
- test_summary_provenance_metadata_not_forwarded_in_openai_chat_message
- test_contradictory_summary_is_not_promoted_as_source_truth
Selected broad 15-suite regression plus all other quality cases: **103 PASS, 2 deselected, 2 library warnings, exit 0, duration 149.55s**. Exactly the two audit RED tests were deselected from the green run, never silently modified. A separate SSE G1 RED-only missing turn_id from earlier P0-02 scope remains outside this audit selection.
Re-run performance: 40 turns 5.7 ms; 200 122.3 ms; 500 694.1 ms; 1000 2771.5 ms. Timings are environment-specific and do not represent production SLAs.
New test source SHA256 e0f8bf72d6c46568cd9088a052fa811a3b41a4e9bf3e9f3de8e70001fe5de001.
No production file changed in this audit: seven source SHA256 pins from PS_CTX_SUMMARY_COMPACT_PROVENANCE_RED_GREEN_20261122.md and PS-STAB03 match; git diff --check 0, staged empty, HEAD dc123e92 unchanged.

## Prioritized recommendations (NOT executed)
P0-QUALITY-01: RED-first fix in provider adapter for OpenAI-native message conversion, ensuring provenance metadata stays inside server evidence, not in outbound Chat Completions messages. Verify normal+streaming tools and other provider adapters before changing code.
P0-QUALITY-02: provenance is not truth. Introduce traceable evidence-backed summary claims and a validation/reconciliation gate for contradictions against canonical Session facts; preserve uncertainty and explicit user correction. Test intentional false or omitted summaries; prevent incorrect factual promotion. Cannot guarantee semantic accuracy via SHA alone or fixed Mock Provider.
P1-PERF-01: replace repeated full suffix token re-estimation in compact_model_context with equivalent linear-time counting of complete turns, preserving latest/system/developer/tool boundaries, confidence budget, and immutability.
P1-REAL-LLM: use explicitly authorized local/test provider to score factual recall, conflict resolution, prompt-injection resistance and answer latency; no secrets or personal history. External provider call and model-native/multimodal token counting not verified.

Disposition: STRUCTURAL_GREEN_SCOPED; SEMANTIC_QUALITY_HOLD; OPENAI_WIRE_RED; LONG_CONTEXT_PERFORMANCE_RISK. No merge, push or deploy.
