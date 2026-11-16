# SYS-09 — User Quota, AE Task Budget & Reserved Orchestration

| Field | Value |
| --- | --- |
| ID | AOS2-SYS-09 / v0.1 / 2026-10-29 |
| Status | PROPOSED / NOT FROZEN; document design only |
| Owner | UBQ user-resource owner, AE TaskBudget owner, reserved TBO roadmap owner |
| Source HEAD | 858004fae17732f3b388383c28146c12b36ecdb9 |
| Upstream | [AOS-2 Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) / [Cross-System Gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) |

## 1. Current evidence

UserBudgetRepository (se/src/infrastructure/storage/repositories/user_budget.py) persists quota accounts, policies, windows and task/dual-accounting receipts. Application services user_budget.py, user_inference_quota.py and user_tool_quota.py own resource admission and charging. AE's se/src/runtimes/agent/task_budget.py owns a different execution/task budget, retry/delegation/fork and durable consumption.

The [UBQ coordination freeze](../../user_budget_quota/USER_RESOURCE_BUDGET_TIMEOUT_REFREEZE.md) explicitly separates renewable user resources from AE TaskBudget and reserves production/schema work to owner stages. [TBO roadmap](../../task_budget_orchestration/TBO_ROADMAP_CONTRACT_FREEZE.md) is RESERVED/NOT OPEN.

## 2. Owner and authority matrix

| Concern | Owner | Constraint |
| --- | --- | --- |
| Renewable per-user token/tool/inference ceiling | UBQ | Server-derived budget owner, no client chosen account |
| Task iteration/tool/fork/retry allocation | AE TaskBudget | Not a user renewable quota |
| Provider usage receipt | Provider/UBQ canonical accounting | Model text cannot mint credits |
| Capability permission and revocation | Auth/Capability (CR-02) | Quota admission does not grant Tool execution |
| Scheduling/priority/dependencies | TBO future | No scheduler by implication of existing Task APIs |
| Automation occurrences | AAT future | No repeating background workflow without separate release |

**Critical separation:** UBQ may resolve a standard API-key budget owner through verified application→organization owner for *quota purposes*. Owner-scoped AOS-2 Agent Core still requires server-validated Identity.user_id. Quota owner resolution does **not** grant Agent authorization. Both gates must pass when applicable.

## 3. Proposed admission sequence

Gateway validates principal and requested owner → Agent checks AE TaskBudget for the specific execution → UBQ resolves canonical user budget owner and resource ceiling → Capability requires separate current grant/target authorization plus proposed serialized CR-02 dispatch admission → physical Tool executes only once → AE/UBQ settle or reconcile canonical receipts. Order/transaction details must be approved by their respective owners; this is a **conceptual sequence**.

The pre-dispatch denied attempt must not be charged as successful physical execution. Conversely, an unknown remote outcome must not automatically be refunded and retried as if no side effect happened. Retry, fork, adopt/aggregate and resume must retain invocation and budget identity across workers, using exactly-once logical receipts where supported.

## 4. Failure / rollback contract

Budget exhausted or owner unresolved → fail closed before new physical effect. Storage busy/transaction conflict must not lead to an unmetered retry. Parallel tasks racing for the last quota window must not double-consume. Provider usage arriving late or cancellation during remote effect must be reconciled through canonical receipt owner. Rollback does not rewind committed expense or replay a tool.

## 5. Verification matrix

| ID | Target oracle |
| --- | --- |
| BUD-01 | Normal user vs standard API key vs admin/guest: separate quota and Agent admission results |
| BUD-02 | TaskBudget and renewable UBQ windows charged independently |
| BUD-03 | Tool quota exhausted: zero new effects, correct reservation state |
| BUD-04 | Two workers contend for last allowance: no negative balance, no double receipt |
| BUD-05 | Retry/fork/aggregate and uncertain remote result reconcile one canonical charge |
| BUD-06 | Provider timeout and usage accounting preserve bounded token/time policy |
| BUD-07 | Auth grant revoked after quota reserve still blocks unauthorized dispatch |
| BUD-08 | TBO/AAT scheduler stays unavailable until separately released |

## 6. Dependencies / exit gate

Owner sign-off from UBQ and AE on charge/release ordering, plus Capability authorization fence and DB transaction behavior. Require isolated SQLite/Postgres parity and injected failures before implementation certification. The historical AE-R14 final production exit remains HOLD, independent of UBQ. TBO has no implementation authority through this document.
