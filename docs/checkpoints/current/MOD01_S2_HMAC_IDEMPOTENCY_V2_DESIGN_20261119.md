# MOD01 S2 — HMAC Idempotency-Key v2 / dual-read / rotation ADR (PROPOSED)

**Date:** 2026-11-19 (Asia/Ho_Chi_Minh)
**Baseline HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3
**Branch:** feature/mod01-s2-server-default-red-first
**Parent checkpoint:** MOD01_S2_A1_A4_SOURCE_REMEDIATION_20261119.md
**Authority:** DESIGN ONLY, requested by Owner. No production source or migration changes, no PostgreSQL E2E, no ENFORCED flip, no Main Host action, no stage/commit/merge/push.
**Decision state:** PROPOSED / OWNER_REVIEW_REQUIRED / HMAC_IMPLEMENTATION_HOLD / PG_MULTIWORKER_HOLD / RELEASE_HOLD.

## 1. Problem statement and exact AS-IS

Current canonical client-key hash: application/messages/idempotency.py:22-25 uses SHA256(raw ASCII Idempotency-Key), 16–128 characters. The existing 64-hex key is a server-side digest, NOT an authentication credential. Client intent uses a distinct canonical JSON SHA256 hash. No raw key is intentionally persisted.
transport/gateway/api/v1/chat_router.py:270-300 and :1001-1010 compute the same digest for POST preflight and GET status. SessionRuntime forwards server-only key_digest/intent_digest to CanonicalMessageService. service.py:187-226 claims mapping BEFORE fresh Auth grant, Session, receipt and asset writes in one UoW. TurnReceiptRepository.claim_idempotency:196-240 uses INSERT ON CONFLICT DO NOTHING + SELECT FOR UPDATE; find_idempotency:242-257 reads the scoped existing mapping. Existing SQL mapping PK = (owner_user_id, endpoint, key_digest); key_digest length=64, intent_digest length=64; expires_at/tombstoned_at nullable, and terminal tombstones retained. 32c creates mapping; 32h adds TTL. No scheme, kid or cross-generation unique index exists.
D0 frozen design says future versioned HMAC, but did not approve key provider, rotation, retention or SQL cutover. A1-A4 checkpoint explicitly keeps HMAC and multiworker HOLD.
Current mode defaults LEGACY, writer OFF, post-audit OFF. Historical scoped 67/67 and 65/65 tests are INHERITED, not fresh HMAC proof.

### Root-cause trace

Raw client header -> digest_idempotency_key(v1 SHA) -> Gateway preflight OR GET status -> owner-scoped find -> server admission -> SessionRuntime internal trusted event -> CanonicalMessageService -> TurnReceiptRepository SQL mapping -> Session/Receipt/Message, with no reexecute on duplicate. A naive replacement SHA(raw) -> HMAC(K_active,raw) would create two SQL identities for the same raw key after rotation and across concurrent v1/v2 workers. Merely selecting v1 before v2 is a TOCTOU check if any old writer can still insert v1.

## 2. Non-negotiable invariants

I1. One (authenticated owner, canonical endpoint, raw key) maps to at most ONE canonical Session+turn across retry, auth refresh, server worker restart and HMAC writer-key rotation.
I2. Owner and canonical endpoint scopes stay independent. Different owner or endpoint can reuse the same key without leaking foreign row existence.
I3. Same key/different client intent = 409; distinct key/same intent = distinct logical turn.
I4. Existing v1 rows, legacy NULL expires_at, terminal tombstones, A4 running/waiting status 202, and output 410 are preserved. Never silently delete mapping or convert expired key into a new Agent execution.
I5. Only trusted server code derives digests. Raw client key is not stored, logged, included in event payload, error detail or response. Never trust client-provided kid/scheme or _server_idempotency.
I6. Mapping ownership/uniqueness must be enforced by PostgreSQL UNIQUE/transactional SQL, not a process mutex or EventBus.
I7. SQL mapping lock precedes Member (CR-02), Session, Receipt. PostgreSQL E2E is required before declaring this ordering deadlock-safe.
I8. Every secret error, unknown kid, ambiguous row or database mismatch fails closed. No SHA fallback for a new v2 write.
I9. Mixed unpatched v1 WRITERS and v2 WRITERS are NOT supported; only v1 READ compatibility survives cutover.
I10. A v2 writer MAC rotation may not change canonical key identity or mutate old mapping PK.

## 3. Alternatives assessed

