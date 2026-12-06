# UAR-01B3 — Split regression evidence matrix
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Frozen source HEAD: 1fda1e6f. Docs-only follow-up does not change tested source.
Collection: 189 tests, 41 files, exit 0 (5.30s) at mode source; replay correction added no tests.
## Current-source evidence
| Group | Count | Job | Exit |
| --- | ---: | --- | --- |
| marked_retry_chain | 2 | 6ec57d607dc8ea14b9e447d8ce15c7b8 | 0 |
| marked_source | 5 | 00c0d1ec52962adfde93907c24fd85a3 | 0 |
| heartbeat_drain | 2 | b613285d81a527cc3ca06a3c4f6239bd | 0 |
| awaited_preparation | 3 | b613285d81a527cc3ca06a3c4f6239bd | 0 |
| compensation_claim | 3 | b613285d81a527cc3ca06a3c4f6239bd | 0 |
| direct_preparation | 4 | b613285d81a527cc3ca06a3c4f6239bd | 0 |
| descendant_resume_controls | 2 | 5a044cc40b8e86c86390bd514219defc | 0 |
| descendant_waiting_rollback | 1 | 5a044cc40b8e86c86390bd514219defc | 0 |
| fixture_authority | 3 | 5a044cc40b8e86c86390bd514219defc | 0 |
| inference_accounting_fence | 3 | 5a044cc40b8e86c86390bd514219defc | 0 |
| raw_publication | 7 | 84ce5eba2249ffcba1589ff7e3c80016 | 0 |
| publication_payload | 2 | 84ce5eba2249ffcba1589ff7e3c80016 | 0 |
| post_inference_grant | 2 | 84ce5eba2249ffcba1589ff7e3c80016 | 0 |
| result_publication | 3 | 84ce5eba2249ffcba1589ff7e3c80016 | 0 |
| task_projection | 3 | fe2468c9c92adc68eceea1a3022968fa | 0 |
| task_projection_controls | 5 | fe2468c9c92adc68eceea1a3022968fa | 0 |
| task_projection_root | 1 | fe2468c9c92adc68eceea1a3022968fa | 0 |
| renewable_task_budget | 5 | fe2468c9c92adc68eceea1a3022968fa | 0 |
56/189 final-source direct PASS; 33 distinct historical PASS on 9a05be93; 100 not exercised on either source. 133 pending strict final-source rerun (100 new + 33 historical). All four new chains exited 0. No running jobs. Raw publication split 4+3; all other new groups at most five tests.
## Remaining manifest
Suffix relative to se/tests/integration/test_uar01b3_<suffix>.py. Prioritize NOT_RUN before historical reruns. Split groups larger than 5 by exact node IDs; at most two jobs; preserve actual exit and output. Keep source frozen except confirmed regression fixes.
| Suffix | Pending | Evidence |
| --- | ---: | --- |
| admission_publication_mode | 6 | Historical PASS on 9a05be93 |
| descendant_resume_claim | 3 | Historical PASS on 9a05be93 |
| descendant_waiting | 4 | Historical PASS on 9a05be93 |
| exact_context_seed | 6 | NOT_RUN |
| immutable_seed | 5 | Historical PASS on 9a05be93 |
| lineage_activation | 4 | Historical PASS on 9a05be93 |
| live_grant | 8 | NOT_RUN |
| local_preparation | 5 | NOT_RUN |
| owned_runtime_handoff | 9 | NOT_RUN |
| pending_snapshot_authority | 4 | NOT_RUN |
| preclaim_publication | 2 | Historical PASS on 9a05be93 |
| prestart_handoff | 5 | NOT_RUN |
| projection_fence | 19 | NOT_RUN |
| raw_authority | 11 | NOT_RUN |
| raw_r6_authority | 8 | NOT_RUN |
| released_resume_reproof | 2 | NOT_RUN |
| renewable_resume_claim | 4 | NOT_RUN |
| renewable_task_finish | 8 | NOT_RUN |
| resume_preack | 4 | Historical PASS on 9a05be93 |
| resume_receipt_binding | 2 | NOT_RUN |
| root_runtime | 5 | Historical PASS on 9a05be93 |
| runner_identity_seed | 5 | NOT_RUN |
| single_use_runner | 4 | NOT_RUN |

## Historical source evidence added this session
### 9a05be93 (33/189)
- Mode 6 PASS, WAITING 4 PASS, immutable seed 5 PASS: see AOS2_UAR01B3_ADMISSION_PUBLICATION_MODE_20261206.md.
- Lineage activation 4 PASS and descendant resume claim 3 PASS: 7bd3e803f40b9fda3571c955b9459120 (per-group exit 0; overall exit 1 due to marked retry chain RED, now corrected).
- Root runtime 5 PASS, pre-ACK 4 PASS, root preclaim 2 PASS: 7dd8b6ca69bf95368dacc3f195b67d9b, exit 0.
### 62ffe0a6 (15/183)
- Prior matrix evidence remains in b44150f2 and AOS2_UAR01B3_ROOT_PRECLAIM_PUBLICATION_20261206.md.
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
Admission mode scoped PASS; retry replay defect corrected. Historical WAITING mode repair, supplemental R9-C fixture bootstrap timeout, post-commit transport/revocation, PostgreSQL and complete B3 regression open. No activation, provider, live migration, push/merge/deploy.
