# CHECK_POINT_ACTION — assistant Project Work Ledger

Current track: Personal AI Server / PS-COMPLETE-V1 / AOS-2 UAR.
Updated: 2026-12-10 (+07).
Source custody: 300ce84f875976ffa8c1528858efe01e08159f06.
Branch: feature/mod01-s2-server-default-red-first.
Verified historical baseline: 1fda1e6f (189/189 full enumerated B3 regression PASS). Frozen regression source: 6d88ea44 (191/191 PASS). Prior source: 8a3f88b8 (post-commit result grant, 3 new + 6 baseline PASS). Frozen ba1c0f27: SQLite 194/194 PASS at checkpoint 24bc61da. Prior f0877d2c: SQLite 13/194 PASS. Prior 3da9674a: SQLite 23/194 PASS. Historical frozen source: 24128acf (lineage/ResumeClaim epoch and owned capacity recovery; SQLite 194/194 PASS, final receipt). Current frozen source: 0167ddc2 (grant organization continuity; PG 24/73 scoped PASS, full PG attempt timeout; transport 63/63, SQLite 191/194 PASS).
Status: DEVELOPMENT / SINGLE DEVELOPER; PS-00 complete; PS-01 R03 PARTIAL; PS-02 R02 PARTIAL (offline provider and dispatcher scoped PASS); PS-03 R06 PARTIAL (Client selection and signed HTTP scoped PASS); PS-04 R04 partial (shared convergence); UAR-00 DOC VERIFIED; ADR-004 DOC VERIFIED; UAR-01 PARTIAL / 01A scoped PASS / 01B1 scoped PASS / 01B2 scoped PASS / 01B3 PARTIAL; RELEASE HOLD; ENFORCED OFF constraint.

## Current action — read this first

### 2026-12-11 - MP-03 fresh Agent Memory and MP-04 resume fencing

Parent 3c316351 plus prior dirty MP-03. Commit 26a76937 integrates internal, explicitly injected AgentMemoryBinding/PersonalMemorySelection only; no composition-root or public DTO/workflow changes. Fresh root only, scoped proof before durable execution; no tools in model request even if snapshot offers tools; tool-call response rejected before transcript/checkpoint; Memory pre-attempt guard preserves lease guard; canonical checkpoint uses original messages and actual empty tool list. Memory timeout auto-extension disabled. Resume shared preparation and durable row binding reject with RESUME_MEMORY_SELECTION_UNSUPPORTED; F3-B rejects with RECOVERY_MEMORY_SELECTION_UNSUPPORTED. RED 3/4 resume selectors reached activation sentinel (F3-B control PASS), GREEN 13/13 fresh/admission/resume, 3/3 resume regression including persisted-row oracle, 3/3 lease/checkpoint, 8/8 DIRECT/admission. Five JUnit verified: .test-runtime/mp04-3c316351-resume-red.xml (3 failures), mp03-mp04-3c316351-green.xml, mp04-3c316351-resume-regression.xml, mp03-3c316351-lease-regression.xml, mp03-3c316351-direct-regression.xml (27 total PASS). Fresh tests use isolated SQL and fake inference/Memory authority, persisted-row oracle reuses synthetic R7 store. First commit attempt TIMEOUT; verified unchanged HEAD/index, bounded retry committed. MP-02 public admission remains partial; MP-03 internal scoped PASS; MP-04 denial only, full recovery lineage/claim/fork/retry not proven; MP-05 scoped checkpoint isolation only. Next real PersonalMemorySelection with isolated SQL, verify canonical turn binding and persisted refs across all recovery constructors before activation. AGENT Memory public gate CLOSED, B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - MP-01 shared projection and MP-02 admission control evidence

Parent f85c45a9. d2ca43db extracts DirectChatRuntime's existing Memory projection to runtimes/context/memory_projection.py, project_memory_reference; immutable revision refs, separate projected messages, existing PersonalMemorySelection and provider retry guard. RED 2/2 missing-module contract, GREEN 2/2, DIRECT selection regression 3/3 including revoke before provider fallback, signed HTTP corrected lifecycle 1/1 PASS. JUnit .test-runtime/mp01-f85c45a9-{red,green,direct,http}.xml. 0676d8f0 adds pre-persistence ingress test (5/5 PASS, .test-runtime/mp02-d2ca43db-admission.xml): unsupported AGENT, missing authority, stale/rejected proof and outage deny before Session write; DIRECT proof succeeds with refs only. This is MP-02 control evidence, not Agent parity activation. Trace: six AgentExecutionContext.create recovery/admission reconstruction sites in persistence.py (900,1551,4787,7370,7588,7727); Workflow :882 builds request input. Fresh runtime :3176 and checkpoint :3244 separate inference requests; recovery :2416 uses durable ownership guard. Provider adapter/handler already compose both pre-attempt guards; preserve existing grant/lease fences. Next MP-02 positive Agent admission with server-owned durable reference identity, MP-03 fresh inference-only projection and no-tool response denial, MP-04 reconstruction/retry/fork/recovery authority, MP-05 canonical checkpoint isolation. Keep AGENT selection deny until combined proof. B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - R06 composed Memory storage restore

Parent 5d79c990. Test-only 7f7d90cb adds test_ps_memory_composed_restore.py, reusing existing synthetic Owner/CAS and committed ToolResult fixtures. One new dataset across storage engine reopen, corrected SQL/CAS bundle restore and revoked bundle restore; original digest, current revision, stale/revoked selection denial, integrity/FK, ToolResult and exact asset bytes verified. First 48s attempt timeout/no JUnit; independent rerun 1/1 PASS 28.80s, exit 0, verified .test-runtime/r06-5d79c990-memory-restore-reproof.xml. Not the historical Owner/MCP bundle (absent in main workspace), not real Gateway PID restart. No behavioral RED or application changes. Agent parity trace: DTO/workflow intentionally deny AGENT; fresh runtime.py:3176 uses context guard, recovery :2416 uses recovery guard; transcript and :3244 checkpoint persistence must exclude injected reference text. Next RED-first shared inference-only reference projection and combined guards, preserve current deny gate until fresh/recovery authority, no-tool and persistence tests pass. B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - R06 storage dependencies

Parent 542c54c1. Isolated project-venv tests, no application changes: test_ps_memory_state_migration.py 1/1 PASS (4.57s), additive migration preserves original record and refuses downgrade with revoked state. test_ps_f05_sql_cas_bundle_red.py::test_p005_red_full_personal_bundle_restores_sql_and_canonical_asset 1/1 PASS (28.09s), restores canonical SQL and asset bytes. JUnit .test-runtime/r06-542c54c1-{memory-migration,bundle}.xml verified zero failures/errors/skips. Separate datasets: no claim of composed Memory restore on earlier Owner/MCP chain. Next composed Memory restore/restart with same synthetic dataset, then Agent/Tool parity. B4/PG01/release HOLD, ENFORCED OFF, no push or deploy.


### 2026-12-11 - R06 bounded Server and corrected HTTP lifecycle

Parent 5398ed58; E:/assistant clean development branch. Project venv isolated SQLite. Import probe 13.234s; lifecycle 1/1 PASS (22.82s), readback 1/1 PASS (31.79s, call 19.67s), signed HTTP original 1/1 PASS (31.38s, setup 22.84s). Prior grouped 45s timeout likely bounded execution cost, not proven deadlock; prior exact stop point unknown. Receipts .test-runtime/r06-5398ed58-{lifecycle,readback,signed-http}.xml. Test-only a2bbf640 adds corrected revision signed HTTP case using existing helper: correction revision 1, original digest retained, stale reference refused with no inference/history, current correction used once, canonical history excludes correction, revoke revision 2 and readback denied. New case 1/1 PASS (24.36s); original selector rerun 1/1 PASS (24.26s). Receipts .test-runtime/r06-5398ed58-{corrected-http,original-http-reproof}.xml. No behavioral RED or application source changes. Same real-process composed dataset restart/restore still NOT_RUN, as are Agent Memory parity and physical Desktop/provider UAT. Next Memory migration/restore, then R03/R04/R07. Keep B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - Main Issue/CI reconciliation and R06 resume

Main 2eff71ab; E:/assistant, development/personal-20261210. All 14 open Issue bodies reviewed; scope-level source/evidence mapping, not full Alpha acceptance. No Issue/PR mutations.

| Issues | Personal disposition and evidence/gap |
|---|---|
| #649 | PARTIAL: scoped SQL/CAS restore and Memory migration tests; full historical DB integrity matrix unverified. |
| #652, #663 | PARTIAL: client_invocation_ledger.py, HITL/ledger tests and composed MCP approval/deny/restart; complete cross-OS lifecycle proof missing. |
| #653, #664 | PARTIAL: UAR/Skill/identity contracts and scoped tests; Agent Memory parity and mixed-client matrix open. |
| #656 | PARTIAL DOC: README, index, Personal roadmap and this ledger; independent review not proven. |
| #650, #661 | HOLD: OTP/logout source/tests present; distributed Redis/PG17 proof deferred, auth guarantees preserved. |
| #651, #662 | SECURITY_HOLD: portable baseline is not physical Native proof; no activation. |
| #655, #665 | BLOCKED: exact-main CI failed before pytest; full regression and release evidence missing. |
| #654, #657 | DEFERRED: expansion and historical Alpha execution order; retain technical obligations. |

