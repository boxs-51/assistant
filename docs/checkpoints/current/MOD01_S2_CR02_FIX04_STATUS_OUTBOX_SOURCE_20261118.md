# MOD01 S2 — CR-02, FIX-04, FIX-01 status/replay, outbox recovery source

**Artifact:** MOD01-S2-CR02-FIX04-STATUS-OUTBOX-SOURCE-20261118 / v1.0
**Date:** 2026-11-18 / Asia/Ho_Chi_Minh
**Baseline:** `dc123e92e7c3c925448ff4fad0eac225ded855a3` / `feature/mod01-s2-server-default-red-first`
**Previous:** `MOD01_S2_POSTAUDIT_SOURCE_SLICES_20261118.md` and `PROJECT_SOURCE_COMPLETION_FIRST_MATRIX_DC123E92_20261118.md`
**Current verdict:** SOURCE_IMPLEMENTED_SCOPED / OFFLINE_TEST_PASS_WITH_HOLDS / CR02_PG_TRIGGER_HOLD / PG_E2E_DEFERRED / ENFORCED_OFF / RELEASE_HOLD
**Owner authorization:** Source-only completion, RED-first contract tests, preserve unrelated dirty files, defer PostgreSQL E2E and multiworker to one acceptance wave. NO database DDL execution, Main Host mutation, ENFORCED activation, stage, commit, merge or deploy.

## 1. Authoritative module discovery and root cause

The existing Auth data source is `users.status`, `members`, `member_roles`, `roles`, `role_permissions`, `permissions`, read by the real `PermissionHelper.get_permissions_for_member_role_ids` and `AuthorizationService`. JWT verification resolves membership/permissions from actual persisted role IDs; do not trust token role labels or create a second shadow-grant ledger.

Preexisting defect CR-02: an Auth grant can be revoked after initial admission yet before a durable Assistant SQL commit, and no shared transactional epoch/row lock made the revoke and commit serializable. Existing `AuthorizationService.is_allowed` is a synchronous policy check and NOT a transaction fence.

Source design: a new `members.auth_grant_epoch` counts grant mutations; PostgreSQL role/permission membership triggers bump the SAME canonical member row. Opt-in Chat output locks user (active), then Member (grant epoch), then Session, Receipt and output slot in one SQL UoW, and rechecks original grant/Agent owner before final commit. Revocation that commits earlier must be observed; one that arrives while the Member row is locked must wait until the output COMMIT or rollback. This property is a design claim awaiting real PostgreSQL evidence, not certified by SQLite.

## 2. Implemented source slices

| Slice | Current implementation | Source proof and limits |
|---|---|---|
| CR-02 canonical SQL Auth/Capability | `application/policy/chat_grant_epoch.py` adapter reuses Auth permission graph and Capability catalog; `members.auth_grant_epoch` plus `32d_s2_auth_grant_epoch.py` SQL triggers for member_roles and role_permissions INSERT/UPDATE/DELETE and Role/Permission UPDATE; fields added to receipt for grant epoch/org and admitted/current Agent | Fail closed for missing owner/member, inactive user, unsupported scope-dependent permissions, non-PostgreSQL, expired/revoked rights; test 4 initial and final 8 PASS. PG permissions/trigger concurrency not executed |
| FIX-04 execution generation | Workflow creates server execution ID; after durable request commit, `CanonicalMessageService.claim_execution` locks Auth -> Session -> Receipt and binds ID/epoch, Agent and grant; Workflow publishes `chat.execution.claimed` BEFORE provider start; result execution ID must match; stream chunk and completion carry owner/epoch/attempt; Assistant output rechecks epoch/owner in SQL | No automatic lease takeover on crash; stale result typed `MessageStaleExecutionError`; controlled recovery takeover remains separate contract |
| FIX-01 status and replay | `application/messages/status.py` reads owner-key mapping, locks mapping then verifies current SQL membership, refresh-locks Session and Receipt, reads final Message/Output; Gateway opt-in existing key returns retained result, 202 pending, 410 expired; new GET `/v1/chat/completions/status` accepts key in header, not URL | No extra Agent/Tool execution; no approved key TTL, tombstone GC, retention SLA or broad provider envelope parity; cross-owner status must stay denied |
| Outbox recovery | `application/messages/outbox.py` discovers unlocked pending IDs then locks Member -> Session -> Receipt -> Outbox, checks current epoch/Agent and publishes stable outbox event ID; SessionRuntime has opt-in polling task and graceful cancel; output writer queues outbox in the same UoW, including attempt ID | At-least-once publish (duplicates after crash possible), not exactly-once. No live crash/restart, leasing, performance or independent DB scheduler witness; pre-CR02 events are not dispatched in advanced lane |
| FIX-03 terminal/attempt provenance | Gateway advanced path only accepts claimed active attempt ID + execution ID + monotonic epoch; no `provider.stream.completed` raw success; SessionRuntime emits committed terminal via outbox after SQL commit; failures carry attempt/epoch as well; legacy/default branch unchanged | One source transport test validates wrong attempt, stale epoch, raw precommit and successful postcommit ordering; real ASGI network/timeouts/late events still HOLD |

Core schema: `32d_s2_auth_grant_epoch.py` is an additive linear child of 32c. Requires coordinated worker drain, PostgreSQL SQL role grants and migration approval before deployment. PostgreSQL downgrade always refuses without an explicit, independently reviewed drain and data-retention witness. No trigger was executed against a database.

## 3. Root-cause RED-first correction: stale SQLAlchemy identity map

