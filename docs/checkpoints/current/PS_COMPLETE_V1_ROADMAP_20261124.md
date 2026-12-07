# PS-COMPLETE-V1: Personal AI Server roadmap
Version 2.1 | 2026-12-06 (+07) | DEVELOPMENT / SINGLE DEVELOPER / RELEASE HOLD
Source custody: 300ce84f875976ffa8c1528858efe01e08159f06.
[Owner goal](PROJECT_PERSONAL_SERVER_FIRST_20261119.md) | [PS-00 baseline](PS_COMPLETE_V1_PS00_BASELINE_20261124.md)

## Active priority override — AOS-2 UAR
Owner approved eliminating independent online DIRECT runtime. [UAR ADR-003](../../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) and [UAR-00 checkpoint](AOS2_UAR_ARCHITECTURE_REVIEW_20261203.md) define convergence under PS-COMPLETE-V1. PS goals and prior evidence remain valid; UAR is the current dependency order for affected work, not a replacement roadmap. No independent DIRECT feature investment except safety/compatibility fixes.

| UAR phase | PS alignment | Status |
|---|---|---|
| UAR-00 docs | R08 | DOC VERIFIED; no runtime PASS |
| UAR-01 Agent chat / lease | PS-01 R03 | PARTIAL; [01A scoped PASS](AOS2_UAR01A_AGENT_CHAT_FOUNDATION_20261203.md); 01B PARTIAL / 01B3 PARTIAL |
| UAR-01A selection / admission | PS-01 R03 | 9 RED→GREEN; 114 confirmed PASS across completed runs; opt-in default OFF |
| UAR-01B durable execution lease / heartbeat | PS-01 R03 | PARTIAL; [01B1 scoped PASS](AOS2_UAR01B1_FRESH_LEASE_FOUNDATION_20261203.md); runtime activation HOLD |
| UAR-01B2 runtime integration | PS-01 R03 | [Scoped PASS](AOS2_UAR01B2_RUNTIME_LEASE_INTEGRATION_20261203.md); 14 new + 54 core regression PASS; activation HOLD |
| UAR-01B3 persistence / WAITING / Task | PS-01 R03 | [PARTIAL; scoped verified](AOS2_UAR01B3_PERSISTENCE_FENCING_20261203.md); 19 new + 68 core regression PASS at B3 base; [raw writer slice](AOS2_UAR01B3_RAW_WRITER_AUTHORITY_20261204.md) 11 RED→GREEN; [renewable root Task admission](AOS2_UAR01B3_RENEWABLE_TASK_ADMISSION_20261205.md) 5 new scoped PASS; [Task finish/WAITING](AOS2_UAR01B3_RENEWABLE_TASK_FINISH_20261205.md) scoped PASS; [root ResumeClaim SQL](AOS2_UAR01B3_RENEWABLE_RESUME_CLAIM_20261205.md) scoped PASS; [lineage activation SQL](AOS2_UAR01B3_LINEAGE_ACTIVATION_20261206.md) 4 scoped PASS; [marked-source admission](AOS2_UAR01B3_MARKED_SOURCE_20261206.md) scoped PASS; [marked Retry chain](AOS2_UAR01B3_MARKED_RETRY_CHAIN_20261206.md) 2 new + 10 regression PASS; [descendant WAITING](AOS2_UAR01B3_DESCENDANT_WAITING_20261206.md) 5 new + 8 root regression PASS; [lineage ResumeClaim](AOS2_UAR01B3_DESCENDANT_RESUME_CLAIM_20261206.md) 5 new + 4 root regression PASS; [exact resume receipt](AOS2_UAR01B3_EXACT_RESUME_RECEIPT_20261206.md) 2 new + 9 regression PASS; [Task projection/writer lease fencing](AOS2_UAR01B3_TASK_PROJECTION_FENCE_20261206.md) 9 new + 7 regression PASS across split runs; [raw R6 outcome/identity](AOS2_UAR01B3_RAW_R6_OUTCOME_20261206.md) 8 new + 4 regression PASS; [pending snapshot authority](AOS2_UAR01B3_PENDING_SNAPSHOT_20261206.md) 4 new + 2 regression PASS; [released resume reproof](AOS2_UAR01B3_RELEASED_RESUME_REPROOF_20261206.md) 2 clean GREEN + 6 regression PASS markers (Host timeout); [owned Task runner](AOS2_UAR01B3_OWNED_RUNTIME_HANDOFF_20261206.md) 9 new + 14 taskless regression PASS; [single-use Task runner](AOS2_UAR01B3_SINGLE_USE_RUNNER_20261206.md) 4 new + 9 regression PASS; [owned pre-start](AOS2_UAR01B3_OWNED_PRESTART_HANDOFF_20261206.md) 5 new + 19 regression PASS; [inference/usage fence](AOS2_UAR01B3_INFERENCE_ACCOUNTING_FENCE_20261206.md) 3 new + 9 regression PASS; R5-B rerun 9 PASS; [owned resume pre-ACK](AOS2_UAR01B3_RESUME_PREACK_20261206.md) 4 new + 13 regression PASS; [root runtime admission](AOS2_UAR01B3_ROOT_RUNTIME_ADMISSION_20261206.md) 5 new + 10 regression PASS; [exact context seed](AOS2_UAR01B3_EXACT_CONTEXT_SEED_20261206.md) 6 scoped PASS; [direct preparation](AOS2_UAR01B3_DIRECT_PREPARATION_AUTHORITY_20261206.md) 4 new + 38 regression PASS; [immutable runner seed](AOS2_UAR01B3_IMMUTABLE_RUNNER_SEED_20261206.md) 5 new + 4 regression PASS; [runner principal snapshot](AOS2_UAR01B3_RUNNER_PRINCIPAL_SNAPSHOT_20261206.md) 5 new + 9 regression PASS; [local preparation ownership](AOS2_UAR01B3_LOCAL_PREPARATION_OWNERSHIP_20261206.md) 5 new PASS; [heartbeat drain](AOS2_UAR01B3_HEARTBEAT_DRAIN_20261206.md) 2 new + 4 regression PASS; [awaited preparation](AOS2_UAR01B3_AWAITED_PREPARATION_20261206.md) 3 new + 4 regression PASS; [live grant revalidation](AOS2_UAR01B3_LIVE_GRANT_REVALIDATION_20261206.md) 8 new + 12 regression PASS; [compensation claim](AOS2_UAR01B3_COMPENSATION_CLAIM_20261206.md) 3 new + 19 regression PASS (11 additional on b69a3893); [post-inference grant](AOS2_UAR01B3_POST_INFERENCE_GRANT_20261206.md) 2 new PASS; [runtime publication](AOS2_UAR01B3_RESULT_PUBLICATION_20261206.md) 3 new + 3 regression PASS; [explicit fixture authority](AOS2_UAR01B3_EXPLICIT_FIXTURE_AUTHORITY_20261206.md) 3 new + 3 regression PASS; [regression matrix](AOS2_UAR01B3_REGRESSION_MATRIX_20261206.md) 189/189 frozen-source regression PASS (41 files, 0 pending); [claimed raw publication](AOS2_UAR01B3_RAW_PUBLICATION_PARITY_20261206.md) 7 new + 9 regression PASS; [publication payload proof](AOS2_UAR01B3_PUBLICATION_PAYLOAD_BINDING_20261206.md) 2 new + 12 regression PASS; [root preclaim](AOS2_UAR01B3_ROOT_PRECLAIM_PUBLICATION_20261206.md) 2 new + 4 regression PASS; [admission publication mode](AOS2_UAR01B3_ADMISSION_PUBLICATION_MODE_20261206.md) 6 new + 9 regression PASS; [retry replay correction](AOS2_UAR01B3_RETRY_REPLAY_AUTHORITY_NORMALIZATION_20261206.md) 2 RED to GREEN + 5 regression PASS; historical full enumerated B3 regression PASS at 1fda1e6f; [historical WAITING](AOS2_UAR01B3_HISTORICAL_WAITING_MODE_20261206.md) 2 RED to GREEN + 10 regression PASS at 6d88ea44; supplemental R9-C 6/6 PASS; 191/191 frozen B3 PASS at 6d88ea44; [post-commit result grant](AOS2_UAR01B3_POST_COMMIT_RESULT_GRANT_20261206.md) 3 new + 6 regression PASS at 8a3f88b8; [PostgreSQL SQL parity](AOS2_UAR01B3_POSTGRES_RENEWABLE_PARITY_20261206.md) 4/4 scoped PASS; [transport/PG grant](AOS2_UAR01B3_TRANSPORT_PG_GRANT_20261206.md) ASGI/TCP 8/8 + 13 related regression + PG 6/6 scoped PASS; frozen SQLite 194/194 at ba1c0f27; [cross-path/transport](AOS2_UAR01B3_CROSS_PATH_TRANSPORT_20261207.md) 12 RED to GREEN, transport 51/51 and PG/TCP 13/13 PASS, SQLite 13/194 at f0877d2c; [R12/ABA/live egress](AOS2_UAR01B3_R12_ABA_LIVE_EGRESS_20261207.md) 8 RED to GREEN, PG/TCP 53/53 and transport 61/61, SQLite 23/194 at 3da9674a; [lineage/ResumeClaim ABA and recovery](AOS2_UAR01B3_LINEAGE_RESUME_EPOCH_RECOVERY_20261207.md) 11 RED to GREEN, PG/TCP 70/70, transport 61/61 on frozen 24128acf; historical final SQLite regression 194/194 PASS (43 files); [grant organization continuity](AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md) 3 RED to GREEN, current 0167ddc2 PG 24/73, transport 63/63, SQLite 191/194; full PG timeout; finish frozen regression NEXT |
| UAR-01B4-B5 dispatch and recovery | PS-01 R03 | Pending B3 parity; activation HOLD |
| UAR-02 Context / Memory | PS-03 R06 | Pending |
| UAR-02A Goal System | PS-03 R06, PS-05 R05 | Pending; durable CRUD/evidence/context |
| UAR-02B User/Session restrictions | PS-03 R06 | Pending; versioned user decisions |
| UAR-03 Capability / Skill / MCP / HITL | PS-04 R04 | Pending; structured result, revoke, replay |
| UAR-03A Tool Risk Scanner | PS-04 R04 | Pending; advisory reports |
| UAR-03B HITL V2 | PS-04 R04, PS-06 R01 | Pending; three modes, Owner consent |
| UAR-03C Durable approvals | PS-04 R04, PS-05 R05 | Pending; replay/cancel/reconnect |
| UAR-04 Canonical turn / SSE | PS-05 R05, PS-02 R02 | Pending |
| UAR-05 Routing cutover | PS-01/02 | Pending parity gates |
| UAR-06 Client | PS-06 R01 | Pending |
| UAR-07 Remove DIRECT | PS-01/04 | Pending zero-bypass and regression proof |
| UAR-08 Acceptance | PS-07 R07 | Pending |

