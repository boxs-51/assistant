# PS-F02 Personal Server Chat Safety — RED-first (2026-11-20)

Artifact: PS-F02-PERSONAL-CHAT-RED-GREEN v1.0.
Repo E:\assistant, branch feature/mod01-s2-server-default-red-first.
HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3, unchanged.
User authority: PS-F02 RED-first minimal, protect INDETERMINATE Client conversations from duplicate POST, preserve streamed partial output, GET-only bounded readback. Preserve existing dirty files and ENFORCED OFF. No migration, multiworker, advanced SSE fault recovery, Main Host update, merge, commit, push or deploy.
Scoped outcome: PASS_WITH_LIMITATIONS for the personal Desktop entrypoint only. Broader G1 raw legacy and durable request-identity tests remain RED/HOLD. Full personal-server goal remains PARTIAL.

## Frozen baseline and source boundaries

Before writing PS-F02 tests, freeze:
.test-runtime/ps_f02_20261120/baseline.json
Baseline 115 original dirty/untracked Git status paths with bytewise SHA-256 and separate source pins for all relevant Client/Server modules.
HEAD dc123e92.
All 115 original paths and all pre-existing regular-file byte hashes verified identical after implementation. No original dirty file was changed.
Explicit protected sources unchanged: cl/src/ui/bridge.py, cl/src/ui/web/js/state/conversationStore.js, cl/src/ui/web/js/app.js, cl/src/core/gateway_client.py, cl/src/core/client_runtime.py and the inherited SSE G1 test modules.
All work is independent of ENFORCED, Client authentication secrets, production persistence schemas and provider endpoints. Zero staged files.

New paths, SHA256:
- cl/src/ui/personal_chat_bridge.py: 1ccd5093ee472740e1e825436c1ef493611d282c1ab3619ee55ae88ef5dd2b43
- cl/src/ui/web/js/ps_f02_reconcile.js: 2b8d8ef7c97e89feac0cc5e41680b6035e890847159edaf3e9032c3059b0438a
- cl/tests/test_ps_f02_personal_chat_safety.py: 295bc8119eedcafdfe31c0bd9b62f912d56ab20c5b1006865ebc28fbf18f8314
- cl/tests/test_ps_f02_ui_reconciliation.py: 5e156977fa1a478ad157e1db67de30de4df4e37830cd4610863c138d76be1657
Clean files modified (not dirty on entry), SHA256:
- cl/src/main.py: 24660d94839a95f67fe59caa08680b4dfdbba9ba1365eee0b88050495f006f47
- cl/src/ui/web/index.html: 55418fce70bdf7d2cc77569eaa3e4efb227865547511e7d74705164b86dda6de

## Runtime design / owner boundary

The previously dirty UIBridge implementation is unchanged and reused via a new subclass PersonalChatBridge. cl/src/main.py now instantiates this subclass for the real desktop entrypoint. Existing UIBridgeJSFacade permission allowlist remains; the personal facade adds exactly one read-only operation reconcile_indeterminate_turn and reuses submit_prompt as the existing public path.

Before delegating to the existing UIBridge submit_prompt, PersonalChatBridge atomically reserves a conversation in its existing state RLock. A second attempt while QUEUED, BUSY or INDETERMINATE is denied BEFORE a worker or Gateway POST can be created. Different conversations remain available; normal terminal results allow future turns. The same conversation is also fenced while its readback request is pending. Per-conversation callback ownership is tracked with execution ID and authentication generation; stale/late events cannot release the unknown terminal, and old Owner readback cannot erase a new Owner reconciliation lock.

Existing stream_content and stream_end render paths are retained untouched. The personal facade raises a typed, sanitized runtime error on duplicate submission denial instead of returning bare success:false: the unchanged app.js/inputFrame.js already restore pending text and attachments only through their catch branch.

An optional new JS module is loaded after app.js using the previously clean HTML index. It exposes an explicit button "Đối soát lịch sử" only when the active conversation is INDETERMINATE. The module uses existing state getters and active/Owner generation fencing and refuses stale BUSY after an unknown terminal; it neither submits chat nor rewrites the console history. UI status is written as plain textContent. It is not a new privileged general-purpose endpoint.

GET-only reconciliation uses existing authenticated GatewayLLMClient.get_session Session API, with no direct POST or ClientRuntime.start side effects. On a structurally valid Owner-scoped GET, only message_count is exposed: success means history was READ, not that the unresolved POST committed. The unknown operation stays locked because no authoritative Client-operation/turn receipt exists. Identical prompt text, order or older 100 messages cannot unlock it. On errors, Owner change or foreign Session identity, it fails closed without exposing exception details. GET requests can be retried only by the pre-existing read-only GatewayClient transport rule; never automatic chat POST.

In-memory fence only: no durable persistence of Client operation identity; restart and a second desktop process remain OUT OF SCOPE and do not prove end-to-end exactly-once. Existing G1 raw legacy UIBridge and conversationStore tests are intentionally not rewritten.

## RED-first history and runtime evidence