Totals 6 PARTIAL / 4 HOLD / 2 BLOCKED / 2 DEFERRED; 0 closed. CI run 48593781017: Linux setup Python FAIL, Windows 2 dependency install FAIL, all tests skipped. Raw logs unavailable. fb2d7b84 fixes conflicting asyncpg 0.31/0.32 pins; direct-pin scan RED -> GREEN {}, full install/CI unverified. R06 Client 2/2 PASS on fb2d7b84, JUnit .test-runtime/r06-main-2eff71ab-client.xml. Server lifecycle/readback timeout 45s, no JUnit, matching test processes 0. Alembic heads timeout 12s. No behavioral RED established. Next bounded R06 selectors then composed restore and R03/R04/R07. B4/PG01/release HOLD, ENFORCED OFF, no multi-channel or live DB/provider. No push in this slice.


Candidate `add4e68132906c81b7b74fc948711825766ee9d4` reuses the ordered committed Tool batch before the renewable Task resume ACK. Thirty R7/resume tests and seven Tool loopback tests passed. Missing Tool dispatch remains outside the current leased ResumeClaim path. ENFORCED OFF and release HOLD. [Resume evidence](docs/personal_server/IMPLEMENTATION.md#dùng-lại-kết-quả-tool-đã-commit-khi-agent-task-tiếp-tục)

Candidate `4f2a34e219729d31de90f81de667d150f17b9b67` rechecks Server authority before a new leased Remote Tool enters the Desktop driver after HITL. Thirty-eight Agent and risk tests, 45 transport tests and 469 Desktop tests passed. Three SQLite/loopback root Task scenarios covered approval, grant revocation and lease expiry during HITL. The current Personal profile passed signed MCP approval/denial, restart and six WebView2 restore checks. Pending Tool continuation and invocation-bound HITL V2 consent remain open. ENFORCED OFF and release HOLD. [Server authority evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-quyền-server-ở-bước-cuối-sau-hitl)

Candidate `379b33faa49c53ceb7c64244cc89e0f94b9c4d77` validates current Desktop registration after HITL and before the local callable. The same SHA passed 469/469 Desktop, 49/49 scoped Server, 4/4 Memory and six WebView2 restore checks from the Personal loopback MCP approval and denial run. The prior 45/48 Server run isolated three cancellation fixture failures, and `9f53c65c` passed all five lifecycle cases after fixing the test renewal handoff. [Desktop and cancellation evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-lại-đăng-ký-tool-trên-desktop-sau-hitl)

Candidate `d8ee710b2d16cbbe8578b2590cfad32743989751` binds the experimental Task's first Tool send to the current runner, grant, saved ToolCall and quota receipt. The preceding `2a0b0448` passed 15 SQLite accounting checks. On `d8ee710b`, MCP/HITL approval and denial, warning readback across restart, six WebView2 restore checks and 463 Desktop regressions passed. Tool continuation and Server authority at the Client driver boundary after HITL remain open. ENFORCED OFF and release HOLD. [Task Tool evidence](docs/personal_server/IMPLEMENTATION.md#quota-và-quyền-gửi-tool-của-task-có-lease)

Candidate `d5c1fd863f45749b228e751954c91868b2bb56ea` binds the experimental taskless Agent's initial Tool send to the live SQL lease and saved ToolCall. Fifty-seven scoped checks, two loopback TCP/WebSocket checks, Personal MCP/HITL and WebView2 restore passed. [Initial Tool dispatch evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-quyền-ngay-trước-lần-gửi-tool-mới)

Candidate `f24c86fd29d135d5d9ec668e9f2405afcb0e6d03` passed four signed Task API checks, five isolated PostgreSQL parity checks, and a two-process Personal loopback run that released an expired renewable root Task slot and returned `AGENT_EXECUTION_LEASE_EXPIRED` to the Owner. The preceding runtime candidate `64e37907` passed 29 SQLite recovery and release checks, including a resumed delegated fork and interruption before commit. The Task aggregate follows R8/R9 branch resolution. B4 novel Tool dispatch, remaining B5 parity and release remain open with ENFORCED OFF. [Task expiry evidence](docs/personal_server/IMPLEMENTATION.md#trả-suất-chạy-khi-lease-gia-hạn-của-agent-task-hết-hạn)

The selected R01–R06 matrix passed 71 tests on `f08c5c73`, with two skips where Windows denied symlink creation. The difference from `f24c86fd` is the Task readback fixture. Full Server acceptance remains open. [JUnit](.test-runtime/goal-personal-source-20261209-validation/.test-runtime/candidate-f08c5c73-personal-r01-r06-regression-20261209.xml)

Frozen runtime candidate `47ade18710a2826c9c8955751a0274af3ba49d2f` terminalizes an expired renewable taskless chat once and retains its authority receipt. A two-process Personal loopback run verified SQLite recovery and both listener shutdowns. Lease and recovery regressions passed 52/52, Desktop passed 463/463, and the composed MCP/HITL, SQL/CAS and WebView2 readback passed on the same SHA using a synthetic dataset. The preceding test-only commit `08063864` passed 9 workflow and diagnostic regressions. [Recovery, Desktop and composed evidence](docs/personal_server/IMPLEMENTATION.md#kết-thúc-chat-không-gắn-task-khi-lease-hết-hạn)

Test-only candidates `b4837f64` and `ce75f09a` passed 13 checkpoint and recovery checks and three source-contract checks respectively. `b4837f64` also passed 13 WebView2 Memory checks, Memory bundle readback, and the two-process Personal Task cancellation and capacity check. [Memory evidence](docs/personal_server/IMPLEMENTATION.md#memory-trên-webview2-sau-lượt-xử-lý-lease) · [R11 and R12 evidence](docs/personal_server/IMPLEMENTATION.md#đối-chiếu-phép-đo-checkpoint-và-kiểm-tra-r12)

Candidate `50417c9ad50611f6afe03d43b99ef892a8d0f39a` verifies recovery authority at the WebSocket send boundary and preserves the outcome of earlier Tool attempts. It passed 72 transport and recovery checks and 9 separate TCP/WebSocket and SQLite checks. New Tool dispatch on the experimental leased Agent path and release remain on HOLD. [WebSocket and Server evidence](docs/personal_server/IMPLEMENTATION.md#khôi-phục-tool-qua-websocket-và-kết-quả-server-diện-rộng)

Candidate `6a90959f867a42c372b804c22dd29bb4ee3fbf6e` passed 20 scoped checks for the Provider pre-send authority of the experimental leased Agent paths. A separate WebView2 loopback smoke passed six checks for the current Personal profile with the mock Provider. [Lease and Provider evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-lease-agent-tại-lần-gửi-provider)

Candidate `a7046a039a108a159214efecb413a6e57794fbc3` passed 79 scoped Provider, SSE, WebSocket, retry, cleanup and migration checks. The Provider event path preserves 504, turn correlation and typed timeout metadata. A failure to record Event Bus diagnostics preserves the original handler error. [Transport and migration evidence](docs/personal_server/IMPLEMENTATION.md#timeout-provider-và-lỗi-ghi-chẩn-đoán)

Operational candidate `c2e9da61f7bf58fc28e774a5cf36918bf6fde08e` passed 62 bootstrap and risk checks, six Agent admission checks, 463 Desktop regressions and the loopback MCP/HITL, restart, SQL/CAS and WebView2 restore. Separate process tests confirmed Owner cancellation releases an interrupted Task slot, and Memory revocation and provenance survive restart and restore. The broad Server verdict and remaining UAR gates keep release at HOLD. [Personal bootstrap and operation evidence](docs/personal_server/IMPLEMENTATION.md#khởi-tạo-profile-qua-application-factory)

The broad Server rerun on `c2e9da61` finished with 2,209 passes and 48 failures across 2,257 architecture and Memory transport checks. Every failed test ID also failed on `1e9464a4`. [JUnit](.test-runtime/goal-personal-source-20261208-skill/.test-runtime/candidate-c2e9da61-architecture-memory-20261209.xml)

Candidate `ed2fb85bcdb7a4456c9d293f927bc9a438cf4589` preserves the pinned Coordinator files on Windows. Its 94 scoped tests passed, including 18 cases reported failing on `1e9464a4`. [Windows policy evidence](docs/personal_server/IMPLEMENTATION.md#bảo-toàn-sha-256-của-agent-mặc-định-trên-windows)

Candidate `153749f0d84f15026e40cb84a3e1d7564be87361` passed 44 scoped tests, 463 Desktop regressions and the composed loopback MCP/HITL, restart, SQL/CAS and WebView2 restore. The restored dataset included the synthetic Gemini turn from `b66227f6`. `cb7f56af` removes a repeated Task lock during Fork, Retry and Aggregate activation and passed 66 scoped tests. [Candidate evidence](docs/personal_server/IMPLEMENTATION.md#kích-hoạt-nhánh-task-và-kiểm-chứng-agent-cùng-asset)

Candidate `a088b18627f66b2e15fbfbce5a0d5dbc6e714f57` rechecks bound DIRECT Skill instructions before Provider attempts and preserves authorized Asset projection. The clean checkout passed 54 focused tests for Skill, Asset, Provider recovery, Memory and offline behavior. [Skill guard evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-quyền-skill-tại-điểm-gửi-provider-trên-a088b186)

Candidate `1e9464a4ec2bdcec287cdc9d7b0c19cbd3988478` adds warnings derived from the durable prompt of an owned Agent Task. It passed 40 focused tests and a signed loopback MCP proof. The warning was already available during HITL and persisted across restart. The broader composed run and B3 SQLite batches are recorded on its predecessor `b66227f6`. [Task prompt evidence](docs/personal_server/IMPLEMENTATION.md#quy-định-từ-lời-nhắc-agent-task-trên-1e9464a4)

The same candidate has a physical WebView2 receipt for Memory read, correction, single-turn selection, stale revision rejection, revocation and cold readback. SQLite retained both the immutable source and revocation state. [R06 proof](docs/personal_server/IMPLEMENTATION.md#vòng-đời-memory-trên-webview2)

On `b66227f6`, the SQLite B3 matrix finished with 191 verified passes across the exact-revision seed and 22 completed batches. The three previously held selectors remain without a verdict. On `1e9464a4`, PostgreSQL B3 passed 73/73 and the test cluster stopped. The Server architecture and Memory transport run passed 2,173 of 2,257, leaving 84 failures for R07 triage. [Final B3 SQLite receipt](.test-runtime/goal-personal-source-20261208-v2/.test-runtime/candidate-b66227f6-b3-matrix-20261208/progress.json) · [Server and PostgreSQL evidence](docs/personal_server/IMPLEMENTATION.md#hồi-quy-server-và-postgresql-trên-1e9464a4)

Personal Server candidate `b66227f6d5fd534d6c16153f2bf4a3a10d055e3b` records Tool risk warnings against active capability attempts for the Owner's Task detail and Agent Studio. It passed 19 targeted tests, 463/463 Desktop tests and a same-commit chain from Gemini/WebView2 through SQLite/CAS restore and MCP stdio HITL. Both approval branches exposed their warning during confirmation, after restart and in Agent Studio on the restored bundle. SQLite B3, remaining UAR parity, full Server regression, independent review and Owner acceptance still gate release. ENFORCED is OFF and release is HOLD. [Implementation and evidence](docs/personal_server/IMPLEMENTATION.md) · [Acceptance matrix](docs/personal_server/ACCEPTANCE.md)

Earlier evidence on `4249ae9a` includes 66 focused Personal tests and WebView2 restore readback. The terminal Task error changes on `d10ae929` have 49 scoped regressions plus a signed TCP/SQLite receipt. PostgreSQL B3 passed 73/73 on `96478e00`. [Evidence by commit](docs/personal_server/IMPLEMENTATION.md)

Owner request: "ban thuc hien cac chuoi cong viec tu kiem tra sua loi, va phat trien di dung tu dung lai tai moi buoc nua" (continuous local development, testing and fixing).
Goal: functional single-Owner personal server, not multi-user expansion or release certification. Autonomous local development authorized by [Owner decision](docs/checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md).

**Current Owner direction (2026-12-03):** eliminate independent online DIRECT runtime and converge on existing AgentRuntime. [UAR ADR-003](docs/agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) / [UAR-00 checkpoint](docs/checkpoints/current/AOS2_UAR_ARCHITECTURE_REVIEW_20261203.md). **UAR-01A:** [Agent Chat foundation checkpoint](docs/checkpoints/current/AOS2_UAR01A_AGENT_CHAT_FOUNDATION_20261203.md) — 9 RED→GREEN, 114 confirmed PASS across completed runs (one expanded run timed out; standalone legacy fixture import-order failure noted). Opt-in selection/admission implemented, default OFF. **UAR-01B1:** [Fresh lease checkpoint](docs/checkpoints/current/AOS2_UAR01B1_FRESH_LEASE_FOUNDATION_20261203.md) — atomic taskless lease, renewable SQL fence and cooperative heartbeat, 14 new tests + 40 regression PASS. Runtime activation HOLD. **UAR-01B2:** [Runtime lease integration](docs/checkpoints/current/AOS2_UAR01B2_RUNTIME_LEASE_INTEGRATION_20261203.md) — 14 new + 54 core regression PASS; additional 20 PASS, 3 fixture FAIL and rerun timeout. Internal root-taskless injection only; no activation. **UAR-01B3:** [Persistence fencing checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PERSISTENCE_FENCING_20261203.md) — 19 new + 68 core regression PASS; 12 additional PASS, 7 fixture FAIL, expanded rerun incomplete. Main activation HOLD. **B3 raw writer slice:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_WRITER_AUTHORITY_20261204.md) — 11 new behavioral RED→GREEN; fresh raw writes, exact WAITING replay and unowned continuation CAS predicates. **Renewable Task admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_ADMISSION_20261205.md) — 5 new scoped PASS; atomic root capacity/lease/reservations, exact replay without second runner authority, scoped renewal. **Renewable Task finish/WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_FINISH_20261205.md) — 7 new contract RED→GREEN + 35 regression PASS; atomic release receipt and normalized checkpoint. **Renewable ResumeClaim SQL:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_RESUME_CLAIM_20261205.md) — 4 new + 10 regression PASS; next generation, capacity and claim CAS in one UoW, replay no runner authority. **Lineage activation/release:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LINEAGE_ACTIVATION_20261206.md) — 3 RED→GREEN plus actual delegated Fork PASS; scoped SQL only. **Marked-source admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_MARKED_SOURCE_20261206.md) — 2 RED→GREEN, Fork control PASS, 2 negative + 19 regression PASS. **Marked Retry chain:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_MARKED_RETRY_CHAIN_20261206.md) — marker-only Fork seed fingerprint and identity-only Retry replay 2 RED→GREEN + 10 regression PASS. **Descendant WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DESCENDANT_WAITING_20261206.md) — 4 RED→GREEN, 1 rollback + 8 root regression PASS. **Lineage-aware ResumeClaim:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DESCENDANT_RESUME_CLAIM_20261206.md) — 3 RED→GREEN + 2 controls + 4 root regression PASS. **Exact resume receipt:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXACT_RESUME_RECEIPT_20261206.md) — 2 RED→GREEN + 9 regression PASS. **Task projection/writer lease fencing:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_TASK_PROJECTION_FENCE_20261206.md) — 6 RED→GREEN, 9 new + 7 regression PASS (split rerun after timeout); raw outcome/snapshot authority remains open. **Raw R6 outcome/identity:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_R6_OUTCOME_20261206.md) — 8 RED→GREEN + 4 regression PASS. **Pending snapshot authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PENDING_SNAPSHOT_20261206.md) — 3 RED→GREEN + 1 positive + 2 regression PASS. **Released resume reproof:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RELEASED_RESUME_REPROOF_20261206.md) — 2 RED→GREEN (clean exit 0), 6 regression PASS markers (Host timeout after pytest summary). **Owned Task runtime runner:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_OWNED_RUNTIME_HANDOFF_20261206.md) — 7 RED→GREEN + 2 controls + 14 taskless regression PASS; **Durable single-use runner:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_SINGLE_USE_RUNNER_20261206.md) — 4 new + 9 owned runtime regression PASS; **Owned pre-start:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_OWNED_PRESTART_HANDOFF_20261206.md) — 5 new + 19 supervisor/R7-G regression PASS; **Inference/usage fencing:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_INFERENCE_ACCOUNTING_FENCE_20261206.md) — 3 new + 9 runtime regression PASS; R5-B rerun 9 PASS with canonical model registration; **Owned ResumeClaim pre-ACK:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RESUME_PREACK_20261206.md) — 4 new + 13 R7 regression PASS; **Root runtime admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ROOT_RUNTIME_ADMISSION_20261206.md) — 5 new + 10 regression PASS; **Exact context seed:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXACT_CONTEXT_SEED_20261206.md) — 6 scoped PASS; expanded SQL run timeout; **Direct preparation authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DIRECT_PREPARATION_AUTHORITY_20261206.md) — 4 new + 38 architecture/B2 regression PASS; expanded SQL jobs timed out; **Immutable seed receipt:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_IMMUTABLE_RUNNER_SEED_20261206.md) — 5 new + 4 regression PASS; **Runner principal snapshot:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RUNNER_PRINCIPAL_SNAPSHOT_20261206.md) — 5 new + 9 root/pre-ACK regression PASS; **Runtime-local preparation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LOCAL_PREPARATION_OWNERSHIP_20261206.md) — 5 new PASS; pre-ACK cancellation SQLite lock observed, isolated rerun PASS; **Heartbeat drain:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_HEARTBEAT_DRAIN_20261206.md) — 2 new + 4 regression PASS; **Awaited preparation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_AWAITED_PREPARATION_20261206.md) — 3 new + 4 regression PASS; **Live grant revalidation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LIVE_GRANT_REVALIDATION_20261206.md) — 8 new + 12 regression PASS; **Compensation claim:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_COMPENSATION_CLAIM_20261206.md) — 3 new + 19 regression PASS (11 additional on b69a3893); **Post-inference grant:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POST_INFERENCE_GRANT_20261206.md) — 2 new PASS; **Runtime publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RESULT_PUBLICATION_20261206.md) — 3 new + 3 regression PASS; **Explicit fixture authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXPLICIT_FIXTURE_AUTHORITY_20261206.md) — 3 new + 3 regression PASS; **Regression matrix:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_REGRESSION_MATRIX_20261206.md) — 189/189 frozen-source regression PASS (41 files, 0 pending); **Claimed runner raw publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_PUBLICATION_PARITY_20261206.md) — 7 new + 9 regression PASS; **Publication payload proof:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PUBLICATION_PAYLOAD_BINDING_20261206.md) — 2 new + 12 regression PASS; **Root preclaim publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ROOT_PRECLAIM_PUBLICATION_20261206.md) — 2 new + 4 regression PASS; **Admission publication mode:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ADMISSION_PUBLICATION_MODE_20261206.md) — 6 new + 9 regression PASS; **Retry replay correction:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RETRY_REPLAY_AUTHORITY_NORMALIZATION_20261206.md) — 2 RED to GREEN + 5 regression PASS; **Historical WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_HISTORICAL_WAITING_MODE_20261206.md) - 2 RED to GREEN + 10 regression PASS; supplemental R9-C 6/6 PASS. **Frozen regression:** 6d88ea44, 191/191 PASS. **Post-commit result grant:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POST_COMMIT_RESULT_GRANT_20261206.md) - 2 RED to GREEN + 1 control + 6 regression PASS. **PostgreSQL:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POSTGRES_RENEWABLE_PARITY_20261206.md) - 4/4 scoped renewable SQL parity PASS, cluster cleanup verified. **Transport/PG grant:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_TRANSPORT_PG_GRANT_20261206.md) - ASGI and TCP each 2 RED to GREEN + 2 controls PASS; 13 regression PASS; PG grant/epoch/lock-order scoped 6/6 PASS, cleanup verified. **Cross-path/transport acceptance:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_CROSS_PATH_TRANSPORT_20261207.md) - 12 behavioral RED to GREEN across lock upgrade and egress; PG grant/TCP 13/13, transport 51/51, current SQLite 13/194 PASS. **R12/ABA/live egress:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_R12_ABA_LIVE_EGRESS_20261207.md) - 8 behavioral RED to GREEN, PG/TCP 53/53, transport 61/61, SQLite 23/194 PASS at 3da9674a. **Lineage/ResumeClaim ABA and recovery:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LINEAGE_RESUME_EPOCH_RECOVERY_20261207.md) - 11 behavioral RED to GREEN including 3 descendant, 3 resume, 5 capacity; PG/TCP 70/70, transport 61/61 on 24128acf. **Next:** complete superseding frozen-source regression after [grant organization continuity](docs/checkpoints/current/AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md): 3 behavioral RED to GREEN, 24/73 PG scoped PASS (49 without verdict after full-run timeout), transport 63/63, SQLite 191/194 PASS (3 without confirmed verdict); split PG serially and finish SQLite on 0167ddc2; historical 24128acf SQLite 194/194, PG/TCP 70/70, transport 61/61 preserved. Historical Alembic-head assertion outside matrix; keep B4 HOLD; B4/B5 before activation; ENFORCED OFF. UAR-02..08 pending. The PS backlog below is carry-forward, not current execution order; MCP structured result, Skill revoke, replay migrate to UAR-03. No source changes in UAR-00.

