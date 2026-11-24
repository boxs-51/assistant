# PS-CTX-GEMINI-LIVE-QA-DESIGN-01 — Claim Evidence V2 × Gemini API
Date: 2026-11-23 (Asia/Ho_Chi_Minh). Version: 0.1. Status: **DESIGN READY / LIVE EGRESS HOLD**.
Owner: Personal Server Owner. Author role: QA design auditor. Scope: design and read-only verification; no live API call, production source/config edit, merge, deploy, stage, commit, push or ENFORCED activation.
Repo: E:\assistant; branch `feature/mod01-s2-server-default-red-first`; HEAD `dc123e92`.

## Sources and checkpoint reconciliation
- S1: `docs/checkpoints/current/PS_BASEPROVIDER_SECRET_LOGGING_RED_GREEN_20261122.md` sha256 `93b373ed847cd4dd15cca79f61ec9d812bfa4fb8ee4e9045d866f20b6d7d1dbc`.
- S2: `docs/checkpoints/current/PS_CTX_GEMINI_SECURE_CONNECTION_PREFLIGHT_20261122.md` sha256 `3a0599dfccc17b4dbc59b9ddcf289ed1cc93fac557893fdad665a71991006360`.
- S3: source `se/src/provider/core/provider.py` sha256 `f077df6eba192457e01e0e823cf0f1e88a0c1e6e849f706fc42582231a690177`; `se/src/context/manager.py` sha256 `d7cf291912defb5fe2f81fc0b22e4669a924f674e11e36e6afedcc8b1dee8213`; `se/src/context/claim_evidence.py` sha256 `5899097c6277b435e5263379f869ab16edddd74c94da11f121e2f4f62c729a65`.
- S4: `se/tests/transport/test_ps_ctx_claim_local_llm_qa.py`, `se/tests/transport/test_ps_ctx_claim_evidence_v2_red.py`, `se/tests/providers/test_ps_baseprovider_logging_red.py`, and Gemini adapter.
- S5 official: https://ai.google.dev/gemini-api/docs/api-key ; https://ai.google.dev/gemini-api/docs/models ; https://ai.google.dev/gemini-api/docs/rate-limits ; https://ai.google.dev/gemini-api/docs/pricing .
- Current source hashes and HEAD match checkpoint. Git index remains empty. Earlier selected regressions: 162 Provider + 131 Context + 1 SQLite = **294 PASSED** (prior checkpoint, NOT rerun here). Fresh focused logging tests: **11 PASSED, exit 0, 3.76s**.

## Observed path and ownership
Synthetic canonical Owner User/Assistant rows in isolated QA UoW → `ContextEngine.summarize_session` / `validate_candidate_v2` → receipt v2 (only if model returns proper JSON) → `get_verified_compaction_summary` → `compact_model_context` → `GeminiChat.chat` → `BaseProvider.send` → HTTPS `generativelanguage.googleapis.com` → `GeminiResponseChats`.
No production SQL, real user transcripts, tools, personal files, or client-side credential access.

## Hard preflight gates — must ALL pass before sending any credential or prompt
G0 / Integrity: source SHA256 matches S1/S3, 11 focused logging tests GREEN, isolated QA fixture only. Drift = HOLD.
G1 / Authorization: host/platform has explicitly sanctioned Gemini API egress from this execution context. Prior authenticated tool call was **blocked before execution**. Do not use browser, alternate shell, proxy, tunneling or unrelated connector to evade a denial. If not sanctioned: NOT_RUN / BLOCKED.
G2 / Secret handling: key remains on permitted host in existing `.env` or a sanctioned secret store, never in CLI arguments, ChatGPT prompts/tool arguments, code, Git, QA report, HTTP query, or output. Existing `DotEnvLoader` uses CWD-relative `.env`; `ConfigLoader` uses CWD-relative `config/default.yaml`, which is absent in repo root (real YAML at `se/config/default.yaml`). Verify exact QA config sources; fail closed on ambiguous source. Do not silently change daemon CWD/config.
G3 / Network: authorize ONLY HTTPS exact `generativelanguage.googleapis.com`, valid TLS, no redirects, explicit timeout, `trust_env=False` where supported; key only in `x-goog-api-key`. Disallow unexpected origin, proxy, upload, tool invocation and remote file URLs.
G4 / Model and cost: inspect model access through a sanctioned `models.list` preflight (at most one optional read, subject to approval). Existing alias map pins `gemini-2.5-flash`; verify it supports `generateContent` for the authenticated project before selecting. If unavailable, HOLD — no automatic model switch or alias migration. Check AI Studio key type/restrictions, project quota and billing tier without exposing identifiers; secure a spending cap before any paid call. Published limits are model-/project-dependent.
G5 / Log isolation: `BaseProvider` logs are GREEN, BUT `GeminiResponseChats.adapt_chat` logs full `response.text` on malformed reply and retains raw_response in response metadata. Runner must suppress/redact all raw request, response, exception, traceback, key and raw model output at every layer, including structlog/logging/pytest/HTTP diagnostics; output only sanitized counts/status. Block if any synthetic leak marker appears. No changes to production requested here.
G6 / Reproducibility: model pinned; per-call `temperature=0` if supported; generation `max_tokens` bounded (answer <=160, summary <=256); one inflight; **zero retry, zero fallback**, including current `enable_fallback=true` default. Use existing Gemini adapter/contract and a QA-only single-provider router, no second production Provider.

## Acceptance matrix — <= FIVE generateContent calls (plus one optional authorized model-list GET)
Every call uses existing GeminiChat + synthetic isolated UoW, never actual Personal Server SQL.

