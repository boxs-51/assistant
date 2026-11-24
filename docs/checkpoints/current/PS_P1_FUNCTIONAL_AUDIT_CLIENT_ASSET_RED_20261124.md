# P1 personal functional audit / Client Asset identity RED
Date: 2026-11-24 Asia/Ho_Chi_Minh. Repo E:\assistant.
Authority: routine source audit/test-only continuation, no new production patch approval.
Goal: PROJECT_PERSONAL_SERVER_FIRST_20261119.md; finish single Owner Client/Server functions before scaling.
Status: P0_SCOPED_GREEN / P1_PARTIAL / ASSET_IDENTITY_RED / ENFORCED_OFF / RELEASE_HOLD.

## Current source reconciliation
P0-03 and P0-05 latest scoped GREEN checkpoints remain valid; not a release certificate.
Context manager raw SHA matches PS_CTX_GEMINI_NATIVE_V2_SHAPE_FIX_RED_GREEN_20261123.md, not the older V1 checkpoint that still reported native shape RED. V1/V2 semantic support is limited; latest native mock shape tests had 144 combined PASS in prior checkpoint, not rerun here. No real Gemini egress. Gemini response converter lines 418 and 454 default unknown finish reason to stop and log response.text on malformed response; separate provider audit, no secrets accessed.
Memory domain/promotion primitives exist; no demonstrated normal personal chat promotion/retrieval E2E in this slice. Keep PARTIAL until runtime caller/authority traced and tested, do not activate dormant promotion implicitly.
Agent configuration: agent_router list/get/register and durable personal immutable registration exist. Client gatewayPanel save/run routes use existing bridge. No approved mutable definition/revoke lifecycle.
Skills: UIBridge.activate_skill loads local DynamicRegistry first, then POST /v1/capabilities/skills. Server register_skill_capability -> CapabilityRuntime.publish_caller_context_skill -> _require_publication_authority; without optional PostgreSQL publication authority fails 503 (source trace, not fresh HTTP E2E). Local mutation precedes remote success. deactivate_skill only unloads local; no server revoke call here. Agent registration only accepts server-managed trusted skills, caller context Skill must never become SYSTEM. Design separate SQLite-compatible personal skill workflow only after authority review; no bypass.
Client Asset: actual cl/src/main.py instantiates PersonalChatBridge/PersonalChatJSFacade; inherits UIBridge asset methods. _notify_identity_changed increments generation and resets sessions; app.js resets input. _upload_asset_worker emits progress/complete/error with path only; fileManager.js map keyed by path; stale callbacks can affect reselected path. read_asset_content makes metadata and content requests without checking readiness/generation; default max_bytes None skips size check; gateway_client.asset_content uses buffered response.content. Server ACL still required; synthetic tests do not prove actual cross-account exploit.

## Test-first evidence
New cl/tests/test_ps_p1_asset_identity_red.py reuses existing CAS-F6 fake gateway/runtime/engine, tests actual PersonalChatBridge. 4 FAIL / 1 PASS in 0.54s, exit 1. Failures: old upload completion emitted after identity change; old synthetic content returned after identity change; logged-out read reaches mock Gateway; default >32 MiB preview fetches body. Positive current-identity read passes.
Existing selected CAS-F6 controls and P0-02 recovery: 13 PASS in 0.54s, exit 0. No real files/Owner account, external calls, or physical GUI.

## Minimal proposed patch — approval required
1. Reuse auth_generation and _state_lock, capture at queue admission before worker spawn; fail closed if generation or authenticated readiness changes. Bind metadata/content requests and upload to captured token/identity without holding UI lock across network IO. A stale queued worker must not initiate an upload under a later Owner.
2. Emit generation and per-preparation request ID; JavaScript discards stale callbacks, including same-path remove/re-add and retry. Reset queue and revoke object URLs on identity transition. Read results must be guarded on both bridge and JS side of await.
3. Use default 32 MiB maximum and strict bounded range/size checks; stream bounded body with response close and reject actual payload over limit. Preserve canonical asset identity and LOCAL_OFFLINE compatibility. No automatic POST retry or asset deletion.
4. RED-first add pre-start identity switch, between metadata/body identity switch, post-return JS switch, oversized actual body, same-path stale callback and range/valid controls. Run CAS-F6 and P0-02 tests; then real synthetic loopback asset upload/read and logout race. No new server schema.
5. Next functional lane: reconcile Skills local activation vs server publication/revocation and personal SQLite storage authority. Memory runtime discovery separate; do not enable any dormant admission blindly.

## Source hashes
- cl/tests/test_ps_p1_asset_identity_red.py: f112ca93702643c12fd76782f163aef7ce57819f4c0b87dba1cd9b6e07ff5134
- cl/src/ui/bridge.py: a51d7acd41f23d4b18e1490f99dd48379a14839d784d332abc6e5326f8f5d009
- cl/src/ui/personal_chat_bridge.py: 4e0a413fba38f2347455f864cefb0c47824938825d54b610f98c5e0e6a441747
- cl/src/core/gateway_client.py: 04a7c7e1930e6e5a41a0610417682328c337e1e6594022d94c5d9b83d272b58a
- cl/src/ui/web/js/app.js: 3012dac7221252270dc862dfde9b82d6a6a8621683f1bd6113e1484512be9693
- cl/src/ui/web/js/components/inputFrame/fileManager.js: 520138a9330bb1c69bc936ac41a364a160403335a21cef56362044715513fc70
- se/src/context/manager.py: ef351d9f0ae1604617a54edd73172d2481b201e7ec95a68efa8f9584fd8d0150
- se/src/provider/gemini/converters/chats/response.py: 06cecd94b0fa9b20aa7a2b19f915c53b894badfe331cdc4f68b95d400bcdf28e

Progress: original objective -> current source reconciliation -> 4 behavioral RED/1 PASS -> 13 regression PASS -> minimal patch proposal. No production edits, migration, stage/commit/merge/deploy or ENFORCED activation.
