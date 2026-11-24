# PS-CTX-GEMINI-LIVE-G0-G6 — Security RED-first checkpoint

Date: 2026-11-23 Asia/Ho_Chi_Minh; version 0.1.
Status: RED_CONFIRMED / REAL_GEMINI_NOT_RUN / PRODUCTION_UNCHANGED / ENFORCED_OFF.
Workspace E:\assistant; HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Authority: Owner approved RED-first tests only, not implementation of production safeguards or authenticated egress.
Source design: docs/checkpoints/current/PS_CTX_GEMINI_LIVE_QA_SECURITY_GATED_V2_DESIGN_20261123.md (sha256 80b20832d786f7ba232662acbb5ce8cb7b8516ff421d665ac00a8e9e5dda2eed).
New test: se/tests/providers/test_ps_gemini_live_g0_g6_security_red.py (sha256 83097aa825992b7890972507f5c059504738d4495e40cd3484bbe58721468f7d).
Test-only fake key and in-memory httpx.MockTransport; no external I/O, actual key, .env reading, private database, config or source change.

## Reused code and proof baseline
- Actual GeminiProvider, GeminiChat, Gemini ResponseChats, BaseProvider, ConfigLoader source registry, ContextEngine, native GatewayResponse and Claim V2 test transcript/fixture.
- Source hashes: manager ef351d9f0ae1604617a54edd73172d2481b201e7ec95a68efa8f9584fd8d0150; BaseProvider f077df6eba192457e01e0e823cf0f1e88a0c1e6e849f706fc42582231a690177; Gemini ResponseChats 06cecd94b0fa9b20aa7a2b19f915c53b894badfe331cdc4f68b95d400bcdf28e; claim_evidence 64e5af1248a5e81225c5ab92c4b781562fbbe35dee18d1897478d54535d51841.
- Test code AST parsed successfully; existing modified/untracked worktree preserved.

## 17-case security matrix: 13 PASS / 4 FAIL (intentional RED)

G0 — PASS: pinned code SHA256 and AST checks on active dirty worktree.
G1 — 3 PASS: QA-only deny router refuses dispatch when either Owner approval or platform permission is absent. Only a QA test guard; actual live platform grant remains NOT_VERIFIED and prior denial stands.
G2 — PASS: ConfigLoader sources shown CWD-relative, no load() invoked, key values never read; actual Owner secret-source validity remains NOT_VERIFIED.
G3 — 2 PASS: exact HTTPS URL, header-only fake API key, no unintended tool payload; HTTP redirect not followed. 1 RED: GeminiProvider will send fake-key request to arbitrary configured base_url without an exact-origin allowlist.
G4 — 1 PASS: QA-only silent logger override suppresses synthetic malformed response. 3 RED: adapter logs raw response.text on invalid upstream shape; GatewayResponse.metadata.raw_response retains full synthetic payload; unknown native finishReason gets normalized to stop. The QA-only sink must be proven across all logs and metadata before real credentials.
G5 — 3 PASS: direct GeminiChat 429 is not auto-retried; QA-only budget denies missing Owner spending approval, enforces <=5 calls/<=2000 input/<=256 output/<=60s. These are TEST ORACLES, not an installed live runner or guaranteed billing cap.
G6 — 2 PASS: foreign Owner denied before provider call; forged native V2 evidence reaches canonical validator, zero SQL commits, original Messages and metadata unchanged.

RED tests deliberately FAIL on actual local source behavior; do not mark as test infrastructure failure or claim G0-G6 GREEN. HTTP 200 by itself is not proof of safe live execution.

## Executed test commands and status
1. venv\\Scripts\\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se\\tests\\providers\\test_ps_gemini_live_g0_g6_security_red.py
   => 4 FAILED / 13 PASSED / exit 1 / 2.79s. All four failures are substantive security oracles G3/G4, with fake marker only.
2. Scoped adjacent regression (six preexisting suites: BaseProvider logging; Gemini connection fake preflight; native Gemini shape; V2 Claim RED/GREEN; V1 semantic):
   => 95 PASSED / 0 FAILED / exit 0 / 2.60s.
3. Attempted pytest -k filter via Windows cmd quoting did not parse (exit 4, zero tests); no file mutations or claims based on that invocation. Replaced by independent six-suite regression above.

git diff --check: exit 0 (prior LF/CRLF conversion warnings only); Git staging empty; HEAD remains dc123e92e7c3c925448ff4fad0eac225ded855a3. Production source hashes equal previous checkpoint.

## Safety decision and next gates
Live Gemini authorization: NOT_RUN_EGRESS_BLOCKED / SECURITY_PRECONDITION_RED. No live model quality or billing evidence.
Before considering authenticated egress, propose a separately approved QA-only guard that enforces exact origin and no fallback, controls egress/calls/budget, disables all raw payload logging/serialization, validates original upstream finishReason before any SQL write, and tests negative probes with fake keys. Production Provider-wide changes are NOT authorized by these test-only results; do not silently alter architecture or global Gateway DTO.
No .env read, no personal SQLite, no test credentials sent externally, no staged changes, no merge, no deploy.
Progress ledger: version v0.1 tests created and RED observed on 2026-11-23; independent regression GREEN. Four RED remain HOLD. Preserve all dirty diffs.