A. Replace SHA by HMAC with active key: REJECT. v1 replay vanishes; rotating kid yields duplicate row.
B. Probe all historical HMAC digests then INSERT new one: REJECT as a concurrency guarantee. Two workers with different active key rings can observe neither row and commit different PKs.
C. Keep writing a shadow SHA alias for every v2 key: technically fences old writers if both aliases share one SQL transaction, but perpetuates offline unkeyed dictionary risk and duplicates rows/storage; NOT recommended.
D. Recommended: no-mixed-writer cutover + independent stable server-only HMAC identity/fence and rotatable writer HMAC digest, both derived from the same validated client key with distinct secrets and domain-separated inputs. SQL UNIQUE on stable identity; never rely on the rotating digest as sole uniqueness authority.
E. Future full key-root rotation via identity alias table: possible but a distinct owner-approved schema/reconciliation project; cannot rehash historical one-way digests without the raw key.

## 4. Proposed v2 cryptographic wire-to-SQL contract

Keys:
- K_identity: randomly generated, independent >=256-bit high-entropy secret, dedicated to the immutable canonical anti-replay identity. Must be shared securely by all v2 workers and retained while any v2 mapping/tombstone exists. Not JWT/session/CSRF/API-key secret. Its rotation/revocation is a separate high-risk migration.
- K_mac[kid]: independent >=256-bit HMAC-SHA256 secret ring for writer representation, with exactly one active kid and a read/review ring. Rotating K_mac does NOT alter the stable identity. Storing MAC digest under old kid is permitted; no in-place rehash of PK.
- kid: small fixed ASCII identifier of a server-pinned secret version, never a client-supplied routing choice. Validate allowlist and no path/URL/dynamic secret identifier injection.

Canonical bytes (ASCII validated raw key; owner and endpoint UTF-8 normalized only by their existing canonical identity contract):
frame(domain,owner,endpoint,raw) = ASCII(domain) || 0x00 || LP32BE(UTF8(owner)) || LP32BE(UTF8(endpoint)) || LP32BE(ASCII(raw)).
LP32BE(x) = four-byte unsigned big-endian length of x followed by x; reject oversized/ambiguous encodings.
v1_digest = HEXLOWER(SHA256(ASCII(raw))) ONLY to find old v1 rows; never persist this alias for a new v2 key.
identity_digest = HEXLOWER(HMAC_SHA256(K_identity, frame("assistant.chat.idem.v2.identity",owner,endpoint,raw))).
key_digest_v2 = HEXLOWER(HMAC_SHA256(K_mac[active_kid], frame("assistant.chat.idem.v2.key",owner,endpoint,raw))).
These are 64 lower-case hex. NEVER MAC the SHA-v1 digest instead of raw key. Never derive one key from the other without a reviewed KDF contract.

Synthetic frozen vector (TEST MATERIAL ONLY, never a production secret):
owner=user-1, endpoint=/v1/chat/completions, raw=ABCDEFGHIJKLMNOPQRSTUVWX.
K_identity=bytes(range(32)); K_mac["a"]=0x11 repeated 32; K_mac["b"]=0x22 repeated 32.
v1 SHA = bfa1d0dfcedae314ea4f7b7b3153216e435372c9aa0c331aec04e3f0fb8bae12
identity HMAC = be8652810c2d8d6ba0a6ed27ed10b359efd86cfca834940381f55bbddad57337
writer HMAC a = 782493a6605a8e9daf4d1a308d44cffb6000f9afca8b8c3b0f746fd0af18291e
writer HMAC b = a96df2d885655977e92f406d3a48fea5605f62876169ef5a13a03e297a48c1aa
Critical test: identity is the same with active kid a or b; writer digest differs. All vectors generated by read-only Python stdlib hmac/hashlib, no key material persisted.

## 5. Proposed additive SQL schema (NOT IMPLEMENTED)

Next logical migration after 32h, provisional name 32i_s2_hmac_key_identity; do NOT create it before Owner approves.
Keep original table chat_request_idempotency and existing PK (owner_user_id, endpoint, key_digest). Add:
- digest_scheme VARCHAR(16) NULL; NULL means historical V1_SHA256, "HMAC_V2" for new rows.
- mac_key_id VARCHAR(64) NULL; required for HMAC_V2, absent for v1.
- identity_digest VARCHAR(64) NULL; required for HMAC_V2, absent for untouched v1.
- CHECK: either all three v2 fields complete and syntactically validated OR all three are NULL legacy. No v1 bulk rewrite/backfill.
- UNIQUE (owner_user_id, endpoint, identity_digest) WHERE identity_digest IS NOT NULL (PostgreSQL partial unique; SQLite offline analogous source test).
- Preserve expires_at, tombstoned_at, intent_digest, session_id, turn_id. No new shadow executor/store or second Session owner.
- V2 write permission requires reviewed SQL role/trigger gate rejecting NEW v1 insert after strict cutover, while existing v1 rows remain readable. Could use a PostgreSQL insert trigger detecting digest_scheme IS NULL after switch; verify role privileges/SECURITY INVOKER/SQLSTATE in isolated PG. A verified all-writer drain and exclusion of old worker restart is mandatory even with this defense.
- Add source-only SQL index/migration tests; do not execute DDL or irreversible downgrade. Migration rollback after any v2 writes remains HOLD.

