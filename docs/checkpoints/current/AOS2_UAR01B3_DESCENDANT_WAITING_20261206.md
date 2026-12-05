# UAR-01B3 — Descendant WAITING
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: 07ea2d19 (marked Retry chain)
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [prior checkpoint](AOS2_UAR01B3_MARKED_RETRY_CHAIN_20261206.md).

## Scope
- Remove only descendant WAITING exclusion at TaskBudgetService and renewable finish repository. Reuse existing normalized checkpoint staging, exact release receipt, Task/Branch/Budget/Execution locks, lease/lineage checks and atomic active_executions/active_parallel_agents decrement.
- Preserve root finish/WAITING, terminal release, used executions, branch count, marker and generation. Old owner cannot write; raw unowned transitions remain denied. ResumeClaim still root-only at this slice; no dispatch or runtime activation.

## Evidence
- RED job d001657fbb3bdabace2effaec6899a2b: 4 FAIL, 100.90s, exit 1, Invalid renewable Task finish authority for Retry, Fork, Aggregate, delegated Fork; actual admission and lease activation.
- GREEN job 1d78639bef42916df3870c7eb89944dd: 4 PASS, 63.89s, exit 0, output complete. Valid REF_BACKED checkpoint, release/replay, old owner denied, mismatched replay denied, delegated capacity accounted exactly once.
- Additional delegated release receipt fault injection after staging and budget/execution CAS, followed by root finish regression job b94dc633c7b90c4534a3c620b2bbe6c7: 9 PASS in 92.63s (1 delegated rollback + 8 root finish regression); exact failure injection restored checkpoint, lease and both capacity counters.
- Commands: venv/Scripts/python.exe -B -m pytest -vv -p no:cacheprovider se/tests/integration/test_uar01b3_descendant_waiting.py --tb=short; rollback test_uar01b3_descendant_waiting_rollback.py and test_uar01b3_renewable_task_finish.py.

## Remaining
- Lineage-aware ResumeClaim must preserve original activation kind, parent/source/checkpoint identity and incarnation, acquire delegated capacity and mint next generation atomically. Test competing claims, fault rollback, old generation denial, replay identity and repeated continuation.
- No descendant runtime handoff, expiry handling, PostgreSQL, real provider, push/merge/deploy/live migration or ENFORCED change.
