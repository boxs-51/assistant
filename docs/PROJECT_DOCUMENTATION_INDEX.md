# Project Documentation Index — assistant

| Field | Value |
| --- | --- |
| Document ID | DOC-INDEX-001 |
| Version / snapshot | 1.10 / 2026-12-03 (ADR-004 Goal/Risk/HITL navigation; historical custody preserved) |
| Status | **Documentation navigation only** — not an authority override |
| Source | Current personal source custody: 300ce84f875976ffa8c1528858efe01e08159f06; earlier main audit 858004fa is historical, not release evidence. |
| Scope | Project-wide document routing, status classification and archival decisions |
| Owner | Project documentation coordination; approval remains with each subsystem owner |

## Active personal-server track
[Roadmap](checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md) | [PS-00 custody](checkpoints/current/PS_COMPLETE_V1_PS00_BASELINE_20261124.md) | [work ledger](../CHECK_POINT_ACTION.md). Prior R14 evidence remains historical.

[Proposed Personal Server reference set](personal_server/README.md) brings together the scope, architecture decisions, acceptance criteria and recovery runbook for review before implementation resumes.

**Active architecture overlay:** [AOS-2 UAR ADR-003](agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) | [UAR-00 checkpoint](checkpoints/current/AOS2_UAR_ARCHITECTURE_REVIEW_20261203.md). Owner approved eliminating independent online DIRECT runtime; detailed design remains proposed. UAR-01 next; original AOS-2 documents and PS goals retained.

**Approved design extension:** [ADR-004 Goal / Risk / HITL V2](agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) | [checkpoint](checkpoints/current/AOS2_ADR004_GOAL_RISK_HITL_20261203.md). UAR-02A/B and UAR-03A/B/C are child slices; implementation and release pending.

## How to choose the right document

**Do not treat the newest title, a file containing “FREEZE”, or a historical PASS as current production approval.** Documents in this project mix as-is observations, owner-scoped proposals, implementation plans, tests and historical evidence.

Use this precedence when planning work: **the user's current task scope and explicitly approved owner contracts → exact-current-HEAD source/config/tests → relevant released subsystem contract/release evidence**. A proposed ADR cannot overwrite current source behavior, and archived documents are reference-only. A retired policy named in an older contract remains retired.

| Classification | Meaning / allowed use |
| --- | --- |
| `CURRENT_REFERENCE` | Reference to current code-backed architecture, API or namespace ownership; verify effective release state |
| `TRACK_CONTRACT` | Scope/ownership contract for its own track; may still be documentation-only or gated |
| `PROPOSED` | Architectural direction awaiting independent review/owner sign-off; **not** implemented or FROZEN |
| `EVIDENCE_HISTORICAL` | Dated phase result, old implementation plan, audit, CI evidence or checkpoint; useful to reconstruct decisions, not to claim a current gate |
| `ARCHIVED` | Moved under `docs/history/`, retired/superseded baseline; explicitly **not** a current requirement source |
| `UNVERIFIED` | Status cannot be established from an inspected current owner/implementation gate; treat as reference only |

## Current navigation by area