The writer MAC digest is a versioned representation, NOT the canonical anti-replay fence. identity_digest UNIQUE is the authoritative v2 uniqueness constraint.

## 6. Reader, owner, transaction and collision rules

Create ONE typed server-private KeyIdentityV2 resolver used by both POST preflight, GET /status and SQL claim path, reusing validation and fingerprint_client_intent from the existing idempotency module; do not create another status store.
For each authenticated request:
1. Validate one Idempotency-Key header, raw syntax/length, owner JWT, canonical endpoint and effective client-intent hash; do not use client-provided kid. Build ephemeral legacy SHA, v2 stable identity and active writer HMAC/KID. No write or Agent before admission.
2. Scope SQL lookups by owner_user_id + exact endpoint. Query historical v1 hash (digest_scheme IS NULL) FIRST, then stable v2 identity (identity_digest equal); use consistent deterministic locking order mapping -> Member -> Session -> Receipt.
3. 0 rows: treat as new *candidate*, not entitlement. Workflow/Agent admission and CR-02 grant must pass before SQL inserts a canonical new v2 mapping and Session/Receipt in ONE UoW.
4. Exactly one: lock mapping; validate owner/session, client intent, Auth grant epoch, current expiry and tombstone; replay existing canonical IDs/result or return 202/410/409. Never reexecute.
5. Both v1 and v2 rows for one raw key, or two inconsistent canonical rows: fail closed 503 and emit sanitized administrative conflict alert; do not silently choose an arbitrary row or repair it without an Owner-authorized reconciliation.
6. Writer transaction first checks locked v1 candidate, then attempts INSERT of v2 row with unique identity. INSERT ON CONFLICT DO NOTHING must cover BOTH original PK and new identity UNIQUE; after a conflict, SELECT FOR UPDATE the winner using identity, on a fresh READ COMMITTED statement. Compare intent, then Auth->Session->Receipt; no orphaned mapping, no duplicate messages, no Asset refs on loser.
7. Another v2 worker using different active K_mac kid has the SAME identity HMAC and therefore loses the UNIQUE contest. No app-only SELECT-only race protection.
8. Old worker attempting a fresh v1 INSERT after cutover must fail via SQL cutover fence; client may receive sanitized 409/503, but never launch a second Agent/Tool.
9. An old v1 row has NULL identity_digest and is never silently altered. On future replay a carefully audited lazy v2 alias could be considered, but this design does not need it and does not assume raw historical keys are available.

One application-level preflight can be stale; the durable winner determination belongs to the transaction and SQL constraints. No EventBus publication before the canonical acceptance/commit authority.

## 7. Secret source, startup checks and operational rotation

Provision K_identity and K_mac[kid] through a dedicated Owner-approved secret-provider/KMS reference or pinned protected file/OS secret source. Add names/IDs/generation to typed configuration, never secret value in YAML, repo docs, checkpoint, exception or telemetry. Existing ConfigLoader supports YAML/dotenv/GATEWAY_ environment layering; that does not by itself certify secure secret custody. Secret values must not reach config validation/error logs; require review of boot/log pipeline.
At startup, when the opt-in v2 gate is enabled: resolve key IDs to bytes only once per controlled rotation epoch; require exact length/high-entropy provisioning, distinct keys and a pinned non-secret verification fingerprint; all workers MUST agree on K_identity generation; reject missing/duplicate/unknown ids. No automatic "latest" key or fallback to SHA when key provider unavailable. The legacy default OFF remains bootable.
Normal K_mac rotation:
R0: existing K_identity stable, all workers support dual-read and identity UNIQUE.
R1: install/verify new K_mac[B] on all workers in read-ready ring with K_mac[A] still active; collect readiness receipts.
R2: Operator atomically flips active writer kid A->B after all worker readiness checks, with no raw keys logged. Different active KIDs during rolling activation are safe only because all workers share K_identity and UNIQUE identity.
R3: Existing A rows remain in place; incoming key resolves by identity, not MAC A. K_mac[A] may be retired only after an explicit policy accepts that replay does not need to recompute old writer digest and all consumers have moved off A. No PK rewrite.
R4: Rollback active kid B->A remains safe while K_identity is unchanged; no row can create a second turn. New v2 rows remain readable via identity.
K_identity root rotation is NOT the same operation; historical keys cannot be rederived from one-way HMAC alone. Root loss/compromise => fail closed and perform a separate identity-alias/rekey incident plan. Do not promise key erasure while permanent tombstones depend on the root.
Owner must define operator, secret store type, backup/restore custody, number of retained keys and incident-revoke procedure before source approval.

