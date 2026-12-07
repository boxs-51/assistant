# UAR-01B3 — Split regression evidence matrix
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Historical frozen source HEAD: 1fda1e6f. Superseded by 6d88ea44 for current-source regression; historical evidence below stays intact. Docs-only follow-up does not change tested source.
Collection: 189 tests, 41 files, exit 0 (5.30s) at mode source; replay correction added no tests.
## Historical frozen-source evidence (1fda1e6f)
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
| projection_fence | 19 | ad0b9ddff3c3fadf73f109fd2f620fab | 0 |
| pending_snapshot_authority | 4 | ad0b9ddff3c3fadf73f109fd2f620fab | 0 |
| raw_authority | 11 | 0ba3ee28c1568f4d402005f248d660da | 0 |
| raw_r6_authority | 8 | 0ba3ee28c1568f4d402005f248d660da | 0 |
| released_resume_reproof | 2 | 0ba3ee28c1568f4d402005f248d660da | 0 |
| renewable_task_finish | 8 | e461dc57df6c2b7080af03004455e6b3 | 0 |
| renewable_resume_claim | 4 | e461dc57df6c2b7080af03004455e6b3 | 0 |
| resume_receipt_binding | 2 | e461dc57df6c2b7080af03004455e6b3 | 0 |
| single_use_runner | 4 | e461dc57df6c2b7080af03004455e6b3 | 0 |
| exact_context_seed | 6 | d26de4d8945cd3a71ab959a468678539 | 0 |
| runner_identity_seed | 5 | d26de4d8945cd3a71ab959a468678539 | 0 |
| live_grant | 8 | d26de4d8945cd3a71ab959a468678539 | 0 |
| local_preparation | 5 | fd48d83bd80f6c73b4d86f08651cc7f4 | 0 |
| owned_runtime_handoff | 9 | fd48d83bd80f6c73b4d86f08651cc7f4 | 0 |
| prestart_handoff | 5 | fd48d83bd80f6c73b4d86f08651cc7f4 | 0 |
| admission_publication_mode | 6 | a111ded4ca3adcd23c4874a126a9965f | 0 |
| descendant_resume_claim | 3 | a111ded4ca3adcd23c4874a126a9965f | 0 |
| descendant_waiting | 4 | a111ded4ca3adcd23c4874a126a9965f | 0 |
| immutable_seed | 5 | a111ded4ca3adcd23c4874a126a9965f | 0 |
| lineage_activation | 4 | 5d2902c0c13e5b3f8d979146d4601b3f | 0 |
| preclaim_publication | 2 | 5d2902c0c13e5b3f8d979146d4601b3f | 0 |
| resume_preack | 4 | 5d2902c0c13e5b3f8d979146d4601b3f | 0 |
| root_runtime | 5 | 5d2902c0c13e5b3f8d979146d4601b3f | 0 |
189/189 final-source direct PASS, 0 pending, 0 failures. This session: 100 NOT_RUN + 33 historical reruns, seven chains exited 0. All groups at most five exact collected test nodes, at most two concurrent jobs; no production/test source changes.
## Historical remaining manifest (1fda1e6f)
None (all 41 files verified on frozen source).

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
Full enumerated B3 regression PASS (189/189, 41 files, frozen source 1fda1e6f). Admission mode scoped PASS; retry replay defect corrected. B3 broader acceptance remains PARTIAL: historical WAITING mode repair, supplemental R9-C fixture bootstrap timeout, post-commit transport/revocation and PostgreSQL remain open. No activation, provider, live migration, push/merge/deploy.

## 6d88ea44 current-source continuation
Historical WAITING: 2 new PASS; 10/189 baseline rerun PASS; 6/6 supplemental R9-C PASS (not part of B3 enumerated matrix). See [historical WAITING](AOS2_UAR01B3_HISTORICAL_WAITING_MODE_20261206.md). Current-source PASS: descendant_waiting 4, immutable_seed rotation 1, renewable_resume_claim 4, admission_publication_mode runtime downgrade 1, historical_waiting_mode 2. Total 12/191 PASS, 179 NOT_RUN. Remaining baseline rerun 179/189. Post-commit transport/revocation and isolated PostgreSQL open. Do not combine counts across source SHAs.

## 6d88ea44 continuation from e65fc0fa (session 2)
Collection: 191 tests / 42 files, exit 0 (5.71s), using venv and canonical SqlAlchemyUnitOfWork model bootstrap. Previous current-source 12 PASS retained. No production/test source changes; five chains, at most two concurrent chains, max five nodes per pytest group; all chains exited 0, output complete. Isolated SQLite; anyio assert-rewrite warning only.

| New group (full file unless remaining) | PASS | Job | Pytest seconds | Exit |
| --- | ---: | --- | ---: | ---: |
| descendant_resume_claim | 3 | 8afbc7185c49d337eeb1e9c0c26260ce | 89.86 | 0 |
| descendant_waiting_rollback | 1 | 8afbc7185c49d337eeb1e9c0c26260ce | 23.02 | 0 |
| descendant_resume_controls | 2 | 8afbc7185c49d337eeb1e9c0c26260ce | 52.59 | 0 |
| released_resume_reproof | 2 | 1996ab20d38365dd970876da7442c2ed | 61.82 | 0 |
| resume_receipt_binding | 2 | 1996ab20d38365dd970876da7442c2ed | 49.50 | 0 |
| task_projection_controls | 5 | 1996ab20d38365dd970876da7442c2ed | 115.63 | 0 |
| admission_publication_mode remaining 5 (exclude runtime WAITING downgrade) | 5 | 73cd9639168908f246bd87aaef6d45f2 | 100.02 | 0 |
| immutable_seed remaining 4 (exclude resume receipt rotation) | 4 | 73cd9639168908f246bd87aaef6d45f2 | 43.37 | 0 |
| preclaim_publication | 2 | 64df6aa554b4377190632012d1c05505 | 21.21 | 0 |
| marked_retry_chain | 2 | 64df6aa554b4377190632012d1c05505 | 50.29 | 0 |
| marked_source | 5 | 64df6aa554b4377190632012d1c05505 | 114.57 | 0 |
| renewable_task_budget | 5 | 4d5fe8dd80e5b5eb6989cafaa514bc6e | 50.42 | 0 |
| lineage_activation | 4 | 4d5fe8dd80e5b5eb6989cafaa514bc6e | 105.06 | 0 |

42 new PASS, 54/191 current-source PASS, 137 NOT_RUN, 0 FAIL/SKIP in completed runs; 16/42 files complete. Historical 189/189 at 1fda1e6f and supplemental R9-C 6/6 at 6d88ea44 retained separately. No pending jobs.

### Remaining 6d88ea44 manifest (NOT_RUN)
| File suffix | Count |
| --- | ---: |
| heartbeat_drain | 2 |
| awaited_preparation | 3 |
| compensation_claim | 3 |
| direct_preparation | 4 |
| fixture_authority | 3 |
| inference_accounting_fence | 3 |
| raw_publication | 7 |
| publication_payload | 2 |
| post_inference_grant | 2 |
| result_publication | 3 |
| task_projection | 3 |
| task_projection_root | 1 |
| projection_fence | 19 |
| pending_snapshot_authority | 4 |
| raw_authority | 11 |
| raw_r6_authority | 8 |
| renewable_task_finish | 8 |
| single_use_runner | 4 |
| exact_context_seed | 6 |
| runner_identity_seed | 5 |
| live_grant | 8 |
| local_preparation | 5 |
| owned_runtime_handoff | 9 |
| prestart_handoff | 5 |
| resume_preack | 4 |
| root_runtime | 5 |
| Total | 137 |

Run `se/tests/integration/test_uar01b3_<suffix>.py`; split any group exceeding five collected nodes into exact selectors. Post-commit transport/revocation and isolated PostgreSQL remain OPEN after full regression; B4 HOLD, ENFORCED OFF.

## 6d88ea44 continuation from 193c15e4 (session 3, checkpoint A)
Collection: 191 tests / 42 files, exit 0 (6.36s); canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite. No source/test changes. At most two concurrent chains, at most five exact nodes per pytest process. Split suffixes _1, _2, etc. denote consecutive collected nodes in each file (five per group except final group). Six completed chains exit 0, output complete. One overlong launch was rejected before execution, replaced by bounded selectors; no test outcome from rejected launch. Anyio assert-rewrite warning only.

| Group | PASS | Job | Pytest seconds | Exit |
| --- | ---: | --- | ---: | ---: |
| heartbeat_drain | 2 | c5fe2b9606967739a48a799bc745d7bb | 65.76 | 0 |
| awaited_preparation | 3 | c5fe2b9606967739a48a799bc745d7bb | 91.82 | 0 |
| compensation_claim | 3 | c5fe2b9606967739a48a799bc745d7bb | 109.28 | 0 |
| direct_preparation | 4 | c5fe2b9606967739a48a799bc745d7bb | 151.54 | 0 |
| fixture_authority | 3 | c5fe2b9606967739a48a799bc745d7bb | 80.84 | 0 |
| inference_accounting_fence | 3 | c5fe2b9606967739a48a799bc745d7bb | 81.68 | 0 |
| post_inference_grant | 2 | 6ea50169f7c88666fea234468dce0e14 | 65.68 | 0 |
| result_publication | 3 | 6ea50169f7c88666fea234468dce0e14 | 90.49 | 0 |
| publication_payload | 2 | 6ea50169f7c88666fea234468dce0e14 | 85.84 | 0 |
| task_projection | 3 | 6ea50169f7c88666fea234468dce0e14 | 137.24 | 0 |
| task_projection_root | 1 | 6ea50169f7c88666fea234468dce0e14 | 27.39 | 0 |
| pending_snapshot_authority | 4 | 6ea50169f7c88666fea234468dce0e14 | 116.54 | 0 |
| raw_authority_1 | 5 | 563b445c64cf347d56a3d2a993d9be3e | 12.09 | 0 |
| raw_authority_2 | 5 | 563b445c64cf347d56a3d2a993d9be3e | 31.10 | 0 |
| raw_authority_3 | 1 | 563b445c64cf347d56a3d2a993d9be3e | 9.52 | 0 |
| raw_r6_authority_1 | 5 | 563b445c64cf347d56a3d2a993d9be3e | 98.41 | 0 |
| raw_r6_authority_2 | 3 | 563b445c64cf347d56a3d2a993d9be3e | 61.68 | 0 |
| projection_fence_1 | 5 | d581d421829bf9c81e8b46e453c4b2cc | 18.36 | 0 |
| projection_fence_2 | 5 | d581d421829bf9c81e8b46e453c4b2cc | 30.40 | 0 |
| projection_fence_3 | 5 | d581d421829bf9c81e8b46e453c4b2cc | 47.68 | 0 |
| projection_fence_4 | 4 | d581d421829bf9c81e8b46e453c4b2cc | 27.41 | 0 |
| renewable_task_finish_1 | 5 | becf73501c7357cc2288eb631c76532f | 43.34 | 0 |
| renewable_task_finish_2 | 3 | becf73501c7357cc2288eb631c76532f | 39.87 | 0 |
| single_use_runner | 4 | becf73501c7357cc2288eb631c76532f | 96.35 | 0 |
| root_runtime | 5 | becf73501c7357cc2288eb631c76532f | 132.07 | 0 |
| resume_preack | 4 | becf73501c7357cc2288eb631c76532f | 92.49 | 0 |
| raw_publication_1 | 5 | f9e6cb817177bb03e7ec751c5c1663ce | 118.84 | 0 |
| raw_publication_2 | 2 | f9e6cb817177bb03e7ec751c5c1663ce | 45.58 | 0 |
| exact_context_seed_1 | 5 | f9e6cb817177bb03e7ec751c5c1663ce | 138.63 | 0 |
| exact_context_seed_2 | 1 | f9e6cb817177bb03e7ec751c5c1663ce | 26.39 | 0 |
| runner_identity_seed | 5 | f9e6cb817177bb03e7ec751c5c1663ce | 157.35 | 0 |