**Owner-approved ADR-004 extension:** [Goal / Risk / HITL V2](docs/agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) / [checkpoint](docs/checkpoints/current/AOS2_ADR004_GOAL_RISK_HITL_20261203.md). Persistent Session Goals, Agent/User CRUD and evidence, advisory scanner, versioned restrictions, L1 always ask / L2 MEDIUM+ or UNKNOWN / L3 scoped opt-in no risk-based prompt. UAR-02A/B and UAR-03A/B/C pending; UAR-01B3 remains PARTIAL; finish remaining B3 gates first. ADR-004 implementation not started; no authority bypass.

| Priority | Action | State / acceptance |
|---|---|---|
| 1 | PS-04 Capability/Tool/MCP/HITL | IN_PROGRESS: MCP error 26 PASS; transport expiry/reconnect 35 PASS; WS ownership/cleanup 16 PASS; HITL cancel 28 PASS + TCP/SQLite approve/deny 3 PASS; next MCP structured result, Skill revoke and replay; automatic ClientRuntime reconnect unverified |
| 2 | PS-02 Provider Runtime | PARTIAL: shared Model/File/Embedding dispatcher cleanup 31 PASS; actual provider, publication deadline/work cancellation and direct error gaps remain |
| 3 | PS-01 Recovery | PARTIAL: cold start/cancel, H1-A expired lease scoped PASS; fresh execution lease/heartbeat and uncertain invocation recovery open |
| 4 | Session/Execution persistence | SCOPED PASS: fdaa43d8, d7c9f9dc; taskless provenance and history bounds open |
| 5 | PS-03 Context/Memory | PARTIAL: Client selection 56 PASS; signed HTTP canonical turn 1 PASS; physical WebView/Provider and expanded bounds/races deferred to composed acceptance |
| 6 | PS-05 through PS-07 | Storage, Client, composed acceptance |

