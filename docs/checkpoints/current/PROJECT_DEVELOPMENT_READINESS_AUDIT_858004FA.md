# Project Development Readiness Audit — assistant / 2026-11-16

## 0. Control

| Field | Value |
|---|---|
| Repository | boxs-51/assistant |
| Workspace | Computer Bridge alias assistant |
| Branch / reviewed HEAD | main / 858004fae17732f3b388383c28146c12b36ecdb9 |
| Upstream | origin/main at same SHA during audit |
| Audit date and timezone | 2026-11-16 / Asia/Ho_Chi_Minh; time-of-day not captured |
| Scope | Source inventory, AST syntax, targeted runtime tests, CI/config, documentation, security-process and development gates |
| Audit outcome | READY_FOR_SCOPED_PLANNING / HOLD_FOR_PRODUCTION_EXIT |
| Fresh tests | Two selected Windows local tests (see below); NOT a full suite |
| Authority | Documentation changes and preparatory read/test only; no production code, merge or release |

## 1. Executive decision

The repository is sufficiently inspectable to plan bounded future development. The source-level Python syntax check passed. Two deliberately scoped Windows tests passed from the project's virtual environment. This is **not** a current production-readiness or R14 exit certification: full exact-HEAD CI, real PostgreSQL parity, multiworker race proof and composed restart + HITL + K1/K2 remain unverified.

The pre-existing dirty Git state and untracked documentation need explicit integration review. Do not assume the local documents are published in Git.

## 2. Architecture and ownership inventory

| Surface | Observed basis | Development caution |
|---|---|---|
| Client | cl/ Python and tests; README describes desktop client | Check SE/CL contracts and Windows-specific behavior for UI/transport changes |
| Server | se/ server AI Gateway / Agent runtime | Trace callers through coordinator, persistence/repository, models/migrations and data ownership |
| Agent lifecycle | se/src/runtimes/agent/coordinator.py, persistence.py and integration tests | TaskBudget, ResumeClaim, R7-R9 and recovery gates must stay atomic and fail-closed |
| Tooling | tools/ plus tools/v1 tests | Reuse existing adapters and preserve capability/authorization boundary |
| CI | .github/workflows/architecture-baseline.yml | Linux full suite and two Windows jobs; workflow presence is not exact-HEAD run evidence |
| Proposals | docs/agent_platform/AOS-2 and PROJECT_DOCUMENTATION_INDEX | Proposed design must not be mistaken for existing production implementation |
| Governance | AGENT.md | Prior Policy #85, M1-M7 and Developer Harness v3.2 withdrawn 2026-10-16; no implicit fallback |

This is a bounded inventory, not a line-by-line code, dependency-vulnerability or architecture security certification.

## 3. Reproducible inspection and execution receipts

| Check | Command / surface | Environment / SHA | Result and limits |
|---|---|---|---|
| Git source baseline | git rev-parse HEAD; git rev-parse origin/main | Windows Host / 858004fae17732f3b388383c28146c12b36ecdb9 | MATCH |
| Source AST | Python ast.parse for all Git-tracked .py returned by git ls-files | Python 3.12, same HEAD | 1,016 parsed / 0 syntax errors; NO imports/run |
| Test collection with global Python | python -B -m pytest --collect-only -q -p no:cacheprovider se/tests/integration/test_r9_h_race_matrix.py | Host default interpreter / same HEAD | BLOCKED_ENV: ModuleNotFoundError sqlalchemy; 0 tests executed, exit 2 |
| Virtualenv dependency check | cmd /c venv\Scripts\python.exe -B -c import sqlalchemy,pytest | Local Windows venv / same HEAD | sqlalchemy 2.0.54, pytest 9.1.1 |
| R9-H SQLite race selector | cmd /c venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider se/tests/integration/test_r9_h_race_matrix.py::test_r9_h_resume_claim_create_vs_adopt_never_leaves_created_claim | Windows project venv / same HEAD | PASS: 1 passed in 18.96s; only that selector |
| R14-D architecture meta-selector | cmd /c venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider se/tests/architecture/test_r14_d_composed_critical_p0_fault_matrix.py::test_r14_d_thirteen_fault_boundaries_bind_actual_executable_tests | Windows project venv / same HEAD | PASS: 1 passed in 1.26s; this verifies bindings, NOT real 13-boundary execution |
| Security file tracking | git ls-files and git check-ignore -v .env | Same HEAD | .env was not tracked and matches .gitignore:3; secret content was not opened |
| CI config read | .github/workflows/architecture-baseline.yml | Same HEAD | Linux full suite, Windows client contracts and Windows server/tools baseline defined; no fresh CI run ID |
| Historical phase docs | docs/agent_execution_r0_r2 through r14, including r2.1 | Same HEAD inventory | 130 Markdown source documents linked; claims historical and baseline-scoped |

