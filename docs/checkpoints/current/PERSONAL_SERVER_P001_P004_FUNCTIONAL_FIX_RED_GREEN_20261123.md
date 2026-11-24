# Personal Server P0-01..04 — RED/Green functional hardening
Date: 2026-11-23 (Asia/Ho_Chi_Minh). Version: P0-01-04-v1.
Repository E:\assistant, branch feature/mod01-s2-server-default-red-first, HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Status: SCOPED_GREEN_WITH_HOLDS / PERSONAL_SERVER_PARTIAL / ENFORCED_OFF / RELEASE_HOLD.
Authority: Owner requested source-first minimal fixes P0-01 to P0-04, no destructive migration/data access, no stage/commit/merge/deploy.
Prior checkpoints: PROJECT_PERSONAL_SERVER_FIRST_20261119.md, PS_STAB03_F01_EVENTING_RED_GREEN_20261122.md, PERSONAL_SERVER_P003_AGENT_RESTART_REAL_RED_MANIFEST_GREEN_20261121.md, PS_F04_PERSONAL_TOOL_HITL_SQL_TEST_FIRST_20261120.md, P0_02_SSE_RECOVERY_G1_RED_ONLY_20261120.md and PS_CLIENT_OWNER_TCP_REAL_E2E_20261122.md.

## P0-01 Owner-only startup config
RED: Personal launcher fixes absolute se/config/default.yaml but DotEnvLoader('.env') resolves against arbitrary shell CWD. New test test_ps_f01_personal_dotenv_root_red.py produced 1 FAIL/1 PASS before patch, no actual .env read.
Fix: ConfigLoader optional dotenv_path, default '.env' unchanged for legacy consumers; personal_server.load_personal_config passes root/'.env'. Original secret validation, loopback, ENFORCED OFF unchanged.
GREEN: 23 PASS for new test+existing personal startup/readiness suite. Real deployment not run.

## P0-02 DIRECT SSE canonical turn and bounded Owner readback
RED: G1 8 FAIL/14 PASS: DIRECT SSE frame omits canonical server turn_id; SessionRepository returns oldest 100 without after_sequence.
Fix: chat_router DIRECT _on_chunk injects server-owned turn_id; Server+Client GatewayStreamChunk optional turn_id, legacy missing remains accepted; synthetic G1 SSE fixture now explicitly holds server-t1. New exclusive after_sequence repo query, optional Owner-first GET /v1/sessions/{session_id}/messages and Client GET-only get_session_messages. Cursor validates non-negative integer; page size 1..500; default history remains unchanged. No POST retry or migration.
GREEN: 23 PASS scoped new SQLite + Client DTO/cursor + R11/R12 transport. G1 latest 17 PASS/5 FAIL: remaining legacy generic UIBridge and conversationStore R07/R09/R10 are still RED; personal PersonalChatBridge already provides conservative protection, NOT full exactly-once recovery.

## P0-03 HTTP Agent Owner privilege safety
RED 4 FAIL: HTTP caller Agent marked SYSTEM and had no Owner marker; foreign Owner could list/get/select/re-register same id.
Fix: source HTTP_CALLER, require_auth and caller_owner_user_id marker; user-owned implementation and owner_id; AuthorizationService applies Owner marker before scope shortcut; refuse collisions with trusted and foreign capability names. Existing SYSTEM manifests unchanged.
GREEN: 6 PASS new P0-03 Owner tests, including trusted-manifest collision and missing identity.
HOLD: Caller AgentDefinition is still in process memory and lost after restart. Requires separately scoped Owner-owned durable definition+SQL+hydration and rollback. Server manifest Agent already survives restart.

## P0-04 HITL fail-closed user decision
RED 7 FAIL/7 PASS: truthy non-string JSON and Python objects could approve Tool and consume pending dialog.
Fix: HitlManager.respond rejects all non-(bool,str) without resolving pending ID; original explicit booleans/strings still allowed. _coerce_choice no more bool(non-string) truthiness.
GREEN: 28 PASS HITL/UI; 37 PASS including actual localhost WebSocket Tool/HITL + SQLite E2E. Physical WebView human click not run.

