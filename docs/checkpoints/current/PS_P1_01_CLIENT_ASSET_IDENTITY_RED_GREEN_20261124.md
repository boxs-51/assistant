# P1-01 Client Asset identity guard — RED/GREEN
Date 2026-11-24 Asia/Ho_Chi_Minh. Owner authorized sequential P1 implementation.
Baseline PS_P1_FUNCTIONAL_AUDIT_CLIENT_ASSET_RED_20261124.md. HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3. Status SCOPED_GREEN / NO_RELEASE.
Implementation: GatewayLLMClient asset_request_snapshot pins request headers; bounded stream content with length/actual bytes checks and close on error. UIBridge gates read/upload admission on ready, auth transition, generation; captures scope before worker launch; checks metadata identity/READY/size/range, actual size and current identity before return. No raw upload error/path logging. No automatic POST retry. Online and offline file preparation carry request IDs and auth generation, stale callback/Promise/failed-submit restoration guarded. WebView canonical resolver verifies generation and revokes tracked object URLs on identity reset. Existing offline encoder route retained. Login/logout transitions do not hold state lock across network.
Tests: baseline 4 FAIL/1 PASS; first combined 31 PASS, extended 42 PASS; broad 74 PASS/2 FAIL because two tests construct UIBridge via __new__ without lock/flag. Initialized those fixture fields only, retained assertions. Broad rerun 76 PASS; final 78 PASS in 3.16s exit 0, including real synthetic loopback HTTP range pinned-header test and bounded streaming error response test. Existing CAS-F6 Node harness verifies same-path reselect stale callbacks and identity reset. No actual Owner data, external Provider or physical WebView. No full server AssetService+Client TCP integration in this slice; earlier P005 real synthetic AssetService restore remains prior evidence.
Remaining limitations: offline encoder still buffers legacy local files, out of online preview scope; token refresh can conservatively invalidate a same-owner operation; no durable upload idempotency, automatic orphan deletion, or guarantee against an already-started upload completing on old server identity. No broad logout/session security claim.
No schema, Server source, actual data, stage/commit/merge/deploy or ENFORCED activation.
Next P1-02: Skill local/remote consistency, explicit reversible vs tombstone semantics and SQLite authority.

## Source/test hashes
- cl/src/core/gateway_client.py: e815347bff28c43d1ca4e56e6600970e249a05813548700c8eacfd701b8ef5eb
- cl/src/ui/bridge.py: deaef52c57f0de1dc73609c8e77d28c11ac4cea8b06d7be22bdb25b563a4448c
- cl/src/ui/encoder.py: cad84e5ac92e4167f9b66fa66084a277f5364769fd42e5b97011344dd563678d
- cl/src/ui/web/js/app.js: f99c748e31e740f7e1795a10755663c3420984a16991e3f2178b43d1c55cc85f
- cl/src/ui/web/js/components/inputFrame.js: 355bd67fc1f004ca6e3872546dc253a3b59ba4d80c9af1beefe7945bcb298fc6
- cl/src/ui/web/js/components/inputFrame/fileManager.js: c261aa4bde9d85e1bf962579fe67070d9755fe85818b7901cae921f475dfc7d1
- cl/tests/test_ps_p1_asset_identity_red.py: 745b61011a555f3303e88364aa6341846f0018e21c269afb3bce2c5f5c1fa8ca
- cl/tests/test_cas_f6_client_asset_flow.py: 88dbcef63f1aeb58abf4d656c9591d5c3c13c5900818c90f0b309314729d04f8
- cl/tests/test_ps_client_owner_logout.py: 5c9edc083b0b3972009b883cb5ed2693b179867b91bf8ab1b88e1f44ee7bd9e3
- cl/tests/test_ps_client_owner_auth_start.py: 0d9d6c60975143c2a49bfe7e16f95785577551cfbee4fb3a67dd4a84d6d6405c