ENFORCED OFF, release HOLD; SQLite first; retain offline and existing Agent definitions pending separate decisions. Prior next-action headings below are historical, not current work priority.

**Approved ADR-004 extension:** [Goal / Risk / HITL V2](../../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) | [checkpoint](AOS2_ADR004_GOAL_RISK_HITL_20261203.md). UAR-01B3 remains PARTIAL; UAR-02A/B and UAR-03A/B/C are additive child slices. UAR-05 requires parity and affected GA gates; UAR-08 requires U01-U15 and GA01-GA14. No bypass of existing authorization. Parent PS goals and evidence retained.

## Goal ledger
- R01: Single Owner boot/login/shutdown and usable Client.
- R02: Real Provider chat, stream/history/recovery.
- R03: Agent version/disable and Task run/cancel/recovery.
- R04: Tool/Skill/MCP/HITL with correct authority/result.
- R05: Canonical SQL/CAS persistence and restore.
- R06: Context/Memory provenance, selection and correction.
- R07: Exact candidate regression, real E2E, independent review.
- R08: Local commit, checkpoint and clean worktree per slice.
Product remains PARTIAL; no release certification.

## Sequence and acceptance
| Stage | Work | Exit evidence |
|---|---|---|
| PS-00 | Custody, manifest, docs, authority | Exact local commits, clean status |
| PS-01 | P1-08C B, admission, versioning, disable, lifecycle, cancel/retry, recovery, budget | 13 RED fixed, 5 controls retained, signed HTTP and revoke race |
| PS-02 | Embedding cleanup, provider contracts, deadline, G0-G6, Ollama/Gemini/OpenAI, usage | Supported real capabilities, safe failure/egress |
| PS-03 | Context window, compaction, summary, provenance, memory retrieval/correction/selection | Transcript retained; explicit authorization |
| PS-04 | Capability/Tool/MCP/Skill/HITL, result/replay/budget | Actual multi-step task, approve/deny, no duplicate effects |
| PS-05 | Migration, turn/Task/CAS, multimodal, commit/SSE, backup/restore | Exact SQL/CAS edges and restored bytes |
| PS-06 | Auth/chat, Agent Studio, Task/Skill/Tool/Memory/Asset/Provider UI, diagnostics | Physical Client workflows |
| PS-07 | Full regression, architecture/security, TCP/WS/provider/restart/backup, review | Exact candidate and explicit release gate |