## Source hash/change inventory
PRE -> POST:
- se/src/infrastructure/config/core.py: 4ad70485ed4e94ba382bfdb328ed1831332f95782512139beef00e0e0f7ebe83 -> a211087d694a25d9949ce6f9033228e84c54457f803afe427466e60f213d1575
- se/src/personal_server.py: 38025f2ef74b5ffe3d24b494e865fa7c256b54a4aea90a491b3dccbf8e1b0f67 -> df8f4f85e54a3dce19fd9612e67fa37bba7b2c7efae170ac41944fd5acdee97d
- se/src/application/policy/authorization.py: 28c8018df08f789c02deccdab0d52c384dfaf7efd87cf48b2eaa0d06a6f40f70 -> 614ca82396ef61d0e90d647a33a92187c1fa7c92ffbb9866c2b46e7dd6325eb9
- se/src/transport/gateway/api/v1/capability_router.py: 2224eba767e5e566e2eeef4b3d0c9d3a045663f6c4227db988f135d2da364663 -> 2c672dfd631f1cd8e93d0271e8b1e1f20f5df479ab950810a4b907ec567ea693
- cl/src/ui/hitl.py: 9117216426283e5adfda96692b56b661919351bdaab9639422b8f067ba437a8c -> 276c6990c1882236606c21978d39a30827ce165f35978bda81bce313e3a0d24e
- se/src/domain/schemas/response.py: f323cac7305b4e897590e2f72497f5799b31ce0b260f78e34ae4b0c5c1716e46 -> 3943ebe05a1a633a40266a1f56d91c0c1a7163d4b23ffbb9b90acfa32353493e
- cl/src/schemas/response.py: f0f5c7fa843a692392e99fa1a85f6d74f2c8e854ea3e272ce0727601f8ebbeed -> 741d9381cfca0bd692b9f2969c105df1d32f7cb651ae3b386974712c519d6f8c
- se/src/transport/gateway/api/v1/chat_router.py: df206c6d99a33fa5010a2be25d38081b00839b180edc4f0835205359d56c5fe6 -> f5cc20418111aa6b725243d953c2095c250f353d9aac3110897d0c66152672cd
- se/src/infrastructure/storage/repositories/chat_data/sessions.py: 36e4ad040431045b124f0c924562525de1b27a56c1fae719d70fb746ccc34205 -> c4284a0e9f6387c49f8f6112e58c92c7018ba75882348958f33f416fea02dde9
- se/src/transport/gateway/api/v1/session_router.py: 33d121a494efb0350b213303e9d94dc35eb95184c4943afefa0e4bd6fb53f417 -> fff53f6a259a7f4c4bdc645700d852bbe311a985978767b1e1e8f881d5222b07
- cl/src/core/gateway_client.py: 400a303bdab0d80b03bce8ab5d2878f26b238f8b35ab1ea5e5207edfd0985346 -> 04a7c7e1930e6e5a41a0610417682328c337e1e6594022d94c5d9b83d272b58a
- cl/tests/fixtures/p0_02_sse_recovery_g1.json: d6d5392a5684f5cb2a8a15796e9f71cec77749f91472da1e8cc3a37871677a21 -> 89667d776806fccc8971049167601bce74c558e90a1722da536deb0831dfe33d
New test-only paths:
- se/tests/architecture/test_ps_f01_personal_dotenv_root_red.py: 9042031fe2a2b9157650b3d29c2ec9047b6c2cf1b7f33913c5e29085345aafcb
- se/tests/transport/test_ps_p02_history_cursor_sqlite.py: 912a40292316bcc8baa51c9209a04dc4251f31f4dd5bd19ff56eb179e95061c2
- cl/tests/test_ps_p02_direct_turn_id_cursor.py: f8b38105aefba2c3792a869edd3437a2c5f23a79c7527cc5014c5cfaff2657fb
- se/tests/transport/test_ps_f03_caller_agent_owner_authority_red.py: c63658a1f60084821383878ca35747cca304733339ed64b8b6c7e06e3260d361
- cl/tests/test_ps_f04_hitl_decision_type_red.py: 84285d44ef897d0c0b70512f65e602af12d3e3f9e0379e60f47027fe371e8a8c

