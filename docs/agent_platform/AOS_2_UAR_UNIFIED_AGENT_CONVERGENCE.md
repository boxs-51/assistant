# AOS-2 UAR — Unified online Agent Runtime
ID: AOS-2-UAR-ADR-003 | v1.0 | 2026-12-03 (+07)
Baseline: 2508b6f02a1f545dcd597cb3a9fea8d0b2ba9230
Status: OWNER-APPROVED DIRECTION / detailed design PROPOSED / UAR-00 DOCS ONLY / RELEASE HOLD / ENFORCED OFF.

**2026-12-03 approved extension:** [ADR-004: Session Goal, Risk Scanner and HITL V2](AOS_2_GOAL_RISK_HITL_V2.md) adds Goal-driven context, advisory scanning and Owner-controlled consent. It extends, not replaces, the convergence invariants. UAR-02A/B and UAR-03A/B/C are required child slices; GA01-GA14 augment U01-U15. No runtime behavior changed.

**Development implementation slice:** [UAR-01A checkpoint](../checkpoints/current/AOS2_UAR01A_AGENT_CHAT_FOUNDATION_20261203.md) records opt-in LEGACY personal AGENT server default/admission and route binding, 9 RED→GREEN and scoped regression. New setting defaults false; no runtime cutover or ENFORCED activation. UAR-01B lease and fencing remain open; baseline audit below is historical.

**UAR-01B1 development slice:** [Fresh lease foundation](../checkpoints/current/AOS2_UAR01B1_FRESH_LEASE_FOUNDATION_20261203.md) implements atomic root taskless lease creation, renewable provenance-bound checkpoint/terminal fences and cooperative heartbeat (14 new + 40 regression PASS). Runtime integration, complete mutation/dispatch fencing, Task/WAITING and recovery parity remain open; no activation or change to R12 exact-expiry semantics.

**UAR-01B2 development slice:** [Runtime lease integration](../checkpoints/current/AOS2_UAR01B2_RUNTIME_LEASE_INTEGRATION_20261203.md) composes existing AgentRuntime and Supervisor with B1 heartbeat, atomic admission, fenced checkpoint/terminal and cancellation drain (14 new + 54 core regression PASS). Internal taskless-only injection; main unchanged, Tool dispatch HOLD. B3 transactional mutation/WAITING/Task, B4 dispatch and B5 recovery remain open. Additional regression fixture failures and timeout recorded in checkpoint.

**UAR-01B3 development slice:** [Persistence fencing](../checkpoints/current/AOS2_UAR01B3_PERSISTENCE_FENCING_20261203.md) integrates fenced projection writes and atomic taskless WAITING, plus TaskBudget provenance and leased transition guard (19 new + 68 core regression PASS). B3 remains partial: raw writers, continuation/renewable Task parity and expanded fixture regression open. Main activation HOLD; B4/B5 pending.

**UAR-01B3 raw writer slice (2026-12-04):** [Raw writer authority and continuation gates](../checkpoints/current/AOS2_UAR01B3_RAW_WRITER_AUTHORITY_20261204.md) extends fresh fence to repository writer APIs, exact WAITING replay and unowned Retry/Fork/Aggregate activation predicates (11 new behavioral RED→GREEN). Positive renewable resume/Task/continuation, broader legacy/R12 writer parity and expanded regression remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 renewable Task admission slice (2026-12-05):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_ADMISSION_20261205.md) implements internal generation-1 root Task lease bound to Branch and TaskBudget incarnation, atomic admission, duplicate replay without runner authority, and scoped renewal (5 new scoped PASS). Task finish/WAITING, positive continuation and runtime integration remain open; B3 PARTIAL; activation HOLD.

**UAR-01B3 renewable Task finish/WAITING slice (2026-12-05):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_FINISH_20261205.md) couples root Task capacity release, normalized WAITING and lease release with RELEASE_EXECUTION receipt; 7 new contract tests and 35 regression PASS. Positive renewable continuation and runtime handoff remain open; B3 PARTIAL; activation HOLD.