110 new PASS; 164/191 current-source PASS; 27 remaining across four files. Historical 189/189 and supplemental R9-C 6/6 unchanged. In-progress (not counted at checkpoint A): 4ab8942e94fe7189e825f16d921c234b (live_grant 8, local_preparation 5); e656c03c5b627077aba61234b1c8cddd (owned_runtime_handoff 9, prestart_handoff 5). B3 PARTIAL; B4 HOLD, ENFORCED OFF. No transport/PG acceptance yet.

## 6d88ea44 session 3 final regression receipt
Both remaining chains exited 0, output complete. Live grant split 4+4; owned runtime handoff split 5+4 (exact consecutive collection order). All other groups full file.

| Group | PASS | Job | Pytest seconds | Exit |
| --- | ---: | --- | ---: | ---: |
| live_grant_1 | 4 | 4ab8942e94fe7189e825f16d921c234b | 152.08 | 0 |
| live_grant_2 | 4 | 4ab8942e94fe7189e825f16d921c234b | 116.39 | 0 |
| local_preparation | 5 | 4ab8942e94fe7189e825f16d921c234b | 155.43 | 0 |
| owned_runtime_handoff_1 | 5 | e656c03c5b627077aba61234b1c8cddd | 176.69 | 0 |
| owned_runtime_handoff_2 | 4 | e656c03c5b627077aba61234b1c8cddd | 78.21 | 0 |
| prestart_handoff | 5 | e656c03c5b627077aba61234b1c8cddd | 62.96 | 0 |

27 additional PASS; session total 137/137 formerly NOT_RUN; cumulative 191/191 PASS across 42 files on frozen source 6d88ea44, 0 FAIL/SKIP/NOT_RUN, 8 completed chains exit 0, no pending jobs. Historical 189/189 (1fda1e6f) and supplemental R9-C 6/6 preserved separately. No source/test changes. Remaining regression manifest: NONE. B3 broader acceptance PARTIAL: Post-commit Transport/Revocation and isolated PostgreSQL OPEN; next RED-first. B4 HOLD, ENFORCED OFF; no activation, external provider, live migration, push/merge/deploy.

## Superseding source 8a3f88b8
Post-commit result grant RED-first: [checkpoint](AOS2_UAR01B3_POST_COMMIT_RESULT_GRANT_20261206.md). New source scoped 3 new + 6 baseline PASS (9/194 SQLite tests); 185 not rerun on new source. Prior 191/191 remains frozen at 6d88ea44. No physical transport or PostgreSQL acceptance claimed.

## Separate PostgreSQL parity (a9b75b7a)
[Checkpoint](AOS2_UAR01B3_POSTGRES_RENEWABLE_PARITY_20261206.md): real PostgreSQL 18.7 isolated, 4/4 PASS, exit 0, no skip; cluster stop/port/data cleanup verified. Production source unchanged from 8a3f88b8. SQLite manifest remains 194 tests (9 PASS, 185 NOT_RUN); exclude test_uar01b3_postgres_parity.py from SQLite-only collection and run its 4 selectors with required PostgreSQL backend separately. Frozen 191/191 at 6d88ea44 retained. Physical transport/delivery revocation and PostgreSQL live grant/epoch lock-order parity remain OPEN.

## Frozen ba1c0f27 rerun (test commit 1d0a91f6)
Collection: 194 integration tests / 43 files, exit 0, 4.75s. Exclude test_uar01b3_postgres_*.py. ASGI/PG separate. Two chains were canceled after six completed batches because of Host throughput; no canceled batch counts.

| Batch | PASS | Job | Summary |
| --- | ---: | --- | --- |
| 1 | 5 | 0bc9abcdfa339ff68a481df2e80a73c7 | 5 passed, 1 warning in 155.28s (0:02:35) |
| 2 | 5 | cfc380a9c7e5971faa3a129d13d7261d | 5 passed, 1 warning in 162.31s (0:02:42) |
| 3 | 5 | 0bc9abcdfa339ff68a481df2e80a73c7 | 5 passed, 1 warning in 188.34s (0:03:08) |
| 4 | 5 | cfc380a9c7e5971faa3a129d13d7261d | 5 passed, 1 warning in 190.74s (0:03:10) |
| 5 | 5 | 0bc9abcdfa339ff68a481df2e80a73c7 | 5 passed, 1 warning in 234.99s (0:03:54) |
| 6 | 5 | cfc380a9c7e5971faa3a129d13d7261d | 5 passed, 1 warning in 227.01s (0:03:47) |

Exact PASS selectors (do not rerun unless source changes):

- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[retry]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[fork]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[aggregate]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[resume]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_sql_only_descendant_requires_explicit_fixture_and_cannot_claim
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_waiting_cannot_downgrade_resume
- se/tests/integration/test_uar01b3_awaited_preparation.py::test_awaited_preparation_drift_never_acknowledged[read]
- se/tests/integration/test_uar01b3_awaited_preparation.py::test_awaited_preparation_drift_never_acknowledged[checkpoint]
- se/tests/integration/test_uar01b3_awaited_preparation.py::test_awaited_preparation_drift_never_acknowledged[checkpoint_alias]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_compensation_claim_cannot_authorize_execution[grant]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_compensation_claim_cannot_authorize_execution[accounting]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_resume_prestart_compensation_releases_capacity
- se/tests/integration/test_uar01b3_descendant_resume_claim.py::test_descendant_resume_generation_and_replay[retry-False]
- se/tests/integration/test_uar01b3_descendant_resume_claim.py::test_descendant_resume_generation_and_replay[fork-True]
- se/tests/integration/test_uar01b3_descendant_resume_claim.py::test_descendant_resume_generation_and_replay[aggregate-False]
- se/tests/integration/test_uar01b3_descendant_resume_controls.py::test_delegated_resume_claim_cas_rollback
- se/tests/integration/test_uar01b3_descendant_resume_controls.py::test_delegated_resume_race_and_second_generation
- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[retry]
- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[fork]
- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[aggregate]
- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[delegated-fork]
- se/tests/integration/test_uar01b3_descendant_waiting_rollback.py::test_delegated_waiting_release_receipt_failure_rolls_back
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_cannot_mutate_renewable_claim[prepare]
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_cannot_mutate_renewable_claim[recover]
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_cannot_mutate_renewable_claim[legacy_receipt]
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_rejects_even_after_runner_claim
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_descendant_seed_cannot_drift_after_activation[fork]
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_descendant_seed_cannot_drift_after_activation[retry]
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_descendant_seed_cannot_drift_after_activation[aggregate]
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_resume_seed_cannot_mint_usage_or_mutate_input

30/194 PASS, 164 NOT_RUN/unverified; no behavioral failure in completed batches. Remaining manifest is the collected SQLite integration node set minus the above 30. Prior frozen 191/191 at 6d88ea44 and 9/194 at 8a3f88b8 remain separate. No production changes during this rerun.
Chain 0 redacted synthetic receipt SHA256: be4af3a065a6d5ff43a0d659b8b8d56ed3b9b1dcdc7f87a2b438559735a1ddeb
Chain 1 redacted synthetic receipt SHA256: c9dbd68cb96e7474292ee67dcc7626ee33435115fb160b575b0f2f68cfa2dc13

## ba1c0f27 continuation from ac242a71 (2026-12-07)
Two parallel collections (8a2395949ba9ca85878f54d59477f503, 3dea4cda71584af1a1230f67cf75f338) timed out at 60s before tests; excluded. Serial collection exit 0: 194 nodes, 164 remaining, excludes both PG-only files. Host free RAM observed 405 MB / 8045 MB, later 1059 MB; no other processes modified. Serial job baeee4ecdffc5adb6fe6577cb41e49d1 canceled after six completed batches; each pytest subprocess exit 0. No canceled batch counts.

| Batch | PASS | Exit | Pytest summary |
| --- | ---: | ---: | --- |
| 1 | 3 | 0 | 3 passed, 1 warning in 71.54s (0:01:11) |
| 2 | 3 | 0 | 3 passed, 1 warning in 107.67s (0:01:47) |
| 3 | 3 | 0 | 3 passed, 1 warning in 64.70s (0:01:04) |
| 4 | 3 | 0 | 3 passed, 1 warning in 48.98s |
| 5 | 3 | 0 | 3 passed, 1 warning in 48.47s |
| 6 | 3 | 0 | 3 passed, 1 warning in 45.27s |

Additional exact PASS selectors:

- se/tests/integration/test_uar01b3_exact_context_seed.py::test_root_seed_cannot_drift_after_admission
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_runner_seed_cannot_extend_active_deadline
- se/tests/integration/test_uar01b3_fixture_authority.py::test_default_store_rejects_sql_only_descendant_runner
- se/tests/integration/test_uar01b3_fixture_authority.py::test_explicit_fixture_opt_in_still_requires_normal_claim
- se/tests/integration/test_uar01b3_fixture_authority.py::test_fixture_opt_in_does_not_bypass_root_owner
- se/tests/integration/test_uar01b3_heartbeat_drain.py::test_cancel_drains_locked_renewal_before_return[False]
- se/tests/integration/test_uar01b3_heartbeat_drain.py::test_cancel_drains_locked_renewal_before_return[True]
- se/tests/integration/test_uar01b3_historical_waiting_mode.py::test_historical_waiting_without_seed_requires_principal
- se/tests/integration/test_uar01b3_historical_waiting_mode.py::test_sql_only_waiting_retains_mode_and_resumes
- se/tests/integration/test_uar01b3_immutable_seed.py::test_projection_and_context_cannot_rewrite_seed[retry]
- se/tests/integration/test_uar01b3_immutable_seed.py::test_projection_and_context_cannot_rewrite_seed[aggregate]
- se/tests/integration/test_uar01b3_immutable_seed.py::test_seed_receipt_is_reserved
- se/tests/integration/test_uar01b3_immutable_seed.py::test_resume_receipt_rotates_with_generation
- se/tests/integration/test_uar01b3_immutable_seed.py::test_root_receipt_rejects_rewritten_metadata
- se/tests/integration/test_uar01b3_inference_accounting_fence.py::test_lease_loss_at_accounting_boundary[reserve_inference]
- se/tests/integration/test_uar01b3_inference_accounting_fence.py::test_lease_loss_at_accounting_boundary[account_usage]
- se/tests/integration/test_uar01b3_inference_accounting_fence.py::test_accounting_exact_request_claim_and_replay
- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[retry]

