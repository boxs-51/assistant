# P0-02-SSE-RECOVERY G2 LIVE fault injection — 2026-11-20

Artifact: ASSISTANT-P0-02-SSE-RECOVERY-G2-LIVE-20261120 / v1.0
Project: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Parent checkpoints: P0_02_SSE_RECOVERY_RED_FIRST_DESIGN_20261119.md; P0_02_SSE_RECOVERY_G1_RED_ONLY_20261120.md; P0_02_CHAT_OS_PROCESS_RESTART_ACCEPTANCE_20261119.md.
Authority: Owner explicitly approved G2 LIVE QA fault injection with SQLite, restart and cleanup. Production, all dirty files, migrations, ENFORCED, Main Host, commit, merge, push and deploy unchanged.
Task verdict: PASS_WITH_LIMITATIONS — real before/after-commit socket fault windows, independent SQLite readback, OS-process restart and cleanup proven. Actual disk rollback, hard kill, full ADR-02 exactly-once and new Client reconciliation still HOLD.
Release verdict: P0-02 SSE-RECOVERY HOLD. No production fix was made.

## 1. Execution architecture

On Windows Computer Bridge Unified V2 Host, started seven direct registered bounded terminal_launch jobs; all terminated with Host state exited / exit code 0 and output_complete true. No Scheduled Task, host update, unrestricted child process, or external provider was used.

Reused prior verified QA worker (worker.py, SHA256 06048f7dd43b3e6437d20715a067deb743e3aabda6c61813add0abc8b3de8c7b) with a QA-only wrapper. Production se.src.main.create_app, real Uvicorn loopback 127.0.0.1, actual Gateway auth, EventBus, Workflow, SessionRuntime, SQLAlchemy UoW, and offline Mock Provider. One fresh isolated SQLite per scenario, synthetic guest Owner and temporary JWT secrets, Agent LEGACY, durable writer OFF, post-audit lifecycle OFF and ENFORCED OFF.

QA instrumentation, confined to ignored .test-runtime:
- SessionRuntime._persist_assistant_message wrapped in the QA process only: expose pre-write and post-real-write barrier markers.
- Independent sqlite3 file: read-only URI connection at the barrier, separate from SQLAlchemy UoW; only count User/Assistant and sequence/turn identity, never infer a commit from Provider completion.
- EventBus.publish wrapped only in QA process to observe chat.output.committed and chat.output.failed enqueue.
- ASGI send wrapper receives actual transport body, marks DONE send attempt, and can block immediately BEFORE passing DONE bytes to Uvicorn.
- The client either closes its actual owned SSE connection after the partial chunk or actively reads until the ASGI pre-DONE gate, then shuts down its own TCP socket before the gate is released. No POST retry.

QA harness, receipts, and case roots:
E:\assistant\.test-runtime\p0_02_sse_recovery_g2_20261120\
E:\assistant\.test-runtime\p0_02_sse_g2_pre_20261120\
E:\assistant\.test-runtime\p0_02_sse_g2_post_20261120\
E:\assistant\.test-runtime\p0_02_sse_g2_done_20261120\
E:\assistant\.test-runtime\p0_02_sse_g2_done2_20261120\
E:\assistant\.test-runtime\p0_02_sse_g2_done3_20261120\
E:\assistant\.test-runtime\p0_02_sse_g2_failure_20261120\

No original user data was used. Each case has one SQLite and isolated credentials; all temporary private_config.json and private_client_state.json files were deleted after readback.

## 2. Result matrix, actual LIVE observations