Dependency order PS-00 -> 01 -> 02 -> 03 -> 04 -> 05 -> 06 -> 07; safe read-only discovery may parallelize. SQLite personal first, retain PostgreSQL and Legacy compatibility. Reuse existing UoW, policies and runtimes. No broad rewrite.

## Historical next action (2026-11-24): PS-01.01 P1-08C Phase B
Trace all Task callers, reuse history predicates, distinguish raw internal lookup, Owner-scoped read and transactional mutation authority. Development scope authorized; RED-first, signed isolated HTTP, revoke race and regression. Historical A01-A10: 13 FAIL/5 PASS.

## 2026-11-25 progress
[Continuation checkpoint](PS_COMPLETE_V1_CONTINUATION_20261125.md): PS-01.01 design traced; canonical production scope unresolved. PS-02.01 independent RED 2 FAIL/3 PASS; neither stage has exited. Owner authorizes autonomous continuation within applicable scope.

[Signed HTTP RED](PS_COMPLETE_V1_SIGNED_HTTP_RED_20261125.md): Task mismatch/orphan/inactive returned HTTP 200; embedding regression 2 FAIL/37 PASS. Production scope and release remain HOLD.

[Owner development authority decision](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md): canonical Issue prerequisite superseded for local development; release gates unchanged. Earlier HOLD entries above are historical.

