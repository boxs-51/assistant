# AOS-2 — Related System Design Dossiers

**Status:** all dossiers in this directory are **PROPOSED v0.1 (2026-10-29)**; source anchors were inspected at local `main@858004fa` but have **not** been owner-approved, merged, tested E2E or frozen. They are *integration designs*, not replacements for each subsystem's canonical contract.

**Start at [System Architecture Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md)** and the [Cross-System Test & Release Matrix](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md). The [two primary AOS-2 ADRs](../README.md) remain authoritative within their proposed design scope for the single server Agent and Auth/Core seam.

| System | Dossier |
| --- | --- |
| SYS-01 | [Gateway & Session](AOS2_SYS_01_GATEWAY_SESSION.md) |
| SYS-02 | [Capability, Tools & HITL](AOS2_SYS_02_CAPABILITY_TOOLS_HITL.md) |
| SYS-03 | [Agent Execution & Recovery](AOS2_SYS_03_AGENT_EXECUTION.md) |
| SYS-04 | [Client Runtime/UI](AOS2_SYS_04_CLIENT_RUNTIME_UI.md) |
| SYS-05 | [Providers & Inference](AOS2_SYS_05_PROVIDER_INFERENCE.md) |
| SYS-06 | [Context & Memory](AOS2_SYS_06_CONTEXT_MEMORY.md) |
| SYS-07 | [Skills & Publication](AOS2_SYS_07_SKILLS_PUBLICATION.md) |
| SYS-08 | [Assets & Files](AOS2_SYS_08_ASSETS_FILES.md) |
| SYS-09 | [Budget & Task Orchestration](AOS2_SYS_09_BUDGET_ORCHESTRATION.md) |
| SYS-10 | [Observability & Operations](AOS2_SYS_10_OBSERVABILITY_OPERATIONS.md) |
| SYS-11 | [Reserved AIC & Automation](AOS2_SYS_11_AIC_AUTOMATION_RESERVED.md) |

**Reading rule:** `AS_IS` = observation from inspected source; `TARGET` = design obligation pending owner authorization; `RESERVED` = unactivated future subsystem; `GATE` = proof needed. No dossier may silently supersede CTX, CAS, Skill, UBQ, AE, Provider, Auth or legacy-client owner gates.

**Review history:** [Initial Atlas Codex review](../AOS_2_SYSTEM_ATLAS_CODEX_REVIEW_20261029.md) found 0 P0 / 0 P1 / 1 P2. The SYS-06 P2 was corrected to CTX-F5 / CTX-F5-3L with AIC-0-P1 prerequisite; [separate independent delta review](../AOS_2_SYSTEM_ATLAS_SYS06_P2_CODEX_DELTA_REVIEW_20261029.md) now records **PASS_DELTA / RESOLVED_IN_DESIGN**, no new P1/P2 in that scoped fix. **Not a whole-platform FROZEN decision.** Owner sign-offs and AE-R14 production exit remain HOLD. See [Owner Review Packet](../AOS_2_OWNER_REVIEW_AND_FREEZE_READINESS_20261029.md).
