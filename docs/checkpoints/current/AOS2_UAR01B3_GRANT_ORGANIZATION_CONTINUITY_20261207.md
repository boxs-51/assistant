# UAR-01B3 grant organization continuity (2026-12-07)
Base b82a490c; prior frozen production 24128acf; development only. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Behavioral RED and scope
- Existing PostgreSQL grant fixture, Retry/Fork/Aggregate WAITING -> ResumeClaim. Same Owner, Agent and authorized permission, different organization membership with matching epoch 2; consume wrongly succeeded. RED job 4529e124a1528d44b251f96a6467a15e, exit 1, complete: 3 failed, 70 deselected, 12.36s. Receipt SHA256 5b828ea5867b5b2d0932c745879cf0cc84133c09b89b3224b5acb02b16d699d7.
- Root and descendant activation now retain canonical grant organization from existing witness with epoch in RenewableTaskLease; root NEW_EXECUTION fingerprint includes scope. Existing live grant UoW compares both. Resume retains the bound scope through generation rotation; rejection before capacity writes. No new ledger, SQL schema, migration or lock order. Existing Owner/Agent scope checks remain. Unbound legacy markers unchanged; historical epoch-only markers remain parseable for exact cleanup but fail closed at live reproof. No backfill guessed from caller identity.
- GREEN job 9c701e882b18c88835fb50c1cbcd0d84 exited 0, complete: 24 passed, 49 deselected, 37.56s. Includes 3 behavioral RED, 21 root/descendant controls, same-org reconnect with changed request ID and stale/revoked/expired lease cases. Receipt SHA256 b0a4c5113ca124fbec54c1fb3bda70e7ab78d1d0845cd6f109539a1340c4115f. Both PG18.7 clusters stopped (independent pg_ctl status 3), dedicated port free, owned ephemeral data removed.
- Residual historical Alembic assertion: test_s_freeze02_recovery_binding.py::test_32f_schema_is_additive_r12_witness_not_second_lease expects 32h as head; current additive 33a..33e chain. No migration changes in this slice; not evidence of a behavioral B3 regression. Do not modify unrelated assertion or migrations to make B3 green.

## Regression and next
Historical 24128acf SQLite 194/194, PG/TCP 70/70, transport 61/61 retained separately. New source scoped PG 24/73 PASS, 49 NOT_RUN; new-source SQLite and transport rerun pending. Freeze exact source and complete regression; no activation, no B4 tool dispatch, no live DB/provider, no push/merge/deploy.

## Frozen 0167ddc2 regression receipt
- Job e5794f43f9b6473c5e93f08588ad20db exited 0, complete. Transport 63/63 (48 delivery/revocation + 15 Agent Chat Foundation), 71.30s; SQLite descendant ResumeClaim 3/3, 59.12s; root admission/replay, rollback, scope/no raw finish 3/3, 25.69s. Anyio rewrite warning only. SQLite 6/194 PASS, 188 NOT_RUN. Transport set not asserted identical to historical 61.
- Full PG job 923651cdc4dde2c44f869d83e681bb2f hit pytest timeout (225s), no complete verdict. Fast stop timed out, exit 98. Independent late pg_ctl status 3 and port 55432 free; owned ephemeral data removed. No active test cluster or pending job. Scoped 24/73 remains confirmed, 49 without current-source verdict. Split remaining PG cases into serial bounded groups without concurrent SQLite load. No behavioral RED established by timeout.
- Read-only Alembic graph: single head 33e_personal_memory_state, 49 revisions, historical 32h present in ancestry. No migration/config diff. Historical assertion outside B3 behavioral matrix.
- Freeze 0167ddc2; finish PG and SQLite matrix. B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Frozen 0167ddc2 regression continuation
Three additional isolated SQLite cases passed in two foreground runs (1 passed in 12.65s; 2 passed in 14.27s; both exit 0). Root completion, rollback/retry and legacy writer compatibility. Exact selectors and evidence in regression matrix. Current SQLite 9/194, 185 NOT_RUN; no source changes. PG 24/73, transport 63/63 unchanged. No pending job started in this continuation.

## Frozen 0167ddc2 continuation from 2761baae
14 additional SQLite functional cases PASS in four foreground runs (5/3/2/4, all exit 0), covering Task finish/release, WAITING rollback/replay, heartbeat drain, ResumeClaim lifecycle and descendant WAITING. Exact selectors and durations in regression matrix. SQLite 23/194 PASS, 171 NOT_RUN; PG 24/73 and transport 63/63 unchanged. No production/test changes or pending jobs. B3 PARTIAL, B4 HOLD, ENFORCED OFF.