Latest verified slices: e9bc75b0 physical expiry/explicit reconnect 35 PASS; a63b30e2 WS registration ownership and exceptional cleanup 16 PASS. Automatic ClientRuntime reconnect probe timed out; prior connection and HITL evidence retained. Counts overlap; no pending jobs. No physical WebView/actual Provider/live migration.
Next action does not authorize live DB migration, push, merge, deploy, external Provider request or ENFORCED change. Preserve historical evidence and source; local commit per slice.

## Current entry points
- [Active roadmap and Goal Ledger](docs/checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md)
- [PS-00 baseline](docs/checkpoints/current/PS_COMPLETE_V1_PS00_BASELINE_20261124.md)
- [Owner objective](docs/checkpoints/current/PROJECT_PERSONAL_SERVER_FIRST_20261119.md)
- [P1-08C Phase A RED](docs/checkpoints/current/PS_P1_08C_A_TASK_AUTHORITY_RED_20261124.md)

- [PS-01.01 and PS-02.01 continuation](docs/checkpoints/current/PS_COMPLETE_V1_CONTINUATION_20261125.md)

- [Signed HTTP RED and embedding regression](docs/checkpoints/current/PS_COMPLETE_V1_SIGNED_HTTP_RED_20261125.md)

- [Owner development authority](docs/checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md)

- [Development fixes and test evidence](docs/checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_FIXES_20261125.md)

- [Cancel authority and compatibility](docs/checkpoints/current/PS_COMPLETE_V1_CANCEL_AUTHORITY_20261125.md)

- [Start/Execute admission](docs/checkpoints/current/PS_COMPLETE_V1_START_ADMISSION_20261125.md)

- [Start verification and branch authority](docs/checkpoints/current/PS_COMPLETE_V1_BRANCH_AUTHORITY_20261125.md)

- [Branch verification and Fork/Retry scope](docs/checkpoints/current/PS_COMPLETE_V1_FORK_RETRY_SCOPE_20261125.md)

- [Branch activation Owner authority](docs/checkpoints/current/PS_COMPLETE_V1_BRANCH_ACTIVATION_20261125.md)

- [Agent version selection foundation](docs/checkpoints/current/PS_COMPLETE_V1_AGENT_SELECTION_20261125.md)

- [Explicit selected Task admission](docs/checkpoints/current/PS_COMPLETE_V1_SELECTED_TASK_ADMISSION_20261125.md)

- [Physical Agent Disable and Session Join](docs/checkpoints/current/PS_COMPLETE_V1_PHYSICAL_AGENT_DISABLE_20261125.md)

- [Chat and Capability Agent disable](docs/checkpoints/current/PS_COMPLETE_V1_AGENT_EXECUTION_DISABLE_20261125.md)

