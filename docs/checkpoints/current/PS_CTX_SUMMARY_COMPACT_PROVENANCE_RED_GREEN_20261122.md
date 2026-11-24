# Personal Server P0/P1 — CTX Summary→Compact provenance (2026-11-22)

Root: E:\assistant; branch feature/mod01-s2-server-default-red-first; HEAD dc123e92; main 6a542f45.
Scope authority: Owner requested integration with RED-first, provenance, immutable canonical history, dirty diff preserved. No stage/commit/merge/push/deploy. ENFORCED OFF. Version: PS-CTX-PROV-01.

## Architecture traced
Gateway owner JWT -> Workflow DIRECT -> DirectChatRuntime -> ProviderInferenceAdapter (trusted owner_user_id and server session_id) -> ChatExecutionHandler._prepare_model_context (selected provider ModelInfo.limits) -> existing ContextEngine + SessionRepository, existing metadata_json.summary_v1. No new database schema, event buses, architectural subsystem, provider model fallback, automatic Memory promotion, or automatic LLM summary generation.

## Implementation
- ContextEngine.get_verified_compaction_summary: read-only, checks exact SQL Session Owner, v1 summary text, through_sequence and SHA256 source_digest/covered_digest against the ordered canonical Message prefix. Appending later Messages remains allowed for prefix consumption; editing/deleting covered Messages yields no proof. Restricts prefix to complete plain-text user/assistant turns and max 5000 rows.
- VerifiedSessionSummary: immutable server-owned receipt containing Owner, Session, digest, watermark and exact ordered model text pairs. Source provenance is rechecked against the actual model-visible history prefix before injection. Client metadata cannot substitute for trusted Owner identity.
- compact_model_context: old-turn pruning unchanged as fallback; when at >=85% of usable input budget, a genuine matched receipt may replace exactly covered old turns with a bounded assistant-role untrusted-data summary. System/developer, latest user and tool-dependent messages are preserved. Source digest and sequence travel in the summary message metadata; Owner and additional Session ID do not.
- ProviderRuntime binds the existing ContextEngine resolver once at startup for the personal compaction path. ChatExecutionHandler nonstream and streaming calls receive owner_user_id from the existing server-owned parameter; only trusted DIRECT scope can read summary. No SQL call when prompt comfortably fits or when no trusted Owner/session. SQL unavailable -> safe normal pruning; summary too large -> safe normal pruning; malformed prompt -> controlled ContextWindowExceeded.

## Evidence / RED-first → GREEN
RED: VerifiedSessionSummary import missing (test collection error); SQL provenance lookup missing (4 failed); Provider owner-bound summary bridge missing (3 failed); malformed model history raised AttributeError instead of bounded error (1 failed). Existing standalone Summary/Compact baseline had already passed at prior checkpoint.
GREEN: 18 targeted source/projection test PASSED; all new/follow-up test groups PASSED. Real SQLite persistence/restart test PASSED and now checks exact stored Owner, v1 source digest, prefix proof after append, fail-closed on edited source, canonical SQL integrity. Existing real Personal FastAPI HTTP test PASSED: JWT Owner login, summary POST/GET/restart, stale detection, DIRECT/SSE compaction and 413 error; additionally asserts ProviderRuntime binds the canonical ContextEngine resolver.
Final scoped pytest selection including bootstrap/Agent/Direct/Auth regressions: **72 passed, 2 nonblocking deprecation warnings (Starlette, Argon2), exit code 0**. RED-only SSE turn-id expectation from separate P0-02 scope was not in this test selection; remains HOLD as before.

## Boundaries and unresolved verification
A newly authored combined HTTP QA test (Session Summary → the same DIRECT Provider request → compacted summary) was blocked by the environment safety check. No alternative route or repeated attempt was used. Therefore no claim of fully independent end-to-end HTTP proof for the newly connected scenario. Verified unit/Provider integration and real SQL provenance readback are GREEN; combined HTTP end-to-end remains HOLD. No external provider model, physical Desktop WebView, strict SQL read-to-provider admission linearizability, or native token tokenizer certified. Summary generation remains on-demand/internal event; no automatic threshold-triggered model calls. No extra Session/Owner identifiers are placed in injected message metadata. Never merge until remaining gates.

## Readback SHA256 of changed slice
- se/src/context/compaction.py: f05569a937243a403a92d2fb14689114e800315e7a81020dad2ae635a67c47da
- se/src/context/manager.py: 23f9d19a7724e129e7f65a786e2b87f3b58b82827d2267422cd3c5b849e153c1
- se/src/provider/handlers/chat_handler.py: 768ddd19cb675419a4bff176b5e8be4a54edd5c0e709cf69f452a661134126d6
- se/src/runtimes/provider/runtime.py: 43a855f7bf696d05d466aeee0c5aaee692e38b86cde2e8433b4902adab0ae952
- se/tests/transport/test_ps_summary_compact_provenance_red.py: 8c035b9ed29d978563f6f9c9e3395776133edfcf8aba739a5199295adea848b6
- se/tests/transport/test_ps_verified_summary_source_red.py: 1fa193d28a3cf156a741f044a635377a1e4ecab818daa65353858bd4c358e5f8
- se/tests/transport/test_ps_provider_summary_bridge_red.py: 5b93da702e445313a0750c4c2cf8355dd8d9c88f32949241c7c77b143d1479b8
- se/tests/integration/test_ps_session_summary_sqlite.py: 4647248f9c286291d45190f90e501144dbc86ff91dd778272020d9ba53d7e2de
- se/tests/transport/test_ps_session_summary_http_e2e.py: 31e61a8d05e9168a094ad1dcea53f62d9bed26a1d38432edd3726d1fe99218a8