## Frozen 0167ddc2 continuation from 877e9b6d
3 additional SQLite functional cases PASS (23.82s, exit 0). Two subsequent subprocess timeouts (105s lineage group; 50s competing root admission); no final verdict or established behavioral RED, no PASS credit. Current SQLite 26/194, 168 without confirmed verdict. PG 24/73 and transport 63/63 unchanged. Exact selectors and timeout evidence in matrix. Frozen source preserved; B3 PARTIAL, B4 HOLD, ENFORCED OFF.

## Frozen 0167ddc2 timeout diagnostic from cb473a8f
Two isolated existing SQLite lifecycle cases PASS, both exit 0. Individual reruns of competing root admission (15.09s pytest, setup 8.13s) and delegated fork lifecycle (24.09s pytest, setup 19.63s); phase timing and host elapsed evidence in regression matrix. Setup is the largest measured phase, but historical timeout cause remains unproven. Current SQLite 28/194, 166 without confirmed verdict. PG 24/73 and transport 63/63 unchanged. No application/test changes or background jobs started. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Bounded serial continuation from b17e2d94: 8 additional distinct SQLite PASS across four completed batches, exit 0; combined five-case grant publication batch timeout (exit 124), no credit. Current SQLite 36/194, 158 without confirmed verdict. PG 24/73 and transport 63/63 unchanged. See regression matrix for exact selectors and durations. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Bounded serial continuation from 1aa17c89: 11 distinct additional SQLite PASS in five completed batches (1-3 cases, exit 0), including complete re-proof of Post-inference Grant and Post-commit Revocation. Result Publication and Root Runtime groups complete. SQLite 47/194, 147 without confirmed verdict; PG 24/73 and transport 63/63 unchanged. No timeout or source/test change. See regression matrix for exact selectors. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Bounded serial continuation from 32b04acc: 13 distinct additional SQLite PASS in six completed batches (1-3 cases, exit 0), Renewable Task Budget 5/5, Live Grant 8/8 and Resume Pre-ACK 4/4. SQLite 60/194, 134 without confirmed verdict; PG 24/73 and transport 63/63 unchanged. No timeout or source/test change. See regression matrix for exact selectors. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Bounded serial continuation from d23d2a7c: 18 distinct additional SQLite PASS in seven completed batches (2-3 cases, exit 0), Owned Runtime Handoff 9/9, Pre-start Handoff 5/5 and Single-use Runner 4/4. Additional Compensation Claim invocation blocked by tool safety check; no verdict or alternate retry. SQLite 78/194, 116 without confirmed verdict; PG 24/73 and transport 63/63 unchanged. No timeout in completed batches or source/test change. See regression matrix for exact selectors. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Bounded serial continuation from 5c39e598: 15 distinct additional SQLite PASS in six completed batches (2-3 cases, exit 0), Exact Context Seed 6/6, Immutable Seed 5/5, Released Resume Reproof 2/2 and Resume Receipt Binding 2/2. SQLite 93/194, 101 without confirmed verdict; PG 24/73 and transport 63/63 unchanged. Prior Compensation Claim tool safety blocker remains open, no retry. No timeout or source/test change. See regression matrix for exact selectors. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Continuation from 03f44211: 27 distinct SQLite PASS in ten batches, all exit 0. Runner Identity Seed 5/5, Pending Snapshot Authority 4/4, Projection Fence 19/19. SQLite 120/194, 74 without confirmed verdict; PG 24/73, transport 63/63 unchanged. No timeout or source/test changes. Prior blocker retained. See matrix. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Continuation from d89d5528: 18 distinct SQLite PASS in eight batches, all exit 0. Task Projection 3/3, Controls 5/5, Admission Publication Mode 6/6, Root Preclaim Publication 2/2, Publication Payload 2/2. SQLite 138/194, 56 without confirmed verdict; PG 24/73, transport 63/63 unchanged. No timeout or source/test edits. Prior blocker retained. See matrix. B3 PARTIAL; B4 HOLD; ENFORCED OFF.

Continuation from 75fcc416: 53 distinct SQLite PASS in 20 batches, all exit 0. All non-blocked historical manifest nodes confirmed: SQLite 191/194, 3 without confirmed verdict (Compensation Claim tool safety blocker, no retry). PG 24/73, transport 63/63 unchanged. No source/test changes, timeout or behavioral RED. See exact remaining nodes in matrix. B3 PARTIAL; B4 HOLD; ENFORCED OFF.
