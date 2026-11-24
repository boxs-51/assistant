# Personal Server P0 — Session Summary + Context Compact RED/GREEN (2026-11-22)

Repo: E:\assistant | branch feature/mod01-s2-server-default-red-first | HEAD dc123e92.
Scope: personal-server-first. ENFORCED OFF; no schema/migration, stage/commit/merge/push/deploy.

## Functional scope
Session Summary reuses ContextEngine + Session SQL metadata_json. Authenticated Owner on-demand POST /v1/sessions/{id}/summary and GET /v1/sessions/{id}/summary. Source SHA256 digest + Message sequence watermark, idempotent on unchanged source; incremental new-turn update, reject changes during inference. GET rechecks digest and reports STALE if history differs. Source Message bytes remain canonical; no transcript rewrite. Existing event subscriber invokes ContextEngine on session.summary.needed.

Context Compact: pure copy of model-visible request, uses selected Provider's ModelInfo.limits and reserves output tokens. Drops oldest complete conversation turns, preserves system/developer, latest user, tool calls/results and schemas. Both DIRECT Chat and Provider streaming paths covered. Personal profile enables; legacy opt-out. Unknown model limits fail closed 503; prompt beyond mandatory input returns 413.

## Evidence (current source, isolated QA)
RED: 4 Session Summary behavioral failures; Context Compact stub 4 failed/1 passed; stale GET returned outdated summary; oversized real HTTP Chat returned 500.
GREEN: dedicated Summary owner/idempotency/stale/incremental 4 PASS; event hook 1 PASS; SQLite restart 1 PASS; Context Compact 5 PASS; provider model selection 3 PASS. Owner HTTP TestClient + real QA SQLite: login/auth 401/200, summary POST/GET/restart, historical Message persistence, corrected stale summary, DIRECT long Chat + SSE compact, compact size reduced, oversized HTTP 413 with no user-payload echo.
Final 12-suite scoped run: 61 PASS, 1 deselected, 2 nonblocking Starlette/Argon2 deprecation warnings, process exit code 0. Deselect only se/tests/transport/test_p0_02_sse_disconnect_barriers.py::test_sr_r12_client_sse_frame_exposes_authoritative_server_turn. This is explicitly G1 RED-only, 1 known failure (SSE frame lacks canonical turn_id); NOT changed, NOT GREEN. See prior unfiltered run 60 PASS / 1 FAIL and exact targeted RED message.

## Limits and next closure
Summary is on-demand or internal event only; no automatic threshold emitter, and stored verified summary is not yet injected into compacted prompts. Compaction is bounded turn pruning, not automatic summary synthesis. Uses conservative UTF-8 byte estimate (not native provider tokenization). External Internet Provider, physical WebView, concurrent summary CAS, inference quota accounting and crash/restart of in-flight summary NOT VERIFIED. User-wide/Agent-private auto-Memory promotion not activated. Whole-repo merge into main remains separate HOLD.

## Pinned source SHA256

- se/src/context/compaction.py: 6c17dbbc11abc38420dc93342238ace6ce1f89532af5fb4c270fefd10e355c25
- se/src/context/manager.py: 872282d86ea4799f10d3c00b11ceca7cc96a45ae95ef36af9441f80d00bc73ae
- se/src/infrastructure/event_bus/subscribers.py: e11328590cc1df8e73d1ea59f054eedc5f6433d0b5175956ef78f46929e6b034
- se/src/infrastructure/config/schemas.py: e057c6851338eb8054106e6ec43005b93212624bb2a1ea016d0ce8b94dfcaebf
- se/src/personal_server.py: 38025f2ef74b5ffe3d24b494e865fa7c256b54a4aea90a491b3dccbf8e1b0f67
- se/src/provider/handlers/chat_handler.py: b86860feb77e308912a87181eb0a430569322db7cfefd51f1601bc40e7c19435
- se/src/runtimes/provider/runtime.py: 00f52bc6c8ed13c10b7e1ed401ec954f0331813850677010e3b2151e22929cd1
- se/src/runtimes/workflow/runtime.py: 874f7251b4c6b173ecf2e63f8b65fb6388b41543e8ffe855d4ecaab7fe926507
- se/src/transport/gateway/api/v1/session_router.py: 33d121a494efb0350b213303e9d94dc35eb95184c4943afefa0e4bd6fb53f417