| Domain / path | Start here | Classification & caution |
| --- | --- | --- |
| Namespace ownership — `docs/` | [ROADMAP_NAMESPACE_REGISTRY.md](ROADMAP_NAMESPACE_REGISTRY.md) | `CURRENT_REFERENCE` for namespace collisions, **not** proof a roadmap stage has opened |
| Agent Execution — `docs/agent_execution_r0_r2/` through `agent_execution_r14/` | [current checkpoint index](checkpoints/tracks/AE_CHECKPOINT_INDEX.md), [R14 HOLD reconciliation](checkpoints/current/AE_R14_HEAD_RECONCILIATION_858004FA.md), [historical roadmap](AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md) | `TRACK_CONTRACT` plus `EVIDENCE_HISTORICAL` by phase; **R14_E_FINAL_EXIT=HOLD**, no production certificate |
| Single server-owned Agent — `docs/agent_platform/` | [Agent Platform index](agent_platform/README.md), [AOS-2 ADR-001 v0.2](agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md) | `PROPOSED` AOS-2; existing APR contracts retain their own gates and ownership |
| AOS-2 related system designs — `docs/agent_platform/systems/` | [System Architecture Atlas](agent_platform/AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md), [11 dossiers](agent_platform/systems/README.md), [Test Matrix](agent_platform/AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md), [SYS-06 P2 Codex delta](agent_platform/AOS_2_SYSTEM_ATLAS_SYS06_P2_CODEX_DELTA_REVIEW_20261029.md), [Owner Review Packet](agent_platform/AOS_2_OWNER_REVIEW_AND_FREEZE_READINESS_20261029.md) | **PROPOSED v0.1**; sole Atlas P2 `RESOLVED_IN_DESIGN` by **PASS_DELTA**; owner signatures, runtime tests, freeze and release **NOT GRANTED** |
| Auth / Agent Core test isolation — `docs/agent_platform/` | [AOS-2 ADR-002 v0.2](agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md), [CR-02 Codex review](agent_platform/AOS_2_CODEX_REVIEW_CR02_ADMISSION_FENCE_20261029.md) | `PASS_DESIGN` for CR-02 proposal, **HOLD for freeze/cutover** until Auth/Capability/AE sign-off and durable multiworker evidence |
| Client / Gateway and capability | [APR runtime contract](agent_platform/AGENT_PLATFORM_RUNTIME_CONTRACT.md), [Capability sandbox contract](capability_runtime/AGENT_ONLY_CAPABILITY_SANDBOX_CAS_CONTRACT_REFREEZE.md), `cl/src` + `se/src` | Existing tool host + authorization boundaries are **not replaced** by the AOS-2 proposal |
| Context and Memory — `docs/context_future/` | [CTX scope roadmap](context_future/CTX_USER_AGENT_MEMORY_SCOPE_ROADMAP.md) | `TRACK_CONTRACT`/`PROPOSED`; per-Agent private Memory **not** automatically available |
| Assets — `docs/central_asset/` | [CAS Agent grant roadmap](central_asset/CAS_AGENT_ASSET_GRANTS_ROADMAP.md) | `PROPOSED/RESERVED` grant model; released asset stages own actual storage |
| Skills — `docs/skill_v2/` | [Skill Contract V2](skill_v2/SKILL_CONTRACT_V2.md) | `TRACK_CONTRACT`; staged Skill V2 semantics, do not invent new registries |
| Budget — `docs/user_budget_quota/` | [User Budget Re-freeze](user_budget_quota/USER_RESOURCE_BUDGET_TIMEOUT_REFREEZE.md) | `TRACK_CONTRACT`; user-resource quota ownership distinct from AE historical budget |
| Task orchestration — `docs/task_budget_orchestration/` | [TBO roadmap](task_budget_orchestration/TBO_ROADMAP_CONTRACT_FREEZE.md) | `PROPOSED/RESERVED`; no automatic scheduling implementation authority |
| Agent instance / communication — `docs/agent_interconnect/` | [AIC roadmap](agent_interconnect/AIC_ROADMAP.md) | `RESERVED/NOT OPEN`; stable AgentInstance not yet a released runtime guarantee |
| Automation — `docs/agent_automation/` | [AAT roadmap](agent_automation/AAT_ROADMAP.md) | `RESERVED/NOT OPEN` |
| Provider tool contract — `docs/provider_tool_contract/` | [PTC-1 contract](provider_tool_contract/PTC_1_CONTRACT_FREEZE_AND_IMPLEMENTATION_PLAN.md) | `TRACK_CONTRACT`; prior-phase plans are not current provider rewrite requirements |
| Structured Provider output — `docs/provider_output/` | [Structured output v1](provider_output/STRUCTURED_OUTPUT_V1_CONTRACT_BA894FD7.md) | `TRACK_CONTRACT`; check actual API/provider status |
| Game Automation — `docs/game_automation/` | [GAC-0 contract](game_automation/GAC_0_ARCHITECTURE_CONTRACT_FREEZE_23D24E1A.md) | `TRACK_CONTRACT`, separate client capability runtime |
| Security and stage evidence — `docs/security/` | [Skill publication evidence](security/SEC408_STAGE_A_SKILL_PUBLICATION.md) | `EVIDENCE_HISTORICAL` unless current issue/release proves otherwise |
| Prior client/server and retired policy docs | [History index](history/README.md) | `ARCHIVED`; do **not** pick these for new implementation |

