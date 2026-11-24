# Personal Server — BaseProvider Secret-Safe Logging RED→GREEN (2026-11-22)

Checkpoint status: **SECURITY_SCOPED_GREEN; SCOPED_REGRESSION_COMPLETE**.
Workspace `E:\assistant`; HEAD before implementation `dc123e92`; branch `feature/mod01-s2-server-default-red-first`. User approved *minimal BaseProvider logging patch*, preserve all existing dirty work, ENFORCED OFF; no migration, stage, commit, merge, push or deploy.

## Goal and root cause
Goal: prevent credential and private-message leakage from provider transport observability without altering request construction, authentication, networking, response mapping or exception propagation.

Tracing:
- `GeminiChat.chat` → `GeminiProvider` → `BaseProvider.send` → `ApiKeyHeader` → upstream HTTP.
- `GeminiChat.chat_stream` → `BaseProvider.send_stream` → upstream HTTP stream.
- `BaseProvider.build_endpoint` logged custom route template and variables.
- Previously `send` logged full JSON at DEBUG, headers with incomplete name masking, full query-bearing response URL, untrusted HTTP error body, and raw network exceptions.
- `send_stream` logged full URL and imperfectly masked headers; error branch logged untrusted body and raw URL. A 403 response echoing a *fake* key was demonstrably printed by the old code.

## RED-first and minimal change
- Existing unchanged `se/tests/providers/test_ps_gemini_qa_connection_preflight_red.py` initially showed 1 FAIL / 2 PASS.
- Added `se/tests/providers/test_ps_baseprovider_logging_red.py` with six new synthetic in-memory HTTP RED tests: normal request leak, HTTP error, network error, stream HTTP error, stream network error, and endpoint build kwargs. Combined **7 FAIL / 2 PASS** before patch, exit 1.
- Only production change: `se/src/provider/core/provider.py`. Preserve request URL, headers, params, payload, actual HTTP, and provider exceptions; use operational metadata only (provider name, method, status code, elapsed time, exception class). Removed raw endpoint kwargs/template, request/response URL, auth headers, full JSON, untrusted HTTP bodies and exception text from logs. In stream HTTP error, existing `aread()` behavior preserved.
- Removed stale `mask_auth_url` import from BaseProvider (utility itself unchanged).
- Added two further PASS guards: stream success preserves payload and a plain-text 429 response does not leak.
- After patch: **11 PASS / 0 FAIL**, exit 0, 4.10s (existing and expanded tests).

## Scope, risks and exclusions
All test markers and credentials are fictitious, HTTP is `httpx.MockTransport` with `trust_env=False`, no external network and no real Gemini token read. Existing dirty ChatGrantEpochAuthority and all other P0 source preserved.
No model QA real API call was performed or implied.
Security scope is BaseProvider *logging* only. Upstream exceptions still contain their normal response and URL and must not be logged raw by callers. `GeminiResponseChats` may still log malformed response content; remains a separate audit item, outside this approved source patch.
The log deliberately sacrifices payload detail for privacy; observability retains status, timing, error classes. Model billing/authentication/external egress are outside scope.

## Rollback
Revert only this small `se/src/provider/core/provider.py` diff through an approved targeted revert; never reset/checkout the whole working tree because extensive dirty code predates this work.

## Executed regression (verified 2026-11-22)
- Provider/Gemini/Tool/CAS/usage/response tests across 14 selected test files: **162 PASSED, 0 FAILED, exit code 0, 15.75s**. Includes 11/11 RED→GREEN logging contract tests.
- Context/Session/Gateway/Claim Evidence V2/Owner/HTTP across 17 selected test files: **131 PASSED, 0 FAILED, 2 dependency deprecation warnings, exit code 0, 88.03s**.
- Warnings only from Starlette anyio.abc.BlockingPortal alias and passlib argon2 version deprecation. No Provider logging failure.
- Isolated SQLite V2 restart/provenance test separately launched; record its verified result below, do not count before completion.

## Integrity and source SHA256 (post patch)
- `se/src/provider/core/provider.py`: `f077df6eba192457e01e0e823cf0f1e88a0c1e6e849f706fc42582231a690177`.
- `se/tests/providers/test_ps_baseprovider_logging_red.py`: `0cf0eae91d864184c69ade4513c163f187563198b177a958f446fafa5735c920`.
- Existing Gemini preflight fixture unchanged: `add3828151dc7ddce35d8ed8703c8a59eb48f1187d09bbd3742717b7319be3ce`.
- Existing protected 10 source hashes verified unchanged (core auth, Gemini Provider and chat, Context manager/claim/compact, Main, kernel and lifecycle, OpenAI converter).
- `git diff --numstat` for production patch: 17 insertions, 57 deletions, one file. AST parse verified.

## Isolated SQLite V2 acceptance
- `se/tests/integration/test_ps_summary_v2_sqlite.py`: **1 PASSED, exit code 0, 48.03s**. SQL evidence survives database restart, tampering fails closed, later Owner correction invalidates old receipt, original synthetic messages preserved.
- Execution total over independent runs: **162 Provider PASS + 131 Context PASS + 1 SQLite PASS = 294 PASS** (all selected scope; not a full repository-wide pytest). No reported FAIL or SKIP in these regression runs.
