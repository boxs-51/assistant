# MAIN merge readiness and Storage/CAS/CTX next lane — 2026-11-22

Repo E:\assistant; feature/mod01-s2-server-default-red-first @ dc123e92. Local main @ 6a542f45, ancestor with 43 committed changes ahead. User requested all-work merge into main, then Storage/CAS/compact/session summary/user Memory.

MERGE STATUS: BLOCKED / NOT PERFORMED. Worktree contains 43 modified tracked + 128 untracked paths, none staged, including 7 uncommitted migrations and unverified P0/P1/RED-only changes. Fast-forwarding committed HEAD alone would omit those 171 paths. Full independent candidate review, scope partition and exact-candidate tests needed. No add/commit/merge/reset/push/deploy done. ENFORCED OFF.

Source ownership: Session/Message UoW and SQL models, AssetService + AssetRepository/ObjectStorage CAS, ContextEngine/ContextRuntime, ContextBuilderAdapter token_estimate, ModelInfo ContextLimits, MemoryRecord/MemoryRepository. No new service needed.

Gaps: no confirmed per-model prompt window compaction; ContextRuntime assembles complete session Messages. ContextEngine.summarize_session exists, hardcodes gpt-4o-mini and first 100 Messages; only event subscriber logger/comment, no active summary call. Owner scope/provenance and safe replay needed. CTX-F5 user memory scope policies restrict auto-promotion; AGENT_PRIVATE remains separately gated.

Next sequence: (1) frozen merge manifest, HOLD classification, independent review and integration tests; (2) SQL plus CAS asset backup/restore, integrity/recovery; (3) asset ingest/read/fingerprint/ownership; (4) context limits with reserved output and token estimate RED-first, compaction in model-visible snapshot only; (5) per-session incremental versioned summary preserving SQL transcript and source watermark; (6) consent-based user-wide memory/profile facts with correction/delete/revocation; (7) Owner-local restart E2E. Scope: personal server only; no HMAC-v2 or distributed expansion.

Baseline six CAS/CTX/Memory/AgentContextBuilder suites: 57 PASS, exit 0. Worktree and local main remain unchanged except this checkpoint file.

## 2026-11-22 Owner reaffirmed merge-all; independent gate result

User explicitly requested to merge everything into local main before moving to Storage/CAS/CTX. This authorizes an integration attempt but does not supply missing test/release proof for the uncommitted candidate.

Source verification still shows branch HEAD dc123e92, main 6a542f45, 43 committed changes ahead, 43 tracked edits and 128 untracked entries before this continuation. No staged paths. Seven SQL migration files and other security/runtime changes remain uncommitted.

Fresh actual contract suite:
- venv/S2 HMAC-v2 synthetic fake-KMS RED-only tests: **18 FAILED / 15 PASSED, exit code 1**. These assertions intentionally verify incomplete v2 implementation and must not be weakened or reclassified GREEN. Owner approved v2 design policies only, while HMAC-v2 source/KMS/migration and activation remain on HOLD.
- Therefore integration of every path into a supposedly GREEN main has no passing canonical candidate. **NO MERGE, NO COMMIT, NO MAIN POINTER UPDATE, NO PUSH/DEPLOY**. The user request is recorded, not silently ignored; reattempt only after candidate classification and appropriate gate proof.

## New focused CTX / Session Summary RED-first

Source trace: se/src/infrastructure/event_bus/subscribers.py::handle_session_summary_needed receives context_engine but currently only logs. se/src/context/manager.py::ContextEngine.summarize_session exists, but needs model_router and http_client; it is not invoked. New test-only se/tests/transport/test_ps_context_session_summary_red.py (SHA256 19faa3709daf8830c5ee43b487d9211532d00c84180665710e43b0be42cc935b) uses synthetic context engine and fake event to assert event actually invokes summary. **1 FAILED, exit 1** as expected; test reports [] instead of expected one call. No production source changed; does NOT imply security model for summary has been designed.

Next safe work:
1. Freeze owner-scoped Session summary trigger, source-watermark, committed turn and idempotency contract; use existing ContextEngine/SQLite, no raw transcript overwrite.
2. Prove model-specific input budget through ModelInfo.limits, output reserve, tool schema and ContextBuilderAdapter.token_estimate; treat missing/unsafe limits as explicit error, compact only model-visible snapshot, never canonical SQL rows.
3. CAS backup/recovery for object-local asset bytes plus SQL refs and checksums; verify cross-restart owner access and referential consistency.
4. User profile/Memory: distinguish user-authored facts from inferred summaries; source references, revocation, correction, deletion and consent. Respect USER_WIDE classification and AGENT_PRIVATE HOLD.
5. Release proper summaries only after complete fail/rollback tests, independent review and authorized main candidate merge. ENFORCED remains OFF.
