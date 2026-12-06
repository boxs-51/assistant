# UAR-01B3 — Split regression evidence matrix
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Source HEAD: 211c7f66. Docs-only follow-up does not change tested source.
Collection: 172 tests, 37 files, exit 0 (5.33s).
## Current-source evidence
| Group | Count | Job | Exit |
| --- | ---: | --- | --- |
| Fixture default denial | 1 | 1c3525aeddb7a3beeb479530ba0d6194 | 0 |
| Fixture controls | 2 | fa61dda5656e5ab8e84dbf88858e9022 | 0 |
| Descendant real loops | 3 | cc2db7e65399544e16fc6c73d401bcd4 | 0 |
| Root runtime | 5 | f8497705462a63b6182f694457b69d1f | 0 |
| Resume pre-ACK | 4 | ec11a1bacbcd04345854a1f0e7dd5583 | 0 |
| Raw R6 authority | 8 | d2089bedb3a3719cec2fcedfdaa5ec8d | 0 |
23/172 distinct cases verified on current source; 149 pending current-source rerun. Historical evidence stays in slice checkpoints. All six listed jobs completed; none running.
## Remaining manifest
File suffix below is relative to se/tests/integration/test_uar01b3_<suffix>.py. Split any group larger than 5 cases by exact collected node IDs; run sequentially or at most two jobs to limit SQLite contention. Keep actual exit code and output; never count partial markers.
| Suffix | Pending |
| --- | ---: |
| awaited_preparation | 3 |
| compensation_claim | 3 |
| descendant_resume_claim | 3 |
| descendant_resume_controls | 2 |
| descendant_waiting | 4 |
| descendant_waiting_rollback | 1 |
| direct_preparation | 4 |
| exact_context_seed | 6 |
| heartbeat_drain | 2 |
| immutable_seed | 5 |
| inference_accounting_fence | 3 |
| lineage_activation | 4 |
| live_grant | 8 |
| local_preparation | 5 |
| marked_retry_chain | 2 |
| marked_source | 5 |
| owned_runtime_handoff (excluding real_loop) | 6 |
| pending_snapshot_authority | 4 |
| post_inference_grant | 2 |
| prestart_handoff | 5 |
| projection_fence | 19 |
| raw_authority | 11 |
| released_resume_reproof | 2 |
| renewable_resume_claim | 4 |
| renewable_task_budget | 5 |
| renewable_task_finish | 8 |
| result_publication | 3 |
| resume_receipt_binding | 2 |
| runner_identity_seed | 5 |
| single_use_runner | 4 |
| task_projection | 3 |
| task_projection_controls | 5 |
| task_projection_root | 1 |
## Gate
Do not claim full regression complete. Prioritize publication/live-grant, finish/release and raw projection parity; then remaining fixture groups. Publication guard is runtime-supplied and optional at existing low-level writer boundary; transport delivery, post-commit revoke, PostgreSQL and B5 recovery remain separate. No Main/Gateway activation, external provider, migration, push/merge/deploy.