**UAR-01B3 renewable root ResumeClaim SQL slice (2026-12-05):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_RENEWABLE_RESUME_CLAIM_20261205.md) mints new generation with normalized R7 claim/capacity/Execution CAS; 4 new + 10 regression PASS. No renewable handoff activation; descendant lease accounting and Retry/Fork/Aggregate pending. B3 PARTIAL; activation HOLD.

**UAR-01B3 lineage activation SQL slice (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_LINEAGE_ACTIVATION_20261206.md) binds Retry/Fork/Aggregate activation CAS to lineage/admission and atomic terminal release; 4 scoped PASS including delegated Fork. Marked-source admission provenance, descendant WAITING/resume, Task writers and owned handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 marked-source admission (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_MARKED_SOURCE_20261206.md) verifies released provenance, derives isolated descendant seed and retains marked aggregate source proof (5 scoped + 19 regression PASS). Marker-only Fork retry/replay and runtime handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 marked Retry chain (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_MARKED_RETRY_CHAIN_20261206.md) reconstructs marker-only Fork seed from immutable receipt and separates Retry identity replay from lease authority. Descendant WAITING/resume and owned handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 descendant WAITING (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_DESCENDANT_WAITING_20261206.md) extends existing atomic release to normalized descendant WAITING (5 scoped + 8 root regression PASS). ResumeClaim and runtime handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 lineage ResumeClaim (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_DESCENDANT_RESUME_CLAIM_20261206.md) preserves activation lineage, reacquires delegated capacity and mints next generation in atomic claim transaction (5 scoped + 4 root regression PASS). Exact receipt binding, projection writers and handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 exact resume receipt (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_EXACT_RESUME_RECEIPT_20261206.md) binds CAS and active continuation lease to the exact claim/marker fingerprint (2 RED→GREEN + 9 regression PASS). Projection and runtime handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 Task projection lease fencing (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_TASK_PROJECTION_FENCE_20261206.md) introduces execution-bound projection fence for root/descendant SQL, separates lifecycle CAS and protects raw ToolCall/Result identity. Raw R6 outcome/pending checkpoint proof and runtime handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 raw R6 outcome/identity (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_RAW_R6_OUTCOME_20261206.md) binds raw ToolCall/Result to locked invocation identity and canonical terminal outcome (8 RED→GREEN + 4 regression PASS). Pending snapshot, released receipt reproof and handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 pending snapshot (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_PENDING_SNAPSHOT_20261206.md) binds REF_BACKED staging and exact R6 snapshots to same SQL transaction (4 new + 2 regression PASS). Released receipt reproof and handoff remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 released resume reproof (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_RELEASED_RESUME_REPROOF_20261206.md) verifies latest consumed resume receipt after release (2 clean GREEN + 6 regression PASS markers, Host timeout). Owned runtime handoff remains open. B3 PARTIAL; activation HOLD.

**UAR-01B3 owned Task runner (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_OWNED_RUNTIME_HANDOFF_20261206.md) integrates explicit renewable lease with supervised loop, full projection/heartbeat fence and atomic lifecycle release (9 new + 14 taskless regression PASS). Pre-start, ResumeClaim preparation and inference/usage fencing remain open. B3 PARTIAL; activation HOLD.

**UAR-01B3 single-use Task runner (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_SINGLE_USE_RUNNER_20261206.md) — durable generation/revision runner claim, 4 new + 9 owned runner regression PASS; pre-start and accounting gates remain open.

**UAR-01B3 owned pre-start (2026-12-06):** [Checkpoint](../checkpoints/current/AOS2_UAR01B3_OWNED_PRESTART_HANDOFF_20261206.md) — reserve-before-activation and exact cancellation compensation, 5 new + 19 regression PASS; ResumeClaim pre-ACK and accounting remain open.

**UAR-01B3 inference accounting (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_INFERENCE_ACCOUNTING_FENCE_20261206.md) — scoped 12 PASS; legacy fixture regression open; ResumeClaim pre-ACK RED; B4 HOLD.

**UAR-01B3 owned ResumeClaim pre-ACK (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_RESUME_PREACK_20261206.md) — 17 scoped PASS; readiness callback only, transport activation HOLD. Accounting R5-B rerun 9 PASS with canonical UoW registration.

