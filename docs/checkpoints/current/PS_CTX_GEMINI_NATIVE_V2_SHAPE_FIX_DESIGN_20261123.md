# PS-CTX-GEMINI-NATIVE-V2-SHAPE-FIX — Minimal patch proposal

Date 2026-11-23 (Asia/Ho_Chi_Minh); version 0.1; **DESIGN ONLY / APPROVAL PENDING**.
Project: single-owner Personal AI Server; workspace `E:\assistant`; branch `feature/mod01-s2-server-default-red-first`, HEAD `dc123e92`.
Authorized: inspect callers, analyze safety, propose patch and tests, create design checkpoint. Not authorized: modifying production, merging, staging, deployment, ENFORCED activation, or real Gemini egress.

## Source-of-truth and verification
- RED checkpoint: `docs/checkpoints/current/PS_CTX_GEMINI_NATIVE_V2_BOUNDARY_RED_20261123.md`, sha256 `c623dee0074d0ee8e258377dd52515b811a8b338efd112fa4319d5a13b59effa`.
- Native Gemini adapter: `se/src/provider/gemini/converters/chats/response.py` -> `GatewayResponse.choices[].message.content = list[MessageContentPart]`.
- Message schema: `se/src/domain/schemas/message.py` allows `str | list[MessageContentPart]`; parts distinguish TEXT/THINKING/IMAGE/AUDIO/VIDEO/FILE/URL/TOOL_RESULT.
- Context summary: `se/src/context/manager.py` lines ~502-515 reads `choices[0].message.content` and hard-rejects non-`str`, before V1/V2/source verification and UoW commit.
- Current source manager SHA256 `d7cf291912defb5fe2f81fc0b22e4669a924f674e11e36e6afedcc8b1dee8213`; Gemini response SHA256 `06cecd94b0fa9b20aa7a2b19f915c53b894badfe331cdc4f68b95d400bcdf28e`.
- Current RED test file `se/tests/transport/test_ps_ctx_gemini_native_v2_boundary_red.py` is *newer than the earlier checkpoint*: current test asserts forged evidence reaches validator and includes split-text and mixed-content cases. Do not treat prior six-case 3 RED / 3 PASS as current nine-case result.

## Callers and fault propagation
1. Owner API: `POST /{session_id}/summary` in `se/src/transport/gateway/api/v1/session_router.py` supplies authenticated Identity, `provider_runtime.chat_handler`, `container.http_client`, selected model. This maps bad summary `ValueError` to HTTP **422**. Do not alter API or Owner fence.
2. Background event: `handle_session_summary_needed` in `se/src/infrastructure/event_bus/subscribers.py` calls `context_engine.summarize_session(session_id)`, relying on previously bound `_summary_router`, `_summary_http_client`, `_summary_model`. Validate that these dependencies exist separately; event-handler authority and retry behavior are not altered by this patch.
3. `ContextEngine.summarize_session` selects canonical Owner/session rows, computes source digest and watermark, invokes `chat_handler.execute_with_fallback`, then validates model text and writes metadata only after a second owner/source check.
4. `ChatHandler.execute_with_fallback` returns `GatewayResponse`; Gemini creates `GatewayMessage.content` as content-part list. Other chat/agent/stream consumers need list format; never modify the global GatewayMessage schema or Gemini adapter just for summarization.

## Competing choices (proposed ADR-01)
- **A (chosen):** normalize at the **single ContextEngine summarization result boundary**, after the selected model reply and before the existing text bounds, JSON v2 check, v1 fact check and UoW. One production file and no schema/network change. Keep existing `str` compatible with Ollama/test routers.
- B (rejected): force GeminiResponseChats to return string globally. Breaks chat multimodal, content-part contracts, citations, tool and streaming consumers.
- C (rejected): add new router/provider wrapper or generic `_flatten_text`. Duplicates conversion, risks including thinking/tool/file payload as purported fact; `se/src/runtimes/agent/selection.py::_flatten_text` recursively coerces arbitrary Mapping/iterables and is **not safe** for SQL evidence.
**Owner of conversion:** ContextEngine summary path only. Existing DTO and SQL provenance validators remain owners of their separate contracts.

## Proposed minimal code contract (NOT IMPLEMENTED)
Edit only `se/src/context/manager.py` inside `summarize_session`, immediately after `result = await router.execute_with_fallback(...)`, replacing the direct assignment of `choices[0].message.content`. Import/reuse existing `MessageContentPart` and `MessageContentType` from domain schemas; no new global generic flattener.