18 new PASS; cumulative 48/194 PASS, 146 NOT_RUN/unverified, no behavioral failure or skip in completed batches. Remaining manifest is collection minus all 48 exact PASS selectors in frozen ba1c0f27 sections. No source/test changes. Historical evidence and transport/PG scope preserved. B3 PARTIAL; B4 HOLD; ENFORCED OFF.
Serial receipt SHA256: 81206adf4de74f3e8ec0207c87e75879e8bc8253339703ab735f12d46c928279

## ba1c0f27 continuation from f213bca6 (2026-12-07)
Serial collection exit 0: 194 nodes, exactly 48 excluded and 146 remaining; both PG-only files excluded. Host free RAM 3655 MB / 8045 MB at start. Serial job 333c1dbd30be513b75d8c71614360a87 exited 0, output complete, all ten bounded batches exited 0; no timeout or canceled batch.

| Batch | PASS | Exit | Pytest summary |
| --- | ---: | ---: | --- |
| 1 | 3 | 0 | 3 passed, 1 warning in 34.31s |
| 2 | 3 | 0 | 3 passed, 1 warning in 31.70s |
| 3 | 3 | 0 | 3 passed, 1 warning in 32.17s |
| 4 | 3 | 0 | 3 passed, 1 warning in 34.47s |
| 5 | 3 | 0 | 3 passed, 1 warning in 34.81s |
| 6 | 3 | 0 | 3 passed, 1 warning in 36.07s |
| 7 | 3 | 0 | 3 passed, 1 warning in 33.12s |
| 8 | 3 | 0 | 3 passed, 1 warning in 33.44s |
| 9 | 3 | 0 | 3 passed, 1 warning in 37.95s |
| 10 | 3 | 0 | 3 passed, 1 warning in 34.56s |

Additional exact PASS selectors:

- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[fork]
- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[aggregate]
- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[delegated-fork]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[owner]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[session]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[after_claim]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[before_inference]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[revoked]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[member_removed]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[admission_disabled]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[scoped]
- se/tests/integration/test_uar01b3_local_preparation.py::test_private_resume_method_requires_local_owner[prepare]
- se/tests/integration/test_uar01b3_local_preparation.py::test_private_resume_method_requires_local_owner[recover]
- se/tests/integration/test_uar01b3_local_preparation.py::test_private_resume_method_requires_local_owner[activate]
- se/tests/integration/test_uar01b3_local_preparation.py::test_post_claim_seed_drift_cannot_start_loop
- se/tests/integration/test_uar01b3_local_preparation.py::test_ack_callback_cannot_rewrite_runner_seed
- se/tests/integration/test_uar01b3_marked_retry_chain.py::test_retry_identity_replay_from_marked_root
- se/tests/integration/test_uar01b3_marked_retry_chain.py::test_retry_from_marked_fork_seed
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_source_admission[retry]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_source_admission[fork]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_source_admission[aggregate]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_retry_source_denied[missing-release]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_retry_source_denied[changed-marker]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_real_loop[retry-False]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_real_loop[fork-True]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_real_loop[aggregate-False]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[cancel]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[lost]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[duplicate]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[failure]

30 new PASS; cumulative 78/194 PASS, 116 NOT_RUN/unverified, no behavioral failure or skip in completed batches. Remaining manifest is collection minus all 78 exact PASS selectors in frozen ba1c0f27 sections. No source/test changes. Historical evidence and transport/PG scope preserved. B3 PARTIAL; B4 HOLD; ENFORCED OFF.
Serial receipt SHA256: 1a03e1dc55080bcc52c76c0fafbb3e84e8fd1cea8fd0ff15f6e10a9af738d64f

## ba1c0f27 continuation from ff0ceff8 (2026-12-07)
Serial collection exit 0: 194 nodes, exactly 78 excluded and 116 remaining; both PG-only files excluded. Serial job cec7e34407515764051e5b2f722b67e7 exited 0, output complete, duration 1300233 ms. All 39 bounded batches exited 0 (38 x 3 and 1 x 2); no timeout or canceled batch.

| Batch | PASS | Exit | Pytest summary |
| --- | ---: | ---: | --- |
| 1 | 3 | 0 | 3 passed, 1 warning in 33.56s |
| 2 | 3 | 0 | 3 passed, 1 warning in 31.74s |
| 3 | 3 | 0 | 3 passed, 1 warning in 35.48s |
| 4 | 3 | 0 | 3 passed, 1 warning in 30.70s |
| 5 | 3 | 0 | 3 passed, 1 warning in 33.39s |
| 6 | 3 | 0 | 3 passed, 1 warning in 37.20s |
| 7 | 3 | 0 | 3 passed, 1 warning in 5.90s |
| 8 | 3 | 0 | 3 passed, 1 warning in 5.80s |
| 9 | 3 | 0 | 3 passed, 1 warning in 11.00s |
| 10 | 3 | 0 | 3 passed, 1 warning in 9.67s |
| 11 | 3 | 0 | 3 passed, 1 warning in 14.90s |
| 12 | 3 | 0 | 3 passed, 1 warning in 9.31s |
| 13 | 3 | 0 | 3 passed, 1 warning in 29.24s |
| 14 | 3 | 0 | 3 passed, 1 warning in 5.58s |
| 15 | 3 | 0 | 3 passed, 1 warning in 7.70s |
| 16 | 3 | 0 | 3 passed, 1 warning in 6.26s |
| 17 | 3 | 0 | 3 passed, 1 warning in 19.28s |
| 18 | 3 | 0 | 3 passed, 1 warning in 34.72s |
| 19 | 3 | 0 | 3 passed, 1 warning in 37.01s |
| 20 | 3 | 0 | 3 passed, 1 warning in 30.38s |
| 21 | 3 | 0 | 3 passed, 1 warning in 33.88s |
| 22 | 3 | 0 | 3 passed, 1 warning in 85.44s (0:01:25) |
| 23 | 3 | 0 | 3 passed, 1 warning in 25.56s |
| 24 | 3 | 0 | 3 passed, 1 warning in 24.78s |
| 25 | 3 | 0 | 3 passed, 1 warning in 16.83s |
| 26 | 3 | 0 | 3 passed, 1 warning in 16.36s |
| 27 | 3 | 0 | 3 passed, 1 warning in 17.60s |
| 28 | 3 | 0 | 3 passed, 1 warning in 23.03s |
| 29 | 3 | 0 | 3 passed, 1 warning in 40.16s |
| 30 | 3 | 0 | 3 passed, 1 warning in 41.08s |
| 31 | 3 | 0 | 3 passed, 1 warning in 36.80s |
| 32 | 3 | 0 | 3 passed, 1 warning in 41.47s |
| 33 | 3 | 0 | 3 passed, 1 warning in 73.04s (0:01:13) |
| 34 | 3 | 0 | 3 passed, 1 warning in 67.64s (0:01:07) |
| 35 | 3 | 0 | 3 passed, 1 warning in 70.71s (0:01:10) |
| 36 | 3 | 0 | 3 passed, 1 warning in 71.31s (0:01:11) |
| 37 | 3 | 0 | 3 passed, 1 warning in 54.68s |
| 38 | 3 | 0 | 3 passed, 1 warning in 33.55s |
| 39 | 2 | 0 | 2 passed, 1 warning in 21.82s |

Additional exact PASS selectors:

- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_handoff_rejects_wrong_scope_revision_and_pending_dispatch
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_tool_dispatch_hold
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_raw_pending_snapshot_proof[foreign-invocation]
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_raw_pending_snapshot_proof[wrong-revision]
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_resumed_task_cannot_append_to_old_pending_snapshot
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_pending_snapshot_atomic_stage_and_orphan_denial
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[owner]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[session]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[none]
- se/tests/integration/test_uar01b3_post_inference_grant.py::test_post_inference_revocation_preserves_usage[response]
- se/tests/integration/test_uar01b3_post_inference_grant.py::test_post_inference_revocation_preserves_usage[accounting]
- se/tests/integration/test_uar01b3_preclaim_publication.py::test_unclaimed_root_cannot_publish[checkpoint]
- se/tests/integration/test_uar01b3_preclaim_publication.py::test_unclaimed_root_cannot_publish[finish]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_cancel_after_runner_claim_commit_before_return
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_prestart_cleanup[activation_cancel]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_prestart_cleanup[start_failure]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_prestart_cleanup[cancel_before_entry]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_duplicate_cannot_compensate_winner
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[checkpoint]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[update]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[cas]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[iteration]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_save_cannot_forge_provenance
- se/tests/integration/test_uar01b3_projection_fence.py::test_iteration_requires_actual_parent_and_current_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_runtime_propagates_iteration_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_legacy_writer_compatibility
- se/tests/integration/test_uar01b3_projection_fence.py::test_tool_projection_fence_and_identity
- se/tests/integration/test_uar01b3_projection_fence.py::test_null_checkpoint_cannot_erase_fresh_provenance
- se/tests/integration/test_uar01b3_projection_fence.py::test_waiting_atomic_checkpoint_and_release
- se/tests/integration/test_uar01b3_projection_fence.py::test_waiting_expiry_after_staging_rolls_back
- se/tests/integration/test_uar01b3_projection_fence.py::test_runtime_waiting_transition_uses_fresh_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_task_budget_cannot_forge_or_bypass_execution_lease
- se/tests/integration/test_uar01b3_projection_fence.py::test_tool_projection_promotion_requires_current_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_tool_projection_cannot_cross_execution_parent
- se/tests/integration/test_uar01b3_projection_fence.py::test_fresh_provenance_cannot_use_recovery_projection_writer
- se/tests/integration/test_uar01b3_projection_fence.py::test_real_loop_cancel_iteration_is_fenced[False]
- se/tests/integration/test_uar01b3_projection_fence.py::test_real_loop_cancel_iteration_is_fenced[True]
- se/tests/integration/test_uar01b3_publication_payload.py::test_publication_proof_rejects_payload_drift[checkpoint]
- se/tests/integration/test_uar01b3_publication_payload.py::test_publication_proof_rejects_payload_drift[terminal]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_writer_rejects_fresh_without_fence[update]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_writer_rejects_fresh_without_fence[cas]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_writer_rejects_fresh_without_fence[insert_iteration]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_save_rejects_forged_marker
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_iteration_update_cannot_reparent
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_waiting_resume_cannot_drop_renewable_authority
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_activation_cannot_use_leased_task_execution[retry]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_activation_cannot_use_leased_task_execution[fork]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_activation_cannot_use_leased_task_execution[aggregate]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_tool_projection_parent_and_fence
- se/tests/integration/test_uar01b3_raw_authority.py::test_fresh_waiting_exact_replay_preserves_winner
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[checkpoint]
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[raw_checkpoint]
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[finish]
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[raw_finish]
- se/tests/integration/test_uar01b3_raw_publication.py::test_publication_proof_is_single_use_and_transaction_local
- se/tests/integration/test_uar01b3_raw_publication.py::test_noop_publication_callback_is_not_authority
- se/tests/integration/test_uar01b3_raw_publication.py::test_compensation_cannot_publish_result
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[absent-success]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[inflight]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[terminal-forged]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[foreign-invocation]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[local-running]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_promotion_requires_terminal_proof
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_tool_call_unique_invocation_binding[existing-invocation]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_tool_call_unique_invocation_binding[existing-binding]
- se/tests/integration/test_uar01b3_released_resume_reproof.py::test_released_resume_receipt_corruption_denied[WAITING]
- se/tests/integration/test_uar01b3_released_resume_reproof.py::test_released_resume_receipt_corruption_denied[COMPLETED]
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_atomic_and_replay
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_rollback
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_competing_claims
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_requires_explicit_authority
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_lease_admission_and_replay
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_admission_rollback
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_renewable_lease_scope_and_no_raw_finish
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_competing_root_admission_one_winner
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_legacy_admission_and_forged_fields
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[COMPLETED]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[FAILED]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[CANCELLED]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[TIMEOUT]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_release_and_replay
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_rollback_after_stage
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_wrong_scope_and_no_raw_bypass
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_expiry_after_stage
- se/tests/integration/test_uar01b3_result_publication.py::test_result_publication_rechecks_grant_in_writer[checkpoint]
- se/tests/integration/test_uar01b3_result_publication.py::test_result_publication_rechecks_grant_in_writer[terminal]
- se/tests/integration/test_uar01b3_result_publication.py::test_completion_event_follows_durable_commit
- se/tests/integration/test_uar01b3_resume_preack.py::test_owned_resume_preack[success]
- se/tests/integration/test_uar01b3_resume_preack.py::test_owned_resume_preack[cancel_preack]
- se/tests/integration/test_uar01b3_resume_preack.py::test_resume_preack_rejects_pending_tools_before_consumption
- se/tests/integration/test_uar01b3_resume_preack.py::test_resume_runner_claim_requires_exact_consumed_receipt
- se/tests/integration/test_uar01b3_resume_receipt_binding.py::test_resume_tampered_staged_receipt_rolls_back
- se/tests/integration/test_uar01b3_resume_receipt_binding.py::test_resume_corrupt_committed_receipt_revokes_write_authority
- se/tests/integration/test_uar01b3_root_runtime.py::test_owned_root_runtime_completion
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_cancel_after_admission_commit
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_rejects_foreign_and_unowned_entry
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_rollback_and_retry
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_duplicate_cannot_release_winner
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_runner_agent_identity_snapshot[fork]
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_runner_agent_identity_snapshot[retry]
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_runner_agent_identity_snapshot[aggregate]
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_resume_principal_snapshot
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_root_principal_snapshot
- se/tests/integration/test_uar01b3_single_use_runner.py::test_independent_runtimes_cannot_consume_same_activation
- se/tests/integration/test_uar01b3_single_use_runner.py::test_claim_is_immutable_and_single_use
- se/tests/integration/test_uar01b3_single_use_runner.py::test_claim_rollback_stale_and_release
- se/tests/integration/test_uar01b3_single_use_runner.py::test_raw_cas_cannot_inject_reserved_runner_claim
- se/tests/integration/test_uar01b3_task_projection.py::test_task_projection_write_and_raw_lifecycle_denial[retry-False]
- se/tests/integration/test_uar01b3_task_projection.py::test_task_projection_write_and_raw_lifecycle_denial[fork-True]
- se/tests/integration/test_uar01b3_task_projection.py::test_task_projection_write_and_raw_lifecycle_denial[aggregate-False]
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_projection_same_worker_cross_execution_and_rollback
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_projection_stale_generation_after_resume
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_raw_tool_projection_integrity[foreign-result]
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_raw_tool_projection_integrity[arguments]
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_raw_tool_projection_integrity[committed-result]
- se/tests/integration/test_uar01b3_task_projection_root.py::test_task_root_projection_and_remote_promotion

116 new PASS; cumulative 194/194 PASS, 0 FAIL/SKIP/NOT_RUN. All 194 unique selectors on frozen production ba1c0f27, 43 files. Remaining regression manifest: NONE. No production/test changes. Historical 189/189, frozen 191/191, prior post-commit 9/194, ASGI/TCP 8/8 plus 13 transport regression, PG SQL 4/4 and grant 6/6 remain separate evidence. B3 regression complete; broader acceptance PARTIAL (cross-path lock ordering and transport acceptance scope remain open). B4 HOLD; ENFORCED OFF; no activation/push/merge/deploy.
Serial receipt SHA256: 826f8fa50222aae161b53350aabe4fb70df97e60ad1e54114a71ee51971516f1

## Superseding production f0877d2c (2026-12-07)
After frozen 194/194 at ba1c0f27 (checkpoint 24bc61da), behavioral RED prompted 846cd93e, 6614ba4f, f0877d2c. Test-only a35e4065. No changes to the 43-file SQLite B3 selector set; two PG-only files excluded as before.
Current-source scoped SQLite job 70260811c6586477a19e645467c31321 exited 0, complete, 158047 ms.
| Whole-file selector (se/tests/integration/) | PASS | Exit |
| --- | ---: | ---: |
| test_uar01b3_post_commit_revocation.py | 3/3 (33.92s) | 0 |
| test_uar01b3_post_inference_grant.py | 2/2 (25.66s) | 0 |
| test_uar01b3_live_grant.py | 8/8 (92.62s) | 0 |
13/194 PASS; 181 NOT_RUN/unverified on f0877d2c. Remaining manifest: collect same 194 nodes, subtract all selectors from the three whole files above. Historical 194/194 and all prior evidence unchanged. 51 transport and 13 PG/TCP PASS on current source, separately scoped. B3 PARTIAL, B4 HOLD, ENFORCED OFF.

## Superseding production 3da9674a (2026-12-07)
After f0877d2c 13/194, confirmed behavioral RED led to a1685d99 (R12 authority), 01a740b1 (root admission epoch), 3da9674a (HTTP/SSE replay egress); cd009524 test-only. Historical evidence unchanged. Collection 194, both PG-only files excluded. Priority job eaab9ccf7720bd4ae427f157e87256f7 exited 0, output complete, duration 248108 ms. Eight serial batches, no timeout or cancel.

| Batch | PASS | Exit | Summary |
| --- | ---: | ---: | --- |
| 1 | 3 | 0 | 3 passed, 1 warning in 33.63s |
| 2 | 3 | 0 | 3 passed, 1 warning in 26.94s |
| 3 | 3 | 0 | 3 passed, 1 warning in 12.69s |
| 4 | 3 | 0 | 3 passed, 1 warning in 26.17s |
| 5 | 3 | 0 | 3 passed, 1 warning in 36.10s |
| 6 | 3 | 0 | 3 passed, 1 warning in 34.62s |
| 7 | 3 | 0 | 3 passed, 1 warning in 34.80s |
| 8 | 2 | 0 | 2 passed, 1 warning in 23.30s |

Exact current-source PASS selectors:

- se/tests/integration/test_uar01b3_root_runtime.py::test_owned_root_runtime_completion
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_cancel_after_admission_commit
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_rejects_foreign_and_unowned_entry
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_rollback_and_retry
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_duplicate_cannot_release_winner
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_lease_admission_and_replay
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_admission_rollback
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_renewable_lease_scope_and_no_raw_finish
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_competing_root_admission_one_winner
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_legacy_admission_and_forged_fields
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[owner]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[session]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[after_claim]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[before_inference]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[revoked]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[member_removed]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[admission_disabled]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[scoped]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[owner]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[session]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[none]
- se/tests/integration/test_uar01b3_post_inference_grant.py::test_post_inference_revocation_preserves_usage[response]
- se/tests/integration/test_uar01b3_post_inference_grant.py::test_post_inference_revocation_preserves_usage[accounting]

23/194 PASS; 171 NOT_RUN/unverified on 3da9674a. Remaining manifest: collect same 194 nodes and subtract these 23 exact selectors only. Separate 53 PG grant/TCP and 61 transport PASS; historical 194/194 at ba1c0f27 retained. B3 PARTIAL; lineage ABA and recovery capacity OPEN; B4 HOLD, ENFORCED OFF.
Receipt SHA256: 863956612b5e38f623f0d9c151ac8a093374d7093404221408ab9fd09b2b247c

## Superseding production 24128acf (2026-12-07)
Historical 194/194 at ba1c0f27, 23/194 at 3da9674a retained. Production commits 6cc3a09e, 56f9a4e8, 24128acf; test-only 7fe23f08. 194 unique collected nodes, PG-only files excluded. Serial job 11aa2ecb5f4a735089ca2f7de0992920, max batch 3. Intermediate receipt batches 1-16 exit 0 (job still running at this evidence cut).

| Batch | PASS | Exit | Summary |
| --- | ---: | ---: | --- |
| 1 | 3 | 0 | 3 passed, 1 warning in 31.92s |
| 2 | 3 | 0 | 3 passed, 1 warning in 29.05s |
| 3 | 3 | 0 | 3 passed, 1 warning in 12.37s |
| 4 | 3 | 0 | 3 passed, 1 warning in 24.79s |
| 5 | 3 | 0 | 3 passed, 1 warning in 34.26s |
| 6 | 3 | 0 | 3 passed, 1 warning in 37.35s |
| 7 | 3 | 0 | 3 passed, 1 warning in 34.98s |
| 8 | 3 | 0 | 3 passed, 1 warning in 33.89s |
| 9 | 3 | 0 | 3 passed, 1 warning in 36.07s |
| 10 | 3 | 0 | 3 passed, 1 warning in 36.44s |
| 11 | 3 | 0 | 3 passed, 1 warning in 33.65s |
| 12 | 3 | 0 | 3 passed, 1 warning in 35.13s |
| 13 | 3 | 0 | 3 passed, 1 warning in 36.48s |
| 14 | 3 | 0 | 3 passed, 1 warning in 33.32s |
| 15 | 3 | 0 | 3 passed, 1 warning in 29.05s |
| 16 | 3 | 0 | 3 passed, 1 warning in 26.19s |

