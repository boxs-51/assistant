# Repository Audit & Development Priority — 2026-11-16

## 0. Document control

| Field | Evidence |
|---|---|
| Repository | assistant / Windows Host / Computer Bridge workspace alias assistant |
| Branch | audit/repo-readiness-20261116 |
| Audit source baseline | 6a542f45138df0ecf3fe74f6619d7ed4c8b23955 |
| Main baseline | Same commit; three documentation-only commits after 858004fa |
| Source-change scope | Read-only source; executed selected local tests; no production modifications |
| Audit disposition | SCOPED_AUDIT_COMPLETE / PRODUCTION_EXIT_HOLD |
| Authority | Select and propose next slice only; no implementation/merge/release |

## 1. Outcome and priority

**No current production P0 defect is proven by this audit.** The most urgent unresolved area is durability and concurrency of Agent Task terminalization / ResumeClaim under a real PostgreSQL backend, followed by fully composed SQL restart + Agent HITL + client K1/K2 reconciliation. A SQLite PASS is not PostgreSQL transaction parity.

The R14-E historical final-exit ledger remains HOLD / NOT CERTIFIED. Its recorded source SHA is 604a1abae68ea17a68b78fcad59be9865d0fe2c4. The later source adds atomic legacy terminalization; a code change and a passing targeted test do not recertify the complete historical exit matrix.

**Recommended next slice:** R14-PG-01, RED-first real PostgreSQL Task/ResumeClaim terminalization and ADOPT/create/consume race parity. Do not start a general AOS-2 implementation or broad persistence refactor as a substitute for this evidence.

## 2. Source and call-chain trace

1. A client reconnect enters se/src/transport/gateway/api/v1/events_router.py and invokes DurableAgentStore.get_or_create_resume_claim after computing an execution/checkpoint plan (around line 808).
2. se/src/runtimes/agent/coordinator.py routes production DurableAgentStore terminalization through terminalize_legacy_task_and_reject_resume_claims (around lines 498-509); a legacy update_task fallback is explicitly labeled for lightweight non-production store doubles.
3. se/src/runtimes/agent/persistence.py lines 6521-6619 acquire a Task GC fence, reject TaskBudget-owned Tasks, read CREATED claims, CAS terminal Task, CAS-reject claims and commit within one UnitOfWork, retrying bounded conflicts.
4. se/src/infrastructure/storage/repositories/agent.py around lines 2322-2341 selects CREATED claims belonging to a Task and applies with_for_update(), while actual lock behavior depends on the SQL dialect and transaction semantics.
5. SQLAlchemy 2.0.54 compiled the same SELECT ... with_for_update() without FOR UPDATE under SQLite, but with FOR UPDATE under PostgreSQL. Thus SQLite cannot prove equivalent row-lock ordering and concurrency behavior.

The traced flow shows an intended atomic design and specific rollback/conflict handling. No independently proven source defect is asserted from code inspection alone. The missing evidence is real-backend concurrency/transaction certification.

## 3. Test and runtime evidence

| Check | Environment | Result | What it does not prove |
|---|---|---|---|
| Git source inventory | audit branch at 6a542f45 | 1,018 / 1,018 Git-tracked Python files parse via ast.parse | Not import/runtime correctness |
| R14-D/R14-E architecture/evidence | Windows project venv, pytest | 6 PASS in 1.14s | No real PostgreSQL or composed HITL restart |
| R9-H integration discovery | Windows project venv, pytest --collect-only | 24 selectors discovered | Test presence is not execution |
| R9-H complete file | Windows project venv, Host bounded job | TIMED_OUT at 180s; 11 progress dots, no final 24-test report | Do not claim 24 PASS or code FAIL |
| R9-H no-Budget terminal late-claim | Windows project venv, selected COMPLETED parameter | 1 PASS in 20.06s | Not every race variant, no PostgreSQL |
| R9-H claim-create vs ADOPT | Historical same-source local receipt at 858004fa | 1 PASS in 18.96s | Single SQLite selector, not complete current exit |
| Checkpoint verifier | audit source HEAD | PASS; 15 phases, 130 historical documents, 408 links, 0 broken | Not production release |
| GitHub CI | Local workflow file inspected | Linux full suite, Windows client and Windows server/tools jobs defined | No exact-HEAD remote CI result fetched; local commits not pushed |

R14-D real TCP E2E completed: 1 PASS in 17.77s. This is a client K1/K2 reconciliation check only, not the missing SQL restart + HITL composition. The e2e test source itself states that it does NOT compose HITL with K1/K2 and does NOT prove real server SQL restart.

## 4. Findings ranked by risk

