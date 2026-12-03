# AOS-2 ADR-004 — Goal / Risk / HITL V2 checkpoint
2026-12-03 (+07) | UAR-00 architecture extension | DEVELOPMENT / DOCS ONLY
Baseline: d4c8017940ff4e9454ea87053b54f52da12264e6 (clean before edit)
Branch: feature/mod01-s2-server-default-red-first

Owner approved preceding Goal, advisory Risk Scanner and three-level HITL V2 design, and requested ADR-004 plus architecture/roadmap/checkpoint updates. [ADR-004](../../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) is the active design overlay; [ADR-003](../../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) remains the convergence contract. No full AOS-2 freeze.
- Baseline scan: 9 source observations, 0 literal goal_id/acceptance_criteria references in tracked server/client Python. Existing RiskAnalyzer/HITL and coordinator retained as reuse candidates.
- Requirements G01-G08, S01-S07, H01-H08; 14 GA acceptance oracles planned. No runtime tests executed.
- Owner-approved design choices: multi-Goal session, soft-delete, evidence-based completion, default L2, explicit scoped L3. Scanner advisory only; mandatory authorization separate.
- UAR-02A/B and UAR-03A/B/C integrated under existing parent stages. UAR-01 remains NEXT. U01-U15 and PS goals retained.
- Detailed field permissions, SQL schema, retention, mode precedence and grant lifetimes pending implementation design.
- Precommit documentation verification PASS: 10 expected Markdown files only (8 modified, 2 new); 20/20 local link occurrences resolve; 23 requirement IDs, 9 source observations, 14 acceptance oracles, 15 HITL matrix cells and 5 child stages present; git diff --check exit 0. LF/CRLF normalization warnings only. ADR-004 SHA256 (precommit LF bytes): 122211912cd2591d72270f359d0b28edcd8e9515cb8364bae145fae10334ce9f. Commit and clean readback reported separately.
- No runtime/source/schema changes, provider egress, push/merge/deploy/live migration or ENFORCED activation. Release HOLD; independent review not run.
