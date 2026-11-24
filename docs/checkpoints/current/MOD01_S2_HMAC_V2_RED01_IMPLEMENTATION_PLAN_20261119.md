# MOD01 S2 — V2-RED-01 HMAC Idempotency-Key v2 test plan

**Artifact:** MOD01-S2-HMAC-V2-RED01-PLAN-20261119 / v1.0
**Date:** 2026-11-19 / Asia/Ho_Chi_Minh
**Baseline HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**Parent:** MOD01_S2_HMAC_IDEMPOTENCY_V2_DESIGN_20261119.md; MOD01_S2_A1_A4_SOURCE_REMEDIATION_20261119.md
**Authority:** three Owner policies approved; this task is PLAN ONLY, no source code, migration, real KMS, PostgreSQL E2E, ENFORCED, Main Host, stage/commit/merge/push.
**State:** OWNER_POLICY_APPROVED / V2_RED01_PLAN_READY / IMPLEMENTATION_NOT_STARTED / RELEASE_HOLD.

## 1. Owner-approved policy

- **D-V2-01 (APPROVED):** drain and fence ALL v1 writers BEFORE enabling any v2 writer; mixed unpatched v1/v2 writers forbidden.
- **D-V2-02 (APPROVED):** dedicated KMS/secret provider; never reuse JWT, session, auth cookies or API-key secrets.
- **D-V2-04 (APPROVED):** historical SHA-256 mappings remain readable; after cutover, v1 INSERT forbidden; preserve old NULL expiry and tombstones.

Provider vendor/IAM, specific migration, feature activation and implementation are NOT approved by this planning request.

## 2. Source trace, reuse and blast radius

- Application/messages/idempotency.py:22-25: current client raw ASCII header SHA-256 (64 lowercase hex); fingerprint_client_intent is a separate unchanged SHA-256 canonical request-intent contract.
- Gateway chat_router.py:250-360 and :973+: POST preflight and GET status independently call current SHA helper.
- SessionRuntime runtime.py:193-244: trusted internal key_digest and intent route from admission into the durable writer; never accept client-provided server fields.
- CanonicalMessageService service.py:140-280: mapping claim, Auth grant, owned Session/Receipt and Message/AssetRefs use ONE SQL UoW. Preserve this transaction owner.
- TurnReceiptRepository turn_receipts.py:196-257: scoped INSERT ON CONFLICT DO NOTHING + SELECT FOR UPDATE. PK currently owner_user_id, endpoint, key_digest.
- Model turn_receipt.py:148-182, migrations 32c and 32h: 64-hex digest; no scheme/kid/identity; historical NULL expiry, terminal tombstones retained.
- ConfigLoader core.py reads yaml/dotenv/GATEWAY_ environment; Auth JWT/session secrets are unrelated and may NOT substitute for KMS.

Do not change LEGACY/DIRECT, R12, CR-02, intent v1, StatusService, Outbox, data owner, migrations 32b–32h or unrelated dirty files in RED-01.

## 3. Proposed application contracts, NOT IMPLEMENTED

**SecretProvider/MacProvider port** (KMS adapter in later slice):
- get_snapshot returns verified generation, identity_ref, allowed writer_mac_refs, active_kid and readiness without exporting raw keys.
- mac(ref, payload_bytes) returns exactly 32-byte HMAC-SHA256. Offline fake uses public synthetic bytes; no live KMS calls.
- fail closed on missing/duplicate/unapproved key IDs, unavailable root, wrong algorithm/output length, mismatch between workers, stale/unattested snapshot; typed sanitized 503 in opted-in path, no SHA fallback for v2 writes.
- Stable K_identity is independent of rotating K_mac[kid], retained while any mapping/tombstone depends on it; rotation of identity root is a SEPARATE high-risk migration.
- No raw secret, header, HMAC digest, key material, raw KMS body or SQL exception may reach logs/headers/telemetry/fixtures.

**One KeyIdentityResolver port** shared by Gateway POST, GET status and durable claim:
- Inputs: authenticated owner, canonical endpoint, one validated raw Idempotency-Key header, canonicalized request and server-pinned provider snapshot.
- Server-only immutable output: scheme=HMAC_V2, legacy_v1_digest (lookup-only), identity_digest (stable across MAC rotation), writer_digest, active_kid, intent_digest, snapshot_generation.
- LP32BE framed, domain-separated message: ASCII(domain) + NUL + LP32BE(UTF8(owner)) + LP32BE(UTF8(endpoint)) + LP32BE(ASCII(raw-key)); deterministic; do not use user-selected KID or v1 digest as HMAC input.
- v1 digest=lowerhex(SHA256(ASCII raw key)) only for old-row reads. v2 identity=HMAC(K_identity, identity-domain frame); writer digest=HMAC(K_mac[active_kid], writer-domain frame).
- Preserve strict 16..128 ASCII key syntax; owner/endpoint are Auth-owned, not client-controllable.