- [Cold Task start and Session restore](docs/checkpoints/current/PS_COMPLETE_V1_COLD_TASK_START_20261125.md)

- [Durable lifecycle chain](docs/checkpoints/current/PS_COMPLETE_V1_DURABLE_LIFECYCLE_20261125.md)

- [Recovery and Provider egress](docs/checkpoints/current/PS_COMPLETE_V1_RECOVERY_PROVIDER_EGRESS_20261125.md)

- [Provider public errors and Gemini file operations](docs/checkpoints/current/PS_COMPLETE_V1_PROVIDER_ERRORS_FILES_20261125.md)

- [Dispatcher and Memory readback](docs/checkpoints/current/PS_COMPLETE_V1_DISPATCH_MEMORY_READ_20261125.md)

- [Memory lifecycle and Client management](docs/checkpoints/current/PS_COMPLETE_V1_MEMORY_LIFECYCLE_CLIENT_20261203.md)

- [DIRECT Memory selection](docs/checkpoints/current/PS_COMPLETE_V1_MEMORY_SELECTION_20261203.md)

- [Client Memory selection and signed HTTP acceptance](docs/checkpoints/current/PS_COMPLETE_V1_CLIENT_MEMORY_SELECTION_20261203.md)

- [MCP tool result status](docs/checkpoints/current/PS_COMPLETE_V1_MCP_RESULT_STATUS_20261203.md)

- [Connection and HITL cleanup](docs/checkpoints/current/PS_COMPLETE_V1_CONNECTION_HITL_20261203.md)

- [WS expiry/reconnect and registration ownership](docs/checkpoints/current/PS_COMPLETE_V1_WS_RECONNECT_20261203.md)

## Prior PS handoff (carry-forward under UAR)
PS-00: source custody committed; documentation reconciliation and final Git readback.
PS-01.01: P1-08C Phase B; historical 13 FAIL/5 PASS; signed HTTP aggregate RED mismatch/orphan/inactive=200. Scoped read fix b6c71cf8; Cancel writer fix e5fc9752, 42 selected PASS. Start/execute and branch mutation/activation addressed in later slices below; residual SQL and transport checks remain.
PS-02.01: cleanup fix 4f45e25b; targeted GREEN. See continuation checkpoint.
PS-01.02: durable Start/Execute admission fixed at 4727fd0c, 7 selected PASS plus 2 follow-up PASS at 2e055848; branch writer 39feb998: 14 architecture PASS and 3 SQL denial PASS markers (suite timed out); Fork/Retry replay/consume scope 0bf56f2b: 21 architecture PASS + 1 real SQLite Fork positive/replay PASS; activation scope f5b9759c: 6 RED -> GREEN, 30 architecture PASS + 1 SQLite revoke/restore Fork PASS; next Agent lifecycle/versioning, residual branch SQL checks retained. PS-01.03: version selection SQL/API b6c91f1a, 19 selected PASS; selected root Task admission b5569cf4, 13 selected PASS; physical Agent disable/Session join 7075746f, 21 pre-Join + 10 final targeted PASS (overlap); Chat/Capability/Workflow admission 50e446f3, 4 RED -> GREEN, 93 selected PASS; cold Task start/Session restore 54ed9b07, 10 selected PASS; next interrupted execution and orphan RUNNING recovery, Session/Execution durable readback. Provider, Context/Memory, Capability, Storage, Client and integration remain open. Owner explicitly authorizes autonomous development within roadmap, no canonical Issue prerequisite; release gates unchanged.

Every work slice: inspect current source/authority, trace root cause, test, record exact evidence and gaps, update checkpoint, commit explicit paths locally, verify clean status. WIP is not release. No push/merge/deploy or ENFORCED activation implicit.

---

## Historical ledger (2026-11-17 and earlier)
The original ledger below is retained for provenance, not current priorities or authority.

# CHECK_POINT_ACTION — assistant Project Work Ledger

**Document role:** current local work ledger and handoff, not a release/Owner authority override.
**Repository:** boxs-51/assistant
**Historical source baseline:** main @ 858004fae17732f3b388383c28146c12b36ecdb9.
**Current audit branch baseline:** audit/repo-readiness-20261116 @ 6a542f45138df0ecf3fe74f6619d7ed4c8b23955; local main clean; origin/main not pushed.
**Date / timezone:** 2026-11-16 / Asia/Ho_Chi_Minh (calendar date only).
**Status:** DOCUMENTATION NORMALIZATION VERIFIED; PROJECT DEVELOPMENT READINESS = SCOPED PLANNING ONLY / PRODUCTION HOLD.

## 1. Current objective and scope

Normalize Agent Execution R14 through R0 evidence, close audit findings AUD-01..AUD-07 where authorized, and independently inspect the codebase and development gates. Keep old evidence immutable and preserve unrelated dirty files. This work is documentation/verification only; no production code, migration, service restart, merge, deployment or release was authorized here.

## 2. Source of truth and work rules

1. Confirm current user instruction, Git HEAD/upstream, Git dirty state and exact workspace.
2. Read current source, callers, data persistence and tests before proposing code changes. Trace backward from symptoms to entrypoints, dependencies and authority boundaries.
3. Reuse existing utilities and tests before introducing new ones. Scope each change, risk and rollback.
4. For development slices, alternate RED-first automated tests with real application/backend/transport acceptance evidence when applicable; never make historical CI a fresh PASS.
5. Keep test execution, independent review, code implementation, staging, merge and release as **separate decisions**. A green unit test is not the production exit gate.
6. Record failures with full selectors, environment, SHA, evidence and unresolved HOLD. Never publish credentials, signed URLs or local secret contents.
7. Update the affected phase record, current reconciliation, readiness audit and this ledger after every slice.
8. The retired Policy #85 / former Developer Harness is historical only (AGENT.md); do not reactivate it from old R13/R14 documents.
9. Protect pre-existing staged renames, README modifications and untracked AOS-2/Project Index work. No broad git add/restore/reset/commit.

## 3. Task and finding register

| ID | Work | Status | Evidence / gap |
|---|---|---|---|
| DOC-01 (AUD-01) | Full R14→R0 phase evidence overlays | DOC_FIXED | 15 phase pages with requirements, status, source-line SHA, reported tests and current gates; old sources unchanged |
| DOC-02 (AUD-02) | Strict historical status parsing | DOC_FIXED | No arbitrary status_code/data text treated as formal checkpoint status; unavailable claims marked NOT_EXTRACTED |
| DOC-03 (AUD-03) | Project Documentation Index navigation | DOC_FIXED | Index routes to checkpoint entry point and this ledger |
| DOC-04 (AUD-04) | Distinguish verification from exit | DOC_FIXED | R14 verification not comprehensive; overall exit HOLD |
| DOC-05 (AUD-05) | R0 plan vs phase artifact accounting | DOC_FIXED | R0: 1 R0 checkpoint + 1 shared R0–R2 plan; global unique corpus 130 |
| DOC-06 (AUD-06) | Git persistence of new docs | CLOSED_LOCAL | Checkpoints committed in 220638da, older docs in ab3d3ca; main clean, origin not pushed |
| DOC-07 (AUD-07) | Template escaping and date metadata | DOC_FIXED | Placeholders rendered as literal code; date and timezone explicitly distinguished |
| READY-01 | Code syntax inventory | PASS_STATIC_ONLY | 1018/1018 Git-tracked Python files parsed via ast.parse |
| READY-02 | Focused R9-H race check | PASS_SCOPED_ONLY | Windows venv: 1 passed in 18.96s; remaining SQLite races and PostgreSQL parity NOT_RUN |
| READY-03 | R14 architecture meta-check | PASS_SCOPED_ONLY | Windows venv: 1 passed in 1.26s; this does NOT execute 13 real fault boundaries |
| READY-04 | Full CI, restart, multiworker, PostgreSQL | HOLD / NOT_RUN | No fresh exact-HEAD CI or real composed backend proof |
| READY-05 | Project development readiness report | COMPLETED_SCOPED_AUDIT | See linked audit; not a full security/release certification |
| PRECOMMIT-01 | Checkpoint-only Git diff and dependency closure | COMMITTED / VERIFIED | Fixed two links; checkpoint commit 220638da (25 paths), previous-doc integration ab3d3ca (32 paths); snapshot validator RED then GREEN on new HEAD |
| AUDIT-REPO-01 | Repository audit and priority selection | AUDIT_COMPLETE / NO_FIX | Branch audit/repo-readiness-20261116; P1 priority R14-PG-01 real PostgreSQL Task/ResumeClaim parity; full R9-H matrix timeout |
| R14-PG-01 | RED-first PostgreSQL Task/ResumeClaim parity candidate | REAL_PG_SCOPED_PASS / COMPOSED_HOLD | PostgreSQL 18.7 on localhost in project venv: 30/30 PASS twice, 0 SKIP; SQLite R9-H 3 PASS; stopped/cleaned; no runtime change |
| R14-PG01-IA | Independent audit of 2f43e0f3 | SCOPED_PASS_WITH_LIMITS | Redacted PG receipt SHA verified, 6 SQL selectors PASS; fresh separate HITL/K1/K2 3 PASS, R7-J 1 PASS but in-process restart only |
| R14-COMP-02 | Composed SQL process restart + Agent HITL + K1/K2 | A1_REAL_PROCESS_SQL_PASS / A2_B_C_HOLD | Code commit 3878ab6d; real Windows S1/S2 PID + PostgreSQL durable state PASS, exact-SHA rerun 2/2 PASS in 13.90s; R7-J SQLite 1 PASS; runtime unchanged |
| R14-COMP02-IA | Independent Phase A audit of 3878ab6d + 3f3fce26 | A1_SCOPED_PASS / P1_CLEANUP_HOLD / A2_BLOCKED | Fresh PostgreSQL 2 PASS in 36.63s; PID/claim SQL receipt SHA verified; simulated server.wait timeout bypasses launcher cleanup; early launcher exit branch unguarded |
| R14-COMP02-P1-FIX | RED-first cleanup repair for Windows server/launcher PIDs | EXACT_SHA_TEST_GREEN / INDEPENDENT_REVIEW_PENDING / A2_NOT_OPENED | Commit f3a0fee5: Job Object ownership; 7 Windows fault PASS, real PostgreSQL 2 PASS/0 SKIP in 13.00s; PostgreSQL stop/port readback PASS; runtime unchanged |