No runtime tests on PostgreSQL, real transport composition, restart, fault injection under production conditions, full Linux or Windows suites, or external deployment were run in this pass.

## 4. Findings and risks

| ID | Severity | Finding | State / risk |
|---|---|---|---|
| DEV-AUD-P1-01 | P1 | R14 production exit still lacks current independent multi-backend/restart/composed evidence; the targeted #409 test is insufficient | OPEN; cannot certify production |
| DEV-AUD-P1-02 | P1 | Exact-HEAD Linux full suite and Windows CI job receipts not retrieved or rerun | NOT_RUN; CI workflow does not certify HEAD |
| DEV-AUD-P1-03 | P1 | Pre-existing staged renames, modified README and untracked AOS-2/Project Index/checkpoints are mixed in the working tree | OPEN; accidental staging or merge scope risk |
| DEV-AUD-P2-01 | P2 | Default Host Python lacks sqlalchemy, while repository venv works | Environment selection documented; global Python test execution unsupported |
| DEV-AUD-P2-02 | P2 | GitHub Actions use major-version tags (checkout@v4, setup-python@v5) rather than immutable action commit SHAs | Review supply-chain pin policy; no exploit claimed |
| DEV-AUD-P2-03 | P2 | Historical R13/R14 documents reference retired Policy #85; current AGENT.md says it has no authority | Keep historical, route new work through current owner decisions |
| DEV-AUD-P2-04 | P2 | Full dependency vulnerability / license audit, deployment config and security penetration tests not performed | NOT_RUN; must not assume security PASS |
| DEV-AUD-P3-01 | P3 | Document index snapshots and current-HEAD phase records can drift as Git moves | Use root ledger and regeneration/validation procedure |

## 5. Acceptance gates to begin code development

| Gate | Present state | To unlock |
|---|---|---|
| Context/discovery | PASS_SCOPED | Confirm target feature and trace full callers, data and ownership on next branch/HEAD |
| Documentation visibility | PASS_LOCAL / GIT_HOLD | Review intended doc diff; stage and commit by explicit scoped approval |
| Python source syntax | PASS_STATIC_ONLY | Preserve as baseline; retest modified code |
| Selected agent lifecycle regression | PASS_SCOPED_ONLY | Add RED-first negative tests and real backend checks for next slice |
| SQL multiworker / PostgreSQL parity | NOT_RUN | Exact SHA, real PostgreSQL and race/restart receipts |
| Composed server SQL restart + HITL/K1/K2 | NOT_RUN | Actual end-to-end, durable outcomes and rollback assertions |
| Linux full suite + Windows CI | NOT_RUN_EXACT_HEAD | Exact build/run/job IDs and results |
| Owner approval / integration | NOT_GRANTED | Specific implementation scope, risk, rollback and merge gate |

**Decision:** Documentation and scoped design work may proceed. Broad production refactoring, migration cutover, merge/release or declaring R14 PASS is **HOLD** pending the missing gates.

## 6. Recommended bounded first development wave

1. Establish clean candidate/worktree without modifying existing user dirty files; explicitly enumerate owner documents and merge dependencies.
2. Create RED-first test plan for R9-H #409 beyond the single passing selector: concurrency variants, failed CAS, lost ACK/restart and PostgreSQL parity.
3. Verify SQL transaction lifetime/callers in coordinator.py, persistence.py and repository implementation; retain Task/ResumeClaim atomicity.
4. Run real SQLite and PostgreSQL focused tests, then composed server restart/HITL/K1/K2. Record SHA, command, backend and outcomes in the R14 current report.
5. Run full CI and independent audit before updating any production exit status.

## 7. Traceability

- [Root CHECK_POINT_ACTION](../../../CHECK_POINT_ACTION.md)
- [Checkpoint standard](../README.md)
- [Agent Execution phase index](../tracks/AE_CHECKPOINT_INDEX.md)
- [R14 current reconciliation](AE_R14_HEAD_RECONCILIATION_858004FA.md)
- Deferred documentation reference: `docs/PROJECT_DOCUMENTATION_INDEX.md` (maintained in a separate documentation integration; not a dependency of checkpoint-only commit).
- [Original R14-E evidence](../../agent_execution_r14/R14_E_FINAL_PRODUCTION_EXIT_EVIDENCE_9D9A6F20.md)
- [Agent Execution roadmap](../../AGENT_EXECUTION_CONTINUATION_BRANCHING_ROADMAP_V2.md)

2026-11-16: initial scoped development-readiness audit. No code source/test changes and no commit in this pass.
