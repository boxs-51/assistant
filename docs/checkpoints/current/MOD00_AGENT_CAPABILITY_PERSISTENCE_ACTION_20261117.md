# MOD-00 — action checkpoint / owner-dependency atlas

**Artifact:** MOD00-ACTION-20261117 / v1.0
**Date:** 2026-11-17, Asia/Ho_Chi_Minh
**Baseline:** 91522dc96fa41ee4f5956a77978af3bf5cdea996
**Stage:** MOD00_STATIC_EVIDENCE_PASS / INDEPENDENT_OWNER_APPROVAL_PENDING
**Current task:** Agent–Capability–Persistence dependencies and owner attribution only.

| Stage | Status | Evidence |
|---|---|---|
| Read AS-IS implementation and prior checkpoints | PASS | AOS-2 ADR-001/002, SYS-02/03/09, module audit at 91522dc9 |
| Build static import graph and classify owner | PASS | 121 target modules, 89 external neighbour nodes, 562 edges |
| Verify risk-bearing reverse imports | PASS_STATIC | Agent→Capability 32; Capability→Agent 4 |
| Reconstruct real entrypoint/caller handoff | PASS_SOURCE | Chat, Task, Tool, Claim/Resume, Budget, SQL; 42 AST-verified operations |
| Explicitly separate AS-IS / PROPOSED and authority gates | PASS_DESIGN | D00-01..07 OPEN; AOS-2 NOT FROZEN |
| Reproduce node/edge/operation CSV | PASS (2 independent regenerations) | 210 nodes, 562 import edges, 42 AST symbols; three CSV SHA-256 unchanged across two rebuilds |
| Independent architecture review | HOLD | No owner signoff, no runtime code changes |
| MOD-01 implementation | NOT_STARTED | Requires separate approved default-Agent/compatibility decisions |
| R14 recovery combined tests | DEFERRED | Historical HOLD retained |

## Trạng thái và bước tiếp theo

Current: review D00-01..07 with Agent, Capability, Gateway/Auth, SQL and UBQ owners. Only after authority approval open MOD-01 (Agent default/routing), then MOD-02 (port boundary) and MOD-03 (persistence separation). RED-first and source/caller/failure tracing are mandatory for implementation, not part of this docs-only phase.

### Pinned safety rules

- Never split paired AE Task/Claim/Checkpoint into independent SQL commits.
- Never infer Capability permission from Agent metadata, model output or quota.
- Preserve DIRECT, LOCAL_OFFLINE and multi-agent compatibility until signed migration and rollback.
- No new autonomous Agent loop, second SQL authority, or change to production/source/Main.
- Maintain two pre-existing dirty R14 files untouched and uncommitted.

[Full MOD-00 architecture](MOD00_AGENT_CAPABILITY_PERSISTENCE_ARCHITECTURE_20261117.md) | [Node CSV](MOD00_AGENT_CAPABILITY_PERSISTENCE_NODES_20261117.csv) | [Edge CSV](MOD00_AGENT_CAPABILITY_PERSISTENCE_EDGES_20261117.csv) | [42-operation owner CSV](MOD00_OWNER_ENTRYPOINT_MATRIX_20261117.csv).