## 4. History (non-destructive)

| Date | Event | Outcome |
|---|---|---|
| 2026-11-16 | Initial checkpoint system and R14 reconciliation created | Historical R14-E HOLD retained; reports uncommitted |
| 2026-11-16 | Navigation-only R14→R0 normalization | 130 sources linked; semantic audit found AUD-01..AUD-07 |
| 2026-11-16 | Evidence normalization and test audit | Full source-line register, roadmap gates and historical/fresh separation |
| 2026-11-16 | Windows current-HEAD focused tests | One R9-H selector and one R14 architecture selector passed; comprehensive gates remain HOLD |
| 2026-11-16 | Development readiness inspection | Static code, CI, dependency and Git scope reviewed; production exit not certified |
| 2026-11-16 | Postcommit validator RED to GREEN | Previous SHA-equality check falsely rejected 15 phase snapshots after docs-only commits. Ancestor/source-diff validation corrects it; R14 HOLD remains |
| 2026-11-16 | Precommit checkpoint scope review | Initial 31 dependencies traced; two direct links repaired, closure PASS; checkpoint and previous docs committed separately via isolated indexes |
| 2026-11-16 | Main cleanup and branch handoff | Three local commits 220638da, ab3d3ca, 6a542f45; clean main; audit/repo-readiness-20261116 opened; no push |
| 2026-11-16 | Scoped code/recovery audit | AST 1018 PASS, R14 architecture 6 PASS, R14-D E2E 1 PASS, focused R9-H 1 PASS; full 24-test job timed out, real PostgreSQL still NOT_RUN |
| 2026-11-16 | R14-PG-01 RED-first candidate | Initial safety guard RED (NameError), then 10 PASS. Five real PostgreSQL tests SKIP due absent isolated PG and driver; SQLite comparator 2 PASS. Runtime code untouched |
| 2026-11-16 | Independent PG01 test-harness audit | RED-first DDL scope and CI-required-backend guards corrected; deterministic ADOPT scan barrier added; 12 local PASS, 6 real PG SKIP; no source fix |
| 2026-11-16 | PG01 local backend preparation | No service/CLI/asyncpg. Added read-only preflight, exclusive advisory lock, dedicated port, limited DB owner role; 28 local PASS, 6 PG SKIP, strict readiness exit 2; no install |
| 2026-11-17 | Real PostgreSQL PG01 direct repo tests | E:\assistant\venv + asyncpg 0.31, portable PostgreSQL 18.7; RED 5 fixture/setup failures then 30/30 PASS twice with 0 SKIP; 3 SQLite R9-H PASS; server stopped and test DB/archive cleaned |
| 2026-11-17 | Independent PG01 audit and COMP02 planning | Audited archived receipt SHA and six SQL selectors; fresh HITL APPROVE/DENY + K1/K2 3/3 PASS, R7-J 1/1 PASS in 106.73s but same-process restart only; composed RED-first execution plan prepared |
| 2026-11-17 | COMP02 Phase A actual process SQL restart | S1/S2 actual Windows server PIDs, PostgreSQL Task/checkpoint/ResumeClaim rehydration; first RED exposed launcher PID mismatch, then 2 PASS with enhanced SQL/auth/cleanup witnesses; original R7-J SQLite 1 PASS |
| 2026-11-17 | COMP02 Phase A exact-commit rerun and cleanup | After commit 3878ab6d, fresh PG cluster 2 PASS in 13.90s, 0 SKIP; server stop readback and port free; temporary 48.6 MiB DB removed, sanitized receipt SHA-pinned |
| 2026-11-17 | Independent audit of COMP02 Phase A PID / SQL / cleanup | New clean PG 2 PASS in 36.63s and stop/port readback PASS. Fault-injected server.wait timeout bypassed launcher cleanup; early launcher-exit skipped subtree cleanup. Report P1 HOLD before A2, no runtime fix |
| 2026-11-17 | COMP02 Windows Job cleanup RED to GREEN | Suspended launcher assigned to kill-on-close Job before resume; 7 fault tests PASS, real PostgreSQL 2 PASS in 15.74s, R7-J SQLite 1 PASS; server stop and port readback PASS; no runtime source changed |
| 2026-11-17 | COMP02 P1 cleanup exact commit verification | Test helper commit f3a0fee5, 7 Win32 fault PASS, fresh PostgreSQL E2E 2 PASS in 13.00s; exit 0, stop readback and port free; 48.6 MiB DB removed, sanitized SHA evidence |

## 5. Next handoff and gates

**Documentation cleanup evidence:** separate isolated-index commits: `220638da2e222a8588f4cd4739f7316ea28c97e3` (checkpoint) and `ab3d3ca2ab44aef77afa02d819591f4fe1dd328d` (previous documents). Historical inventory is pinned to `858004fa`; documentation commits do not re-certify R14. Main status was confirmed clean before branching.

1. **P1 CLEANUP REVIEW GATE:** R14-COMP02-P1-FIX exact committed-SHA fault and PostgreSQL tests PASS. Conduct independent audit of owned Windows Job lifecycle and error-path cleanup, then consider A2. A2 remains NOT_OPENED.
2. **P1:** Revalidate #409 through full SQLite race matrix plus PostgreSQL Task/ResumeClaim parity, negative rollback and multiworker race evidence.
3. **P1:** Compose real server SQL restart + Agent HITL + K1/K2, prove safety and run Linux/Windows Architecture at exact approved HEAD.
4. **P1:** Independent review of current source/code/test/security evidence; record Owner decisions for production implementation and integration.
5. **P2:** For each new feature slice, open a dedicated checkpoint with source baseline, RED-first tests, real-world evidence, risk and rollback.

## 6. Documents

- [Checkpoint standards](docs/checkpoints/README.md)
- [R14→R0 evidence index](docs/checkpoints/tracks/AE_CHECKPOINT_INDEX.md)
- [R14 current reconciliation](docs/checkpoints/current/AE_R14_HEAD_RECONCILIATION_858004FA.md)
- [Project development readiness audit](docs/checkpoints/current/PROJECT_DEVELOPMENT_READINESS_AUDIT_858004FA.md)
- [Documentation remediation and independent audit](docs/checkpoints/current/DOCUMENTATION_REMEDIATION_AUDIT_858004FA.md)
- [Checkpoint verifier](docs/checkpoints/verify_checkpoint_docs.py)
- [Checkpoint-only precommit manifest](docs/checkpoints/current/CHECKPOINT_PRECOMMIT_MANIFEST_858004FA.md)
- Project Documentation Index: `docs/PROJECT_DOCUMENTATION_INDEX.md` (integrated separately in ab3d3ca; intentionally a non-clickable checkpoint-only reference).