Exact current-source PASS selectors (batches 1-16):

- se/tests/integration/test_uar01b3_root_runtime.py::test_owned_root_runtime_completion
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_cancel_after_admission_commit
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_rejects_foreign_and_unowned_entry
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_rollback_and_retry
- se/tests/integration/test_uar01b3_root_runtime.py::test_root_runtime_duplicate_cannot_release_winner
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_lease_admission_and_replay
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_admission_rollback
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_renewable_lease_scope_and_no_raw_finish
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_competing_root_admission_one_winner
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_legacy_admission_and_forged_fields
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[owner]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[session]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[after_claim]
- se/tests/integration/test_uar01b3_live_grant.py::test_live_owner_session_revocation[before_inference]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[revoked]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[member_removed]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[admission_disabled]
- se/tests/integration/test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[scoped]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[owner]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[session]
- se/tests/integration/test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[none]
- se/tests/integration/test_uar01b3_post_inference_grant.py::test_post_inference_revocation_preserves_usage[response]
- se/tests/integration/test_uar01b3_post_inference_grant.py::test_post_inference_revocation_preserves_usage[accounting]
- se/tests/integration/test_uar01b3_descendant_resume_claim.py::test_descendant_resume_generation_and_replay[retry-False]
- se/tests/integration/test_uar01b3_descendant_resume_claim.py::test_descendant_resume_generation_and_replay[fork-True]
- se/tests/integration/test_uar01b3_descendant_resume_claim.py::test_descendant_resume_generation_and_replay[aggregate-False]
- se/tests/integration/test_uar01b3_resume_preack.py::test_owned_resume_preack[success]
- se/tests/integration/test_uar01b3_resume_preack.py::test_owned_resume_preack[cancel_preack]
- se/tests/integration/test_uar01b3_resume_preack.py::test_resume_preack_rejects_pending_tools_before_consumption
- se/tests/integration/test_uar01b3_resume_preack.py::test_resume_runner_claim_requires_exact_consumed_receipt
- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[retry]
- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[fork]
- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[aggregate]
- se/tests/integration/test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[delegated-fork]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_real_loop[retry-False]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_real_loop[fork-True]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_real_loop[aggregate-False]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[cancel]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[lost]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[duplicate]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[failure]
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_handoff_rejects_wrong_scope_revision_and_pending_dispatch
- se/tests/integration/test_uar01b3_owned_runtime_handoff.py::test_owned_task_tool_dispatch_hold
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_atomic_and_replay
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_rollback
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_competing_claims
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_requires_explicit_authority
- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[retry]

48/194 PASS, 146 NOT_RUN at this evidence cut. Separate PG/TCP 70/70 and transport 61/61. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

## 24128acf intermediate regression batches 17-32
Same serial job 11aa2ecb5f4a735089ca2f7de0992920. Additional 16 batches exited 0. Job still running at this evidence cut.

| Batch | PASS | Exit | Summary |
| --- | ---: | ---: | --- |
| 17 | 3 | 0 | 3 passed, 1 warning in 33.37s |
| 18 | 3 | 0 | 3 passed, 1 warning in 33.66s |
| 19 | 3 | 0 | 3 passed, 1 warning in 36.84s |
| 20 | 3 | 0 | 3 passed, 1 warning in 35.73s |
| 21 | 3 | 0 | 3 passed, 1 warning in 33.64s |
| 22 | 3 | 0 | 3 passed, 1 warning in 38.37s |
| 23 | 3 | 0 | 3 passed, 1 warning in 37.03s |
| 24 | 3 | 0 | 3 passed, 1 warning in 34.41s |
| 25 | 3 | 0 | 3 passed, 1 warning in 32.67s |
| 26 | 3 | 0 | 3 passed, 1 warning in 33.17s |
| 27 | 3 | 0 | 3 passed, 1 warning in 32.78s |
| 28 | 3 | 0 | 3 passed, 1 warning in 34.03s |
| 29 | 3 | 0 | 3 passed, 1 warning in 35.41s |
| 30 | 3 | 0 | 3 passed, 1 warning in 33.21s |
| 31 | 3 | 0 | 3 passed, 1 warning in 35.90s |
| 32 | 3 | 0 | 3 passed, 1 warning in 36.68s |

Additional exact current-source PASS selectors:

- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[fork]
- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[aggregate]
- se/tests/integration/test_uar01b3_descendant_waiting.py::test_descendant_waiting[delegated-fork]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[retry]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[fork]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[aggregate]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_preclaim_publication_denied[resume]
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_sql_only_descendant_requires_explicit_fixture_and_cannot_claim
- se/tests/integration/test_uar01b3_admission_publication_mode.py::test_runtime_waiting_cannot_downgrade_resume
- se/tests/integration/test_uar01b3_awaited_preparation.py::test_awaited_preparation_drift_never_acknowledged[read]
- se/tests/integration/test_uar01b3_awaited_preparation.py::test_awaited_preparation_drift_never_acknowledged[checkpoint]
- se/tests/integration/test_uar01b3_awaited_preparation.py::test_awaited_preparation_drift_never_acknowledged[checkpoint_alias]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_compensation_claim_cannot_authorize_execution[grant]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_compensation_claim_cannot_authorize_execution[accounting]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_resume_prestart_compensation_releases_capacity
- se/tests/integration/test_uar01b3_descendant_resume_controls.py::test_delegated_resume_claim_cas_rollback
- se/tests/integration/test_uar01b3_descendant_resume_controls.py::test_delegated_resume_race_and_second_generation
- se/tests/integration/test_uar01b3_descendant_waiting_rollback.py::test_delegated_waiting_release_receipt_failure_rolls_back
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_cannot_mutate_renewable_claim[prepare]
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_cannot_mutate_renewable_claim[recover]
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_cannot_mutate_renewable_claim[legacy_receipt]
- se/tests/integration/test_uar01b3_direct_preparation.py::test_direct_preparation_rejects_even_after_runner_claim
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_descendant_seed_cannot_drift_after_activation[fork]
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_descendant_seed_cannot_drift_after_activation[retry]
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_descendant_seed_cannot_drift_after_activation[aggregate]
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_resume_seed_cannot_mint_usage_or_mutate_input
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_root_seed_cannot_drift_after_admission
- se/tests/integration/test_uar01b3_exact_context_seed.py::test_runner_seed_cannot_extend_active_deadline
- se/tests/integration/test_uar01b3_fixture_authority.py::test_default_store_rejects_sql_only_descendant_runner
- se/tests/integration/test_uar01b3_fixture_authority.py::test_explicit_fixture_opt_in_still_requires_normal_claim
- se/tests/integration/test_uar01b3_fixture_authority.py::test_fixture_opt_in_does_not_bypass_root_owner
- se/tests/integration/test_uar01b3_heartbeat_drain.py::test_cancel_drains_locked_renewal_before_return[False]
- se/tests/integration/test_uar01b3_heartbeat_drain.py::test_cancel_drains_locked_renewal_before_return[True]
- se/tests/integration/test_uar01b3_historical_waiting_mode.py::test_historical_waiting_without_seed_requires_principal
- se/tests/integration/test_uar01b3_historical_waiting_mode.py::test_sql_only_waiting_retains_mode_and_resumes
- se/tests/integration/test_uar01b3_immutable_seed.py::test_projection_and_context_cannot_rewrite_seed[retry]
- se/tests/integration/test_uar01b3_immutable_seed.py::test_projection_and_context_cannot_rewrite_seed[aggregate]
- se/tests/integration/test_uar01b3_immutable_seed.py::test_seed_receipt_is_reserved
- se/tests/integration/test_uar01b3_immutable_seed.py::test_resume_receipt_rotates_with_generation
- se/tests/integration/test_uar01b3_immutable_seed.py::test_root_receipt_rejects_rewritten_metadata
- se/tests/integration/test_uar01b3_inference_accounting_fence.py::test_lease_loss_at_accounting_boundary[reserve_inference]
- se/tests/integration/test_uar01b3_inference_accounting_fence.py::test_lease_loss_at_accounting_boundary[account_usage]
- se/tests/integration/test_uar01b3_inference_accounting_fence.py::test_accounting_exact_request_claim_and_replay
- se/tests/integration/test_uar01b3_local_preparation.py::test_private_resume_method_requires_local_owner[prepare]
- se/tests/integration/test_uar01b3_local_preparation.py::test_private_resume_method_requires_local_owner[recover]
- se/tests/integration/test_uar01b3_local_preparation.py::test_private_resume_method_requires_local_owner[activate]
- se/tests/integration/test_uar01b3_local_preparation.py::test_post_claim_seed_drift_cannot_start_loop
- se/tests/integration/test_uar01b3_local_preparation.py::test_ack_callback_cannot_rewrite_runner_seed

96/194 PASS; 98 NOT_RUN at interim cut. All unique selectors. No source changes. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

## 24128acf intermediate regression batches 33-48
Same serial job 11aa2ecb5f4a735089ca2f7de0992920. Additional 16 batches exited 0. Job still running at this evidence cut.

| Batch | PASS | Exit | Summary |
| --- | ---: | ---: | --- |
| 33 | 3 | 0 | 3 passed, 1 warning in 33.68s |
| 34 | 3 | 0 | 3 passed, 1 warning in 34.01s |
| 35 | 3 | 0 | 3 passed, 1 warning in 33.57s |
| 36 | 3 | 0 | 3 passed, 1 warning in 34.21s |
| 37 | 3 | 0 | 3 passed, 1 warning in 33.81s |
| 38 | 3 | 0 | 3 passed, 1 warning in 35.77s |
| 39 | 3 | 0 | 3 passed, 1 warning in 5.92s |
| 40 | 3 | 0 | 3 passed, 1 warning in 6.58s |
| 41 | 3 | 0 | 3 passed, 1 warning in 10.41s |
| 42 | 3 | 0 | 3 passed, 1 warning in 9.70s |
| 43 | 3 | 0 | 3 passed, 1 warning in 14.52s |
| 44 | 3 | 0 | 3 passed, 1 warning in 9.49s |
| 45 | 3 | 0 | 3 passed, 1 warning in 24.26s |
| 46 | 3 | 0 | 3 passed, 1 warning in 6.14s |
| 47 | 3 | 0 | 3 passed, 1 warning in 8.54s |
| 48 | 3 | 0 | 3 passed, 1 warning in 6.70s |

Additional exact current-source PASS selectors:

- se/tests/integration/test_uar01b3_marked_retry_chain.py::test_retry_identity_replay_from_marked_root
- se/tests/integration/test_uar01b3_marked_retry_chain.py::test_retry_from_marked_fork_seed
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_source_admission[retry]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_source_admission[fork]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_source_admission[aggregate]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_retry_source_denied[missing-release]
- se/tests/integration/test_uar01b3_marked_source.py::test_marked_retry_source_denied[changed-marker]
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_raw_pending_snapshot_proof[foreign-invocation]
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_raw_pending_snapshot_proof[wrong-revision]
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_resumed_task_cannot_append_to_old_pending_snapshot
- se/tests/integration/test_uar01b3_pending_snapshot_authority.py::test_pending_snapshot_atomic_stage_and_orphan_denial
- se/tests/integration/test_uar01b3_preclaim_publication.py::test_unclaimed_root_cannot_publish[checkpoint]
- se/tests/integration/test_uar01b3_preclaim_publication.py::test_unclaimed_root_cannot_publish[finish]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_cancel_after_runner_claim_commit_before_return
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_prestart_cleanup[activation_cancel]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_prestart_cleanup[start_failure]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_prestart_cleanup[cancel_before_entry]
- se/tests/integration/test_uar01b3_prestart_handoff.py::test_owned_activation_duplicate_cannot_compensate_winner
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[checkpoint]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[update]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[cas]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_writer_cannot_mutate_fresh[iteration]
- se/tests/integration/test_uar01b3_projection_fence.py::test_ordinary_save_cannot_forge_provenance
- se/tests/integration/test_uar01b3_projection_fence.py::test_iteration_requires_actual_parent_and_current_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_runtime_propagates_iteration_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_legacy_writer_compatibility
- se/tests/integration/test_uar01b3_projection_fence.py::test_tool_projection_fence_and_identity
- se/tests/integration/test_uar01b3_projection_fence.py::test_null_checkpoint_cannot_erase_fresh_provenance
- se/tests/integration/test_uar01b3_projection_fence.py::test_waiting_atomic_checkpoint_and_release
- se/tests/integration/test_uar01b3_projection_fence.py::test_waiting_expiry_after_staging_rolls_back
- se/tests/integration/test_uar01b3_projection_fence.py::test_runtime_waiting_transition_uses_fresh_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_task_budget_cannot_forge_or_bypass_execution_lease
- se/tests/integration/test_uar01b3_projection_fence.py::test_tool_projection_promotion_requires_current_fence
- se/tests/integration/test_uar01b3_projection_fence.py::test_tool_projection_cannot_cross_execution_parent
- se/tests/integration/test_uar01b3_projection_fence.py::test_fresh_provenance_cannot_use_recovery_projection_writer
- se/tests/integration/test_uar01b3_projection_fence.py::test_real_loop_cancel_iteration_is_fenced[False]
- se/tests/integration/test_uar01b3_projection_fence.py::test_real_loop_cancel_iteration_is_fenced[True]
- se/tests/integration/test_uar01b3_publication_payload.py::test_publication_proof_rejects_payload_drift[checkpoint]
- se/tests/integration/test_uar01b3_publication_payload.py::test_publication_proof_rejects_payload_drift[terminal]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_writer_rejects_fresh_without_fence[update]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_writer_rejects_fresh_without_fence[cas]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_writer_rejects_fresh_without_fence[insert_iteration]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_save_rejects_forged_marker
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_iteration_update_cannot_reparent
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_waiting_resume_cannot_drop_renewable_authority
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_activation_cannot_use_leased_task_execution[retry]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_activation_cannot_use_leased_task_execution[fork]
- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_activation_cannot_use_leased_task_execution[aggregate]

144/194 PASS; 50 NOT_RUN at interim cut. All unique selectors. No source changes. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

## 24128acf final regression receipt (2026-12-07)
Job 11aa2ecb5f4a735089ca2f7de0992920 exited 0, output complete, CHAIN_COMPLETE 0. All 65 JSONL receipts reconciled; SHA256 78acd57a68280399fd52eb8a419bc357a2a45b5058c220b8f0e19ce721f90b3c. Production 24128acf; test-only 7fe23f08.

| Batch | PASS | Exit | Summary |
| --- | ---: | ---: | --- |
| 49 | 3 | 0 | 3 passed, 1 warning in 20.15s |
| 50 | 3 | 0 | 3 passed, 1 warning in 31.99s |
| 51 | 3 | 0 | 3 passed, 1 warning in 33.51s |
| 52 | 3 | 0 | 3 passed, 1 warning in 31.02s |
| 53 | 3 | 0 | 3 passed, 1 warning in 31.99s |
| 54 | 3 | 0 | 3 passed, 1 warning in 32.98s |
| 55 | 3 | 0 | 3 passed, 1 warning in 21.53s |
| 56 | 3 | 0 | 3 passed, 1 warning in 14.87s |
| 57 | 3 | 0 | 3 passed, 1 warning in 16.18s |
| 58 | 3 | 0 | 3 passed, 1 warning in 36.18s |
| 59 | 3 | 0 | 3 passed, 1 warning in 35.15s |
| 60 | 3 | 0 | 3 passed, 1 warning in 36.05s |
| 61 | 3 | 0 | 3 passed, 1 warning in 35.31s |
| 62 | 3 | 0 | 3 passed, 1 warning in 35.24s |
| 63 | 3 | 0 | 3 passed, 1 warning in 37.59s |
| 64 | 3 | 0 | 3 passed, 1 warning in 35.83s |
| 65 | 2 | 0 | 2 passed, 1 warning in 21.98s |

Additional exact current-source PASS selectors:

- se/tests/integration/test_uar01b3_raw_authority.py::test_raw_tool_projection_parent_and_fence
- se/tests/integration/test_uar01b3_raw_authority.py::test_fresh_waiting_exact_replay_preserves_winner
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[checkpoint]
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[raw_checkpoint]
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[finish]
- se/tests/integration/test_uar01b3_raw_publication.py::test_raw_publication_requires_current_grant[raw_finish]
- se/tests/integration/test_uar01b3_raw_publication.py::test_publication_proof_is_single_use_and_transaction_local
- se/tests/integration/test_uar01b3_raw_publication.py::test_noop_publication_callback_is_not_authority
- se/tests/integration/test_uar01b3_raw_publication.py::test_compensation_cannot_publish_result
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[absent-success]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[inflight]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[terminal-forged]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[foreign-invocation]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_result_requires_r6_outcome[local-running]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_promotion_requires_terminal_proof
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_tool_call_unique_invocation_binding[existing-invocation]
- se/tests/integration/test_uar01b3_raw_r6_authority.py::test_raw_tool_call_unique_invocation_binding[existing-binding]
- se/tests/integration/test_uar01b3_released_resume_reproof.py::test_released_resume_receipt_corruption_denied[WAITING]
- se/tests/integration/test_uar01b3_released_resume_reproof.py::test_released_resume_receipt_corruption_denied[COMPLETED]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[COMPLETED]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[FAILED]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[CANCELLED]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once[TIMEOUT]
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_release_and_replay
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_rollback_after_stage
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_finish_wrong_scope_and_no_raw_bypass
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_expiry_after_stage
- se/tests/integration/test_uar01b3_result_publication.py::test_result_publication_rechecks_grant_in_writer[checkpoint]
- se/tests/integration/test_uar01b3_result_publication.py::test_result_publication_rechecks_grant_in_writer[terminal]
- se/tests/integration/test_uar01b3_result_publication.py::test_completion_event_follows_durable_commit
- se/tests/integration/test_uar01b3_resume_receipt_binding.py::test_resume_tampered_staged_receipt_rolls_back
- se/tests/integration/test_uar01b3_resume_receipt_binding.py::test_resume_corrupt_committed_receipt_revokes_write_authority
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_runner_agent_identity_snapshot[fork]
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_runner_agent_identity_snapshot[retry]
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_runner_agent_identity_snapshot[aggregate]
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_resume_principal_snapshot
- se/tests/integration/test_uar01b3_runner_identity_seed.py::test_root_principal_snapshot
- se/tests/integration/test_uar01b3_single_use_runner.py::test_independent_runtimes_cannot_consume_same_activation
- se/tests/integration/test_uar01b3_single_use_runner.py::test_claim_is_immutable_and_single_use
- se/tests/integration/test_uar01b3_single_use_runner.py::test_claim_rollback_stale_and_release
- se/tests/integration/test_uar01b3_single_use_runner.py::test_raw_cas_cannot_inject_reserved_runner_claim
- se/tests/integration/test_uar01b3_task_projection.py::test_task_projection_write_and_raw_lifecycle_denial[retry-False]
- se/tests/integration/test_uar01b3_task_projection.py::test_task_projection_write_and_raw_lifecycle_denial[fork-True]
- se/tests/integration/test_uar01b3_task_projection.py::test_task_projection_write_and_raw_lifecycle_denial[aggregate-False]
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_projection_same_worker_cross_execution_and_rollback
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_projection_stale_generation_after_resume
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_raw_tool_projection_integrity[foreign-result]
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_raw_tool_projection_integrity[arguments]
- se/tests/integration/test_uar01b3_task_projection_controls.py::test_task_raw_tool_projection_integrity[committed-result]
- se/tests/integration/test_uar01b3_task_projection_root.py::test_task_root_projection_and_remote_promotion

Final SQLite: 194/194 PASS, 43 files, 65 batches, 0 FAIL/SKIP/NOT_RUN; anyio assert-rewrite warning only. Separate PG/TCP 70/70, transport 61/61 and corrected R7 oracle 1/1 retained. B3 enumerated regression gate PASS; broader B3 acceptance PARTIAL pending residual scope review (cross-organization identity continuity not independently certified; historical Alembic-head assertion outside matrix). B4 HOLD, ENFORCED OFF, RELEASE HOLD. No activation, source changes, push, merge or deployment.

## Superseding production 0167ddc2 (2026-12-07)
Grant organization continuity: 3 PG behavioral RED to GREEN; 24/73 scoped PG PASS. Full PG attempt timed out; no additional verdict. Transport 63/63 (48 delivery/revocation + 15 Agent Chat Foundation). Historical 24128acf 194/194 SQLite, 70/70 PG/TCP, 61/61 transport retained separately. See AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md.
Current SQLite receipt e5794f43f9b6473c5e93f08588ad20db, exit 0:
- se/tests/integration/test_uar01b3_descendant_resume_claim.py (all 3 collected cases).
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_lease_admission_and_replay
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_atomic_admission_rollback
- se/tests/integration/test_uar01b3_renewable_task_budget.py::test_task_budget_renewable_lease_scope_and_no_raw_finish
6/194 PASS, 188 NOT_RUN. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

## Frozen 0167ddc2 regression continuation
Starting HEAD 6e6cb803, clean tree; diff from 0167ddc2 contains documentation only. Two foreground runs using existing venv and canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite, no source/test changes.