| ID | Fault-injection point | Observed physical boundary | Outcome |
|---|---|---|---|
| SR-R14 / pre | SSE first content CHUNK, then close client socket BEFORE SessionRuntime Assistant persist | Separate SQLite reader observed User=1, Assistant=0 at barrier; after release User=1, Assistant=1; one POST, no received DONE, one turn, GET history=2, integrity=ok | PASS |
| SR-R15 / post | Complete real SQLAlchemy Assistant persist, pause BEFORE chat.output.committed EventBus publication, then close SSE client | At barrier independent SQLite: User=1, Assistant=1; Client only CHUNK; after release event witnessed; history=2; one POST, no received DONE | PASS |
| Restart on SR-R15 DB | Stop first Windows process (PID 25948), start independent Windows OS process (PID 19808), use same synthetic Owner token and unchanged SQLite | Owner ID preserved, GET history exactly 2 messages, SQLite integrity=ok; both Host jobs exited code 0 | PASS |
| SR-R16 / done3 | After actual SQL commit and committed EventBus event, before ASGI passes DONE to TCP, active SSE reader receives CHUNK; gate reached and only owned socket is shut down before release | Gateway ASGI DONE-attempt marker, persisted marker and commit_event marker present; independent SQLite User=1, Assistant=1; client only CHUNK, no DONE; reader raised ChunkedEncodingError; authenticated GET readback=2; exactly 1 POST | PASS |
| SR-R17 | DONE already sent to network transport but not received by Client | No post-send packet-level cut was performed; pre-send ASGI gate cannot prove this distinct window | NOT_RUN |
| SR-R18 / failure | QA-only SQLAlchemyError injected before Assistant write, not a physical storage failure | SSE frames CHUNK, ERROR:DIRECT_OUTPUT_COMMIT_FAILED, DONE; User=1, Assistant=0; GET=1, integrity=ok | PASS as SYNTHETIC failure path, real disk rollback NOT_RUN |
| SR-R19 / foreign Owner | Scoped auth from earlier P0-02 LIVE and G1 source oracles | Not re-run with a second guest in this G2 harness | INHERITED / G2 NOT_RUN |
| SR-R24 / cleanup | Graceful Host shutdown and independent post-exit filesystem/process checks | Seven bounded jobs all exited 0; every QA port closed; no original QA process remains; six SQLite files integrity=ok; no -wal/-shm leftovers; private test secrets deleted | PASS |

Important distinction: Gateway reached the *ASGI send boundary* in SR-R16; the test gate was installed BEFORE forwarding terminal bytes to Uvicorn/TCP. SR-R17 remains NOT_RUN. The observation proves a real socket disconnect with actual SQL committed and the client not receiving DONE; it does NOT prove a kernel-level TCP packet containing DONE was delivered and dropped after send.

## 3. Rejected initial QA method and discriminating control

Attempt 1 (done) and Attempt 2 (done2) stopped consuming SSE immediately after the initial chunk and waited for the ASGI DONE marker. The Gateway SQL commit and chat.output.committed enqueue were observed, but DONE gate was not reached within the 25-second oracle. Both are recorded FAIL as QA method attempts; do NOT reinterpret as passed transport tests or prove a product regression without further evidence.

The second attempt added QA-only ASGI start and first-chunk markers, confirming the wrapper was attached. A control request with continuous reading received DATA and DONE, and the DONE-attempt marker was observed. The final third attempt (done3) used a continuously reading client in a separate thread and reached the precise pre-DONE hook; it then closed the owned TCP socket and passed the SR-R16 pre-transport acceptance, but not SR-R17. Source production remained identical throughout.

The failed QA probes are retained in case execute_evidence.json for review. They did not change the pass/fail assertions of G1 or any production code.

## 4. Evidence and immutability

Before test-only work:
- .test-runtime/p0_02_sse_recovery_g2_20261120/baseline.json
- 107 original Git status entries, frozen by name and SHA256 (all regular file bytes), HEAD dc123e92.
- Production hashes pinned independently for Client, SessionRuntime, Gateway, EventBus, message persistence and main app.

