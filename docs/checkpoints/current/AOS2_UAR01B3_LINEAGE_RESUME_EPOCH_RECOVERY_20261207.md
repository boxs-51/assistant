# UAR-01B3 lineage epoch, ResumeClaim ABA and owned capacity recovery
Base 1a945f7f; descendant commit 6cc3a09e; resumed session from 6cc3a09e with two dirty RED test files. Development only. Frozen ba1c0f27 SQLite 194/194; historical 3da9674a SQLite 23/194, PG 53/53, transport 61/61 remain separate evidence. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Descendant activation (prior session)
- 6cc3a09e binds grant epoch in Retry/Fork/Aggregate activation UoW via ChatGrantEpochAuthority and existing RenewableTaskLease/_descendant_activation_values. RED bb18757c699664bdbcb1d79e56341a32: 3 failed, 3 passed, 8.57s, exit 1; receipt SHA256 99af6dc555c49237735c75f3ef0d106088a9ab9a5efcf731790a11a4eaf56eb1. GREEN 6944a487f8453d8a0d0f673e35df8530: 6/6, 7.34s, exit 0; SHA256 4d0b0add8f1c349d5a5c7af78713662abc4ae3ea326f86fd69ed676397c88d0e.
- Scope: permission-backed activation with explicitly supplied catalog; unbound permission-backed runner fails closed. No gateway activation.

## ResumeClaim epoch continuity
- RED bbc854f8ffe0cb6ccd378660afed2720: 3 failed, 9 passed, 13.41s, exit 1. Existing renewable epoch survived lease replacement but stale grant allowed claim consumption and capacity reacquisition. SHA256 3b929b5eff685bd5e122a4c59353ffe79b864549350088ec9d9e9fc83e0e19c3.
- 56f9a4e8 reuses _require_live_task_runner_grant_in_uow against released execution in the same transaction, before new generation and capacity writes. Bound grant requires exact prepared context/principal and catalog; deny stale epoch with rollback. Owned runtime supplies catalog/context. Legacy no-catalog unbound fixtures preserve original contract. Tests reuse existing waiting plan helper.
- GREEN 5fa61027c5dd451d33a1cb93b16b14f4: 12/12, 26.51s, exit 0, complete. SHA256 7b7b20321244d5e6383f34a108ebbe8c1c101748cadbc11a7de7e2cce32b2790. Three stale ABA cases retain WAITING revision, CREATED claim, exact budget; three current resume controls maintain epoch 2 and generation 2. Same organization tested; cross-organization identity continuity not independently certified.

## Owned capacity recovery
- RED 341b738f31a30ab42cba958c882e0dd0: 5 failed, 16 passed, 49 deselected in 42.37s, exit 1; SHA256 d8f4136ef783b3882c930aaa6d568c296272c11fc854d5c84d5c59e4d3258558. Root after-claim and after-inference, Retry/Fork/Aggregate after-claim retained RUNNING capacity on SQL grant epoch change. Supersedes the previous PG after-claim oracle (intentional retained capacity); old receipts remain historical.
- 24128acf: after heartbeat drain, epoch-bound runner grant denial triggers existing exact renewable Task CANCELLED lifecycle and RELEASE_EXECUTION receipt, not a new recovery authority. No result publication, no inference after grant denial, incurred inference count preserved. Only LEASE_RUNNER_GRANT_REJECTED on a still-owned epoch-bound runner; stale/expired lease remains untouched. Unbound lease legacy behavior unchanged; no general expired-lease reclamation or terminal-commit rollback.
- GREEN 391c5532e4cf6f0b64cfbfdec451d198: 21 passed, 49 deselected, 55.86s, exit 0, complete; SHA256 a3fbeb979ea0ab157dbf3157e00f57cab66bde3b0ea914f4e098599351387d5c. Five behavioral RED to GREEN; expired lease control and prior committed result preservation PASS. All PG test clusters isolated PostgreSQL 18.7, stop readback, port free, temporary data removed after each completed run.

## Frozen current source
24128acf; 194-case SQLite regression must be rerun, prior 194/194 is historical only. Full PG grant suite and transport regression pending at this checkpoint. No schema/migration change, no production rollout or B4 activation, no push/merge/deploy.

## Final-source PostgreSQL and transport
- Production 24128acf, full grant/TCP job 3d591946be677b64a17c326860a3ab6a: 70/70 PASS, 166.34s pytest, 230625ms process, exit 0, complete. SHA256 f95ea45e842ce592068e3552850f8abb9c1489d1d279054d93470e86ef1910ce. Isolated PG18.7 preflight 0, stop readback, port free, password file absent, temporary data removed. Historical 53/53 retained.
- Transport suite job 94c94a5a3993a8830786438dbe5b4f50: 61 transport/related cases PASS, one additional legacy R7 retry test failed due outdated monkeypatch signature (unexpected context keyword), exit 1. Test-only 7fe23f08 forwards kwargs without weakening assertions. R7 retry oracle rerun 708e3d51d33228b682b80d593d3a7160: 1/1 PASS, 19.02s, exit 0, complete. Production source unchanged. Known Alembic-head assertion outside this matrix remains historical.
- Full SQLite runner launched serial on 24128acf, 194 exact selectors, batches <=3, PG-only files excluded. Job 11aa2ecb5f4a735089ca2f7de0992920. Record completed receipts separately before counting PASS.

## Final SQLite regression receipt (2026-12-07)
- Job 11aa2ecb5f4a735089ca2f7de0992920 exited 0, complete; 194/194 PASS, 43 files, 65 serial batches, no failures/skips/pending. JSONL SHA256 78acd57a68280399fd52eb8a419bc357a2a45b5058c220b8f0e19ce721f90b3c. See [regression matrix](AOS2_UAR01B3_REGRESSION_MATRIX_20261206.md) for exact final selectors. No production change; B3 enumerated regression gate PASS, broader acceptance PARTIAL, B4 HOLD, ENFORCED OFF.