Baseline before production changes:
- .test-runtime/ps_f02_20261120/red_baseline.txt SHA256 4bfe5bc15c7e4fdc5db227caa25774495fe0f39a7097d06bd9d971de9685db5e
- 13 FAIL (11 new missing opt-in component and wiring, 2 existing real legacy behavioral RED). No misleading claim that missing-module exception alone proves the underlying behavior.
- G1 pre-existing actual RED: duplicate UIBridge submission and duplicate BUSY state accepted by raw JS store.

Subsequent RED after first personal implementation:
- .test-runtime/ps_f02_20261120/red_race_followup.txt SHA256 68fc83c14d406abe50142db54e808787b1656d84bc301f8a340c5c803b1987f2
- 2 FAIL (late BUSY/TERMINAL event could overwrite uncertain state; old Owner GET could release new Owner's singleflight), 1 PASS normal terminal. Fixed new subclass only; corrected test instrumentation to observe delivered JS callbacks rather than attempted callbacks and extended one bounded synthetic wait gate.
- .test-runtime/ps_f02_20261120/red_draft_restore.txt SHA256 c7a5d6f07ce61e93790e85b03e08076910c4cf05ef5c9812c28b0411562e0c66
- 1 expected RED: facade returned success:false and WebView did not enter existing draft-restoration catch. Fixed facade only.

Final new PS-F02 tests:
- .test-runtime/ps_f02_20261120/ps_f02_target_final.txt SHA256 28a840ee18021ed6c124bb45dfd89ed2fe0ae69ae035c0aa057af3774a95e828
- Windows repo venv: 21/21 PASS, exit 0.
- Concurrent same-session 8-caller admission, late callback rejection, Owner generation changes, alternate conversation availability, GET singleflight, fail-closed foreign identity, no background POST, facade permission allowlist, draft restoration and actual Node ES-module synthetic DOM rendering all covered.

Scoped Client regression:
- .test-runtime/ps_f02_20261120/client_regression_final.txt SHA256 203c1b7fc8549899df6c8e4ec5ebc1bdd024e185195b38eb4002fda8f3d0d390
- 81/81 PASS, exit 0. Includes local UIBridge legacy success/busy and direct source guards, Node JS conversation state and existing transport/owner session comparator.

Server compatibility:
- .test-runtime/ps_f02_20261120/server_compat_green.txt SHA256 ed8993f34318ec3b7d66cda73a6127b75f13bc0b767328f92aee211d75d93fa0
- 35/35 PASS, exit 0, one nonblocking AnyIO/Starlette deprecation warning.

G1 deferred RED deliberately retained and RUN:
- .test-runtime/ps_f02_20261120/g1_remaining_red.txt SHA256 d24d4abae5e64fdae4ccf55e1c3f474d4f25353309dc5338129168e6ecc5ccac: seven expected RED / ten pass.
- .test-runtime/ps_f02_20261120/client_scoped_regression.txt SHA256 4e96d63593d257757571e517b4559168643a1a6f962e7b27de77de195c48fd64: one expected SR-R12 raw Client turn_id RED / 78 pass (before final Client rerun).
- Combined eight remaining G1 RED: raw legacy UIBridge duplicate and GET-only entrypoint, raw JS store duplicate state/reconciler/recovered state, Gateway/Client missing authoritative turn_id and SessionRepository missing after_sequence. Their production sources are protected dirty or outside the minimal PS-F02 owner-approved scope. No assertion edited/removed to manufacture GREEN.

Additional static gates: node --check for new readback JS exit 0, Python AST compile new bridge, scoped git diff --check exit 0; no direct requests.post(), requests.request(), or transport replay in new module.
Full Windows pywebview physical GUI/registered personal Owner was NOT_RUN. Existing prior G2 LIVE server/SQLite evidence is not repurposed as new Client physical proof.

## Risk and exit

PS-F02 end state at actual main Desktop entrypoint: positive bounded in-process safety, partial SSE preservation, conservative authenticated readback. Outcome PASS_WITH_LIMITATIONS.
Residual limitations: after Client restart memory is lost; multiple Desktop processes do not share a fence; exact request/turn correlation absent; cannot unlock the original conversation on a successful readback; user may create a new conversation voluntarily. Raw legacy UIBridge and bare JS store still fail their original G1 oracles and remain HOLD for separately approved source work.
Owner login/registration, live full Windows WebView, cross-restart at-most-once, post-SQL commit packet drop and durable idempotency are NOT_RUN/HOLD. ENFORCED remains OFF; no production deploy, merge, push, commit or Main Host change.
No independent reviewer; self-review only. No broader personal server release claim.
Next practical objective: proceed PS-F03 Agent/Tool happy-path or optionally obtain authority to merge the guarded Client implementation into currently dirty legacy surfaces after review; do not reopen advanced SSE recovery automatically.

Changelog v1.0 2026-11-20: added personal-only subclass, explicit GET-only control and tests, wired clean Client main/index, preserved protected source/dirty baselines, recorded RED-to-GREEN and remaining G1 RED.