| Finding | Severity | Evidence | Decision |
|---|---|---|---|
| RA-P1-01 | P1 | Task/ResumeClaim terminalization uses SELECT FOR UPDATE on PostgreSQL but no corresponding row lock on SQLite; prior R14-E PostgreSQL parity = NOT_RUN | OPEN_EVIDENCE, first priority |
| RA-P1-02 | P1 | Current R14-D E2E describes K1/K2 real TCP, but explicitly excludes HITL and durable server SQL restart composition | OPEN_EVIDENCE, second priority |
| RA-P1-03 | P1 | R9-H full 24-test file exceeded 180s local job cap after 11 progress dots; no full verdict | PERFORMANCE_OR_HANG_UNRESOLVED, diagnose test durations and isolation before trusting a matrix |
| RA-P1-04 | P1 | Exact-HEAD Linux/Windows CI and independent current R14 exit signoff not available for local 6a542f45 commits | NOT_RUN; production certification HOLD |
| RA-P2-01 | P2 | R14-D architecture binder retains historical BLOCKED_P1_409 status while newer SQLite source/selected tests have changed; R14-E ledger remains pinned to old SHA | NEEDS_CURRENT_REVIEW, do not silently rewrite historical evidence |
| RA-P2-02 | P2 | Workflow .github/workflows/architecture-baseline.yml has three jobs but no explicit docs/checkpoint validator job and no separately evidenced PostgreSQL parity gate | CI_GAP, consider after P1 test matrix |
| RA-P2-03 | P2 | AOS-2 ADRs, system atlas and 11 dossiers remain PROPOSED / NOT FROZEN, without owner signatures or runtime signoff | DESIGN_HOLD; not implementation authorization |
| RA-P2-04 | P2 | Architecture workflow references actions/checkout@v4 and actions/setup-python@v5 rather than immutable commit SHA pins | Supply-chain hardening candidate; not an observed exploit |
| RA-P2-05 | P2 | persistence.py exceeds 6,600 lines and integrates numerous persistence operations | Review maintainability/performance only after correctness gates; no unapproved rewrite |
| RA-P3-01 | P3 | Local main had three docs-only commits, while origin/main stayed at 858004fa; documentation entrypoints are locally verified but not remotely published | Push/release separate Owner gate; do not assume remote CI has run |

No secrets, private configuration content, credentials, external backend passwords or production database rows were read. A comprehensive vulnerability audit, complete source semantics review and full integration suite were not performed.

## 5. Recommended ordered development gates (proposal only)

### Slice R14-PG-01 — real SQL race parity (priority 1)

1. Verify exact branch/source SHA, PostgreSQL test endpoint authorization, fixture isolation and rollback scope. Do not point at a production database.
2. RED-first replicate Task no-Budget terminalization racing ResumeClaim CREATE/ADOPT/CONSUME, with deterministic barriers and fail-closed assertions for no actionable orphan CREATED claims.
3. Compare SQLite and PostgreSQL transaction order, row locks and compare-and-set outcomes. Include budget-owned Task denial and error/rollback paths.
4. Reuse DurableAgentStore, AgentRepository and existing R9-H test fixtures; do not introduce duplicate persistence modules or broaden runtime.
5. Run focused tests on both dialects with per-selector outcomes, transaction traces, runtime/lock contention evidence and exact commit SHA.
6. Independent evidence review before any production change, merge or release. A test failure triggers root-cause tracing; do not patch code until the RED failure is independently confirmed.

### Slice R14-COMP-02 — real composed recovery (priority 2)

1. Server SQL restart with durable Task + checkpoint + ResumeClaim authority.
2. Agent HITL APPROVE/DENY across reconnection, K1 lost response and K2 reconciliation; assert absence of duplicated side effects.
3. Multiworker/restart races, lost ACK and task ownership retention/rejection.
4. Linux and Windows exact-HEAD CI plus independent R14 final review.

### Slice TEST-STABILITY-03 — audit suite execution (parallel evidence after priority 1)

Split R9-H into deterministic selector groups, capture --durations and per-test timeout records, identify hangs versus known slow integration, and restore bounded reliable CI results. Never interpret a timed-out suite as success or as a proven product bug.

## 6. Development/merge gate and handoff

The audit permits only planning and evidence preparation. **Implementation is not started.** Before a change, identify the production authority/approval, exact issue scope, benchmark and safety invariants, rollback path, expected negative tests, and independent review gate. Preserve AOS-2 as a design proposal until owners approve.

Root task/history ledger: [CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md).
Historical phase evidence: [R14 evidence record](../tracks/AE_R14.md).
Current R14 HOLD: [R14 HEAD reconciliation](AE_R14_HEAD_RECONCILIATION_858004FA.md).
Docs validator: [verify_checkpoint_docs.py](../verify_checkpoint_docs.py).



## 7. Fresh R14-D real TCP evidence addendum

Command: Windows project venv Python -B -m pytest -q -p no:cacheprovider, selector se/tests/e2e/test_r14_d_composed_critical_p0_fault_matrix.py::test_r14_d_k1_result_loss_k2_wire_reconcile_late_k1_cannot_replay_or_rewrite.

**Result: 1 passed in 17.77s**, exit code 0, current audited source 6a542f45138df0ecf3fe74f6619d7ed4c8b23955.

The test uses real TCP/WebSocket and a client invocation ledger to assert K1 result loss, K2 reconciliation and late K1 response safety. The source explicitly excludes durable server SQL restart and agent HITL composition. Therefore RA-P1-02 remains OPEN_EVIDENCE and R14 production exit remains HOLD. No production operation or external SQL backend was invoked.

Audit completed for prioritization only. No defect remediation performed.