The repository has **222 Git-tracked documents/files under `docs/` before this consolidation**, including phase-by-phase contracts and dated evidence. This index is curated by domain, not a declaration that every stage inside a folder is approved or deployed. Stage-specific source-of-truth stays in the owning track, with reviewed code/test/release proof.

## Active work checkpoint and development readiness

- [Root CHECK_POINT_ACTION](../CHECK_POINT_ACTION.md): current tasks, history, workflow, pending gates and next handoff.
- [Checkpoint standard](checkpoints/README.md): historical vs current evidence semantics and template.
- [R14-R0 phase evidence index](checkpoints/tracks/AE_CHECKPOINT_INDEX.md): 130 historical Markdown sources traced without rewriting originals.
- [Scoped development readiness audit](checkpoints/current/PROJECT_DEVELOPMENT_READINESS_AUDIT_858004FA.md): syntax/test/CI/dependency/Git findings at HEAD 858004fa; **NOT a production certificate**.

## Active AOS-2 documentation contract

`AOS-2` means the **newly proposed single server-owned Agent**: one canonical reasoning loop in `se/src/runtimes/agent/runtime.py`, multiple owner-scoped executions, existing client Capability/HITL host, and two testable Auth/Core logical contexts in one server. It does **not** automatically introduce a global shared Agent session, new persistent instance identity, new Memory engine or separate Auth service.

- [System Architecture Atlas](agent_platform/AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md): 11 adjacent subsystem designs, source/owner mapping and release gates; **PROPOSED v0.1**. [Initial Codex review](agent_platform/AOS_2_SYSTEM_ATLAS_CODEX_REVIEW_20261029.md) found one SYS-06 P2, and [new SYS-06 delta review](agent_platform/AOS_2_SYSTEM_ATLAS_SYS06_P2_CODEX_DELTA_REVIEW_20261029.md) records **PASS_DELTA / P2 RESOLVED_IN_DESIGN**. [Owner handoff and freeze readiness](agent_platform/AOS_2_OWNER_REVIEW_AND_FREEZE_READINESS_20261029.md) still records missing owner signatures and implementation evidence.
- [Cross-System Test Matrix](agent_platform/AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md): negative auth/owner/admission/recovery and isolated-host gates; **NOT RUN** for this documentation pass.
- [ADR-001](agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md): server-owned default Agent, compatible routes, client legacy migration; `PROPOSED v0.2`.
- [ADR-002](agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md): Auth vs Core seam, security/test matrix, lifecycle and release gates; `PROPOSED v0.2`.
- [Pre-freeze review](agent_platform/AOS_2_PRE_FREEZE_REVIEW_20261029.md): F-01..F-09 initial finding register, historic `HOLD`.
- [Codex review after pull](agent_platform/AOS_2_CODEX_REVIEW_20261029.md): independent read-only review of the **pre-CR-correction v0.2**, 0 new P0 / 3 P1 / 2 P2.
- [Codex Delta Review CR-01..CR-05](agent_platform/AOS_2_CODEX_DELTA_REVIEW_CR01_CR05_20261029.md): historical review of the pre-§3.5.1 snapshot; 4/5 RESOLVED_IN_DESIGN, CR-02 OWNER_DECISION_REQUIRED **at that time**.
- [Codex CR-02 admission fence review](agent_platform/AOS_2_CODEX_REVIEW_CR02_ADMISSION_FENCE_20261029.md): independent read-only **PASS_DESIGN** on the proposed `R < L` denial / `L < R` already-admitted semantics. **Owners have not approved or implemented the atomic ordering mechanism.** Contract freeze, runtime tests and AE-R14 production gate remain HOLD.

