# MOD-01 S2-FIX-02C Post-audit FIX-01..04 — Design action checkpoint

**Version:** 0.1\
**Date:** 2026-11-18 / Asia/Ho_Chi_Minh\
**State:** DESIGN_REVIEW_PENDING / IMPLEMENTATION_NOT_STARTED / PG_LIVE_HOLD / ENFORCED_OFF\
**Exact inspected source HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3\
**Branch:** feature/mod01-s2-server-default-red-first\
**ADR:** MOD01_S2_FIX02C_POSTAUDIT_FIX01_04_ADR_20261118.md\
**Authority:** User requested DESIGN of the four post-audit fixes, not production implementation, migration, merge, release or host reconfiguration.

## 1. Read-only discovery / primary sources

- Verified Host Main 31 API ready and workspace assistant ACTIVE; inspected exact HEAD and Git status.
- Existing dirty files, unrelated and NOT TOUCHED:
  - CHECK_POINT_ACTION.md
  - docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md
- Read current MOD01 Durable Writer checkpoint (schema+writer), S2-FIX02B admission checkpoint, existing Durable Turn ADR, project documentation index and checkpoint standard, current Gateway, Workflow, Session, CanonicalMessageService, TurnReceiptRepository, SQL Session/Message models, SessionRepository.add_message, EventBus, AgentExecutionContext and related R12 lease contract.
- Inspected existing User Budget key idempotency / CAS as a transaction pattern reference. It remains a separate quota/ledger namespace, not Chat idempotency authority.
- Exact audit origin is the five P1 findings documented in the current conversation; no additional fresh runtime test evidence was manufactured for this design task.

## 2. Design milestones and owners

| Milestone | Owner | Artifact | State |
|---|---|---|---|
| D0 Freeze identity and canonical fingerprint/status/events/lock order | Gateway/Auth/Message/Agent owners | PROPOSED ADR | DESIGN_READY_FOR_REVIEW |
| A FIX-02 mixed LEGACY/Durable SQL fence and baseline RED tests | Session SQL owner | PG trigger+marker vs no-mix gate choice | NOT_STARTED |
| B FIX-01 stable HTTP idempotency key and SQL mapping | Gateway + Message owner | new owner-scoped key -> canonical turn contract | NOT_STARTED |
| C FIX-04 Agent execution ID/epoch ownership of output | Agent + SQL owner | turn receipt/output schema + CAS event provenance | NOT_STARTED |
| D FIX-03 postcommit terminal with request attempt correlation | Gateway/Session/EventBus owner | HTTP/SSE result/failure settlement | NOT_STARTED |
| E Verification, independent audit and release gates | PostgreSQL Test/Auth/Release owners | two-worker Postgres/ASGI/crash/revoke tests | HOLD |

The labels FIX-01..04 are local to the MOD01-S2-02C post-audit track. Do not confuse FIX-01 with the historical MOD01 S2-FIX01 Agent policy-version gate.

## 3. Decisions requiring review

- D-01: enforce client-provided Idempotency-Key for opted-in Durable Agent HTTP calls. Recommendation YES, HTTP 428 for missing key, preserve LEGACY/DIRECT.
- D-02: cross-version fence: recommendation PostgreSQL trigger with nullable Message origin marker, plus in-app Session lock; if rejected, verify all legacy writer processes are drained (NO-MIX), do not promise mixed-worker correctness.
- D-03: duplicate request in-progress returns own 202 + status/Retry-After; do not send provider.failed for the original turn. Completed replay returns retained durable result; changed key intent returns 409.
- D-04: Chat execution ownership uses AgentExecutionContext.execution_id and ChatTurnReceipt generation CAS; coordinate, don't duplicate AE R12 execution lease.
- D-05: 202 waiting/recovery, retention/GC, tombstone and idempotency-key rotation policies must be version-frozen.
- D-06: CR-02 revoke-vs-commit and transactional outbox/recovery remain separate HOLDs, not solved by this design.

## 4. RED-first acceptance design (NOT RUN)

1. RED-02: two concurrent SQL worker processes, one unpatched LEGACY and one Durable, both arrival orders, 0 duplicate committed Messages/AssetRefs; prove trigger transaction/Session lock behavior on real PostgreSQL.
2. RED-01: two HTTP attempts with same key and missing initial session_id map to one turn; same key changed content => 409; same content fresh key => separate turn; tenant isolation, TTL and crash checkpoints.
3. RED-04: stale execution event arrives FIRST then valid output arrives SECOND; only valid execution commits final.0; after recovery, old epoch cannot mutate output/stream buffer.
4. RED-03: Provider yields a response and SQL commit fails; HTTP must not emit 200 and SSE must not mark successful DONE; original attempt must not be terminated by a replay's synthetic failure.
5. Full MATRIX: ownership/Session deletion/reclaim, foreign Message/Asset, multiworker deadlocks, order changes, crash after receipt commit or output commit and before event delivery, authorization grant revocation CR-02.
6. LEGACY/DIRECT retained unchanged when no durable receipt is present, while mixed-mode cross-boundary writes are blocked.

**Fresh test evidence this design turn:** NOT_RUN (no new RED tests or migrations executed).\
**Inherited evidence, not recertified:** audit of dc123e92 recorded 241 scoped PASS, 9 PostgreSQL SKIP, 6 historical legacy RED. Do not promote any to new FIX-01..04 implementation PASS.

## 5. Explicit scope and risk

No source code, Alembic migration, existing R14 dirty file, service config, Main/Test Host, production database, ENFORCED policy, Git merge or push may change as a result of this DESIGN-only task. Only this new proposed ADR and action checkpoint are authorized documentation deliverables.

PostgreSQL Test has no verified dedicated S2 DB, so trigger mechanics, advisory/row locks, crash/snapshot behavior, performance and backend-specific retention remain PG_LIVE_HOLD. A feature flag alone is not a mixed-version or exactly-once guarantee. Existing user budget idempotency cannot substitute for Chat turn identity. No upgrade to production without canonical Issue authority and merge/release gate.

## 6. Handoff and exit

Recommended sequence: D0 contract freeze → FIX-02 → FIX-01 → FIX-04 → FIX-03 → isolated PostgreSQL/ASGI E2E → independent audit → owner-controlled rollout review. Every implementation slice requires source-first RED, exact-SHA GREEN, rollback evidence, preserved R14 dirty file status and explicit approval for production/merge.

**Exit disposition:** DESIGN_READY_FOR_REVIEW ONLY. No functional FIX-01..04 is marked implemented.
