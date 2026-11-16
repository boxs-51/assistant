# SYS-08 — Assets, Files, Provider Bindings & Provenance

| Field | Value |
| --- | --- |
| ID | AOS2-SYS-08 / v0.1 / 2026-10-29 |
| Status | PROPOSED / NOT FROZEN; document design only |
| Owner | CAS/Files API and canonical asset lifecycle owners |
| Source HEAD | 858004fae17732f3b388383c28146c12b36ecdb9 |
| Upstream | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) / [Cross-System Gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) |

## 1. AS-IS

assets_router.py exposes owner-scoped /v1/assets upload, metadata, list and content streaming including Range handling. AssetRepository in se/src/infrastructure/storage/repositories/assets.py stores blobs, FileAsset references, provider binding revision and tool-media projection records. files_router.py exposes a separate /v1/files provider/file-operation proxy. ProviderAssetProjection (se/src/provider/asset_projection.py) maps provider media into the canonical CAS boundary when permitted.

A remote provider file ID, local file path, CAS asset_id and Context source ID are **four distinct identifiers**. The [CAS Agent grant roadmap](../../central_asset/CAS_AGENT_ASSET_GRANTS_ROADMAP.md) is explicitly RESERVED/NOT OPEN.

## 2. Data ownership

| State | Owner | Invariant |
| --- | --- | --- |
| File bytes / blob digest | CAS Blob lifecycle | Integrity and READY status validated |
| FileAsset owner_user_id and asset_id | CAS | Never infer ownership from agent_id or provider handle |
| Transcript/Context attachment reference | Session/CTX + CAS | Retain source ID/provenance and owner binding |
| Provider file handle/binding | CAS provider binding | Revision/expiration, never indefinite global authority |
| Future Agent-instance asset grants | CAS/AIC, RESERVED | No grant implied by current server Agent default |
| Local file selection | Client UI | Untrusted path until server checks bytes/owner/limits |

## 3. Proposed AOS-2 flow

Client chooses file → authenticated Gateway upload → CAS validates owner, content type/size and integrity → CAS stores canonical asset ID and state → Session/CTX stores **references**, not arbitrary physical paths → Provider receives owner-authorized projection/binding only when supported. Agent may request a reference but **cannot read arbitrary user disk paths** or silently copy user files.

Tool-generated media requires trusted producer provenance and canonicalization by released CAS stages; historical activation evidence cannot be treated as universal production readiness. The proposed metadata shape includes asset ID, owner user, digest, version, MIME/type, source provenance, state and allowed purpose; actual schemas belong to CAS.

## 4. Failure / rollback

- Unknown/not READY/deleted/foreign asset: deny metadata and bytes; no content/range disclosure or model projection.
- Interrupted upload or checksum mismatch: incomplete content remains non-READY and cannot be used as Context evidence.
- Duplicate or conflicting CAS/provider binding: use repository revision/idempotency, preserve one owner identity.
- Provider upload succeeds but canonical binding fails: controlled reconciliation; never fabricate an active binding.
- Tool-media producer not enrolled: no implicit durable CAS promotion.
- Rollback through route and projection adapters; do not delete blob/history shared by active Session or AE checkpoints.

## 5. Verification matrix

| ID | Acceptance |
| --- | --- |
| AS-01 | Owner upload/list/metadata/content range and READY access |
| AS-02 | Cross-owner metadata and byte requests denied with zero output leakage |
| AS-03 | Interrupted stream, bad digest, duplicate/retry and concurrent upload safe |
| AS-04 | Provider binding revision conflict/expiry and exact owner check |
| AS-05 | Context and Session references resolve canonical asset and provenance |
| AS-06 | Generated media untrusted/unenrolled producer never auto-promoted |
| AS-07 | Provider /v1/files IDs never confused with CAS asset_id |
| AS-08 | Agent grant APIs remain absent unless independently released |

Isolated temporary blob store and DB, no live user files or physical deletion. New chunk/resume binary API would require a separate CAS/Files owner design, not activated here.

## 6. Gates and dependencies

Requires CAS owner approval, authenticated Session+CTX source checks, Provider bindings and Client attachment E2E. Future per-Agent grants depend on independently released stable AgentInstance identity (AIC), so remain RESERVED. Source anchors: se/src/transport/gateway/api/v1/assets_router.py and files_router.py; se/src/infrastructure/storage/repositories/assets.py; se/src/provider/asset_projection.py. No new blob engine or migrations are authorized.
