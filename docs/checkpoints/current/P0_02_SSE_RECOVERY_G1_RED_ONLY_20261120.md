# P0-02-SSE-RECOVERY G1 RED-only — 2026-11-20

Artifact: ASSISTANT-P0-02-SSE-RECOVERY-G1-RED01, v1.0
Repo: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
Exact HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Parent: docs/checkpoints/current/P0_02_SSE_RECOVERY_RED_FIRST_DESIGN_20261119.md
Authority: Owner approved G1 test/fixture-only RED-first. Production source, existing dirty files, migration, ENFORCED, Main Host, commit, merge, push and deployment prohibited.
Task verdict: PASS_WITH_LIMITATIONS / G1_BEHAVIORAL_RED_CONFIRMED.
Product verdict: P0-02 RECOVERY HOLD; full LIVE G2 and ADR-02 NOT_RUN.

## 1. Goal and boundaries

Create and execute test/fixture oracles for SR-R01 through SR-R13, using existing RED01 comparator modules. The controlled network/SQLite fault windows SR-R14..R19 and host cleanup SR-R24 are G2 and NOT_RUN. ADR-SR-02 persistent request identity/schema cases SR-R20..R22 remain HOLD requiring separate Owner approval. Only test files, a synthetic fixture and this checkpoint may be added; no production or existing dirty file may be modified.

## 2. Source and working tree identity

Before G1 work, Git HEAD was dc123e92. Working tree contained 100 porcelain entries; frozen status SHA-256 d55581f6489a24f6c09703744de07482b0f9be514923792cf48ff6bce1b5e7d4.
Receipt: .test-runtime/p0_02_sse_recovery_g1_20261120/baseline.json
Receipt SHA-256 bff9056c8dc7bcbb96ba49705cf0347cbba338dc6d5e1c5ad017666d3f067c79
The original 100 paths were verified unchanged, with file-byte hash checks and exact path names; all pinned Client/Gateway/Session/Repository source hashes remained equal. No source/migration changes; ENFORCED OFF.

## 3. New artifacts

All six paths are NEW and test-only:
- cl/tests/fixtures/p0_02_sse_recovery_g1.json | SHA-256 d6d5392a5684f5cb2a8a15796e9f71cec77749f91472da1e8cc3a37871677a21
- cl/tests/test_p0_02_sse_recovery_transport.py | SHA-256 b8c3abe36d1926a2511cacdae5ebd65e2261cfdfd95251fd2fcffd87aa35a480
- cl/tests/test_p0_02_sse_recovery_ui.py | SHA-256 8e314e549609d74e10fb038e61e619435e1f506a22e2066efa1b7d44e1ad94f9
- cl/tests/test_p0_02_sse_recovery_conversation_store.py | SHA-256 22ce74afd5b4518416f0cd77434ff8fc5066088286f8cc6deb7d73f2a5a30400
- se/tests/transport/test_p0_02_sse_disconnect_barriers.py | SHA-256 9f4c41f9f0c8de34605f448cf938521c655b4e3d3a27bc8800cd928a6ed511b4
- se/tests/architecture/test_p0_02_sse_recovery_history_contract.py | SHA-256 95ada454a47c158ec71ee880b98186fb51a73d88e0571eebc74b0f7cf56ed68d

Reuse existing RED01 FakeResponse, transport helper, Node harness, UIBridge, real Gateway router, ManualStreamBus, SessionRouter and SessionRepository. No duplicate production module utilities introduced.

## 4. Behavioral RED evidence (FRESH)

Command (using Windows repo venv, python -B, pytest -q -p no:cacheprovider --tb=line):
  cl/tests/test_p0_02_sse_recovery_transport.py
  cl/tests/test_p0_02_sse_recovery_ui.py
  cl/tests/test_p0_02_sse_recovery_conversation_store.py
  se/tests/transport/test_p0_02_sse_disconnect_barriers.py
  se/tests/architecture/test_p0_02_sse_recovery_history_contract.py

Final result: 22 test instances, 8 behavioral FAIL (expected RED), 14 PASS, exit code 1. Collection errors=0; skips=0; xfail=0. The eight RED are assertion-level missing behaviors, not dependency or fixture errors.

RED findings:
- SR-R07: UIBridge accepts a second submit after an unresolved POST; Node store accepts a new BUSY execution that overwrites the unknown operation.
- SR-R09: UIBridge lacks an owner-scoped read-only recovery entrypoint; Node store lacks a GET-only singleflight reconciliation entrypoint.
- SR-R10: Node store cannot represent RECONCILING and RECOVERED_COMMITTED state transitions.
- SR-R11: SessionRepository history has no after_sequence cursor and returns the oldest limited 100 messages.
- SR-R12: both the parsed Client SSE DTO and actual Gateway SSE frame lack a verified server turn_id for correlating one lost DIRECT request.

PASS controls cover stream partial+EOF, ReadTimeout after first chunk, valid DONE, typed error, visible partial+INDETERMINATE UI, stale selection and auth generation, matching text remaining unknown, owner-scoped user-only history, two identical prompts having separate Server turn IDs, Gateway transport disconnect cleanup, ordering/limit SQL comparator.