**Future canonical SQL owner:** preserve existing mapping table/PK; propose nullable digest_scheme, mac_key_id, identity_digest and partial UNIQUE (owner_user_id, endpoint, identity_digest) for non-null identity. V1 rows remain NULL scheme and no backfill. Scoped legacy lookup first, then v2 identity; ambiguous rows => deny, no arbitrary winner. Transactional uniqueness is mandatory; preflight SELECT alone is not a replay fence. V1 new INSERT denied by controlled DB cutover gate after worker drain.

## 4. V2-RED-01 scope: TEST-ONLY, no production changes

Proposed future tests (creation requires next explicit execution authority):
- se/tests/architecture/test_mod01_s2_hmac_v2_crypto_contract.py — domain framing, public vectors, legacy SHA unchanged, identity scope, K_mac rotation.
- se/tests/architecture/test_mod01_s2_hmac_v2_provider_contract.py — in-memory fake provider, snapshot, key readiness, timeout/fault injection.
- se/tests/architecture/test_mod01_s2_hmac_v2_resolver_contract.py — shared POST/status identity, v1 lookup-only, strict owner/endpoint/intent, conflict, fail-closed.
- se/tests/fixtures/mod01_s2_hmac_v2_vectors.json — public synthetic vectors only.

RED-first sequence:
1. Pin HEAD, per-file SHA256 of dirty tree, source/test baseline; do not reset/stash/checkout.
2. Freeze independently generated bytes and HMAC digests, double-check LP32BE framing; oracle may PASS before code implementation.
3. Define TEST-LOCAL protocols and fake provider so imports work; target behavior tests must fail by assertion, not only ImportError/collection failure.
4. Run targeted RED selectors separately and record expected/observed failure, sanitized output, environment, exit, code paths; preserve existing legacy GREEN.
5. Stop and request separate production crypto/key-provider authority before any implementation, migration, or real KMS call.

## 5. Frozen public synthetic vectors

Owner=user-1; endpoint=/v1/chat/completions; key=ABCDEFGHIJKLMNOPQRSTUVWX.
K_identity=bytes(range(32)); K_mac[A]=0x11 repeated 32; K_mac[B]=0x22 repeated 32.
Legacy SHA: bfa1d0dfcedae314ea4f7b7b3153216e435372c9aa0c331aec04e3f0fb8bae12
Stable identity: be8652810c2d8d6ba0a6ed27ed10b359efd86cfca834940381f55bbddad57337
Writer A: 782493a6605a8e9daf4d1a308d44cffb6000f9afca8b8c3b0f746fd0af18291e
Writer B: a96df2d885655977e92f406d3a48fea5605f62876169ef5a13a03e297a48c1aa

These are public test materials only, never production keys.

## 6. Behavioral RED matrix

| ID | Required oracle (expected behavior; NOT_RUN) |
|---|---|
| T01 | v1 digest stays bit-for-bit identical, malformed key rejected |
| T02 | LP32BE framing is exact and collision-free for ambiguous concatenations |
| T03 | stable identity matches frozen HMAC vector independently of MAC A/B |
| T04 | writer MAC A/B match vectors, differ while identity remains identical |
| T05 | identity changes with owner/endpoint/raw key/domain/K_identity |
| T06 | client forged kid, scheme or _server_* fields are ignored/rejected |
| T07 | KMS missing, denied, timeout, short output, unauthorized ref => fail-closed |
| T08 | missing/duplicate KID, invalid key generation, worker generation mismatch => no new write |
| T09 | duplicate or invalid Idempotency-Key header => old 400/428 semantics |
| T10 | client intent SHA canonicalization and explicit/null session behavior unchanged |
| T11 | historical v1 same key => original turn; changed intent 409; no new v2 mapping |
| T12 | same key under two MAC kids => one stable v2 SQL identity |
| T13 | simultaneous v1+v2 candidate mappings => fail closed and safe alert |
| T14 | POST and GET status use same identity resolver and owner/endpoint isolation |
| T15 | no raw secrets, key values or digest bytes in logs/exception/metrics |
| T16 | LEGACY/DIRECT unaffected while v2 OFF, old SHA helper remains available |
| T17 | A->B->A MAC rotation preserves canonical identity, rollback reads old row |
| T18 | fake provider is test-only, no real KMS network/auth in RED-01 |

