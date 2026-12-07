# CHECK_POINT_ACTION — assistant Project Work Ledger

Current track: Personal AI Server / PS-COMPLETE-V1 / AOS-2 UAR.
Updated: 2026-12-07 (+07).
Source custody: 300ce84f875976ffa8c1528858efe01e08159f06.
Branch: feature/mod01-s2-server-default-red-first.
Verified historical baseline: 1fda1e6f (189/189 full enumerated B3 regression PASS). Frozen regression source: 6d88ea44 (191/191 PASS). Prior source: 8a3f88b8 (post-commit result grant, 3 new + 6 baseline PASS). Frozen ba1c0f27: SQLite 194/194 PASS at checkpoint 24bc61da. Prior f0877d2c: SQLite 13/194 PASS. Prior 3da9674a: SQLite 23/194 PASS. Historical frozen source: 24128acf (lineage/ResumeClaim epoch and owned capacity recovery; SQLite 194/194 PASS, final receipt). Current frozen source: 0167ddc2 (grant organization continuity; PG 24/73 scoped PASS, full PG attempt timeout; transport 63/63, SQLite 120/194 PASS).
Status: DEVELOPMENT / SINGLE DEVELOPER; PS-00 complete; PS-01 R03 PARTIAL; PS-02 R02 PARTIAL (offline provider and dispatcher scoped PASS); PS-03 R06 PARTIAL (Client selection and signed HTTP scoped PASS); PS-04 R04 partial (shared convergence); UAR-00 DOC VERIFIED; ADR-004 DOC VERIFIED; UAR-01 PARTIAL / 01A scoped PASS / 01B1 scoped PASS / 01B2 scoped PASS / 01B3 PARTIAL; RELEASE HOLD; ENFORCED OFF constraint.

## Current action — read this first
Owner request: "ban thuc hien cac chuoi cong viec tu kiem tra sua loi, va phat trien di dung tu dung lai tai moi buoc nua" (continuous local development, testing and fixing).
Goal: functional single-Owner personal server, not multi-user expansion or release certification. Autonomous local development authorized by [Owner decision](docs/checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md).