Initial execution had 10 FAIL / 12 PASS because three newly written Gateway fixture tests checked ingress before advancing the async generator past the initial ping yield. A bounded scheduler barrier and safe waiter cancellation were added ONLY to the NEW test fixture, preserving all substantive assertions. Server rerun gave 1 intended RED / 2 PASS. Final full rerun gave 8 RED / 14 PASS.

Frozen test results:
- .test-runtime/p0_02_sse_recovery_g1_20261120/new_suite_red_final.txt | SHA-256 5817d25c861a3532336a40f065f00a51da777bdf5a643bb0a5553684b6e38dc1
- .test-runtime/p0_02_sse_recovery_g1_20261120/g1_junit.xml | SHA-256 6c3a724cfe81daa391daa19df0c27c3307efcfc85ba0ccbfadb7e698285832b8
- .test-runtime/p0_02_sse_recovery_g1_20261120/g1_case_summary.json | SHA-256 7259953bae6b9c4f3b8ac78e3df3f926a3822b7d4c1a3c5616123bde91ccdbb5
JUnit parsed post-run: exactly 22 tests, eight assertion failures, 14 passes, zero errors and skips.

## 5. Reused comparator regression (FRESH)

Exact selectors:
- cl/tests/test_p0_02_chat_gateway_contract.py
- cl/tests/test_p0_02_chat_ui_terminal.py
- cl/tests/test_p0_02_chat_conversation_store.py
- se/tests/transport/test_p0_02_direct_chat_terminal.py
- se/tests/architecture/test_p0_02_chat_history_contract.py
- se/tests/transport/test_chat_sse_lifecycle_regressions.py
- se/tests/architecture/test_p0_02_metrics_lifecycle.py
- se/tests/transport/test_p0_02_metrics_http_export.py

Run with venv python -B pytest -q -p no:cacheprovider --tb=line.
61/61 PASS, exit 0; one nonblocking AnyIO/Starlette deprecation warning.
Receipt: .test-runtime/p0_02_sse_recovery_g1_20261120/existing_comparator_green.txt
SHA-256 02ef31f565ff8bd6f7ec29ff2fd3b24ef0482b77fff285d39565807175504505.

## 6. Scenario matrix and proof tier

SR-R01 PASS partial EOF comparator (unit).
SR-R02 PASS ReadTimeout and one POST (unit).
SR-R03 PASS valid DONE comparator.
SR-R04 PASS typed failure frame.
SR-R05 PASS late conversation selection fence (Node).
SR-R06 PASS stale Owner generation fence (Node).
SR-R07 RED two client/UI duplicate-attempt oracles.
SR-R08 PASS matching text remains untrusted; no positive recovery proof.
SR-R09 RED two missing GET-only reconciliation API oracles; user-only history comparator PASS.
SR-R10 RED missing recovery state transitions; durable identity mapping ADR-02 HOLD.
SR-R11 RED missing after-sequence cursor; SQL query LIMIT 100 ASC comparator PASS.
SR-R12 RED client DTO and Gateway frame missing turn_id; two identical send IDs different comparator PASS.
SR-R13 PASS Gateway disconnect lifecycle and inherited C17 provider-complete-before-commit gate.
SR-R14..R19 NOT_RUN (G2 real SQLite/TCP fault injection).
SR-R20..R22 HOLD (ADR-02/P0-05 schema and approval).
SR-R23 61 scoped existing comparator PASS, full application/Legacy E2E NOT_RUN.
SR-R24 NOT_RUN (G2 Host safety cleanup).

Proof tier UNIT and fake EventBus, real Node execution. No real network, independent SQLite commit, process crash or owner-registered account in this G1 run.

Provisional interface names in RED tests (reconcile_indeterminate_turn, beginConversationReconciliation, after_sequence, RECOVERED_COMMITTED) are proposed contracts, not newly implemented APIs. Renaming during an approved future implementation must preserve the security acceptance oracles, not remove them to force GREEN.

## 7. Risks and invariant gates

P0: An unknown previous POST is not server-wide fenced; a second Bridge invocation may create another turn.
P0: Session ID and content are not proof of Client-operation identity; no GET-only status with a durable direct turn binding currently exists.
P1: Oldest-100 history readback cannot reliably prove absence in long sessions.
Required negatives: no automatic POST replay; no false success from EOF; no foreign Owner disclosure; no Agent ENFORCED status reuse; do not erase partial state or silently accept late callbacks.

## 8. Exit, authority and handoff

G1 execution: RED_BEHAVIOR_VERIFIED / COMPARATOR_GREEN / SOURCE_PRESERVED / TEST_ONLY.
Task-specific verdict: PASS_WITH_LIMITATIONS for authorized G1, NOT production GREEN.
Whole P0-02: HOLD.
No commits, pushes, merges, migration or ENFORCED change.
Review: self-checked, independent review NOT_PERFORMED.

Next authorized direction requires a new Owner instruction:
G2 test-only Windows localhost real SQLite and SSE fault barriers SR-R14..R19 and cleanup SR-R24. Production GET-only recovery (ADR-01) and durable DIRECT identity (ADR-02/P0-05) remain separate approval gates.

## 9. Integrity references / change log

v1.0 2026-11-20: added five new test modules plus synthetic fixture, executed 8 RED/14 PASS, reused 61 comparator PASS, captured deterministic JUnit and baseline; new fixture scheduling corrected without touching production. All original dirty artifacts protected.