**UAR-01B3 root Task runtime (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_ROOT_RUNTIME_ADMISSION_20261206.md) — 15 scoped PASS; internal opt-in, activation HOLD.

**UAR-01B3 exact context seed (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_EXACT_CONTEXT_SEED_20261206.md) — 6 scoped PASS; immutable generation-bound seed and full regression remain open.

**UAR-01B3 direct preparation authority (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_DIRECT_PREPARATION_AUTHORITY_20261206.md) — 4 new + 38 regression PASS; expanded SQL regression incomplete; B4 and activation HOLD.

**UAR-01B3 immutable runner seed (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_IMMUTABLE_RUNNER_SEED_20261206.md) — 5 new + 4 regression PASS, generation-bound active receipt; identity/local ownership open.

**UAR-01B3 runner principal snapshot (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_RUNNER_PRINCIPAL_SNAPSHOT_20261206.md) — 5 new + 9 root/pre-ACK regression PASS; live grant and local ownership separate.

**UAR-01B3 local preparation ownership (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_LOCAL_PREPARATION_OWNERSHIP_20261206.md) — 5 new scoped PASS; transient SQLite cancellation lock unresolved; B4 and activation HOLD.

**UAR-01B3 heartbeat drain (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_HEARTBEAT_DRAIN_20261206.md) — 2 new + 4 regression PASS; controlled renewal interruption fixed.

**UAR-01B3 awaited preparation (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_AWAITED_PREPARATION_20261206.md) — 3 new + 4 regression PASS; live grant open.

**UAR-01B3 live grant revalidation (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_LIVE_GRANT_REVALIDATION_20261206.md) — 8 new + 12 regression PASS; PostgreSQL epoch and provider dispatch unverified.

**UAR-01B3 compensation claim (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_COMPENSATION_CLAIM_20261206.md) — 3 new + 19 regression PASS (11 additional on b69a3893); compensation cannot authorize inference/accounting.

**UAR-01B3 post-inference grant (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_POST_INFERENCE_GRANT_20261206.md) — 2 scoped PASS; incurred usage preserved before grant denial.

**UAR-01B3 runtime publication (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_RESULT_PUBLICATION_20261206.md) — 3 new + 3 regression PASS; locked response/COMPLETED publication; external delivery open.

**UAR-01B3 explicit fixture authority (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_EXPLICIT_FIXTURE_AUTHORITY_20261206.md) — 3 new + 3 regression PASS; default store fail-closed.

**UAR-01B3 current-source regression (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_REGRESSION_MATRIX_20261206.md) — 189/189 historical frozen-source regression PASS at 1fda1e6f (41 files, 0 pending on that source); [Historical WAITING](../checkpoints/current/AOS2_UAR01B3_HISTORICAL_WAITING_MODE_20261206.md) 2 RED to GREEN + 10 regression PASS at 6d88ea44; supplemental R9-C 6/6 PASS; 191/191 frozen B3 PASS at 6d88ea44; [post-commit result grant](../checkpoints/current/AOS2_UAR01B3_POST_COMMIT_RESULT_GRANT_20261206.md) 3 new + 6 regression PASS at 8a3f88b8; [isolated PostgreSQL SQL parity](../checkpoints/current/AOS2_UAR01B3_POSTGRES_RENEWABLE_PARITY_20261206.md) 4/4 PASS; [transport/PG grant](../checkpoints/current/AOS2_UAR01B3_TRANSPORT_PG_GRANT_20261206.md) ASGI/TCP 8/8 + 13 related regression + PG 6/6 scoped PASS at ba1c0f27; frozen SQLite 194/194 PASS at ba1c0f27; [cross-path/transport acceptance](../checkpoints/current/AOS2_UAR01B3_CROSS_PATH_TRANSPORT_20261207.md) 12 RED to GREEN, 51 transport + 13 PG/TCP PASS at f0877d2c, SQLite 13/194 scoped PASS; [R12/ABA/live egress](../checkpoints/current/AOS2_UAR01B3_R12_ABA_LIVE_EGRESS_20261207.md) 8 behavioral RED to GREEN, PG/TCP 53/53 and transport 61/61, SQLite 23/194 at 3da9674a; [lineage/ResumeClaim ABA and recovery](../checkpoints/current/AOS2_UAR01B3_LINEAGE_RESUME_EPOCH_RECOVERY_20261207.md) 11 behavioral RED to GREEN, PG/TCP 70/70 and transport 61/61 on frozen 24128acf; final SQLite regression 194/194 PASS (43 files, 65 batches); B3 enumerated regression gate PASS, broader acceptance PARTIAL; B4 HOLD. [Grant organization continuity](../checkpoints/current/AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md) supersedes source with 0167ddc2: 3 RED to GREEN, PG 24/73, transport 63/63, SQLite 120/194; full PG timeout, current matrix incomplete.