Requirement: at least one meaningful behavioral target RED for each new contract. Oracle PASS is not product GREEN; do not mark collection failures, xfail or SKIP as behavioral proof.

## 7. Acceptance gates and phases

| Gate | Actual PASS evidence required | Current | Phase |
|---|---|---|---|
| G00 Policy/scope | 3 Owner approvals pinned; source SHA/worktree proof, ENFORCED OFF | POLICY APPROVED; evidence baseline inspected | RED-01 |
| G01 Crypto reference | Independently checked framing/golden vectors, deterministic offline | NOT_RUN | RED-01 |
| G02 Target RED | Assert-level failing tests for new crypto/provider/resolver contracts; no import-only RED | NOT_RUN | RED-01 |
| G03 Negative/security | Fault injection, no v1 write fallback, no raw secret exposure, auth scope and version conflicts | NOT_RUN | RED-01 |
| G04 Non-regression/integrity | Existing legacy selectors GREEN, unrelated dirty bytes unchanged, full test receipts with exit codes | NOT_RUN | RED-01 |
| G05 Crypto/provider GREEN | Minimal source implementation reuses canonical owner, pinned KMS readiness and expected vectors | NOT_RUN | V2-CRYPTO-02 |
| G06 Schema | Additive 32i nullable legacy, partial identity UNIQUE, SQL downgrade refused after data; no DDL now | NOT_RUN | V2-SCHEMA-02 |
| G07 Dual-read/claim | One POST/status resolver; v1 lookup-only; scoped SQL uniqueness/transactions and no Agent replay | NOT_RUN | V2-DUALREAD-03 and CLAIM-04 |
| G08 Writer drain/cutover | All v1 writers and restart paths fenced; SQL v1 INSERT denial verified BEFORE v2 activation | NOT_RUN | V2-CUTOVER-05 isolated PG |
| G09 Rotation/rollback | All workers share stable K_identity; A->B->A, restart/crash, no PK rewrite/duplicate turn | NOT_RUN | V2-ROTATE-06 |
| G10 Release | PostgreSQL 2+ worker READ COMMITTED, revoke/R12/outbox/HTTP-SSE and Owner release gate | HOLD/NOT_RUN | final E2E wave |

**RED-01 exit:** G00–G04 have actual receipts, frozen vectors PASS, meaningful target behavior RED, existing legacy regression GREEN, production source unchanged. Name outcome RED_ORACLES_REPRODUCED, NOT CRYPTO_GREEN or RELEASED. G05–G10 are HOLD/NOT_RUN.

## 8. Dependencies, risks and rollback

- No-mixed v1/v2 writer policy requires verified all-worker drain, disabling stale jobs/restarts and a database hard fence. A config flag alone is insufficient.
- Two keys add custody burden. K_identity loss/rotation cannot recompute HMAC for historical rows without raw keys; plan root aliases under separate Owner authority.
- SHA v1 rows remain offline-guessable if clients chose low-entropy keys; HMAC v2 does not retroactively remove this historical risk.
- HMAC vendor/IAM, signer algorithm/caching, operational latency and protected secret backup remain unspecified; choosing KMS provider implementation requires separate review.
- Cross-version dual-read SELECT is advisory; canonical SQL identity UNIQUE/claim must enforce final result.
- If any v2 mapping survives, rollback to pure v1 writer or dropping identity uniqueness is forbidden. Preserve read-capable binaries, K_identity and tombstones.
- Provider model/usage full response parity and outbox SQL lock hold are separate open gates, not solved by key HMAC.

## 9. Required execution receipt / Owner handoff

Each future test record: source SHA, dirty hash baseline, environment/Python/pytest version, selector, fake provider identity, expected vs actual RED, pass/fail counts, exit code, redacted log, unchanged source and unrelated dirty files, E2E NOT_RUN. No credential values in receipts.
This document is a plan/review artifact; no crypto code, KMS integration, DB migration, tests or SQL executed in this design request.
**Exit:** V2_RED01_PLAN_READY / OWNER_APPROVED_POLICY / RED_TESTS_NOT_RUN / ENFORCED_OFF / PG_E2E_HOLD / RELEASE_HOLD.
