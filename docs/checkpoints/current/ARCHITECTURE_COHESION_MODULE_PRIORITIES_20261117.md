# Architecture and functional-module cohesion audit — assistant

Date: 2026-11-17 (Asia/Ho_Chi_Minh)
Architecture audit branch: audit/architecture-module-cohesion-20261117 (forked from fix/r14-comp02-phasea-pid-cleanup)
Source HEAD: f3a0fee5d6dd25b4de6a78aa1248a2d0b2148cf9
Status: AS-IS SOURCE AUDIT + PROPOSED IMPLEMENTATION SEQUENCE; NOT AN APPROVED REFACTOR
Scope: E:\assistant desktop Client and Gateway/Agent Server.
Authority: latest user priority — functional modules and architecture first; composed, multiworker and recovery testing later.

## Executive decision

Pause expansion of R14-COMP-02 A2/B/C and broad restart, multiworker, crash/recovery campaigns. Their HOLD evidence is retained, NOT deleted or falsely promoted to PASS. First reconcile actual module ownership and interfaces against the existing AOS-2 architecture proposal; then implement small, contract-preserving functional slices; only after module acceptance resume composed testing.

This document does NOT approve changing runtime, deleting legacy APIs, broad migration, modifying Main or overwriting the two pre-existing dirty R14 documentation files.

## Existing architecture guidance, not a new architecture

- [Project documentation index](../../PROJECT_DOCUMENTATION_INDEX.md): distinguishes source-backed reference, PROPOSED, RESERVED and historical status
- [AOS-2 single server Agent proposal](../../agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md): ADR-001 is PROPOSED v0.2, NOT FROZEN
- [Auth versus Agent Core proposal](../../agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md): ADR-002 is PROPOSED, requires cross-owner review
- [AOS-2 System Atlas](../../agent_platform/AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md): eleven subsystem dossiers PROPOSED, not eleven fully activated standalone services
- [AOS-2 systems index](../../agent_platform/systems/README.md): maintain existing source/domain owners, do not silently activate AIC/AAT/TBO

Source implementation and approved subsystem contracts supersede a design proposal. Historical AE-R14 aggregate exit HOLD is not a reason to postpone modular architecture analysis.

## Codebase inventory at exact HEAD

| Area | Tracked files | Python modules | Python LOC |
|---|---:|---:|---:|
| se/src | 482 | 479 | 96,879 |
| cl/src | 94 | 50 | 11,303 |
| se/tests | 399 | 398 | 135,962 |
| cl/tests | 35 | 35 | 9,443 |
| Repository total | 1,472 | — | — |

All 529 se/src and cl/src Python module syntax trees parsed successfully in this read-only inventory. File length is a maintainability signal, not proof of a runtime defect.

| File | LOC | Confirmed ownership concentration |
|---|---:|---|
| se/src/runtimes/agent/persistence.py | 6,639 | DurableAgentStore, mixed durable Task/Execution/Claim/Branch operations and UoW methods |
| se/src/runtimes/agent/task_budget.py | 6,027 | TaskBudget, reservation, delegation, reconciliation, Task activation state |
| se/src/runtimes/agent/runtime.py | 3,304 | AgentRuntime, 46 methods, execute loop approx 889 lines |
| se/src/runtimes/capability/runtime.py | 2,716 | CapabilityRuntime, 39 methods; execute_capability approx 599 lines, invocation-attempt logic approx 495 |
| se/src/infrastructure/storage/repositories/agent.py | 2,373 | AgentRepository, 104 repository methods |
| se/src/main.py | 1,577 | Runtime bootstrap and task-control-plane assembly; bootstrap_runtime_kernel approx 464 lines |

## AS-IS functional call-chain evidence