No test or documentation-only review converts these documents to `FROZEN` or clears AE-R14 production HOLD. The 11 new SYS-01..11 files are **integration proposals**, not independent subsystem rewrites, release claims or requirements to activate reserved AIC/AAT/Memory/TBO. The CR-02 single-use dispatch-admission fence is **PROPOSED / NOT IMPLEMENTED**; grant revocation stops **new admissions** after its committed order point, not physical execution of an already admitted remote action. CR-04 malformed-header fail-closed behavior also remains an unimplemented proposal.

## Historical documents and non-reuse rules

Only **explicitly historical/retired** documents with no known active-path references were physically moved during this consolidation:
- four files from `docs/legacy/` → `docs/history/legacy/`;
- the withdrawn `docs/policy/DEVELOPER_AGENT_HARNESS_V3_2.md` → `docs/history/policy/`.

The Git history preserves original paths and full contents. Existing AE-R0..R14 evidence, CTX, APR and Capability contracts remain at their historical paths because their dependency/ownership references may still matter; they are classified by their own release status **instead of being destructively relocated**. [History navigation and archive policy](history/README.md).

## Maintenance and change discipline

When a new contract supersedes an old one, update **this index plus the old document's authority classification**. Archive physically only when no live doc, source, test, release gate or external consumer requires the old path; otherwise retain it, mark its status, and link to the replacement. Never mass-delete evidence, rewrite historical results or convert prior approvals to fresh authorization.

On each actual release, record branch, exact reviewed HEAD, affected owner documents, external callers, test matrix and explicit release state. The AOS-2 draft is **not the only current system contract**, and this navigation page does not transfer authority from AE, CTX, CAS, Skill, Provider or Auth owners.


## B5 marked Task recovery — development evidence (2026-12-10)

- [B5 final scoped acceptance, 18/18 frozen-source tests](checkpoints/current/PS_B5_FINAL_ACCEPTANCE_20261210.md).
- [R12-E expired lease takeover](checkpoints/current/PS_B5_E_MARKED_EXPIRED_TAKEOVER_20261210.md), [R12-F2 renewable reactivation](checkpoints/current/PS_B5_F2_MARKED_RECOVERY_LEASE_20261210.md), [R12-F3 physical TCP Tool continuation](checkpoints/current/PS_B5_F3_TCP_RECOVERY_20261210.md), and [two-PID worker crash/restart](checkpoints/current/PS_B5_TWO_PID_RECOVERY_20261210.md).
- Classification: DEVELOPMENT EVIDENCE ONLY; B4 HOLD / ENFORCED OFF / RELEASE HOLD. PostgreSQL parity, grant epoch reproof and real Uvicorn Gateway PID mid-send crash are NOT certified.

- [B5 PostgreSQL parity gated tests](checkpoints/current/PS_B5_PG_PARITY_PREPARED_20261210.md) and [bound grant-epoch fail-closed test](checkpoints/current/PS_B5_GRANT_EPOCH_FAIL_CLOSED_20261210.md): development only; PG parity and ABA NOT_RUN.


- [B5 actual Gateway PID crash, R6 terminal-frame fail-closed evidence](checkpoints/current/PS_B5_GATEWAY_PID_CRASH_R6_20261210.md): test-only OS-killed Gateway and client-ledger reconciliation; production orphan RUNNING->WAITING authority still HOLD.

- [B5 Gateway PID crash / unified R12-E to F1 HOLD](checkpoints/current/PS_B5_GATEWAY_PID_R12_E_F1_F2_F3_CHAIN_20261210.md): same Task + R6 invocation physical PID crash, atomic R12-E, F1 fail-closed and separate F2/F3 positive controls; incomplete automated orphan recovery.


- [B5 Gateway PID crash after terminal — full R12-E/F1/F2/F3 E2E](checkpoints/current/PS_B5_GATEWAY_PID_POST_TERMINAL_FULL_CHAIN_20261210.md): physical Gateway kill after R6/ToolResult COMMITTED, safe committed-result reuse; pre-terminal orphan R6 remains HOLD.