**UAR-01B3 claimed raw publication (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_RAW_PUBLICATION_PARITY_20261206.md) — 7 new + 9 regression PASS; unclaimed admission authority open.

**UAR-01B3 publication payload proof (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_PUBLICATION_PAYLOAD_BINDING_20261206.md) — 2 new + 12 regression PASS; exact payload fingerprint.

**UAR-01B3 root preclaim publication (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_ROOT_PRECLAIM_PUBLICATION_20261206.md) — 2 new + 4 regression PASS; descendant mode open.

**UAR-01B3 admission publication mode (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_ADMISSION_PUBLICATION_MODE_20261206.md) — 6 new + 9 regression PASS; runtime WAITING prevents principal-free downgrade.

**UAR-01B3 retry replay correction (2026-12-06):** [checkpoint](../checkpoints/current/AOS2_UAR01B3_RETRY_REPLAY_AUTHORITY_NORMALIZATION_20261206.md) — 2 RED to GREEN + 5 PASS; business lineage preserved.

## Decision and scope
Owner decided to remove independent DIRECT chat and converge online chat on existing AgentRuntime, then explicitly approved UAR-00 documentation and roadmap integration. This does not freeze all AOS-2 proposals. [ADR-001](AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md) and [ADR-002](AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md) retain historical evidence. Preserve current Agent definitions/versioning, Task APIs, offline Client and stored data. Exact default Agent ID, policy representation and definition cardinality remain proposed. One runtime implementation does not mean one global session or execution. No new framework, store, container or microservice. [Development authority](../checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md) applies; no push/merge/deploy/live migration/external provider calls/ENFORCED activation.

## AS-IS audit (baseline source)
| ID | Source | Observed behavior / cutover concern |
|---|---|---|
| UA-01 | se/src/runtimes/chat/direct.py:19-198 | Separate bounded inference/tool loop |
| UA-02 | se/src/runtimes/workflow/runtime.py:750-761 | Missing selector falls back DIRECT |
| UA-03 | workflow/runtime.py:500-532 | Raw provider.chat.execute fallback; remove only chat bypass |
| UA-04 | se/src/domain/schemas/request.py:58-67; workflow/runtime.py:275-293,459-465; chat/direct.py:54-97 | DIRECT-only selected Memory, revision guard, no tools |
| UA-05 | se/src/transport/gateway/api/v1/chat_router.py:250-263; workflow/runtime.py:845-901 | Receipt/claim gated by ENFORCED |
| UA-06 | cl/src/ui/bridge.py:927-952; cl/src/schemas/request.py | Offline branch and online flag |
| UA-07 | chat/direct.py:94-115,155-196; chat/contracts.py | READ_ONLY, batch admission, fresh context Skill, default 2 rounds/4 calls |
| UA-08 | chat_router.py:472-480,819-833 | Different terminal commit and stream semantics |
| UA-09 | se/src/runtimes/agent/resolver.py:86-149 | Legacy metadata default vs ENFORCED server default |
| UA-10 | workflow/runtime.py:790-839; agent/contracts/context.py:51-69 | Last user prompt vs full transcript; task_id optional |
| UA-11 | agent/persistence.py:2199-2251,5757 | Lease primitives exist; static scan found no runtime renewal caller; behavior unverified |
| UA-12 | se/src/main.py:1311-1345,1550-1565; application/container.py:35 | Shared inference adapter, DIRECT-owned Memory wiring |