1. Client startup: cl/src/main.py creates DynamicRegistry, ClientRuntime, AgentEngine and UIBridge. UIBridge.submit_prompt branches into LOCAL_OFFLINE -> AgentEngine.run_agent_session, or ONLINE_AGENT -> ClientRuntime.chat.
2. Server chat: se/src/runtimes/workflow/runtime.py chooses DIRECT versus AGENT. AGENT selection uses se/src/runtimes/agent/resolver.py, currently accepts explicit agent_id or metadata.routing.default_agent_id. When unspecified it can emit AGENT_FALLBACK and execute DIRECT.
3. Decision loops: cl/src/core/agent_engine.py implements a local Agent loop; se/src/runtimes/chat/direct.py has a bounded read-only tool-call loop; se/src/runtimes/agent/runtime.py implements the durable Agent loop. Do not delete the optional local/offline or explicit DIRECT compatibility behavior without an approved caller inventory and migration policy.
4. Tool path: server AgentRuntime -> Agent tool adapter -> CapabilityRuntime.execute_capability -> selected driver. For capabilities that delegate to another registered Agent, the capability Agent driver calls AgentRuntime and handles TaskBudget failures; this is purposeful feature behavior but a cross-domain coupling seam.
5. Persistence path: AgentRuntime / TaskBudget service -> DurableAgentStore -> existing AgentRepository / UoW -> SQL. Task/Claim state, CAS, lock and budget transitions require atomic transaction ownership; splitting implementation files must NOT split a single durable UnitOfWork.

## Dependency structure and ownership concerns

Static AST import graph (module import counts, NOT proof of runtime import cycles):

| Import direction | Count | Examples |
|---|---:|---|
| Agent runtime -> Capability runtime | 32 | agent/adapters/policy.py, agent/adapters/tool.py |
| Capability runtime -> Agent runtime | 4 | capability/drivers/agent_driver.py, skill_driver.py |
| Gateway transport -> Agent runtime | 9 | chat_router.py, events_router.py, multi_agent_router.py |
| Workflow -> Agent runtime | 5 | workflow/runtime.py |
| Direct chat -> Agent runtime | 2 | chat/direct.py uses Agent inference/message contracts |
| Storage infrastructure -> Context memory contracts | 7 | repositories/memory.py and promotion services |

The four reverse Capability->Agent imports are concentrated in drivers; assess extraction of shared contracts or explicit existing ports BEFORE moving files. Infrastructure importing domain-specific Context records may be intentional and must not be labeled a forbidden dependency without an agreed layering rule.

## Priority matrix: features BEFORE composed recovery testing

| Priority | Slice | Existing code to reuse | Needed design/implementation decision | Exit condition |
|---|---|---|---|---|
| A0 immediate | Canonical ownership and entrypoint map | AOS-2 ADR-001/002, Atlas SYS-01..11, existing domain contracts | Map AS-IS/PROPOSED/RESERVED and caller impact; choose one Agent policy decision owner | Reviewed owner/port matrix and ADR delta; no duplicate framework |
| A1 high | Agent selection and decision loop convergence | AgentResolver, WorkflowRuntime, AgentRuntime, ClientRuntime | Define approved default Agent source, explicit-selector alias policy, DIRECT and LOCAL_OFFLINE compatibility | No unauthorized fallback/new Agent loop; existing public behavior preserved until gated transition |
| A2 high | Agent-Capability boundary | ToolExecutionPort, CapabilityToolExecutionAdapter, CapabilityRuntime, agent/skill drivers | Define provider-neutral inference and task/delegation ports, remove reverse direct domain imports only when substitutable | No duplicated dispatch/policy; module contract tests and dependency direction |
| A3 high | Durable Agent persistence decomposition | DurableAgentStore, AgentRepository, UoW, existing CAS/lock helpers | Group execution, checkpoint, claim, Task/Branch, transcript and recovery operations behind facades that reuse one transaction authority | Identical DB schema, CAS/lock semantics, stable error/API contracts, no duplicate stores |
| A4 high | Task/Budget responsibility | TaskBudgetService, UBQ services, AE TaskBudget, existing task/coordinator services | Separate Task lifecycle/orchestration from budget reservation/admission; preserve AE vs UBQ authority | Reservation and cancellation ownership explicit; no split-commit or double charge |
| A5 medium | Capability execution stages | CapabilityRuntime, driver registry, admission and invocation lifecycle services | Isolate validate/admit, resolve target, dispatch, normalize result and continuation while keeping one authority | No bypass of HITL/policy/target or idempotency fences |
| A6 medium | Composition root and Auth/Core seam | ApplicationContainer, bootstrap_runtime_kernel, existing AuthManager and Identity schema | Typed composition modules with one root and explicit trusted Identity transfer; no second auth parser | No new microservice; startup order and lifecycle ownership explicit |
| A7 medium | Client capability/UI and Provider/CTX integration | ClientRuntime, CapabilityDispatcher, HITL, ProviderRuntime, Context owner services | Remove local redundant orchestration only under approved compatibility migration; preserve local tool host | Stable user workflows and module APIs |
| Later | Combined E2E, multiworker, SQL restart and recovery | R14-PG01, COMP02 Phase A, R7-J, R14-C/D | Run after related feature/module interfaces stabilize | Exact source-hash receipts; historical HOLD upgraded only by new composed evidence |