## Proof and constraints
Commands use E:\assistant\venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider, synthetic fixtures; no actual Gemini egress.
Known selected test evidence: new F01 23 PASS, new P0-02 23 PASS, P0-03 6 PASS, new HITL/old HITL 28 PASS; real WebSocket/SQL Tool HITL combined 37 PASS; earlier baseline P0-01/02/03+Client 152 PASS (preceded later P0-02/F01 patches).
Original SSE G1 full suite after repair: 5 FAIL/17 PASS (intentional remaining generic-client recovery RED), before 8 FAIL/14 PASS. No false LIVE RECOVERY green.
P0-03 dynamic caller Agent restart is still BROKEN; existing manifest-backed Agent uses operator-owned trusted loading, so never write caller data directly to trusted manifests.
P0-04 direct physical WebView human approval NOT_RUN; actual real WS and SQL simulated approval complete.

## Final post-patch validation and progress ledger
- Scoped post-patch Server/Client contract regression (11 files): 74 PASSED, 0 failed, exit 0, 32.91s; includes PS-F01, real isolated SQLite cursor, Owner authorization for Agent, R11/R12 SSE, Client DTO and HITL correlation.
- Scoped post-patch Client UI/Owner auth/bridge regression (7 files): 62 PASSED, 0 failed, exit 0, 10.53s.
- Earlier targeted P0-03 Owner isolation: 6 PASSED, exit 0; original baseline 4 FAILED before patch.
- Earlier targeted P0-04 HITL: new 7 FAILED + 7 PASSED before patch; after 28 PASSED; integrated real WebSocket / synthetic Tool/HITL + SQL E2E and Owner Agent tests: 37 PASSED in 47.06s, exit 0.
- Earlier complete selected P0-01/02/03 and Client smoke: 152 PASSED (one Starlette/AnyIO deprecation warning), exit 0 in 34.59s; performed before the later optional SSE cursor/F01 dotenv patches, thus NOT an exact final combined release pass.
- One broad post-patch combined 24-suite Host job b2abaaba4b77d5962d61e02e0c3ad95f TIMED OUT after 180s, state timed_out, exit 1, no final pytest summary; do NOT count this as a PASS or source failure. Reran separated 74+62 tests with true exit 0. Existing original G1 remains intentionally 5 FAILED / 17 PASSED.
- AST parse verified changed/new 17 Python modules and fixtures; git diff --check exit 0 with inherited CRLF warnings only; staged index empty; HEAD remains unchanged dc123e92e7c3c925448ff4fad0eac225ded855a3; existing dirty diff untouched outside narrowly scoped files.
- No authenticated external inference, real personal data read, production server restart, personal SQL writes, config secrets read, migration, ENFORCED activation, commit, merge, push or deploy.

## User-visible completion boundary
P0-01: fixed dotenv source drift; baseline server startup healthy (scoped).
P0-02: fixed DIRECT server turn correlation and post-sequence Owner history; personal safe chat baseline GREEN, generic advanced lost-SSE reconciliation remains RED.
P0-03: fixed caller Agent Owner isolation and SYSTEM namespace protection; dynamic HTTP registration after cold restart still BROKEN; manifest-backed Agent replacement exists and is supported in existing architecture. No fake SYSTEM elevation.
P0-04: fixed malformed HITL approvals; actual Tool/SQLite E2E scoped PASS; physical human-click desktop acceptance not run.
Whole personal server remains PARTIAL / release HOLD. P0-05 SQL+CAS backup is separately RED from prior work and excluded by current user scope.
Suggested next scoped slice: either Owner-owned durable HTTP AgentDefinition with isolated SQL and two-lifespan test after design review, or personal-only direct SSE reconciliation using existing PersonalChatBridge and authoritative turn receipt; never retrofit legacy UIBridge without confirming its active entrypoint and compatibility. Production merge/deploy require separate gate.

Progress 2026-11-23 v1: source audit -> direct RED -> scoped fixes -> targeted GREEN -> real WS/SQL regressions -> G1 five RED preserved -> post-patch focused regressions exit0 -> readback/status verification -> release HOLD.