[Development fixes](PS_COMPLETE_V1_DEVELOPMENT_FIXES_20261125.md): 58 targeted PASS; commits 4f45e25b and b6c71cf8; legacy regression timeout and revoke fixture setup remain open.

[Cancel authority and compatibility](PS_COMPLETE_V1_CANCEL_AUTHORITY_20261125.md): source e5fc9752; behavioral RED fixed, 42 selected PASS. Next public start/execute admission and remaining mutation paths. No stage exit yet.

[Start/Execute admission](PS_COMPLETE_V1_START_ADMISSION_20261125.md): 4727fd0c, 7 selected PASS (8 scenarios in aggregate); duplicate/TBO receipt pending, remaining mutation authority and lifecycle open.

[Start verification and branch authority](PS_COMPLETE_V1_BRANCH_AUTHORITY_20261125.md): duplicate/TBO follow-up 2 PASS; Discard/Adopt/Aggregate writer fix 39feb998, dynamic verification blocked by host timeouts. Fork/Retry and lifecycle remain open.

[Branch verification and Fork/Retry scope](PS_COMPLETE_V1_FORK_RETRY_SCOPE_20261125.md): 14 architecture PASS; 3 SQLite denial cases observed PASS, overall run timeout; Fork/Retry replay/consume 0bf56f2b: 21 architecture PASS + 1 SQLite Fork positive/replay PASS; other SQL controls pending. Activation and lifecycle open.

[Branch activation authority](PS_COMPLETE_V1_BRANCH_ACTIVATION_20261125.md): f5b9759c; 30 architecture PASS (6 RED -> GREEN) and 1 real SQLite Fork revoke/restore replay PASS. Next Agent lifecycle/versioning, remaining SQL/HTTP/PG and independent review open.

[Agent version selection foundation](PS_COMPLETE_V1_AGENT_SELECTION_20261125.md): b6c91f1a, 2 RED -> GREEN, 19 selected PASS. Migration 33c source only. Selection admission/disable integration and lifecycle remain open.

[Explicit selected Task admission](PS_COMPLETE_V1_SELECTED_TASK_ADMISSION_20261125.md): b5569cf4, behavioral RED -> GREEN, 13 selected PASS; new root Task pins physical ID with revision/enable fence, legacy direct-ID unchanged. Physical disable and lifecycle remain open.

[Physical Agent admission disable](PS_COMPLETE_V1_PHYSICAL_AGENT_DISABLE_20261125.md): 7075746f, management missing RED and disabled Join behavioral RED -> GREEN; 21 pre-Join PASS, 10 final targeted PASS. Migration 33d source only. New Task/Session admission scoped; Chat/Capability/Workflow and recovery open.

