# PS-CTX — Gemini secure connection QA preflight (2026-11-22)

Status: **PREFLIGHT_PARTIAL: FAKE_TRANSPORT_PASS / DEFAULT_ERROR_LOGGING_RED / REAL_GEMINI_BLOCKED**.

Workspace: E:\assistant. Branch: feature/mod01-s2-server-default-red-first. HEAD at audit start: dc123e92.
Authority: inspect safe Gemini API QA approach, synthetic-only, retain production/dirty diff, ENFORCED OFF; no merge/deploy, migration, staging or remote API use.

## Verified source and data ownership
- Gemini provider path: ContextEngine (SQL-owner verified Claim V2) -> compact_model_context -> GeminiChat.chat -> RequestChats.adapt_chat -> BaseProvider.send -> x-goog-api-key Header -> Gemini generateContent REST. GatewayResponse mapper reads candidates + usageMetadata.
- Existing Gemini config: se/config/default.yaml enables Gemini and uses official https://generativelanguage.googleapis.com endpoint; model aliases include gemini-2.5-flash and gemini-2.5-pro. Specific model/key viability is NOT authenticated.
- Prior checkpoint verified repo-root .env has populated PROVIDER__CONFIGS__GEMINI__API_KEY; this turn did not read the key value. git check-ignore -v .env: .gitignore:3:*.env. Key has not been copied to tool arguments, docs, tests or responses.
- ConfigLoader uses YamlLoader('config/default.yaml') and DotEnvLoader('.env') relative to process current directory. Observed from E:\assistant: root .env exists, root config/default.yaml absent, se/config/default.yaml exists, se/.env absent. Startup working directory or explicit configuration source must be verified; actual daemon runtime configuration is UNKNOWN.
- No direct connected Gemini model-inference plugin surfaced by Plugin Management search; Google Drive integration is NOT a Gemini inference API.

## Security audit: observed risks
- se/src/provider/core/provider.py::send logs full request JSON at DEBUG, and unredacted HTTP error body at ERROR; it also logs response URL raw. In stream send_stream it logs auth_url raw. Do not rely on logging.level=INFO alone: DEBUG was observed in the fake test run.
- se/src/provider/gemini/converters/chats/response.py::adapt_chat includes raw response data in GatewayResponse metadata; invalid provider shape logs response.text. Keep response/context body out of QA logs or artifacts.
- Header-based auth strategy masks x-goog-api-key at request INFO log, but provider error text is untrusted and may echo a secret. No actual key was tested remotely.
- Previous attempt to invoke real Gemini API from this workspace was blocked *before network execution* by the platform. No alternate path was attempted to bypass that security gate. Credential validity, Google HTTP status, tokens, cost, latency, live model answer accuracy all NOT VERIFIED.

## Test-only evidence (NO real Google request)
NEW se/tests/providers/test_ps_gemini_qa_connection_preflight_red.py uses fake credential and httpx.MockTransport (in-memory), exercises existing GeminiChat and BaseProvider. No .env read, no network, no personal data.
- PASS: exact official HTTPS endpoint, x-goog-api-key header not URL, internal SESSION_SUMMARY metadata omitted; GatewayResponse and usage tokens parsed.
- FAIL (security RED): mocked HTTP 403 with error body echoing fake credential was logged unredacted by BaseProvider.send.
- PASS: process-scoped test-only silent logger stops fake-key echo and exposes numeric HTTP status to test, without changing production. This is not complete production redaction.
- Final: **2 PASS / 1 FAIL / exit 1**. Initial MockTransport elapsed fixture issue corrected before scoring; no assertion of actual network defect.

## Proposed path 1/2 — strictly not executed
1. Reuse existing GeminiProvider and synthetic Claim V2 cases. Do not create another Provider or move secrets into Client.
2. Via an explicitly authorized local QA runner, load the existing key inside the host from an explicitly resolved config source; do not transfer it through chat/tool arguments, CLI flags, documents, logs or test artifacts.
3. Require exact official HTTPS host, verified TLS, no redirects, no untrusted proxies, header-only auth; first confirm key validity, selected model and usage quota through a sanctioned provider operation.
4. QA runner must suppress outgoing bodies, incoming bodies, raw HTTP error text and exception strings. Log only case ID, status, selected model, latency, token usage and PASS/FAIL. Existing production logging does not satisfy this gate.

## Proposed path 2/2 — not executed
5. Sequential maximum five calls: SQLite recall, User correction to PostgreSQL, hypothetical not changing prior choice, no-evidence abstention, native Claim V2 summary generation. Use bounded output/deterministic options; native V2 model prompt is not automatically enabled and may correctly fail QA. No silent fallback/retry to another Provider.
6. Abort on unapproved egress, redirect, 401/403, quota/429, malformed response, leaked log text, stale evidence or SQL source conflict. Source Messages always synthetic/isolated; never query personal SQL or enable Context ENFORCED.
7. Google Gemini API pricing documentation distinguishes Free (submitted content may be used to improve products) and Paid (not used for that purpose, subject to service terms). Send synthetic data only regardless of plan and check billing/quota.
8. Existing host/platform denial for authenticated live Gemini call must be resolved through an authorized channel; no terminal/browser/other-provider workaround. No connected plugin identified that directly invokes Gemini generateContent.

## Release and trace
Production source untouched, dirty diffs preserved. Files added this turn: only this checkpoint and one QA-only test file. No config/key mutation, migration, stage/commit/merge/push/deploy. ENFORCED OFF.
Official references: https://ai.google.dev/gemini-api/docs/api-key ; https://ai.google.dev/gemini-api/docs/rate-limits ; https://ai.google.dev/gemini-api/docs/pricing .

## Verified completion receipts
- Synthetic in-memory provider QA: 2 PASS, 1 FAIL (expected security RED), exit 1; zero actual Google requests.
- Test-only SHA256: add3828151dc7ddce35d8ed8703c8a59eb48f1187d09bbd3742717b7319be3ce
- Protected nine source hashes match prior checkpoints; git diff --check exit 0, Git stage empty, HEAD dc123e92.