| Selector | PASS | Exit | Pytest time |
| --- | ---: | ---: | --- |
| test_uar01b3_root_runtime.py::test_owned_root_runtime_completion | 1 | 0 | 12.65s |
| test_uar01b3_root_runtime.py::test_root_runtime_rollback_and_retry; test_uar01b3_projection_fence.py::test_legacy_writer_compatibility | 2 | 0 | 14.27s |

Both runs emitted only the existing anyio assertion rewrite warning; no timeout or truncation. Three distinct additional cases, not in prior six. SQLite 9/194 PASS, 185 NOT_RUN; PG 24/73 and transport 63/63 unchanged. Historical 24128acf baseline retained separately. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 continuation from 2761baae
Starting HEAD 2761baae, clean tree; only documentation differs from 0167ddc2. Four completed serial foreground SQLite runs with existing venv and SqlAlchemyUnitOfWork bootstrap; no application or test changes. All selectors below are relative to se/tests/integration.

| Selector(s) | PASS | Exit | Pytest time |
| --- | ---: | ---: | --- |
| test_uar01b3_renewable_task_finish.py::test_task_budget_finish_releases_once; test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_release_and_replay | 5 | 0 | 21.10s |
| test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_rollback_after_stage; test_uar01b3_heartbeat_drain.py (whole file) | 3 | 0 | 30.42s |
| test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_atomic_and_replay; test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_rollback | 2 | 0 | 12.68s |
| test_uar01b3_descendant_waiting.py (whole file) | 4 | 0 | 44.56s |

14 additional distinct PASS, no overlap with previous nine. Each run exit 0, complete output, no timeout; one existing anyio rewrite warning per run. Current SQLite 23/194 PASS, 171 NOT_RUN. PG 24/73 and transport 63/63 unchanged; PG not rerun this session. Historical baselines retained separately. No background jobs started. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 continuation from 877e9b6d
Starting HEAD 877e9b6d, clean tree; documentation-only diff from frozen source. Existing venv and canonical SqlAlchemyUnitOfWork bootstrap; serial isolated SQLite, no source/test changes. Confirmed run: 3 passed, 1 existing anyio rewrite warning in 23.82s, exit 0, complete output.
- se/tests/integration/test_uar01b3_renewable_task_finish.py::test_task_budget_waiting_expiry_after_stage
- se/tests/integration/test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_competing_claims
- se/tests/integration/test_uar01b3_task_projection_root.py (whole file, one case)

Subsequent test_uar01b3_lineage_activation.py whole-file run exceeded the subprocess limit (105s; three progress dots, no final pytest summary; wrapper exit 1). Separate test_uar01b3_renewable_task_budget.py::test_task_budget_competing_root_admission_one_winner exceeded subprocess limit (50s; no pytest output; wrapper exit 1). Neither run has a confirmed verdict; do not count progress dots or classify as behavioral RED. Both subprocess.run calls returned TimeoutExpired; no background job launched. Next: use individual bounded selectors and inspect test execution/fixture timing if timeout recurs, preserve frozen source.

3 additional distinct PASS; current SQLite 26/194 PASS, 168 without confirmed verdict (including timeout groups). PG 24/73 and transport 63/63 unchanged; historical baselines retained. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 timeout diagnostic from cb473a8f
Read back current action, development authority, UAR roadmap, grant continuity checkpoint and regression matrix. Starting HEAD cb473a8f, clean tree; only five documentation files differ from frozen source. Historical receipt at 24128acf contains 65 batches; related batches 3, 11 and 12 completed in 12.37s, 33.65s and 35.13s respectively, retained as historical evidence only.

Two individual existing SQLite lifecycle cases rerun with canonical bootstrap, verbose pytest and --durations=0; no application/test source edits.

| Selector (relative to se/tests/integration) | Setup s | Call s | Teardown s | Pytest total s | Host total s | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| test_uar01b3_renewable_task_budget.py::test_task_budget_competing_root_admission_one_winner | 8.13 | 1.39 | 0.00 | 15.09 | 39.266 | 0 |
| test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[delegated-fork] | 19.63 | 3.44 | 0.00 | 24.09 | 25.811 | 0 |

Both runs collected exactly one case and completed with 1 passed, 1 existing anyio rewrite warning. Setup dominates measured phases; first run also has 24.176s host-versus-pytest elapsed difference (not attributed to any specific cause). Earlier timeouts did not reproduce in these individual runs. Root cause of earlier timeout remains unproven; no behavioral RED, no justification for code changes. Continue bounded serial batches, split slower fixture groups and retain phase timings; no credit for incomplete runs.

2 distinct additional PASS; current SQLite 28/194 PASS, 166 without confirmed verdict. PG 24/73, transport 63/63 unchanged. No new PG run or background job. Historical evidence retained. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 bounded serial continuation from b17e2d94
Starting HEAD b17e2d94, clean tree; only five documentation files differ from frozen source. Existing project venv, canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite, verbose pytest with durations. No application/test changes. Foreground serial subprocesses, individual limits 75/55/50s; each completed batch below returned exit 0.

| Selector(s), relative to se/tests/integration | PASS | Exit | Pytest time |
| --- | ---: | ---: | --- |
| test_uar01b3_renewable_resume_claim.py::test_task_budget_waiting_resume_claim_requires_explicit_authority; test_uar01b3_renewable_task_finish.py::test_task_budget_finish_wrong_scope_and_no_raw_bypass | 2 | 0 | 12.10s |
| test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[retry]; test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[fork] | 2 | 0 | 20.99s |
| test_uar01b3_lineage_activation.py::test_lineage_activation_and_release[aggregate] | 1 | 0 | 11.62s |
| test_uar01b3_fixture_authority.py (all three collected cases: test_default_store_rejects_sql_only_descendant_runner, test_explicit_fixture_opt_in_still_requires_normal_claim, test_fixture_opt_in_does_not_bypass_root_owner) | 3 | 0 | 32.32s |

Eight distinct additional confirmed PASS; lineage activation now 4/4 including prior delegated-fork; renewable task finish 8/8 and renewable resume claim 4/4. Each completed batch has one existing anyio assertion rewrite warning. Setup dominated measured durations (3.53-9.62s per case); no observed behavioral RED. A subsequent combined post_inference_grant (2) and post_commit_revocation (3) batch exceeded its 50s subprocess limit, wrapper exit 124. Four progress PASS markers and fifth incomplete, no final summary; none of those five counted. Next split these into 2 and 1-2 selectors, retain phase timings; no application change justified by timeout alone.

Current SQLite 36/194 PASS, 158 without confirmed verdict; PostgreSQL 24/73 (49 outstanding) and transport 63/63 unchanged. No new PG run or background job. Historical baselines retained. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 bounded serial continuation from 1aa17c89
Starting HEAD 1aa17c89, clean tree; only five documentation files differ from frozen source. Existing project venv, canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite, verbose pytest with durations. Five foreground serial subprocesses with 1-3 cases per batch, limits 60/60/45/75/70s. Every batch completed, exit 0; no timeout or behavioral RED.

| Selector(s), relative to se/tests/integration | PASS | Exit | Pytest time |
| --- | ---: | ---: | --- |
| test_uar01b3_post_inference_grant.py::test_post_inference_revocation_preserves_usage[response]; test_post_inference_revocation_preserves_usage[accounting] (same file) | 2 | 0 | 23.22s |
| test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[owner]; test_post_commit_result_boundary[session] (same file) | 2 | 0 | 21.52s |
| test_uar01b3_post_commit_revocation.py::test_post_commit_result_boundary[none] | 1 | 0 | 11.30s |
| test_uar01b3_result_publication.py (all three: test_result_publication_rechecks_grant_in_writer[checkpoint], [terminal], test_completion_event_follows_durable_commit) | 3 | 0 | 34.07s |
| test_uar01b3_root_runtime.py (test_root_runtime_cancel_after_admission_commit, test_root_runtime_rejects_foreign_and_unowned_entry, test_root_runtime_duplicate_cannot_release_winner) | 3 | 0 | 32.08s |

Eleven distinct additional confirmed PASS; prior incomplete combined grant batch is now fully re-proved. Post-inference Grant 2/2, Post-commit Revocation 3/3, Result Publication 3/3, Root Runtime 5/5 including two earlier PASS. Each completed batch emitted one existing anyio assertion rewrite warning. Setup 8.43-9.42s per case, call 0.76-2.26s; split avoided previous timeout but does not establish root cause. Next: remaining renewable Task Budget legacy/forged-field control and Live Grant selectors, then remaining historical manifest nodes in bounded serial groups. No source/test edits.

Current SQLite 47/194 PASS, 147 without confirmed verdict; PostgreSQL 24/73 (49 outstanding) and transport 63/63 unchanged. No new PG run or background job. Historical baselines retained. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 bounded serial continuation from 32b04acc
Starting HEAD 32b04acc, clean tree; only five documentation files differ from frozen source. Existing project venv, canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite, verbose pytest with durations. Six foreground serial subprocesses, 1-3 cases per batch, limits 50/70/70/60/60/60s. All completed exit 0, no timeout or behavioral RED.

| Selector(s), relative to se/tests/integration | PASS | Exit | Pytest time |
| --- | ---: | ---: | --- |
| test_uar01b3_renewable_task_budget.py::test_task_budget_legacy_admission_and_forged_fields | 1 | 0 | 4.14s |
| test_uar01b3_live_grant.py::test_live_owner_session_revocation[owner], [session], [after_claim] | 3 | 0 | 32.11s |
| test_uar01b3_live_grant.py::test_live_owner_session_revocation[before_inference]; test_catalog_bound_current_personal_agent_grant[revoked], [member_removed] (same file) | 3 | 0 | 33.12s |
| test_uar01b3_live_grant.py::test_catalog_bound_current_personal_agent_grant[admission_disabled], [scoped] | 2 | 0 | 22.60s |
| test_uar01b3_resume_preack.py::test_owned_resume_preack[success], [cancel_preack] | 2 | 0 | 24.19s |
| test_uar01b3_resume_preack.py::test_resume_preack_rejects_pending_tools_before_consumption; test_resume_runner_claim_requires_exact_consumed_receipt (same file) | 2 | 0 | 21.39s |

Thirteen distinct additional confirmed PASS; Renewable Task Budget 5/5 including four earlier PASS, Live Grant 8/8, Resume Pre-ACK 4/4. Each batch emitted one existing anyio assertion rewrite warning. Measured setup 3.32-10.06s, call 0.51-2.81s per case. No source/test edits. Next: Owned Runtime Handoff (9 cases), Pre-start Handoff (5 cases), then remaining manifest in bounded serial groups.