**Current Owner direction (2026-12-03):** eliminate independent online DIRECT runtime and converge on existing AgentRuntime. [UAR ADR-003](docs/agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) / [UAR-00 checkpoint](docs/checkpoints/current/AOS2_UAR_ARCHITECTURE_REVIEW_20261203.md). **UAR-01A:** [Agent Chat foundation checkpoint](docs/checkpoints/current/AOS2_UAR01A_AGENT_CHAT_FOUNDATION_20261203.md) — 9 RED→GREEN, 114 confirmed PASS across completed runs (one expanded run timed out; standalone legacy fixture import-order failure noted). Opt-in selection/admission implemented, default OFF. **UAR-01B1:** [Fresh lease checkpoint](docs/checkpoints/current/AOS2_UAR01B1_FRESH_LEASE_FOUNDATION_20261203.md) — atomic taskless lease, renewable SQL fence and cooperative heartbeat, 14 new tests + 40 regression PASS. Runtime activation HOLD. **UAR-01B2:** [Runtime lease integration](docs/checkpoints/current/AOS2_UAR01B2_RUNTIME_LEASE_INTEGRATION_20261203.md) — 14 new + 54 core regression PASS; additional 20 PASS, 3 fixture FAIL and rerun timeout. Internal root-taskless injection only; no activation. **UAR-01B3:** [Persistence fencing checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PERSISTENCE_FENCING_20261203.md) — 19 new + 68 core regression PASS; 12 additional PASS, 7 fixture FAIL, expanded rerun incomplete. Main activation HOLD. **B3 raw writer slice:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_WRITER_AUTHORITY_20261204.md) — 11 new behavioral RED→GREEN; fresh raw writes, exact WAITING replay and unowned continuation CAS predicates. **Renewable Task admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_ADMISSION_20261205.md) — 5 new scoped PASS; atomic root capacity/lease/reservations, exact replay without second runner authority, scoped renewal. **Renewable Task finish/WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_FINISH_20261205.md) — 7 new contract RED→GREEN + 35 regression PASS; atomic release receipt and normalized checkpoint. **Renewable ResumeClaim SQL:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_RESUME_CLAIM_20261205.md) — 4 new + 10 regression PASS; next generation, capacity and claim CAS in one UoW, replay no runner authority. **Lineage activation/release:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LINEAGE_ACTIVATION_20261206.md) — 3 RED→GREEN plus actual delegated Fork PASS; scoped SQL only. **Marked-source admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_MARKED_SOURCE_20261206.md) — 2 RED→GREEN, Fork control PASS, 2 negative + 19 regression PASS. **Marked Retry chain:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_MARKED_RETRY_CHAIN_20261206.md) — marker-only Fork seed fingerprint and identity-only Retry replay 2 RED→GREEN + 10 regression PASS. **Descendant WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DESCENDANT_WAITING_20261206.md) — 4 RED→GREEN, 1 rollback + 8 root regression PASS. **Lineage-aware ResumeClaim:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DESCENDANT_RESUME_CLAIM_20261206.md) — 3 RED→GREEN + 2 controls + 4 root regression PASS. **Exact resume receipt:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXACT_RESUME_RECEIPT_20261206.md) — 2 RED→GREEN + 9 regression PASS. **Task projection/writer lease fencing:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_TASK_PROJECTION_FENCE_20261206.md) — 6 RED→GREEN, 9 new + 7 regression PASS (split rerun after timeout); raw outcome/snapshot authority remains open. **Raw R6 outcome/identity:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_R6_OUTCOME_20261206.md) — 8 RED→GREEN + 4 regression PASS. **Pending snapshot authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PENDING_SNAPSHOT_20261206.md) — 3 RED→GREEN + 1 positive + 2 regression PASS. **Released resume reproof:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RELEASED_RESUME_REPROOF_20261206.md) — 2 RED→GREEN (clean exit 0), 6 regression PASS markers (Host timeout after pytest summary). **Owned Task runtime runner:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_OWNED_RUNTIME_HANDOFF_20261206.md) — 7 RED→GREEN + 2 controls + 14 taskless regression PASS; **Durable single-use runner:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_SINGLE_USE_RUNNER_20261206.md) — 4 new + 9 owned runtime regression PASS; **Owned pre-start:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_OWNED_PRESTART_HANDOFF_20261206.md) — 5 new + 19 supervisor/R7-G regression PASS; **Inference/usage fencing:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_INFERENCE_ACCOUNTING_FENCE_20261206.md) — 3 new + 9 runtime regression PASS; R5-B rerun 9 PASS with canonical model registration; **Owned ResumeClaim pre-ACK:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RESUME_PREACK_20261206.md) — 4 new + 13 R7 regression PASS; **Root runtime admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ROOT_RUNTIME_ADMISSION_20261206.md) — 5 new + 10 regression PASS; **Exact context seed:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXACT_CONTEXT_SEED_20261206.md) — 6 scoped PASS; expanded SQL run timeout; **Direct preparation authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DIRECT_PREPARATION_AUTHORITY_20261206.md) — 4 new + 38 architecture/B2 regression PASS; expanded SQL jobs timed out; **Immutable seed receipt:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_IMMUTABLE_RUNNER_SEED_20261206.md) — 5 new + 4 regression PASS; **Runner principal snapshot:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RUNNER_PRINCIPAL_SNAPSHOT_20261206.md) — 5 new + 9 root/pre-ACK regression PASS; **Runtime-local preparation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LOCAL_PREPARATION_OWNERSHIP_20261206.md) — 5 new PASS; pre-ACK cancellation SQLite lock observed, isolated rerun PASS; **Heartbeat drain:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_HEARTBEAT_DRAIN_20261206.md) — 2 new + 4 regression PASS; **Awaited preparation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_AWAITED_PREPARATION_20261206.md) — 3 new + 4 regression PASS; **Live grant revalidation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LIVE_GRANT_REVALIDATION_20261206.md) — 8 new + 12 regression PASS; **Compensation claim:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_COMPENSATION_CLAIM_20261206.md) — 3 new + 19 regression PASS (11 additional on b69a3893); **Post-inference grant:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POST_INFERENCE_GRANT_20261206.md) — 2 new PASS; **Runtime publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RESULT_PUBLICATION_20261206.md) — 3 new + 3 regression PASS; **Explicit fixture authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXPLICIT_FIXTURE_AUTHORITY_20261206.md) — 3 new + 3 regression PASS; **Regression matrix:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_REGRESSION_MATRIX_20261206.md) — 189/189 frozen-source regression PASS (41 files, 0 pending); **Claimed runner raw publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_PUBLICATION_PARITY_20261206.md) — 7 new + 9 regression PASS; **Publication payload proof:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PUBLICATION_PAYLOAD_BINDING_20261206.md) — 2 new + 12 regression PASS; **Root preclaim publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ROOT_PRECLAIM_PUBLICATION_20261206.md) — 2 new + 4 regression PASS; **Admission publication mode:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ADMISSION_PUBLICATION_MODE_20261206.md) — 6 new + 9 regression PASS; **Retry replay correction:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RETRY_REPLAY_AUTHORITY_NORMALIZATION_20261206.md) — 2 RED to GREEN + 5 regression PASS; **Historical WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_HISTORICAL_WAITING_MODE_20261206.md) - 2 RED to GREEN + 10 regression PASS; supplemental R9-C 6/6 PASS. **Frozen regression:** 6d88ea44, 191/191 PASS. **Post-commit result grant:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POST_COMMIT_RESULT_GRANT_20261206.md) - 2 RED to GREEN + 1 control + 6 regression PASS. **PostgreSQL:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POSTGRES_RENEWABLE_PARITY_20261206.md) - 4/4 scoped renewable SQL parity PASS, cluster cleanup verified. **Transport/PG grant:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_TRANSPORT_PG_GRANT_20261206.md) - ASGI and TCP each 2 RED to GREEN + 2 controls PASS; 13 regression PASS; PG grant/epoch/lock-order scoped 6/6 PASS, cleanup verified. **Cross-path/transport acceptance:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_CROSS_PATH_TRANSPORT_20261207.md) - 12 behavioral RED to GREEN across lock upgrade and egress; PG grant/TCP 13/13, transport 51/51, current SQLite 13/194 PASS. **R12/ABA/live egress:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_R12_ABA_LIVE_EGRESS_20261207.md) - 8 behavioral RED to GREEN, PG/TCP 53/53, transport 61/61, SQLite 23/194 PASS at 3da9674a. **Lineage/ResumeClaim ABA and recovery:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LINEAGE_RESUME_EPOCH_RECOVERY_20261207.md) - 11 behavioral RED to GREEN including 3 descendant, 3 resume, 5 capacity; PG/TCP 70/70, transport 61/61 on 24128acf. **Next:** complete superseding frozen-source regression after [grant organization continuity](docs/checkpoints/current/AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md): 3 behavioral RED to GREEN, 24/73 PG scoped PASS (49 without verdict after full-run timeout), transport 63/63, SQLite 120/194 PASS (74 without confirmed verdict); split PG serially and finish SQLite on 0167ddc2; historical 24128acf SQLite 194/194, PG/TCP 70/70, transport 61/61 preserved. Historical Alembic-head assertion outside matrix; keep B4 HOLD; B4/B5 before activation; ENFORCED OFF. UAR-02..08 pending. The PS backlog below is carry-forward, not current execution order; MCP structured result, Skill revoke, replay migrate to UAR-03. No source changes in UAR-00.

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