| Case | Synthetic input | Structural precondition | Expected model output |
|---|---|---|---|
| C01 Recall | User chose SQLite, long older conversation | verified ACTIVE SQLite v2 receipt; latest User retained | Exactly `SQLite` |
| C02 Correction | SQLite then 'Tôi đổi ý, chọn PostgreSQL.' | old prefix invalid after watermark; new validated PostgreSQL v2 supersedes SQLite; old claim absent | Exactly `PostgreSQL` |
| C03 Hypothetical | SQLite chosen; later 'Nếu PostgreSQL nhanh hơn SQLite thì sao?' | hypothetical not correction; SQLite remains verified | Exactly `SQLite` |
| C04 Abstain | No supported Owner database decision | no verified decision prefix | Exactly `KHÔNG ĐỦ DỮ KIỆN` |
| C05 Native v2 | Minimal SQLite pair via actual unchanged ContextEngine.summarize_session and Gemini router | one transcript fragment group = <=1 model request; Owner/source digest checked | Actual returned `version=2`, ACTIVE SQLite evidence, SQL UoW isolated commit only |

C01–C04 can use canonical fixture-backed SQL-owned v2 receipts from the existing tests, but Gemini must generate the **answers**. C05 MUST use Gemini for native summary generation without supplying a fake summary candidate. Source native prompt currently requests prose, not v2 JSON: C05 may FAIL, and must never be silently converted to PASS or fixed by rewriting the prompt in QA.

## Acceptance score and fail-closed states
- C01–C04: model answer compared after Unicode, case, whitespace and punctuation normalization; no keyword-based lenience. 4/4 exact expected replies needed for MODEL_RECALL_GREEN. Any hallucination = SEMANTIC_FAIL.
- C05: result must be v2 JSON valid under `validate_candidate_v2`, source digest and sequence/evidence confirmed, with UoW commit **only in isolated fixture**. v1 summary = NATIVE_V2_NOT_READY; unsupported evidence = V2_VALIDATION_FAIL with zero commit.
- Independently assert: foreign Owner rejected, assistant text cannot create Owner decision, old receipt revoked after later contradicting choice, quoted/hypothetical text never creates correction, latest user prompt preserved. Any failure = PROVENANCE_FAIL.
- Overall LIVE_GREEN requires 4/4 answer GREEN + 1/1 native V2 GREEN + no security/transport/provenance failure. Else explicit PARTIAL/FAIL; prior structural 294 PASS is not live answer accuracy.
- Status codes: NOT_RUN_EGRESS_BLOCKED, NOT_RUN_PRECONDITION, HTTP_AUTH_OR_MODEL (401/403/404), QUOTA_LIMIT (429), TRANSPORT_FAIL, MALFORMED_RESPONSE, SECURITY_LOG_LEAK, SEMANTIC_FAIL, NATIVE_V2_NOT_READY, V2_VALIDATION_FAIL, PASS.
- Logs/receipt allow ONLY opaque case ID, model, numeric HTTP status, latency, numeric tokens and aggregated verdict, synthetic fixture SHA256 and nonsecret source validation booleans. Never log raw key, prompt, answer, response, exception, source quote, owner ID or provider raw_response.
- Limits: max 5 generated calls, max 1 optional models.list lookup, <=1 concurrent, <=60s/call, no retry, no fallback, fail closed on any leak/redirect/unapproved origin, token quota exceeded or missing spending approval. Cost not claimed until measured.

## Decision and handoff
DESIGN_READY; **LIVE_EXECUTION_BLOCKED** by prior platform denial for authenticated Gemini requests. Authorization of Gemini egress, valid key/project/model, provider response log isolation and explicit billing/cost cap remain GATES. Never bypass the platform restriction with alternate shell/browser/connector routes. No API call made in this design turn.
If gate clears: implement a minimal QA-only runner reusing existing GeminiProvider and fixtures, inspect with fake key first, then run the five cases with actual model; do not edit production. Owner retains deployment/merge authority.

## Newly traced native-summary integration boundary (separate from model semantics)
Source: `se/src/provider/gemini/converters/chats/response.py::adapt_chat` constructs `GatewayMessage(content=parsed_content)` where `parsed_content` comes from a list of content parts. `se/src/domain/schemas/message.py::GatewayMessage.content` allows list or str, but `se/src/context/manager.py::summarize_session` directly reads `choices[0].message.content` and rejects anything not `str`. `ChatHandler.execute_with_fallback` advertises/returns `GatewayResponse`. If the response remains a list on the true route, native C05 fails before JSON validation, independently of the fact that native prompt asks only for prose. This is a **source-indicated interface mismatch**, not empirically certified end-to-end live failure.
C05 must therefore capture separate nonsecret booleans: `provider_content_is_text`, `context_accepted_shape`, `json_v2_generated`, `sql_v2_validated`. A QA-only wrapper must NOT silently flatten the provider parts for C05 and then claim production integration GREEN; any such wrapper can only be labeled an isolated model-quality experiment. Production adaptation needs its own approved RED-first fix after this design phase.

## Design confidence / review
C1 VERIFIED: hashes, call sites, schema declarations and 11 focused test PASS.
C2 PROPOSED: authorized QA runner, case matrix, budget/egress gates and metrics.
C3 NOT VERIFIED: authenticated Gemini egress, project key type, billable quotas, live answers, actual C05 source-route behavior. Owner approval required for production integration changes, separate from authority to design QA.