[Chat and Capability Agent disable](PS_COMPLETE_V1_AGENT_EXECUTION_DISABLE_20261125.md): 50e446f3, 4 RED -> GREEN, 93 selected PASS. Shared SQL guard at inspected new-execution paths; lifecycle/recovery, transport and continuation evidence remain open.

[Cold Task start and Session restore](PS_COMPLETE_V1_COLD_TASK_START_20261125.md): 54ed9b07, behavioral RED -> GREEN, 10 selected PASS. Owner-scoped ASSIGNED start and Session restore; interrupted execution and orphan RUNNING recovery open.

[Durable lifecycle chain](PS_COMPLETE_V1_DURABLE_LIFECYCLE_20261125.md): bafa77cf, fdaa43d8, d7c9f9dc, 2e97710f. Root dispatch/Session/Execution readback and shutdown regression scoped proof; interrupted execution recovery remains active.

[Recovery and Provider egress](PS_COMPLETE_V1_RECOVERY_PROVIDER_EGRESS_20261125.md): 3a5ef36e standalone H1-A 9 PASS; e36f0848 Gemini G3 RED -> GREEN, 114 offline PASS; 6fa163ac personal HTTP 38 PASS. R03 partial (fresh lease and replay authority gaps); PS-02 active, no external egress.

[Provider public errors and Gemini file operations](PS_COMPLETE_V1_PROVIDER_ERRORS_FILES_20261125.md): 1fee361f public failure sanitization and 174 PASS; 3e127c79 scoped File GET/DELETE, status and privacy, 63 PASS. R02 partial; actual Provider not tested, R03 lease gap remains.

[Dispatcher and Memory readback](PS_COMPLETE_V1_DISPATCH_MEMORY_READ_20261125.md): 19692409 shared cleanup 31 PASS; 180bc9bc explicit Owner Session Memory list/detail 70 PASS. PS-03 active; no automatic model visibility or new mutation authority. R02/R03/R06 partial.

[Memory lifecycle and Client management](PS_COMPLETE_V1_MEMORY_LIFECYCLE_CLIENT_20261203.md): 292da838 additive 33e correction/revocation, 14/34/1 scoped PASS; 356730af Client panel 27 PASS. R06 partial; explicit Memory selection/model visibility and physical acceptance remain.

[DIRECT Memory selection](PS_COMPLETE_V1_MEMORY_SELECTION_20261203.md): a14b5ffb explicit revision-pinned reference selection 42 PASS. R06 partial; Client submit integration and signed composed proof remain. No automatic retrieval, Agent/tools on selected turns or actual Provider acceptance.

[Client Memory selection and signed HTTP acceptance](PS_COMPLETE_V1_CLIENT_MEMORY_SELECTION_20261203.md): 64ab6163 Client one-turn selection 56 PASS; 85abcbaf signed HTTP/SQLite composed selected turn 1 PASS. R06 partial, scoped development proof; next PS-04. Physical and external acceptance remain unverified.

[MCP tool result status](PS_COMPLETE_V1_MCP_RESULT_STATUS_20261203.md): 1e625fb2 correct error outcome on both adapters, 26 PASS incl real stdio. R04 partial; registration/lifecycle and HITL/replay remain.

[Connection and HITL cleanup](PS_COMPLETE_V1_CONNECTION_HITL_20261203.md): 512809fd expired transport lifecycle 57 PASS; e62c6319 cancellable HITL 28 PASS and TCP/SQLite approve/deny 3 PASS after fixture reconciliation. R04 partial; physical reconnect, Skill, result/replay and composed cancellation remain.

[WS expiry/reconnect and registration ownership](PS_COMPLETE_V1_WS_RECONNECT_20261203.md): e9bc75b0 physical expiry/explicit reconnect 35 PASS; a63b30e2 WS registration ownership and exceptional cleanup 16 PASS. R04 partial; automatic reconnect unverified; next MCP structured result, Skill revoke and durable replay.

## Per-slice protocol
Inspect HEAD/index/status and current authority; trace root cause, scope and rollback; test before/after. Record changed paths, exact SHA, commands, results, limitations and next action. Update ledger/checkpoint and commit explicit paths locally. Verify clean status. Label unresolved custody WIP/HOLD, never weaken tests. No push/merge/deploy, real migration, paid egress or ENFORCED activation without separate authority.

Deferred: multi-tenant, distributed workers, AIC/AAT/TBO expansion, marketplace, game expansion, HMAC-v2/KMS activation, broad PG multiworker, AOS-2 rewrite, UI framework replacement. Preserve safeguards.
