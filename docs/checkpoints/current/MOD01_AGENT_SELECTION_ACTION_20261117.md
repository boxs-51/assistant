# MOD-01 Action Checkpoint — Agent selection/routing

**Date:** 2026-11-17, Asia/Ho_Chi_Minh
**Branch:** feature/mod01-agent-selector-validation-red-first
**Base:** MOD-00 424543e321d79747c16e3d5179d7b5449c93167d
**Slice:** S1 strict supplied selectors + fail-closed AGENT runtime availability + client nullable preference.
**Status:** S1_SCOPED_EXACT_SOURCE_ACCEPTED / PRODUCT_DEFAULT_AGENT_HOLD / AOS2_NOT_FROZEN

| Bước | Trạng thái | Bằng chứng |
|---|---|---|
| Read MOD-00, inspect caller and security | PASS | UIBridge → Gateway DTO → WorkflowRuntime → AgentResolver → AgentRuntime; owner and fallback checked |
| RED selector malformed | PASS | 8 FAIL / 9 baseline PASS before implementation |
| GREEN selector + workflow | PASS | 17/17 and 7/7 focused compatibility |
| RED agent mode runtime unavailable | PASS | 1 FAIL + DIRECT control PASS |
| GREEN runtime-unavailable | PASS | AGENT_RUNTIME_UNAVAILABLE 503, DIRECT legacy unaffected |
| RED client nullable preference | PASS | 2 FAIL (str(None), nonstring cast) |
| GREEN UI null parity | PASS | null and empty strings become None; integer rejected atomically |
| Initial scoped regression | PASS | 27 UI/client, 40 Agent/compat, 23 control routing, 11 delegation/TaskBudget PASS |
| Gateway DTO additional source tests | PASS | 2 selectors confirmed null omitted and malformed metadata type retained |
| Combined current-source regression | PASS | 16 selected test files, 103 PASS / 0 FAIL / 0 SKIP in 9.93 seconds |
| Implementation-commit acceptance | PASS | Source commit 52b81be26026641dcf48e718e88f807b1ed67786: same 16 files, 103 PASS / 0 FAIL / 0 SKIP in 3.52 seconds |
| Documentation/rollback/Git scope | PASS | Only 7 MOD-01 implementation/docs files committed; R14 dirty docs excluded |
| MOD-01 server default/alias policy | HOLD | D00-01/02 and AOS-2 still PROPOSED/NOT FROZEN |

Current scope changes only resolver.py, workflow/runtime.py, client ui/bridge.py and two existing unit test files. No new Agent loop, no DB, capability grant, public API, TaskBudget or Auth modifications.

Next: combined RED-first regression and evidence, scope/SHA checks, commit only scoped files, rerun at exact commit. Then seek owner disposition for D00-01/02 before moving to product default Agent cutover.

[MOD-01 report](MOD01_AGENT_SELECTION_ROUTING_RED_FIRST_20261117.md) | [MOD-00 source-backed ownership](MOD00_AGENT_CAPABILITY_PERSISTENCE_ARCHITECTURE_20261117.md).

## Post-commit evidence

- Implementation source commit: 52b81be26026641dcf48e718e88f807b1ed67786.
- Exact implementation commit acceptance: 16 selected pytest files, 103 PASS in 3.52 seconds, no FAIL or SKIP; ran in E:\\assistant\\venv\\Scripts\\python.exe.
- No tests claimed for server-approved default Agent, alias mapping, live provider, GUI visual, DB/restart or multiworker. Those decisions remain HOLD.
- The later documentation-only receipt commit does not change implementation source.