Final post-test audit:
- .test-runtime/p0_02_sse_recovery_g2_20261120/audit_receipt.json
- SHA256 38d2f20ecdbcb506dd644f97035eb587f9a68804404ea73d12550cc18caa2e49
- All original 107 entries unchanged; status hash identical, six SQLite files PRAGMA integrity_check ok; no WAL/SHM or open QA ports.
- .test-runtime/p0_02_sse_recovery_g2_20261120/job_receipts.json
- SHA256 b1e450b0b95cb1586fd98f555cb5d642d42f120e0bf0504c388eeff75c102de9
- All seven Host jobs exited 0 with provenance; all QA credentials deleted.
- .test-runtime/p0_02_sse_g2_done3_20261120/done3_evidence.json, plus marker files for the exact ASGI/SQLite/event barriers.
- .test-runtime/p0_02_sse_g2_post_20261120/restart_evidence.json.
- .test-runtime/p0_02_sse_g2_failure_20261120/execute_evidence.json.

Fresh scoped regression after the physical tests:
- G1 behavioral tests: 22 total, 8 unchanged expected RED, 14 PASS (exit 1). Log .test-runtime/p0_02_sse_recovery_g2_20261120/g1_red_regression.txt, SHA256 3922034eb17360747b8c44f40c88cc3c64bbf2dc71f79814204abf60254f8f6e.
- Inherited comparator selectors rerun: 61/61 PASS, exit 0, one Starlette/AnyIO deprecation warning. Log comparators_regression.txt, SHA256 e6dbdd0196bbd5c00f12e926d2ec71195072e3a60138cd4bc30954e291431fcb.

## 5. Findings and risk / handoff

FINDING-P0-02-01 (confirmed): after the Client stops receiving SSE, Assistant can be committed to SQLite despite no Client [DONE]. Blind POST retry risks a second turn, and is forbidden. G2 observed only one submitted POST per active fault scenario; this is NOT Server durable idempotency or exactly-once guarantee.
FINDING-P0-02-02 (G1 still RED): UIBridge and JS allow another BUSY execution after an INDETERMINATE attempt. No owner-scoped GET-only reconciler or authoritative request-to-turn binding. A GET of identical text alone cannot safely unlock the conversation.
FINDING-P0-02-03 (G1 still RED): history GET defaults to oldest 100 messages and lacks an after_sequence cursor. Absence in this page is not evidence of rollback.
FINDING-P0-02-04 (scope limitation): real disk failure/rollback, hard-kill exactly at commit boundary, multiple tabs/sessions racing, authorized registered Owner and DIRECT durable request identity not executed here. G2 did not run PostgreSQL.

Recommended smallest implementation sequence, requiring a distinct Owner implementation instruction:
1. FIX-01 in Client/Bridge: strict singleflight of an unresolved send, preserve INDETERMINATE and partial content, GET-only conservative reconciliation and Owner/execution-generation fence.
2. FIX-02 on DIRECT wire/readback: authoritative server turn correlation and bounded after-sequence history, with negative owner checks; preserve LEGACY/AGENT compatibility.
3. ADR-SR-02/P0-05 durable request identity/receipt/transaction before claiming cross-restart at-most-once admission, no Agent ENFORCED reuse.
4. RED-to-GREEN and live acceptance on original fault-injection harness, stronger crash/rollback, independent review, then separate merge/deploy gate.

## 6. Exit decisions and changelog

G2 task: PASS_WITH_LIMITATIONS (live precommit/postcommit/pre-DONE socket fault, SQLite readback, fresh OS restart, controlled cleanup and negative SQL exception injection completed; R17 packet-after-send NOT_RUN and false-green controls retained).
Overall P0-02-SSE-RECOVERY product: HOLD / NOT_RELEASE_READY due to eight G1 behavioral RED and unimplemented recovery/identity.
Production edits: NONE. Existing dirty/source modifications: NONE. ENFORCED: OFF. Commit/merge/push/deploy: NONE. Independent reviewer: NOT_PERFORMED.

Changelog v1.0 2026-11-20: seven bounded Host runs, four distinct faults plus QA controls, six isolated SQLite files, source SHA preservation, secret cleanup and fresh 8 RED / 14 PASS + 61 comparator PASS.
