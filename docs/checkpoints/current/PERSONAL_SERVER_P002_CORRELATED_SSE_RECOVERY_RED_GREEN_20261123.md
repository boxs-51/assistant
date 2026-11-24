# P0-02 personal SSE correlated recovery — RED/Green checkpoint
Date: 2026-11-23, timezone Asia/Ho_Chi_Minh.
Version P0-02-PS-TURN-CORRELATION-01.
Repo E:\assistant, branch feature/mod01-s2-server-default-red-first, HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Authority: continue previously approved personal-server-first minimal production/test fixes P0-01..04; no migration, no SQL schema/data changes, no real secrets, no Internet LLM, no stage/commit/merge/deploy.
ENFORCED OFF. Whole release HOLD. Individual P0-02 personal SSE recovery is SCOPED GREEN, NOT exactly-once or full Client crash recovery.

## Context and root cause
Previous P0-01..04 checkpoint: PERSONAL_SERVER_P001_P004_FUNCTIONAL_FIX_RED_GREEN_20261123.md.
Original G1 P0_02_SSE_RECOVERY_G1_RED_ONLY_20261120.md, G2 P0_02_SSE_RECOVERY_G2_LIVE_FAULT_INJECTION_20261120.md, prior PS-F02 personal Client tests.
Actual Client entrypoint cl/src/main.py instantiates PersonalChatBridge and PersonalChatJSFacade, NOT standalone UIBridge. Original generic legacy UIBridge still accepts unsafe double submission and lacks a readback method, while the active PersonalChatBridge already reserves an in-process same-conversation lock and authenticated GET-only readback.
Before this slice, active personal reconciler called GET /v1/sessions/{id} and returned a count only, never acknowledged SQL commit even when a server-supplied DIRECT SSE turn_id had been received. Server/Client optional turn_id on DIRECT SSE and Owner GET /v1/sessions/{id}/messages?after_sequence had been implemented and verified by prior checkpoint, but not consumed together by personal readback.

## Scope and solution
- Reuse PersonalChatBridge, owner-authenticated GatewayLLMClient.get_session_messages, existing in-memory _personal_attempts/_auth_generation and existing WebView conversationStore. Do not introduce a duplicate UI bridge or retry mechanism.
- During authenticated stream_content rendering only, capture server-supplied turn_id on the matching session_id, execution_id and Owner generation. Poison proof if two stream chunks disagree about turn_id. No client-text or session-name-based correlation.
- When a turn ID is known and conflict-free, GET a bounded max four pages x 500 messages from owner-protected history endpoint, using exclusive increasing after_sequence; validate ascending positive int sequence and optional row session_id. Require matching user then assistant message for the same exact server turn before calling RECOVERED_COMMITTED. Reject missing user/assistant, other turn, reordered or duplicated same-turn roles, invalid pages, foreign session identity and Owner-generation mismatch.
- For an uncorrelated stream, keep one conservative authenticated GET session readback; do NOT infer commit from message text/count or unlock a failed POST. For any page failure, return sanitized GET_READBACK_UNAVAILABLE and retain the locked attempt.
- Emit RECONCILING, then either RECOVERED_COMMITTED after proof or return to sticky INDETERMINATE. JS finite-state transitions enforce same execution id and Owner generation; late BUSY/TERMINAL cannot override unresolved turn. The visible readback button uses state-owned singleflight and only displays verified success if the bridge also emitted RECOVERED_COMMITTED; otherwise it leaves input disabled.
- Exactly one original POST is retained. No background polling, no automatic POST retransmission, no modification to Server/Provider/Agent/Tool SQL or UI security allowlist in this slice.