AIC, AAT and TBO are RESERVED/NOT OPEN per documentation; they are not considered defective implementations merely because no released runtime exists.

## Proposed boundaries (design, not implementation)

Client: UI + local authentication session + real-time transport + physical Tool/MCP/HITL host. A deliberate legacy local-offline path remains until its compatibility/deprecation policy is accepted.

Gateway: HTTP/WS admission, validated identity and owner-scoped routing, typed request/result translation. No autonomous reasoning and no hidden default chosen by request metadata.

Agent Core: one canonical AgentRuntime decision authority, with tool-policy and inference ports. No new global singleton execution identity. Keep distinct agent_id, owner_instance_id, task_id, execution_id and session_id.

Capability Core: capability catalog and current grant/policy admission, execution target, invocation lifecycle and result. Registered Agent and Skill drivers consume an explicitly injected execution/inference port rather than importing broad Agent implementation where possible.

AE persistence: stable facade and UoW transaction boundary. Internal feature-specific components may be extracted behind that facade, but existing external clients and atomic Task/ResumeClaim/TaskBudget behavior must stay unchanged.

Auth, Provider, CTX/Memory, Assets/CAS, UBQ and Skills keep their domain-owned authority; only adapters/interfaces are allowed to bridge domains.

## Risks and red-first architecture verification

- Existing callers: a default-Agent change affects chat, task, API clients and offline settings. First enumerate callers and compare old/new responses, error codes and authorization before cutover.
- Security: do not relax Auth/Identity, Capability grant, DCS target, HITL, replay, quota or owner-scope fences to simplify module boundaries.
- SQL atomicity: a split into multiple facades must use a single UoW for coupled Task, Claim and Budget state; do not introduce new stores or duplicate state.
- Performance: avoid adding extra SQL queries or duplicate Context/Provider hydration during interface extraction. Baseline request and tool latencies at module-level only when source changes.
- Dependency migration: add façade/adapter with preserved public symbol compatibility; migrate one consumer at a time; remove old code only after import and ABI/API checks. Rollback by reverting a small scoped slice.
- Test order: static import/contract checks -> unit boundary tests -> focused component tests -> only later composed E2E, restart and multiworker recovery. Do not spend the next iteration on rerunning the R14 matrix.

## Recommended next authorized implementation

Begin with an A0/A1 ADR delta and an exact-HEAD feature/caller map. The FIRST code change, once approved, should be a narrowly scoped Agent-routing/ownership slice with no new decision loop and no changed default behavior until the approved contract states otherwise. Do not begin with mass file splitting simply to reduce line counts: first isolate stable interfaces and transactional seams.

Open decisions requiring owner confirmation before implementation: product default Agent definition, compatibility aliases, deliberate LOCAL_OFFLINE policy, DIRECT read-only tools versus one-shot target, and whether the current Gateway public multi-Agent endpoints are retained as explicit compatibility surfaces.

## Working-tree / completion evidence

The audit read source and documentation only. At audit start, two existing R14 documentation files were already modified in the current branch; do not overwrite or stage these when recording architecture work. This document is a PROPOSED architecture prioritization, not an implemented feature, benchmark PASS or completion of historical R14 tasks. No application runtime files were edited by this audit.
