# Agent Platform — document entry point

**Status as of 2026-12-03:** navigation only. [AOS-2-UAR-ADR-003](AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) records the Owner-approved online convergence direction; UAR-00 docs only, UAR-01 next. The historical 2026-10-29 review state follows. The current **AOS-2 single server-owned Agent design is PROPOSED v0.2 / NOT FROZEN**. Historical AE production gate `R14_E_FINAL_EXIT=HOLD` remains separate.

| Question | Use this source | Effectivity |
| --- | --- | --- |
| What are the approved Goal and Tool consent extensions? | [ADR-004](AOS_2_GOAL_RISK_HITL_V2.md), [checkpoint](../checkpoints/current/AOS2_ADR004_GOAL_RISK_HITL_20261203.md) | Owner-approved design direction; docs only, detailed contracts and implementation pending |
| What is the active online convergence plan? | [UAR ADR-003](AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md), [UAR-00 checkpoint](../checkpoints/current/AOS2_UAR_ARCHITECTURE_REVIEW_20261203.md) | Owner-approved direction; design PROPOSED; runtime unchanged |
| Where is the integrated architecture of all other subsystems? | [AOS-2 System Architecture Atlas](AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md), [11 subsystem dossiers](systems/README.md), [Cross-System Test/Release Matrix](AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) | **PROPOSED v0.1** design, not owner-approved/released |
| What was the independent Atlas review result? | [Initial Atlas review](AOS_2_SYSTEM_ATLAS_CODEX_REVIEW_20261029.md), [SYS-06 P2 delta review](AOS_2_SYSTEM_ATLAS_SYS06_P2_CODEX_DELTA_REVIEW_20261029.md) | Initial **REVISE: 1 P2**; subsequent **PASS_DELTA / P2 RESOLVED_IN_DESIGN**, without owner sign-off or freeze |
| What is the target single Agent loop? | [AOS-2 ADR-001](AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md) | **PROPOSED v0.2** — target, not current implementation |
| How can Auth and Agent Core be tested independently? | [AOS-2 ADR-002](AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md) | **PROPOSED v0.2** — test seam, no new Auth service |
| What was blocking the initial contract freeze? | [AOS-2 Pre-freeze Review](AOS_2_PRE_FREEZE_REVIEW_20261029.md) | Historical F-01..F-09 review `HOLD`; v0.2 dispositions require independent re-review |
| What did Codex find after syncing main? | [Initial independent review](AOS_2_CODEX_REVIEW_20261029.md) | Initial `HOLD`: 3 P1 + 2 P2 (before CR corrections) |
| What did Codex find after CR-01..05 revisions? | [Independent Delta Review](AOS_2_CODEX_DELTA_REVIEW_CR01_CR05_20261029.md) | Historical HOLD: CR-02 race not yet specified then |
| What did Codex find on the CR-02 `L/R` proposal? | [Codex CR-02 Admission Fence Review](AOS_2_CODEX_REVIEW_CR02_ADMISSION_FENCE_20261029.md) | **PASS_DESIGN** only; owner validation / durable ordering / freeze still **HOLD** |
| What existing client/agent runtime authority must be preserved? | [Agent Platform Runtime Contract](AGENT_PLATFORM_RUNTIME_CONTRACT.md) | Existing APR design/ownership reference, document-only; does not supersede AE/CTX/DCS |
| Where are specialist runtime proposals? | [Agent Specialization Roadmap](AGENT_SPECIALIZATION_ROADMAP.md) and APR-CU/FC/RT/X/P files here | Planned per-track contract/evidence, not approval to create another Agent brain |

**Key invariants:** the client retains authenticated realtime connection, local Tool execution and HITL; the server's existing `AgentRuntime` is the only planned autonomous decision loop. Do not equate `agent_id`, `agent_instance_id`, `owner_instance_id` (AE lease), `session_id` and `connection_id`. Auth/Identity is an isolated bounded context for testing, **not** an automatically separate microservice.

**Legacy:** [Archived CL-SE v1 contract](../history/legacy/CL_SE_Architecture_Contract_v1.md) is history, not a competing requirement. Follow [project-wide index](../PROJECT_DOCUMENTATION_INDEX.md) to distinguish other current owner contracts.

**Owner decisions and freeze-readiness:** [AOS-2 Owner Review Packet](AOS_2_OWNER_REVIEW_AND_FREEZE_READINESS_20261029.md) identifies explicit missing approvals and evidence gates per subsystem; no signature is implied.

**Additional AOS-2 system integration library:** The Atlas and SYS-01..SYS-11 files document Gateway, Capability, AE, Client, Provider, CTX/Memory, Skills, CAS, UBQ/TBO, Operations and reserved AIC/AAT. They **reuse** existing subsystem ownership and do not supersede currently released track contracts.

**Freeze gate:** independent Codex/owner review must verify AOS-2 dispositions and new SYS docs on exact final HEAD; implementation/test/production gates follow separately. No implied modification to Memory, Provider or Auth design.