Current SQLite 60/194 PASS, 134 without confirmed verdict; PostgreSQL 24/73 (49 outstanding) and transport 63/63 unchanged. No new PG run or background job. Historical baselines retained. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 bounded serial continuation from d23d2a7c
Starting HEAD d23d2a7c, clean tree; only five documentation files differ from frozen source. Existing project venv, canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite, verbose pytest with durations. Seven foreground serial subprocesses, 2-3 cases per batch, limits 75/75/75/75/65/65/65s. All seven completed exit 0, no timeout or behavioral RED.

| Selector(s), relative to se/tests/integration | PASS | Exit | Pytest time |
| --- | ---: | ---: | --- |
| test_uar01b3_owned_runtime_handoff.py::test_owned_task_real_loop[retry-False], [fork-True], [aggregate-False] | 3 | 0 | 38.63s |
| test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[cancel], [lost], [duplicate] | 3 | 0 | 35.56s |
| test_uar01b3_owned_runtime_handoff.py::test_owned_task_controls[failure]; test_handoff_rejects_wrong_scope_revision_and_pending_dispatch; test_owned_task_tool_dispatch_hold (same file) | 3 | 0 | 38.18s |
| test_uar01b3_prestart_handoff.py::test_cancel_after_runner_claim_commit_before_return; test_owned_activation_prestart_cleanup[activation_cancel], [start_failure] (same file) | 3 | 0 | 42.76s |
| test_uar01b3_prestart_handoff.py::test_owned_activation_prestart_cleanup[cancel_before_entry]; test_owned_activation_duplicate_cannot_compensate_winner (same file) | 2 | 0 | 22.87s |
| test_uar01b3_single_use_runner.py::test_independent_runtimes_cannot_consume_same_activation; test_claim_is_immutable_and_single_use (same file) | 2 | 0 | 23.51s |
| test_uar01b3_single_use_runner.py::test_claim_rollback_stale_and_release; test_raw_cas_cannot_inject_reserved_runner_claim (same file) | 2 | 0 | 22.96s |

Eighteen distinct additional confirmed PASS; Owned Runtime Handoff 9/9 (including Tool Dispatch HOLD control), Pre-start Handoff 5/5, Single-use Runner 4/4. Each completed batch emitted one existing anyio assertion rewrite warning. Measured setup 9.22-15.20s, call 1.46-3.68s per case. An additional Compensation Claim invocation was blocked by the tool safety check, no test result and no retry through alternative mechanisms. No source/test edits. Remaining groups are unverified until independently completed.

Current SQLite 78/194 PASS, 116 without confirmed verdict; PostgreSQL 24/73 (49 outstanding) and transport 63/63 unchanged. No new PG run or background job. Historical baselines retained. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 bounded serial continuation from 5c39e598
Starting HEAD 5c39e598, clean tree; only five documentation files differ from frozen source. Existing project venv, canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite, verbose pytest with durations. Six foreground serial subprocesses, 2-3 cases per batch, limits 75/75/75/65/65/65s. All six completed exit 0, no timeout or behavioral RED.

| Selector(s), relative to se/tests/integration | PASS | Exit | Pytest time |
| --- | ---: | ---: | --- |
| test_uar01b3_exact_context_seed.py::test_descendant_seed_cannot_drift_after_activation[fork], [retry], [aggregate] | 3 | 0 | 34.61s |
| test_uar01b3_exact_context_seed.py::test_resume_seed_cannot_mint_usage_or_mutate_input; test_root_seed_cannot_drift_after_admission; test_runner_seed_cannot_extend_active_deadline (same file) | 3 | 0 | 33.16s |
| test_uar01b3_immutable_seed.py::test_projection_and_context_cannot_rewrite_seed[retry], [aggregate]; test_seed_receipt_is_reserved (same file) | 3 | 0 | 33.01s |
| test_uar01b3_immutable_seed.py::test_resume_receipt_rotates_with_generation; test_root_receipt_rejects_rewritten_metadata (same file) | 2 | 0 | 23.44s |
| test_uar01b3_released_resume_reproof.py (both collected WAITING and COMPLETED cases) | 2 | 0 | 24.12s |
| test_uar01b3_resume_receipt_binding.py (both collected staged rollback and committed receipt cases) | 2 | 0 | 22.38s |

Fifteen distinct additional confirmed PASS; Exact Context Seed 6/6, Immutable Seed 5/5, Released Resume Reproof 2/2, Resume Receipt Binding 2/2. Each batch emitted one existing anyio assertion rewrite warning. Setup 8.82-9.83s, call 1.12-3.03s per case. Prior Compensation Claim tool safety blocker remains unresolved; no retry. Persistence Authority broader group remains partial; remaining manifest cases require completed evidence. Next: remaining runner identity and persistence regression cases, subject to tool authorization. No source/test edits.

Current SQLite 93/194 PASS, 101 without confirmed verdict; PostgreSQL 24/73 (49 outstanding) and transport 63/63 unchanged. No new PG run or background job. Historical baselines retained. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 continuation from 03f44211
Clean starting HEAD, existing venv and canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite. Ten foreground serial batches of 2-3 cases, subprocess limits 60-75s. All exit 0 with complete pytest summaries and one existing anyio rewrite warning per batch.

| Group / batch (in historical manifest order) | PASS | Pytest seconds |
| --- | ---: | ---: |
| Runner Identity Seed: fork, retry, aggregate | 3 | 37.80 |
| Runner Identity Seed: resume, root | 2 | 23.06 |
| Pending Snapshot Authority: first two | 2 | 20.46 |
| Pending Snapshot Authority: last two | 2 | 23.27 |
| Projection Fence: first three | 3 | 5.69 |
| Projection Fence: next three | 3 | 6.60 |
| Projection Fence: next three | 3 | 10.81 |
| Projection Fence: next three | 3 | 11.92 |
| Projection Fence: next three | 3 | 15.02 |
| Projection Fence: last three | 3 | 14.18 |

Exact coverage: all 5 nodes in test_uar01b3_runner_identity_seed.py, all 4 in test_uar01b3_pending_snapshot_authority.py, all 18 in test_uar01b3_projection_fence.py except test_legacy_writer_compatibility (already PASS; excluded from batch ordering). Files relative to se/tests/integration. No overlap with earlier frozen-source evidence. Group totals 5/5, 4/4, 19/19 respectively. Setup 1.51-9.77s; call 0.01-2.78s. No timeout, behavioral RED or source/test edits. Previous Compensation Claim tool safety blocker retained; no retry. Broader persistence acceptance partial.

27 additional distinct PASS. SQLite 120/194 PASS, 74 without confirmed verdict; PG 24/73 and transport 63/63 unchanged. No PG run or background job. Historical baselines preserved. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD. Next: remaining Task Projection, Admission Publication Mode and other unverified manifest groups, subject to tool authorization.

## Frozen 0167ddc2 continuation from d89d5528
Clean starting HEAD, existing venv and canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite. Eight foreground serial batches of 2-3 cases, subprocess limits 65-75s. All exit 0 with complete pytest summaries and one existing anyio rewrite warning per batch.

| Group / batch | PASS | Pytest seconds |
| --- | ---: | ---: |
| Task Projection: entire file | 3 | 41.18 |
| Task Projection Controls: cross execution, stale generation | 2 | 25.06 |
| Task Projection Controls: tool projection integrity | 3 | 51.80 |
| Admission Publication Mode: retry, fork | 2 | 22.72 |
| Admission Publication Mode: aggregate, resume | 2 | 24.30 |
| Admission Publication Mode: SQL-only fixture, runtime waiting | 2 | 24.71 |
| Root Preclaim Publication: entire file | 2 | 23.65 |
| Publication Payload: entire file | 2 | 24.54 |

Exact coverage: all nodes in test_uar01b3_task_projection.py (3), test_uar01b3_task_projection_controls.py (5), test_uar01b3_admission_publication_mode.py (6), test_uar01b3_preclaim_publication.py (2), test_uar01b3_publication_payload.py (2), relative to se/tests/integration. No overlap with previous evidence; Task Projection Root previously PASS and not rerun. Setup 9.27-27.78s; call 1.07-3.03s. No timeout, behavioral RED or source/test edits. Prior Compensation Claim tool safety blocker retained without retry. Broader B3 remains partial.

18 distinct additional PASS. SQLite 138/194 PASS, 56 without confirmed verdict; PG 24/73 and transport 63/63 unchanged. No PG run or background job. Historical baselines preserved. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD. Next: remaining historical manifest groups subject to tool authorization.

## Frozen 0167ddc2 continuation from 75fcc416
Clean starting HEAD; existing venv, canonical SqlAlchemyUnitOfWork bootstrap, isolated SQLite. Historical manifest reconciled: 194 unique nodes, 43 files, 138 previously confirmed PASS across 30 files, 56 remaining across 13 files. Compensation Claim (3) retained as tool safety blocker, no retry. All other remaining 53 nodes completed in 20 foreground serial batches of 2-3 cases, subprocess limits 65-75s, each exit 0 with full summary and existing anyio rewrite warning.

| Group / batch | PASS | Pytest seconds |
| --- | ---: | ---: |
| Descendant Resume Controls + WAITING Rollback | 3 | 38.86 |
| Historical WAITING Mode | 2 | 24.53 |
| Awaited Preparation | 3 | 36.42 |
| Direct Preparation first 3 | 3 | 37.10 |
| Direct Preparation last + Local first 2 | 3 | 36.40 |
| Local Preparation last 3 | 3 | 35.19 |
| Inference Accounting Fence | 3 | 35.72 |
| Marked Retry Chain | 2 | 23.36 |
| Marked Source first 3 | 3 | 33.98 |
| Marked Source last 2 | 2 | 21.76 |
| Raw Authority first 3 | 3 | 6.66 |
| Raw Authority next 3 | 3 | 8.61 |
| Raw Authority next 3 | 3 | 6.32 |
| Raw Authority last 2 | 2 | 12.65 |
| Raw Publication first 2 | 2 | 26.21 |
| Raw Publication next 2 | 2 | 25.22 |
| Raw Publication last 3 | 3 | 44.83 |
| Raw R6 Authority first 3 | 3 | 31.84 |
| Raw R6 Authority next 3 | 3 | 33.42 |
| Raw R6 Authority last 2 | 2 | 30.84 |

All 12 previously unverified non-blocked files now fully PASS. No behavioral RED, timeout or application/test edits. SQLite 191/194 PASS, remaining 3 without confirmed verdict (BLOCKED, not FAIL or SKIP):
- se/tests/integration/test_uar01b3_compensation_claim.py::test_compensation_claim_cannot_authorize_execution[grant]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_compensation_claim_cannot_authorize_execution[accounting]
- se/tests/integration/test_uar01b3_compensation_claim.py::test_resume_prestart_compensation_releases_capacity

PG 24/73 (49 outstanding), transport 63/63 unchanged. Historical baselines preserved. No new PG run or background job. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD. Next: authorized remaining PG regression and owner review of outstanding blocked SQLite evidence; no retry of blocked invocation.