## 8. Compatibility, rollout and rollback matrix

- LEGACY / DIRECT: no changes, no mandatory key or HMAC secret; stay OFF as default.
- Existing v1 rows: lookup via SHA of supplied raw key, never use v1 digest for a NEW insert after cutover. Existing NULL expiry remains historical indefinite behavior; existing terminal expired/tombstone semantics retained.
- New v2 rows: 7-day expiry on new mapping, permanent tombstone identity; active REQUEST_PERSISTED/RUNNING/WAITING still owner-pollable 202 after TTL, terminal expired 410.
- Same raw key, new client intent: 409 regardless of digest scheme/kid.
- Foreign owner/endpoint: no row existence disclosure; current Auth/CR-02 checks run before returning content.
- GET status and POST use identical resolver and selection rule; SSE 202/200/FAILED parity remains as in A3.
- Cross-owner same raw key: independent scoped identity, no shared receipt.
- Mixed v1+v2 writers: DENIED. No claims of coexistence without an additional approved legacy alias-fence design.

Mandatory release sequence (all steps source-only DESIGN until separate approval):
P0: review this ADR/secret custody and approve migration + anti-replay contract.
P1: RED-first synthetic/oracle tests and migration offline plan; all gates remain OFF.
P2: stage/add schema 32i and SQL constraints behind OFF; no data backfill and no live rollout by this task.
P3: deploy dual-read capable binaries still writing v1, then verify 100% workers and jobs upgraded; evaluate impact of v1 rows inserted during the transition.
P4: drain ALL v1 writers and prohibit their restart; apply verified SQL v1-INSERT denial gate and v2 UNIQUE identity constraint on isolated PostgreSQL Test; prove two-worker race.
P5: with separate Owner approval, enable v2 writer using K_identity and K_mac[A]; keep LEGACY and ENFORCED gates separately controlled.
P6: rotate to K_mac[B] only after cluster readiness; verify restart, lost request response, foreign scope and revoked grants. No Main cutover until independent release gate.
Rollback after any v2 data exists: switch v2 writer OFF but keep dual-read/status v2 capable, preserve SQL indexes/rows and K_identity. NEVER turn on v1-only writer against surviving v2 rows. Automatic schema downgrade or deletion of old v2 identity/tombstone denied.

## 9. Security and privacy threat review

HIGH — v1 SHA rows remain vulnerable to offline guessing of low-entropy client keys in a leaked DB; HMAC v2 does not retrospectively protect v1, and v1 NULL expiry may be indefinite. Document retention/denial trade-off; do not claim complete DB-at-rest confidentiality until v1 retention policy resolves.
HIGH — K_identity loss/compromise or unauthorized root rotation can break replay defense. Requires independent custody, rotation plan and verified off-site recovery.
HIGH — mixed old v1 writer bypasses identity UNIQUE. Mandatory all-worker drain, SQL guard and negative restart test.
HIGH — preflight-only lookup and inconsistent key rings cause duplicate execution unless SQL UNIQUE is used and all writers use the same K_identity.
HIGH — mis-scoped owner/endpoint, current-Auth permission revoke and encrypted secret leaks through logs. Use existing owner+endpoint scope, CR-02 recheck and sanitized errors; never print MAC inputs/digests/headers.
MED — low-entropy user-selected Idempotency-Key remains permitted by current syntax; recommend clients generate >=128 bits of randomness using CSPRNG. A length regex does not prove entropy; changing validation for old clients needs a separate compatibility decision.
MED — existing SHA256 client intent_digest could reveal low-entropy request contents via offline guessing; separate D0 client-intent-v2 privacy issue, not silently changed in this key-identity slice.
MED — storage growth: v1+v2 permanent tombstones, bounded GC, index bloat; require volume/cost estimates and explicit anti-replay retention policy.
MED — DB administrators or privileged old code can bypass scheme constraints; audit role privileges and SQL migration authority.
MED — constant-time comparisons on fixed-length digests, bounded key header size, no status enumeration, quota/rate limit, Cache-Control no-store for owner-scoped GET/POST responses.

## 10. RED-first test/acceptance matrix (NOT RUN in this design turn)