- [B5 orphan R6 arm / attempt CAS](checkpoints/current/PS_B5_ORPHAN_R6_ARM_CAS_20261210.md): receipt-bound SQL staging, stale-writer fencing, duplicate/ABA/rollback; terminal promotion not yet implemented.

- [B5 canonical orphan R6 terminal after Gateway crash](checkpoints/current/PS_B5_ORPHAN_R6_ATOMIC_TERMINAL_20261210.md): receipt-bound R6/ToolResult SQL commit, pre-terminal physical Gateway PID crash R12-E/F1/F2/F3 recovery, 14 scoped PASS; PostgreSQL/CR-02 and release HOLD.

- [B5 startup marked Task R12-E via H1-A](checkpoints/current/PS_B5_H1A_MARKED_STARTUP_TAKEOVER_20261210.md): bounded existing H1-A sweep, renewed Task recovery, legacy fail-closed, concurrent/rollback 5/5 PASS.

- [B5 H1-A WAITING orphan admission](checkpoints/current/PS_B5_H1A_WAITING_R6_ORPHAN_ADMISSION_20261210.md): bounded startup re-detection and receipt-fenced arm of orphan R6 after R12-E, without Tool re-send or automatic terminal projection.

- [Personal client-ready R6 auto reconciliation](checkpoints/current/PS_PERSONAL_CLIENT_READY_ORPHAN_AUTORECONCILE_20261210.md): owner Desktop reconnection auto-probes R6 terminal after Gateway restart, with socket ABA, missing-ledger fail-closed, 10 scoped PASS; no multi-channel or release gate changes.

- [Personal Windows WebSocket Unicode privacy guard](checkpoints/current/PS_PERSONAL_WINDOWS_WS_UNICODE_LOG_GUARD_20261210.md): raw Client frames removed from logs; cp1252 Unicode and error logging no longer break registered WebSocket; 6 focused PASS, no multi-channel.

- [Personal Server P0 scoped smoke](checkpoints/current/PS_PERSONAL_SERVER_P0_SCOPED_SMOKE_20261210.md): frozen Windows/SQLite environment and 12 targeted R01-R06 PASS, composed acceptance and release still HOLD.

- [Personal R04 HITL and R05 WAL restore](checkpoints/current/PS_PERSONAL_R04_R05_OWNER_HITL_RESTORE_20261210.md): 9 scoped PASS covering Client/Gateway HITL approval/deny, Owner history, Session restart and WAL backup/restore; composed acceptance still HOLD.

- [Personal R01-R08 frozen-source scoped acceptance](checkpoints/current/PS_PERSONAL_R01_R08_FROZEN_ACCEPTANCE_20261210.md): same-SHA 18/18 selected tests R01-R07 plus R08 evidence; full Owner composed acceptance and PG01/B3/B4 gates remain HOLD.

- [Personal R07 historical failure triage](checkpoints/current/PS_PERSONAL_R07_HISTORICAL_FAILURE_TRIAGE_20261210.md): old 48 failures matched to exact current test IDs; 5 fresh PASS, 43 current NOT_RUN with HMAC/mixed-writer RED contracts kept HOLD.

- [Personal composed Owner-MCP and SQL/CAS](checkpoints/current/PS_PERSONAL_COMPOSED_OWNER_MOCK_MCP_20261210.md): real 5-Gateway-PID synthetic Owner/Provider/Agent/MCP-HITL/restored bundle continuity, 3/3 Client UI tests, WebView2 safety BLOCKED, release HOLD.

- [Personal composed R06 Session Summary continuity](checkpoints/current/PS_PERSONAL_COMPOSED_SUMMARY_R06_20261210.md): same synthetic Owner/MCP dataset, three new Gateway PID Summary/restart/SQL-CAS restore passes, digest stable, 17 test-owned processes reaped; WebView2/live Provider HOLD.