- [Repository audit and development priority](docs/checkpoints/current/REPO_AUDIT_PRIORITIES_6A542F45.md)
- [R14-PG-01 test-first checkpoint](docs/checkpoints/current/AE_R14_PG01_RED_FIRST_426E3627.md)
- [R14-PG-01 Windows isolated PostgreSQL runbook](docs/checkpoints/current/AE_R14_PG01_LOCAL_POSTGRES_RUNBOOK.md)
- [R14-PG-01 real PostgreSQL receipts, RED to GREEN](docs/checkpoints/current/AE_R14_PG01_REAL_PG_20261117.md)
- [Independent audit of PG01 commit 2f43e0f3](docs/checkpoints/current/AE_R14_PG01_INDEPENDENT_AUDIT_2F43E0F3.md)
- [R14-COMP-02 RED-first process restart / HITL / K1-K2 plan](docs/checkpoints/current/AE_R14_COMP02_RED_FIRST_PLAN_2F43E0F3.md)
- [R14-COMP-02 Phase A real OS-process PostgreSQL evidence](docs/checkpoints/current/AE_R14_COMP02_PHASEA_REAL_OS_PG_20261117.md)
- [Independent R14-COMP-02 Phase A PID / SQL / cleanup audit](docs/checkpoints/current/AE_R14_COMP02_PHASEA_INDEPENDENT_AUDIT_3878AB6D_3F3FCE26.md)
- [R14-COMP-02 RED-first Windows Job cleanup P1 remediation](docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md)
- Read-only environment preflight: tools/r14_pg01_preflight.py (project venv, --strict).

**Last change:** 2026-11-17; Windows Job Object cleanup P1 exact-SHA tests PASS; independent review pending, no A2, Main unchanged.


---

## 2026-12-10 — B5 marked renewable Task / active development handoff

**Active integration branch:** integration/personal-20261210; **frozen code/test source:** 1b269a29efd9d680c80758a7812a1a9081fd7e41.
**Development only:** B4 HOLD / ENFORCED OFF / RELEASE HOLD, no merge, push or deploy.
**Main E:/assistant:** untouched dirty WIP; saved Git-status SHA-256 matched before/after work.

- B5-E R12 expired marked Task takeover: c98bbb2d (exact transaction-local SQL lease/receipt/budget proof).
- B5-F1/F2 renewable recovery: 4652c7b7 (source authority and new marked runner claim/lease; grant-bound epoch still HOLD).
- B5-F3 physical Tool continuation: a85be804 (R6 terminal/reuse, TCP dispatch, receipt tamper and generation ABA guarded).
- B5 real worker PID death/restart: 1b269a29 (OS kill worker A, R12 takeover, independently restarted worker B, no second Tool charge).
- **Fresh 18/18 PASS, 0 FAIL/ERROR/SKIP on frozen source**, seven bounded serial SQLite batches. Evidence: docs/checkpoints/current/PS_B5_FINAL_ACCEPTANCE_20261210.md; XML .test-runtime/b5-final-acceptance-01.xml through -07.xml.
- **Still HOLD:** PostgreSQL parity; kill actual Uvicorn Gateway mid Tool frame; grant-epoch revoke/regrant reproof; full B3/B4 release matrix; cooperative R7-G RECOVERY without canonical R12-E receipt.

**Next checkpoint action:** bounded PostgreSQL RED-first and grant-epoch authority proof, then true Gateway-PID in-flight crash/reconnect before any B4 release proposal.

- B5 PostgreSQL parity prepared: 36b3b889; 5 preflight PASS, 8 PG cases SKIP/NOT_RUN (no dedicated PG backend).
- B5 bound grant-epoch: SQLite negative plus F2/F3 positive, 3/3 PASS; keep RECOVERY_GRANT_REPROOF_REQUIRED and B4 HOLD.
- Next: isolated PostgreSQL grant revoke/regrant ABA, in-flight Gateway PID crash, full B3/B4 regression.


## 2026-12-10 — B5 Gateway PID crash, physical R6 boundary

- Base: 3fd59e12; isolated integration branch; original main dirty tree protected.
- Real Uvicorn Gateway PID killed after client Tool effect/SQLite ledger terminal, before WebSocket terminal receipt. Fresh Gateway PID receives TERMINAL but R6 refuses RUNNING -> COMMITTED (correct HOLD).
- Test-only validated PID-death + existing lifecycle CAS yields WAITING/OUTCOME_UNKNOWN; third Gateway PID reconciles terminal, effect count still one. This is NOT production auto takeover.
- Frozen source scoped 3/3 PASS: .test-runtime/b5-gateway-pid-r6-crash-final.xml.
- Full details: docs/checkpoints/current/PS_B5_GATEWAY_PID_CRASH_R6_20261210.md.
- Next RED-first: authoritative R12-E expired Task receipt -> orphan R6 invocation CAS within a SQL transaction; duplicate, ABA, PG parity; B4 HOLD, ENFORCED OFF, RELEASE HOLD.

## 2026-12-10 - Unified B5 Gateway PID crash / R12-E to F1 hold
- Base cbe7cd27. Real Gateway PID dies after ClientInvocationLedger terminal, before receipt for the SAME B5 marked Task/R6 ToolCall.
- R12-E takeover succeeds with SQL recovery receipt and unchanged used_tool_calls; F1 correctly defers RECOVERY_RECONCILIATION_REQUIRED, so F2/F3 do not run on this orphan.
- Scoped tests: 3 TCP E2E PASS and 3 F1/F2/F3 clean-input controls PASS; no PG run or production edits.
- Checkpoint: docs/checkpoints/current/PS_B5_GATEWAY_PID_R12_E_F1_F2_F3_CHAIN_20261210.md.
- Next authority: bind orphan R6 CAS and terminal projection to R12-E expired Task receipt before F1; RED-first duplicates, ABA, rollback and PG parity. B4 HOLD / ENFORCED OFF / RELEASE HOLD.


## 2026-12-10 - Gateway post-terminal PID crash R12-E/F1/F2/F3 GREEN
- Parent c5fbed95. Real Gateway continues the same B5 R6 invocation over TCP; Tool effect and R6 terminal are committed while original renewable Task lease is still valid.
- Original runner projects canonical COMMITTED ToolResult via existing fresh-lease fence; Gateway PID is then killed. R12-E takes over expired Task, F1 finds no pending actions, F2 remints runner and F3 reuses both committed results; one Tool effect / no quota drift.
- Frozen source 3/3 PASS in .test-runtime/b5-gateway-pid-two-windows-final.xml, including pre-terminal R12-F1 HOLD and R6 Gateway PID crash control.
- Checkpoint: docs/checkpoints/current/PS_B5_GATEWAY_PID_POST_TERMINAL_FULL_CHAIN_20261210.md.
- Pre-terminal orphan R6 STILL HOLD: RECOVERY_RECONCILIATION_REQUIRED; no SQL-bound R12-E orphan reconciling/projection authority. B4 HOLD, ENFORCED OFF, RELEASE HOLD.

## 2026-12-10 - B5 orphan R6 receipt-scoped arm CAS
- Base c411016d; R12-E receipt + checkpoint + TaskBudget incarnation verified under SQL locks. RUNNING/IN_FLIGHT invocation + current RUNNING attempt CAS to WAITING/OUTCOME_UNKNOWN and FAILED marker, atomically.
- RED-first stale Gateway update_attempt overwritten FAILED marker; fixed with invocation serialization and terminal-attempt state CAS.
- Frozen 5/5 B5 arm/replay/ABA/rollback/stale writer PASS; R6 SQL lifecycle and Gateway crash 2/2 PASS.
- Checkpoint: docs/checkpoints/current/PS_B5_ORPHAN_R6_ARM_CAS_20261210.md. F1 still HOLD until R6 terminal + ToolResult committed by canonical SQL proof.

## 2026-12-10 — B5 canonical orphan R6 terminal
- Parent 75b0f5f8. Canonical originating-client read-only R6 probe through CapabilityRuntime, followed by a single R12-E receipt-fenced SQL transaction for terminal invocation CAS and COMMITTED AgentToolResult. Ordinary R6 terminal bypass is denied for orphan-marked attempts.
- Real Gateway A PID death before R6 receipt, Gateway B connects to same client ledger; explicit arm + terminal reconcile unlock F1/F2/F3 and reuse committed results with one Tool effect and no TaskBudget drift. Unarmed F1 remains HOLD.
- Frozen-source matrix: 14/14 PASS (3 Gateway E2E, 6 terminal positive/duplicate/ABA/rollback, 3 R6 regression, 2 arm CAS regression). No test Gateway workers left.
- Checkpoint: docs/checkpoints/current/PS_B5_ORPHAN_R6_ATOMIC_TERMINAL_20261210.md. PG01/CR-02 cross-process parity and automatic startup orchestration remain HOLD / NOT_RUN. B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## 2026-12-10 - B5 marked Task startup takeover via existing H1-A
- Parent 9e3c1e3b. Reuse H1ARecoveryControlPlane and bounded D1 scanner; revived marked Task with consumed ResumeClaim proof and lease generation >1 enters canonical R12-E WAITING, not blanket FAILED. Initial renewable root and fresh taskless retain old H1-A terminal behavior.
- RED-first initial H1-A terminalization, narrowed after historical root regression; frozen JUnit 3/3 startup+legacy and 2/2 concurrent/rollback PASS.
- Checkpoint: docs/checkpoints/current/PS_B5_H1A_MARKED_STARTUP_TAKEOVER_20261210.md. Follow-on WAITING orphan R6 discovery and client-ready reconciliation still HOLD. B4 HOLD, ENFORCED OFF, no merge/deploy.

