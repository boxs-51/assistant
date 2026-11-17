# MOD-01 S2 — Decision & action checkpoint

**Artifact:** MOD01-S2-ACTION-20261117 v1.0
**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Source baseline:** 3563cfa148f735ac96bf98b436253d1ac86b612b
**Branch:** design/mod01-s2-default-agent-alias-20261117
**Status:** DESIGN_POLICY_SELECTED / IMPLEMENTATION_NOT_STARTED / AOS2_OWNER_FREEZE_PENDING
**Scope:** design documents and test-case matrix only. No deployment config, runtime, DB, client UI or Main modification.

## Decision ledger (technical design vs owner authority)

| Decision | Chosen design | Authority and current gate |
|---|---|---|
| D00-01 default | agent-coordinator as the single product AGENT Chat candidate | DESIGN_SELECTED, owner acceptance of manifest+instruction SHA pending |
| D00-01 policy owner | Existing server ConfigSchema.agent + bootstrap/AgentResolver | DESIGN_SELECTED, no implemented config binding |
| D00-01 alias | Version mod01-s2-v1; empty alias allowlist | DESIGN_SELECTED, no alias activated |
| D00-01 mismatch | Both untrusted selectors must map to same canonical definition; otherwise typed deny | DESIGN_SELECTED, code/tests pending |
| D00-01 no selector | ENFORCED AGENT -> server canonical, never implicit DIRECT | DESIGN_SELECTED, controlled cutover pending |
| D00-02 compatibility | Existing public Multi-Agent and specialist routes retained; LOCAL_OFFLINE and deliberate DIRECT retained until independent migration | DESIGN_SELECTED preserve baseline; deprecation approval NOT_GRANTED |
| AOS2 ADR-001/002 | Owner-scoped Identity, catalog permission, Capability grant and L/R admission gates remain intact | CROSS_OWNER_SIGNOFF_PENDING / CR-02 and R14 HOLD not closed |

## Progress

| Stage | Status | Evidence |
|---|---|---|
| Review MOD-00/MOD-01 S1/AOS-2 source & owner matrix | PASS_SOURCE | Resolver, Workflow, Auth/Gateway DTO, support loader, client UI, manifest |
| Choose server default and empty alias list | PASS_DESIGN | Candidate agent-coordinator, no invented aliases |
| Pin content identity | PASS_SOURCE | manifest SHA f983334e88c701743dd28e8992d7158e1e4aeddf202816a7f96b9a4f68ca0456; instruction SHA 6da8fb9b83c2060971d115471047c846725f4b7795a706a86f2c04f1cb603d4d |
| Define untrusted selector/owner/security semantics | PASS_DESIGN | Explicit and metadata both validated, deny mismatch, key-only principal fail-closed |
| Write phased compatibility/rollback/HTTP-SSE contract | PASS_DESIGN | Existing public APIs retained; one terminal event; no dual-dispatch |
| RED-first test-case matrix | PASS_DESIGN | 41 test scenarios with typed expected response and negative oracle; execution_status NOT_RUN_DESIGN_ORACLE |
| Design file & matrix verification | PASS_STATIC | 16 + 3 Markdown links resolved, 41 x 9 CSV, two deterministic regenerations using tracked generator, both manifest/instruction SHA match; Git scope to be checked at commit |
| Runtime implementation and live integration | NOT_STARTED | Requires next explicit implementation authority; do not run R14 recovery campaign |
| Independent AOS-2 freeze/owner approvals | HOLD | Existing AOS-2 owner packet NOT SIGNED, Auth/Gateway/Capability CR-02/R14 separate |

## Immediate next work

1. Independently audit this S2 design and obtain sign-off for canonical definition and both content fingerprints, Auth owner-scoped Identity, and Gateway HTTP/SSE failure behavior.
2. Upon explicit approval, write RED tests for the 41 scenario matrix. Use existing AgentResolver, WorkflowRuntime, ConfigSchema.agent and LocalSupportLoader; do not introduce another Agent registry, token parser or reasoning loop.
3. Implementation may allow LEGACY and ENFORCED policy generations, but must not silently activate new semantics, change the public Multi-Agent API or grant manifest-listed Tools.
4. After component contracts PASS, benchmark latency/SQL and isolate UI/HTTP/SSE integration; R14 multiworker/restart/combined recovery remains postponed.
5. Record exact commit SHA and rollback gate before any controlled deployment switch.

**Preservation:** CHECK_POINT_ACTION.md and AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md were already dirty before this task; do not stage, overwrite or commit either. Existing MOD-01 S1 code and historical checkpoints remain unchanged.

[Full S2 ADR](MOD01_S2_DEFAULT_AGENT_ALIAS_POLICY_20261117.md) | [S2 41-case matrix](MOD01_S2_SELECTION_ACCEPTANCE_MATRIX_20261117.csv) | [Rebuild generator](../../../tools/generate_mod01_s2_oracles.py) | [MOD-00 owner matrix](MOD00_OWNER_ENTRYPOINT_MATRIX_20261117.csv).

## Exact design verification receipt

- 2026-11-17: project venv verified 41 rows, 9 CSV columns, 41 distinct ordered scenario IDs; all cases explicitly NOT_RUN_DESIGN_ORACLE.
- Two regenerations SHA-256 unchanged: 016eebb19ff6919a9c75effb6b36888e203fcc2c36f9c88ef797585f303e0aa6.
- ADR Markdown SHA-256: 70b3e4833f489d7aae4d6399fc7ee029663130836dcee1e218f32d3649b18157; 18 valid relative links, one Mermaid block.
- Candidate manifest and instruction SHA pins match current tracked source. Runtime implementation tests for S2 were deliberately NOT_RUN; S1 tests remain separately certified.