T01: frozen synthetic v1, identity, writer A/B vectors; domain separation/length framing.
T02: ASCII key malformed, duplicates headers, header UTF-8 edge/oversize; raw never logged.
T03: same key new kid A->B yields same identity, different writer MAC, exactly one v2 row.
T04: same key v1 historical -> first replay uses original Session/turn, no v2 row, no Agent/Tool.
T05: same key/different intent => 409 in both schemes; different key/same intent distinct turn.
T06: same raw different owner/endpoint => distinct scoped identities; no existence leak.
T07: no legacy row: concurrent two new v2 writers K_mac[A]/K_mac[B], UNIQUE resolves one winner; no duplicate request/asset/output.
T08: one old unpatched v1 writer attempts INSERT after cutover => SQL deny, no reexecution.
T09: v1/v2 ambiguous rows fail closed and alert without leaking digest.
T10: GET status and POST use identical finder, including v1 row, active 202, terminal 200/410, revoked grant and SSE replay.
T11: 7-day TTL and NULL legacy expiry; GC terminal-only, no physical purge or alias reset.
T12: K_identity unavailable/mismatch -> 503 fail closed; LEGACY unrelated traffic still works.
T13: K_mac key missing/unknown/duplicate or forged client kid -> fail closed, no fallback SHA for new records.
T14: rotation A->B->A and crash before/after commit; same canonical mapping without PK rewrite.
T15: secret backup/restore and K_identity replacement detection, no sensitive logs/traces.
T16: migration schema old rows nullable and 32h ancestry; migrations 32b..32h byte-identical.
T17: Postgres READ COMMITTED, insert ON CONFLICT with BOTH PK and identity UNIQUE; 2+ workers, lock ordering, replay CAS, deadlock/timeout/rollback.
T18: failed R12 recovery, policy revoke, Auth grant epoch and outbox recovery must never start a second Agent/Tool when key is retried.
T19: mixed instance readiness (active KID differs but same K_identity); missing K_identity worker denied; old v1 writer fenced.
T20: rollback after v2 row remains dual-read capable, old writer cannot write, key never yields two turns.
T21: provider SSE 200/FAILED/202/410, model/usage metadata contract separate HOLD.
T22: verify no raw tokens, key MACs, provider secrets, SQL params, request contents in logs/DLQ/metrics.
Run SQLite/source RED/GREEN first on an isolated branch; PostgreSQL E2E/multiworker is final separately approved wave, not part of this design task.

## 11. Approval choices required before implementation

D-V2-01: approve no-mixed v1/v2 writer policy with hard SQL cutoff and verified all-worker drain (RECOMMENDED), or instead request a costly dual-alias coexistence design.
D-V2-02: approve two independent secrets K_identity (stable long-lived fence) and rotating K_mac[kid] via Owner-selected secret provider. Acknowledge K_identity rotation requires separate migration.
D-V2-03: approve additive 32i columns, partial UNIQUE and historical NULL scheme representation, with no historical rewrite and PG downgrade HOLD.
D-V2-04: approve legacy v1 SHA read support for retained rows while disallowing new v1 writes after cutover; decide legacy indefinite/null-expiry key retention and privacy posture.
D-V2-05: decide whether client key minimum entropy and HMAC intent_digest privacy upgrades belong to this scope or a later independent slice.
D-V2-06: require independent acceptance for full provider response parity, SQL grants/outbox/R12 and actual PG 2-worker tests before any ENFORCED/release.
Suggested implementation sequence after explicit approval: V2-RED-01 crypto+golden vectors -> V2-SCHEMA-02 OFF migration source -> V2-DUALREAD-03 one resolver shared POST/status/SQL -> V2-CLAIM-04 uniqueness and SQL fence -> V2-ROTATE-05 staging/readiness/rollback -> V2-E2E-06 (separately authorized).

## 12. Evidence, integrity and exit

Evidence in this task: inspected live source/config/migrations/checkpoints and documented exact source path+line ranges above. Synthetic HMAC vectors computed using Python stdlib with known public test keys, no production secret read. No source code/migrations/tests changed, no SQL, no PostgreSQL E2E, no Main Host change, no ENFORCED activation, no stage/commit/merge/push.
Existing A1-A4 tests: inherited 67 PASS/65 PASS from the preceding checkpoint. This design has NOT executed HMAC regression, migration or live HTTP/PG tests.
Exit: PROPOSED_DESIGN_COMPLETE / OWNER_APPROVAL_REQUIRED / HMAC_SOURCE_NOT_IMPLEMENTED / PG_E2E_NOT_RUN / RELEASE_HOLD.