## 2026-12-10 - B5 H1-A WAITING orphan admission
- Parent 91b27e56. Same H1-A lifespan worker, bounded read-only ordered WAITING/RECOVERY pending R6 observations, then existing receipt-validated arm_marked_recovery_r6_orphan. No extra scheduler, no network Tool dispatch or terminal result.
- RED: startup failed to arm an eligible orphan R6 still RUNNING/IN_FLIGHT. GREEN: positive, two competing startup admissions, stale observation ABA fail-closed, and full single-start R12-E -> orphan R6 arm; 11/11 bounded scoped tests PASS across 4 JUnits.
- Checkpoint: docs/checkpoints/current/PS_B5_H1A_WAITING_R6_ORPHAN_ADMISSION_20261210.md; client-ready reconciliation still explicit, PG01 and CR-02 HOLD, ENFORCED OFF.

## 2026-12-10 - Personal Desktop client-ready R6 automatic reconciliation
- Personal-server-first, no multi-channel: complete Gateway PID crash/restart R12-E+H1-A arm, Desktop capability ACK -> original client ledger R6 read-only probe -> receipt-fenced SQL terminal+ToolResult COMMITTED, followed by F1/F2/F3 replay without Tool re-dispatch.
- RED first missing post-registration callback; fixed with bounded one-shot 16 probes per socket, single in-flight task, detached WebSocket receiver, exact user/client and connection generation fences. Socket replacement ABA RED->GREEN. Missing ledger stays F1 HOLD.
- Source-frozen 10/10 scoped PASS across TCP E2E, SQL origin isolation, WebSocket registration, R6 foreign principal and real R7-J TCP server restart regression.
- Checkpoint docs/checkpoints/current/PS_PERSONAL_CLIENT_READY_ORPHAN_AUTORECONCILE_20261210.md. PostgreSQL, CR-02, full personal UAT and B4 release HOLD. ENFORCED OFF.

## 2026-12-10 - Personal Windows WebSocket Unicode/log guard
- Parent 8716760b. RED: raw WebSocket frame logger leaked Owner Tool metadata and raised UnicodeEncodeError on cp1252; optional R7-H SQL failure logger.exception also killed registered socket on Windows stdout.
- Remove raw inbound frame logging; emit ASCII exception class only for R7-H waiting ticket, validation and B5 reconciliation boundaries. Keep SQL/auth/R6 authoritative behavior unchanged. Test worker no longer requires UTF-8 stdout workaround.
- Frozen 6/6 PASS (Unicode and R7-H optional failure 3; physical cp1252 two-Gateway E2E 2; R7-J restart 1). Checkpoint docs/checkpoints/current/PS_PERSONAL_WINDOWS_WS_UNICODE_LOG_GUARD_20261210.md.
- Personal Owner acceptance R01-R08, PostgreSQL/CR-02 and B4 release remain NOT_RUN/HOLD, ENFORCED OFF, no multi-channel.

## 2026-12-10 - Personal Server frozen P0 scoped smoke
- Head b353a17c; same-source scoped 12/12 P0 PASS: R01 startup/Owner, R02 Chat/Provider, R03 Task start/cold, R04 real Agent TCP, R05/R06 persistence/memory.
- Checkpoint docs/checkpoints/current/PS_PERSONAL_SERVER_P0_SCOPED_SMOKE_20261210.md. Full Owner WebView2/provider UAT, backup/restore, PG/CR-02 and broad B3/B4 remain HOLD/NOT_RUN; no multi-channel.

## 2026-12-10 - Personal Owner Tool/HITL and WAL backup-restore smoke
- Source 8d686652; 9/9 bounded PASS: real Client/Gateway Agent Tool HITL approve/deny, Owner login/history + Session Summary after SQLite restart, committed-WAL backup/restore/tamper refusal.
- Checkpoint: docs/checkpoints/current/PS_PERSONAL_R04_R05_OWNER_HITL_RESTORE_20261210.md. Full composed Owner UAT, PG01/CR-02, B3/B4/Compensation remains HOLD; no multi-channel.

- 2026-12-10 PG01 read-only preflight on 8969a14a: HOLD (asyncpg available, isolated DSN/opt-in missing, local pg_ctl/initdb/psql unavailable on PATH). No database contact, no DDL. Personal P0 further work stays SQLite/loopback; PG parity NOT_RUN. See PS_PERSONAL_R04_R05_OWNER_HITL_RESTORE_20261210.md.

## 2026-12-10 - Personal R01-R08 frozen-source scoped acceptance
- Parent 2e7b01c1, tree 8a29a13e: R01 3/3, R02 3/3, R03 1/1 real TCP server restart, R04 2/2 real WebSocket HITL approve/deny, R05 2/2 SQL/CAS bundle, R06 2/2 Owner Memory/HTTP summary, R07 5/5 cross-module and signed JWT HTTP; 18/18 selected PASS on same frozen source.
- No observed behavioral RED in these bounded tests, so no production source change. Checkpoint: docs/checkpoints/current/PS_PERSONAL_R01_R08_FROZEN_ACCEPTANCE_20261210.md with 7 JUnit paths, environment and exact open acceptance gates. R08 evidence commit only, not full final acceptance.
- Full composed Owner WebView2/Provider/MCP+restore UAT, broad B3/B4 failures, Compensation Claim, PG01/CR-02, U01-U15/GA01-GA14 remain HOLD/UNVERIFIED. Personal-server-first, B4 HOLD, ENFORCED OFF, no multi-channel, no merge/push/deploy.

## 2026-12-10 - R07 historical failure reconciliation / same-source reproof
- Historical c2e9da61 JUnit: 2209/2257 PASS and 48 FAIL in 24 modules. Compared exact test identifiers; current source 2e7b01c1 / parent checkpoint 13e457ac reproof: 5 former FAIL now 5/5 PASS (DLQ 2, foreign-session 2, duplicate Tool invocation 1), each with current JUnit.
- Remaining 43 historical tests current NOT_RUN; 18 HMAC V2 design RED and 5 S2 mixed-writer explicitly intentional RED at release HOLD must not be silently forced into Personal Server. Other 20 require triage. No current behavioral RED in checked cases; no production edits.
- Checkpoint docs/checkpoints/current/PS_PERSONAL_R07_HISTORICAL_FAILURE_TRIAGE_20261210.md. Continue Personal single-Owner R01-R08 composed acceptance, PG01/CR-02 and broad Server matrix before release. B4 HOLD, ENFORCED OFF.

## 2026-12-10 - Personal composed Owner/Gateway/Provider/Agent/MCP/SQL-CAS
- Parent 616529fd. Actual synthetic 5-Gateway-PID continuous lineage: Owner JWT + mock Provider chat + 2 Task -> restart -> SQL/CAS restore -> JWT Desktop capability registration, MCP stdio Tool + HITL approve/deny -> Task/warning readback and second SQL/CAS bundle. Both process harness receipts PASS on same source; 11 launcher/Gateway/MCP PIDs fully reaped.
- Independent verification: SQL integrity/foreign keys, ZIP CRC/SHA256 and Asset bytes; initial database 1 Owner/2 messages/2 Task, continuing database 1/2/4. Client Owner UI logic JUnit 3/3 PASS. Historical harness input bundle filename mismatch corrected only in ignored test copy. No production behavioral RED.
- Hidden WebView2 automation was blocked by tool safety gate before execution: UNVERIFIED, not product FAIL/PASS. Live Provider, composed Memory, complete B3/B4/PG01/CR-02 remain HOLD. Checkpoint docs/checkpoints/current/PS_PERSONAL_COMPOSED_OWNER_MOCK_MCP_20261210.md. B4 HOLD; ENFORCED OFF; no multi-channel, merge/push/deploy.

## 2026-12-10 - Personal composed R06 Summary continuity after MCP/HITL
- Parent 44121693 (documentation only), production source still 616529fd. Reuse exact Stage B synthetic Owner/MCP-HITL SQL/CAS bundle, run 3 new Gateway PIDs through authenticated Session Summary generate -> SQL readback after restart -> independent SQL/CAS restore/readback. Receipt PASS, source digest unchanged and four Task plus two chat messages and Asset bytes verified.
- Chained 3 ZIP bundle SHA256/CRC and SQLite integrity/FK checks PASS; all 17 test-owned Gateway/launcher/MCP PIDs absent after E2E. No production behavioral RED and no source edits. Checkpoint docs/checkpoints/current/PS_PERSONAL_COMPOSED_SUMMARY_R06_20261210.md.
- WebView2 physical automation safety BLOCKED/UNVERIFIED, live Provider and Owner Memory correction/revoke in this composed dataset still NOT_RUN; full R01-R08/PG01/CR-02/B3/B4 gates remain HOLD, ENFORCED OFF, no multi-channel.