Tracked literal scan across server/client source and tests (.py/.js/.html): DirectChatRuntime 15 files, direct_chat_runtime 11, _execute_direct 13, agent_enabled 35, chat_execution_mode 18, memory_selection 10. Overlapping sets; not full dynamic caller proof. No new runtime tests. Findings are cutover priorities, not confirmed vulnerabilities.

## Target (proposed)
```mermaid
flowchart TD
 C[Client UI / local tools / HITL] --> G[Gateway / Auth]
 G --> A[Admission / Agent selection]
 A --> R[Existing AgentRuntime]
 T[Task coordinator] --> R
 R --> X[Context / Memory / Skill]
 R --> P[ProviderInferenceAdapter]
 R --> K[ToolExecutionCoordinator]
 K --> B[CapabilityRuntime / policy / drivers]
 R --> S[Canonical SQL UoW / AgentStore / MessageService]
 B --> S
 S --> E[Committed output / Gateway stream]
```
Chat uses taskless execution by default (proposed); no obligatory planning or second LLM call. AgentDefinition is versioned configuration; Session is conversation; Turn is request/output; Execution is an attempt; Task optional; Iteration and Invocation belong to execution. One terminal output winner per turn. Keep Owner/session/connection/lease identities distinct.

Gateway owns trusted Identity and transport; Application/Workflow owns admission and mapping, not inference; AgentRuntime owns reasoning/iteration/lifecycle; TaskBudget owns task accounting; Context/Memory owns scoped history and references; CapabilityRuntime owns authorization, invocation and reconciliation; Provider owns model adapter and egress; SQL UoW owns transactions/CAS/receipts; Client owns UI and local host. Keep Auth/Core logical test boundary, no service split.

## Required invariants
- All accepted online chat enters existing AgentRuntime; unavailable/disabled Agent fails closed, no DIRECT/raw chat provider fallback. Non-chat provider operations unchanged.
- Reuse resolver/catalog, trusted server default, fresh version/grant/disable fences; no untrusted metadata default. ENFORCED stays OFF. Audit API-key/guest behavior; never invent Owner identity.
- Legacy false/omitted agent_enabled maps to restricted policy without elevating permission; authorized explicit selection preserved. Policy representation TBD. Preserve read-only visibility, 2/4 bounds, batch pre-admission, temporal context and fresh context Skill authority.
- Selected Memory V1: existing Owner session, <=4 unique revision-pinned refs, plain text, no executable tools including synthetic budget tools, no new realtime authority. Reuse PersonalMemorySelection, canonical_memory_bytes and pre-attempt guard before unsent/retried inference. Reference data not instructions; no unintended transcript exposure.
- Preserve history, multimodal assets/hydration, model/config/structured output, usage, errors, deadline/cancellation and SSE terminal-after-commit. Taskless provenance and atomic receipt/claim/revoke under ENFORCED OFF must be proved, not assumed.
- Stable invocation identity, typed result and replay fence; unknown external effect requires reconciliation, not blind retry. Reuse existing stores/adapters/UoW. SQLite first; retain PG compatibility. No destructive migration.
- Offline and AgentDefinition cardinality changes out of scope. No broad rewrite or parallel side-effect dispatch. Detailed default/alias, policy, receipt, lease and compatibility expiry design unresolved.

## Roadmap (under PS-COMPLETE-V1)
| Phase | Scope and reuse | Exit evidence / PS goals |
|---|---|---|
| UAR-00 | Architecture reconciliation, research, docs | Documentation checks only; R08 |
| UAR-01 | Default selection, admission, taskless lifecycle, lease/renewal/release | U01-U04,U10-U11; PS-01 R03 |
| UAR-02 | Temporal/history/Memory/Skill/assets via Agent adapters | U06-U07,U14; PS-03 R06 |
| UAR-03 | Capability policy, typed result, invocation/replay/HITL | U05,U08; PS-04 R04 |
| UAR-02A/B | Goal CRUD/evidence/context; User/Session restrictions | ADR-004 GA01-GA04, GA07 |
| UAR-03A/B/C | Advisory scanner; three-mode HITL; durable consent/replay | ADR-004 GA05-GA14 |
| UAR-04 | Receipt/claim/output/SSE with ENFORCED OFF | U09-U11, signed SQL/HTTP; PS-05 R05, PS-02 R02 |
| UAR-05 | Route online chat only to Agent; no fallback | U01-U05,U09,U12-U14; parity gates 01..04 |
| UAR-06 | Client wire/UI, offline unchanged | U12; PS-06 R01 |
| UAR-07 | Remove DIRECT runtime and wiring, preserve compatibility | Zero online DIRECT bypass, full caller inventory and regression |
| UAR-08 | Exact candidate composed acceptance, latency/recovery | U01-U15; PS-07 R07 |