Security regression found during post-change audit:
1. A Session was read before acquiring Auth row locks. SQLAlchemy cached that ORM instance.
2. An external/replay SQL mutation could change owner/role state while the transaction waited.
3. A subsequent `SELECT ... FOR UPDATE` did not necessarily refresh cached ORM fields.
4. Using cached owner/receipt fields after acquiring locks violated the ownership witness.

**RED evidence:** `test_session_for_update_refreshes_previously_loaded_identity_map` failed: expected SQL-updated title `changed-in-sql`, received `None` (old identity-map field).
**Fix:** `SessionRepository.get_by_id(for_update=True)` uses `execution_options(populate_existing=True)`; receipt row-lock getters do likewise. New `ChatTurnStatusService.find` locks owner-key mapping, acquires Auth grant, then lock-refreshes Session and Receipt and verifies original owner+Agent before returning any data.
**GREEN:** targeted identity-map case 1 PASS. Final CR-02 module including transfer-after-lock negative test: 8 PASS.
**Test-host anomaly:** one standalone negative selector stalled 95 seconds; faulthandler diagnostic captured Windows Python access violation `0xC0000005` while importing `resume_planning.py` via a large fixture, BEFORE a result for the assertion. That occurrence is INCONCLUSIVE/HOST_CRASH, not a source assertion failure. The full 8-test module rerun afterwards succeeded.

## 4. Test ledger

- CR-02 schema/authority/source initial 4 PASS; extended synthetic SQL grant/claim/output/status and outbox 5 PASS.
- CR-02 final group, including Session for-update identity refresh and owner-transfer status denial: **8 PASS**, exit 0 in 14.95s.
- `test_mod01_post_audit_terminal_source.py` synthetic Gateway attempt high-water event-order regression: **1 PASS**, exit 0.
- Combined CR-02 + previous post-audit source slice module: **14 PASS**, 1 inherited Alembic deprecation warning, exit 0.
- Legacy Durable Writer, Runtime, Session lock-order and Gateway SSE regression: **57 PASS**, exit 0 in **63.36s**, freshly rerun after lock-refresh fixes; receipt `.test-runtime/cr02_fi04_recovery/regression_final_legacy.txt`.
- Migration `32a→32b→32c→32d` source-head and CR-02 guard selectors: **15 PASS, 5 deselected**, 2 Alembic warnings, exit 0. No DDL executed on live DB.
- Python AST 13 touched/new modules PASS and `git diff --check` exit 0 after whitespace cleanup; LF/CRLF notices are advisory only.
- PG trigger execution, SQLSTATE, grants/least privilege, two-worker revocation race, LIVE HTTP/SSE, crash/restart, performance and cross-platform acceptance: **NOT_RUN/HOLD**.

This ledger distinguishes old pass evidence from tests rerun on later source bytes. No current live PostgreSQL proof is claimed.

## 5. Explicit HOLD / risk decisions

1. **P1 PG:** source-only `32d` trigger and `SECURITY INVOKER` privileges are not runtime-certified. PostgreSQL multi-row role revoke/locking order, privileges, lock timeout, `READ COMMITTED` visibility, DDL lock impact, SQLSTATE shaping, and transaction rollback need targeted real two-transaction test. Never apply DDL on production as a test.
2. **P1 heterogeneous writers:** old worker versions without `32b/32c/32d` ORM shape or durable origin marker must be drained before enabling new features. No mixed-version Main cutover.
3. **P1 Auth boundaries:** the scoped source supports persisted JWT membership and existing permission-grants. APIs based solely on non-durable scopes, unaffiliated API-key credentials or ambiguous tenant memberships explicitly fail closed; no synthetic shadow authorization.
4. **P1 status/replay:** final-response reconstruction is from retained canonical Message, not byte-for-byte Provider envelope; TTL, immutable mapping policy, retention, failed-turn terminal state and tombstone GC remain to be finalized before external rollout.
5. **P1 outbox:** at-least-once delivery may duplicate terminal after crash; EventBus dedupe event_id and status lookup mitigate but do not prove exactly-once. Must verify real crash after commit-before-publish, restart, re-attach, revocation and cluster leasing.
6. **P1 output generation:** current claim refuses unknown competing owner; recovery takeover/epoch increment requires an existing AE lease witness and explicit grant, not blind Agent/Tool reexecution.
7. **P1 legacy security:** post-audit gate is False by default, Durable Writer also False in default config, ENFORCED is OFF; current code is NOT safe to deploy against a pre-32d database simply because tests pass.
8. **P2 architecture:** `ChatGrantEpochAuthority` reuses legacy `PermissionHelper` currently located in transport; formal dependency inversion into Auth port should be reconciled with MOD-02 without introducing duplicate auth services.

## 6. Git protection, evidence and handoff

On entry, **34 existing dirty paths** were SHA256-pinned in ignored `.test-runtime/cr02_fi04_recovery/source_baseline.json` (baseline receipt SHA-256 `f510385a05665c74543265b157bbbbee42776f4acb2a8de1b0e491e25220a5d8`). Pre-final verification: **23/34 original paths byte-identical**, **11/34 intentionally changed** source-related paths; unrelated historical R14/checkpoint/migration files preserved. New source/test/docs added separately. Branch and HEAD unchanged, stage empty; no commit, merge, push, ENFORCED activation, external DB DDL or Main Host replacement.

**Next steps:** independent source/security audit of CR-02 SQL triggers, remaining status TTL and recovery takeover design; then one owner-approved PostgreSQL Test E2E wave (32b→32c→32d DDL migration, grants, multiworker revoke/race, outbox crash/restart, HTTP/SSE and benchmark). Do not mark release READY before these gates.

**Exit:** SOURCE_IMPLEMENTED_SCOPED / CR02_PG_HOLD / OUTBOX_E2E_HOLD / ENFORCED_OFF / RELEASE_HOLD.