## RED-first and post-patch evidence
New cl/tests/test_ps_f02_turn_correlated_recovery_red.py: 4 FAILED/3 PASSED before patch; later 9 PASSED. Initial synthetic concurrency fixture erroneously replaced global threading.Thread and lacked join; corrected by reusing original NativeThread; no production issue.
New cl/tests/test_ps_f02_verified_commit_ui_red.py: 2 FAILED before JS state-machine fix (RECONCILING missing), then 5 PASSED. Positive/negative checks include single GET, matching SSE turn + SQL User then Assistant, Owner rotation, >500 sequence cursor, conflicting SSE IDs, malformed/foreign rows, fake readback success without an event and invalid ordering.
New active-personal and original comparison: 35 PASSED; augmented set 40 PASSED, both exit 0.
G1 legacy suite of 22 cases: previously 5 FAILED/17 PASSED; now 2 FAILED/20 PASSED (exit 1). Remaining two target standalone legacy UIBridge R07/R09, NOT actual cl/src/main.py -> PersonalChatBridge path. Do not label all legacy GREEN.
Wide scoped regression across 17 P0-01/02/03/04 Client and Server modules: bounded Host job 2fa682667bcd08cc63a30f9fb8815653 EXITED, exit_code=0, output_complete=true, 129 PASSED in 26.89s.
No physical WebView click, real external Provider, or live TCP fault injection this continuation; synthetic tests plus prior independently scoped acceptance only.

## Current source/checksum inventory
cl/src/ui/personal_chat_bridge.py 4e0a413fba38f2347455f864cefb0c47824938825d54b610f98c5e0e6a441747
cl/src/ui/web/js/state/conversationStore.js 2dea58f2e6ed74ee4914a3b6824a50e22f3c80195678a6d44c6199c882d668f9
cl/src/ui/web/js/app.js 3012dac7221252270dc862dfde9b82d6a6a8621683f1bd6113e1484512be9693
cl/src/ui/web/js/ps_f02_reconcile.js c6181ffe8b9748ca680a299b9e8ce023891c0f0fecf99b58457206713cbdd5a7
cl/tests/test_ps_f02_turn_correlated_recovery_red.py 31958b8e55998f198ad52a968f4f42e71ece935cba31c7da5f2bf3a86de48516
cl/tests/test_ps_f02_verified_commit_ui_red.py d1c27677f437250477c635754421e5bf4a6da92f59c11bc78c12d7791bf47c04
Python files AST parsed; JS actual Node imports in tests. No SQL migration; no changes to Server/Provider/Agent/Tool this turn.

## HOLD / risk and release authority
- If SSE disconnects before any authoritative server turn_id is delivered, Client cannot prove what happened. Retain INDETERMINATE, block duplicate POST; never report success from matching message content or session_id alone.
- Local recovery status is process memory: cross-Client-restart durable request identity is NOT implemented. A fresh Client process cannot identify a lost request by its old local execution ID. No exactly-once claim.
- GET scanning is bounded at 4 pages x 500 rows. If >2,000 messages hide the turn, keep INDETERMINATE and refuse resend; missing/corrupted SQL never implies rollback.
- If a privileged or compromised bridge supplies a false SSE turn reference, authenticated SQL matching is an additional check but this is not a cryptographic client-request receipt. Real local network fault rerun is still necessary before deploy.
- Legacy UIBridge remains 2 RED. Main uses PersonalChatBridge; avoid creating duplicate legacy admission authority. Document residual risk for any consumers invoking standalone UIBridge instead of main personal entrypoint.
- P0-03 HTTP caller-created Agent definition still lacks durable post-restart hydration; P0-05 full SQL+CAS backup is RED. Physical Client WebView, real locally configured Provider and full disaster-recovery E2E not certified.
- No real Owner account, personal DB, secret, live provider calls or Host service restart touched. No client/server migration or architecture extension. ENFORCED OFF, no stage/commit/merge/deploy.

## Progress ledger
Source discovery/Owner entrypoint verified -> 4 backend RED + 2 JS RED -> minimal GET turn correlation -> UI execution FSM -> 35 targeted PASS -> 20/22 generic G1 PASS with 2 intentional legacy RED -> 129/129 combined P0 regression exit0 -> hash/status/checkpoint -> PERSONAL_SERVER_PARTIAL / release HOLD.
Next safe functional lane: design durable HTTP AgentDefinition USER-owned persistence/restart with explicit Owner schema approval, or isolated real localhost SSE disconnect fault acceptance for this new personal correlated recovery.
