# UAR-01B3 — Split regression evidence matrix
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Source HEAD: 62ffe0a6. Docs-only follow-up does not change tested source.
Collection: 183 tests, 40 files, exit 0 (7.35s).
## Current-source evidence
| Group | Count | Job | Exit |
| --- | ---: | --- | --- |
| Root preclaim denial | 2 | cd41e4faa1b6ed5726e7d0a457fbb77f | 0 |
| Renewable finish (test_task_budget_finish_releases_once) | 4 | 93ddec94c7f4c6d85e79ee0d92b268a9 | 0 |
| Root runtime | 5 | 2cd50199f38f9cfe4ff8b1d0a357b565 | 0 |
| Raw publication (requires_current_grant) | 4 | 9f85029239bad5709644644768877854 | 0 |
15/183 distinct cases verified; 168 pending current-source rerun. All four jobs completed, none running.
## Remaining manifest
Suffix relative to se/tests/integration/test_uar01b3_<suffix>.py. Split groups larger than 5 using exact node IDs; at most two jobs; record exit and output.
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
| fixture_authority | 3 |
| heartbeat_drain | 2 |
| immutable_seed | 5 |
| inference_accounting_fence | 3 |
| lineage_activation | 4 |
| live_grant | 8 |
| local_preparation | 5 |
| marked_retry_chain | 2 |
| marked_source | 5 |
| owned_runtime_handoff | 9 |
| pending_snapshot_authority | 4 |
| post_inference_grant | 2 |
| prestart_handoff | 5 |
| projection_fence | 19 |
| publication_payload | 2 |
| raw_authority | 11 |
| raw_publication (excluding requires_current_grant) | 3 |
| raw_r6_authority | 8 |
| released_resume_reproof | 2 |
| renewable_resume_claim | 4 |
| renewable_task_budget | 5 |
| renewable_task_finish (excluding test_task_budget_finish_releases_once) | 4 |
| result_publication | 3 |
| resume_preack | 4 |
| resume_receipt_binding | 2 |
| runner_identity_seed | 5 |
| single_use_runner | 4 |
| task_projection | 3 |
| task_projection_controls | 5 |
| task_projection_root | 1 |

## Historical source evidence (do not count toward current-source coverage)
### 211c7f66 (32/172)
| Group | Count | Job | Exit |
| --- | ---: | --- | --- |
| Fixture default denial | 1 | 1c3525aeddb7a3beeb479530ba0d6194 | 0 |
| Fixture controls | 2 | fa61dda5656e5ab8e84dbf88858e9022 | 0 |
| Descendant real loops | 3 | cc2db7e65399544e16fc6c73d401bcd4 | 0 |
| Root runtime | 5 | f8497705462a63b6182f694457b69d1f | 0 |
| Resume pre-ACK | 4 | ec11a1bacbcd04345854a1f0e7dd5583 | 0 |
| Raw R6 authority | 8 | d2089bedb3a3719cec2fcedfdaa5ec8d | 0 |
| Result publication and post-inference grant | 5 | 090577b68474f2d44ffb4de765c63560 | 0 |
| Owner/Session grant | 4 | 8dabdf4829743878f136033edf4c5138 | 0 |
- 196f0f2b: 16 distinct scoped PASS, see AOS2_UAR01B3_RAW_PUBLICATION_PARITY_20261206.md.
- dd02678f: 14 distinct scoped PASS, see AOS2_UAR01B3_PUBLICATION_PAYLOAD_BINDING_20261206.md.
## Gate
Claimed raw publication, exact payload and root preclaim denial have scoped PASS. Descendant/resume unclaimed publication mode, raw SQL-only classification, post-commit revocation and transport delivery, PostgreSQL and full regression remain open. No activation, provider, live migration, push/merge/deploy. No full-suite claim.
