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