Sequence 00 -> 01 -> 02/03 -> 04 -> 05 -> 06 -> 07 -> 08. 02/03 can proceed independently if contracts stable. Preserve PS goals and prior evidence. Existing MCP structured result, Skill revoke and replay carry to UAR-03. Auto reconnect, Provider, history/assets/backup remain open. No new DIRECT features except safety/compatibility fixes. Next UAR-01 design + RED-first.
## Acceptance oracles (not run)
| ID | Test expectation |
|---|---|
| U01 | One existing Agent loop; one inference for simple no-tool answer |
| U02 | Trusted default and authorized explicit selector; reject untrusted default |
| U03 | No DIRECT/raw chat provider fallback on unavailable/disabled Agent |
| U04 | Taskless chat tracks execution/output, creates no Task/Branch |
| U05 | Legacy restricted mode cannot invoke mutating/ungranted tools; invalid batch zero dispatch |
| U06 | Selected Memory scope, revision, plain-text/no-tool guard and retry/revoke |
| U07 | Revoked Skill not exposed before unsent inference |
| U08 | Stable invocation ID; replay/conflict/uncertain outcome; no duplicate effect |
| U09 | HTTP/SSE committed terminal ordering, idempotency, safe errors |
| U10 | Deadline/cancel releases supervisor, lease, waiters |
| U11 | Restart/lease expiry/recovery fence; no blind side-effect replay |
| U12 | Old/new Client flags, selector/history; offline unaffected |
| U13 | Existing Task start/cancel/fork/retry/budget/disable regression |
| U14 | Multimodal/assets/history/model/config/structured output parity |
| U15 | Measure latency and inference count vs baseline; agree threshold before cutover |

Use fake inference, existing fixtures, isolated SQLite, signed HTTP/SSE, TCP/WS, adversarial revoke/race/replay. Preserve behavioral tests even if selectors change. Physical WebView and real Provider require authorized environment. No fresh runtime PASS.

## Research (public primary references verified 2026-12-03)
- [OpenAI Agents SDK: Running agents](https://openai.github.io/openai-agents-python/running_agents/) — central runner, iterative tools and final output; reuse AgentRuntime.
- [LangGraph: Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) — thread checkpoint vs long-term store; reuse AgentStore and Memory; checkpoint alone cannot guarantee external exactly-once effects.
- [Anthropic: Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) — simple composable patterns, workflow vs agent; no mandatory planner.
- [Pydantic AI: Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/) — typed deferred results/approval/resume; reuse HITL and WAITING.
- [MCP: Tool Annotations as Risk Vocabulary](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/) — untrusted tool hints are not authorization; retain host policy.

Selected: agent-centric modular monolith, one online loop and existing durable/capability contracts. Reject independent DIRECT as long-term runtime (Owner decision), external framework replacement (duplicate ownership/migration risk), mandatory multi-agent supervisor (unnecessary for personal baseline). Research patterns are not evidence of local implementation.

## Rollback and review
Each slice: RED-first, explicit local commit, checkpoint, clean readback. Establish parity before switch; never dual-dispatch side-effect requests. Revert isolated changes only after reconciling receipts/executions and preserving durable data; no destructive schema rollback, blind replay or automatic fallback. After UAR-07 a reviewed Git revert is the rollback, not hidden runtime route. Independent architecture/security review and actual acceptance pending.

[UAR-00 checkpoint](../checkpoints/current/AOS2_UAR_ARCHITECTURE_REVIEW_20261203.md) | [PS roadmap](../checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md).