Proposed rules:
1. Missing/ambiguous choice, wrong assistant role, any `tool_calls` or `tool_results`, explicit `finish_reason` = length/tool_calls/content_filter/safety: **ValueError** before any SQL commit. Legacy string-only fixture response without finish metadata remains compatible. Consider exact-one-choice requirement for real GatewayResponse, and test regression if introduced.
2. `content: str` -> unchanged except the existing `.strip()` and bounds; no implicit reformatting.
3. `content: list[MessageContentPart]` -> require a **nonempty bounded list**, each `part.type == MessageContentType.TEXT`, `part.text` a true `str`, `part.data is None`; reject THINKING, FILE, URL, TOOL_RESULT, AUDIO, IMAGE, VIDEO, other types and malformed raw dictionaries. Reject unapproved text with executable-code/code-execution wrappers (e.g. fenced code) rather than interpreting it as summary.
4. Concatenate allowed text fragments **in original order with no synthetic separators** (do not `str(part)`, `repr`, `' '.join`, or `json.dumps` content parts). Bound number of parts and incremental cumulative characters before joining (proposal <=64 parts, <=16384 chars pre-parse); run existing final <=1200 chars for prose or <=16384 for JSON-shaped output.
5. Continue to original `json.loads` -> `validate_candidate_v2` OR `summary_facts_supported`. Keep canonical source digest, Owner ACL, sequence/watermark, later-correction and second UoW snapshot/commit gates unchanged. Failed conversion/validation must produce zero write.
6. Never log raw model text, content parts, provider raw_response or exception text in this path. Log only bounded error class/outcome if needed; do not expose logs in HTTP responses.

Additional caveat: Gemini adapter already converts `executableCode` / `codeExecutionResult` into TEXT with code fences, so a `type == TEXT` check alone cannot prove 'no code'. Keep those wrappers out of summaries with explicit negative tests, and treat any deeper origin-tagging redesign as a separate approved scope.

## RED→GREEN acceptance matrix (synthetic-only)
1. Direct str model response and existing V1/V2 callers stay PASS.
2. Gemini MockTransport valid SQLite Claim V2 -> `summary_v2` committed once, digest/id/sequence/quote verified, messages unchanged.
3. Later User correction PostgreSQL -> active PostgreSQL supersedes SQLite, one commit.
4. Gemini valid V1 prose -> `summary_v1` accepted if source facts verified.
5. Two or more TEXT parts containing adjacent JSON segments -> exact ordered join, valid V2, one commit.
6. Forged evidence sequence 999 with reconstructed JSON -> must reject specifically inside `validate_candidate_v2`, zero commits, metadata unchanged. Prior mock test now requires this instead of any early ValueError.
7. THINKING+TEXT, TOOL_CALL+TEXT, FILE/IMAGE/URL/TOOL_RESULT+TEXT, empty/malformed parts, wrong role, unfinished answer and ambiguous choices -> fail closed; zero commits. Unknown functionCall name currently raises `ResponseValidationError` inside Gemini adapter before ContextEngine; this is different from boundary rejection. Include recognized tool call or direct GatewayResponse fixture to specifically test ContextEngine.

8. Bounds: <=64 TEXT parts, cumulative <=16384 characters, <=1200 for V1 prose, V2 JSON within existing validation bounds. Empty, whitespace-only, oversized and executable code wrappers fail. The 64-part limit is proposed and should be benchmarked against legitimate response segmentation before being frozen.
9. HTTP route: preserve status 422 invalid summary, 404 foreign Owner and 409 changed source. Event route keeps server-owned dependency path.
10. Run existing Provider/Claim V2 suite plus SQLite restart and immutability acceptance. Check exact source hashes, no stage/commit/merge/deploy.

**Current baseline measured this turn:** focused nine-case mock-native suite **5 FAILED / 4 PASSED / exit 1 / 7.88 s**, all five failing at `se/src/context/manager.py:515`. Existing seven Claim V2/Provider logging suites **59 PASSED / exit 0 / 2.96 s**. These are pre-patch results, NOT post-fix readiness.

## Risk and stop criteria
- HIGH: coercing thinking/tool/binary content into text contaminates summary. Strict allowlist, reject tool calls, zero-write controls.
- HIGH: forged-evidence negative test could pass for the wrong early error. Assert exact validator failure or dedicated spy proof.
- MEDIUM: adding separators/whitespace when joining multi-part text changes JSON semantics. Preserve part order with no invented separators, enforce byte/char limits.
- MEDIUM: strict finish reason or multiple-choice restrictions may affect legacy models. Keep string-path compatibility; inspect OpenAI/Ollama contracts before applying new gates.
- MEDIUM: Gemini executableCode and codeExecutionResult become TEXT with code fences; reject wrappers in summary, acknowledge that type-only filtering does not prove content origin.
- SEPARATE HOLD: Gemini response adapter can log full response.text on malformed replies. This fix does not close that issue, nor unblock authenticated Gemini live egress.

## Release authority and rollback
**DESIGN ONLY.** No changes to production/config/migrations or existing tests are authorized by this handoff. Future approved patch would touch only the single summary-output boundary in dirty `se/src/context/manager.py`. If rollback becomes necessary, revert ONLY that new hunk; never reset the dirty file or whole worktree. ENFORCED OFF; no stage/commit/merge/push/deploy. Real Gemini API QA remains HOLD.
