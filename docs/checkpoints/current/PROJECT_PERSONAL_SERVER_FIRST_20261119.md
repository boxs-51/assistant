# assistant — Owner goal: Personal AI Server first

Date: 2026-11-19, Asia/Ho_Chi_Minh
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Authority: Current Owner objective (priority only, not production implementation approval).
Status: PERSONAL_SERVER_FIRST / SOURCE_FIRST / MULTI_USER_DEFERRED / ENFORCED_OFF.

## Decision

Finish an operable, reliable personal AI server for ONE primary Owner and its desktop client before expanding to multiple users or organizations. Prioritize core functional completeness, not multi-tenant abstractions or distributed-scaling programs. Preserve existing features and API compatibility; do not delete old code merely because a feature is deferred.

## Immediate functional acceptance (P0)

1. P0-01 Server bootstrap/config/health/shutdown: safe defaults, stable startup, visible diagnostics, secret protection.
2. P0-02 Client -> Gateway -> Provider DIRECT Chat: request/stream/error/retry/history work end to end.
3. P0-03 Workflow routing -> AgentRuntime: intended Agent can complete one real task; preserve offline/LEGACY paths.
4. P0-04 Capability/Tool/HITL: permissions, target validation, safe tool invocation, confirmation, clear failure result.
5. P0-05 Canonical Session/Message/Task/output persistence: one turn/result, no lost output, basic safe restart/retry, backup/restore.

## Next after P0 (P1)

Complete Context/Memory, Skills, Task workflows, personal UI/UX and observability. Refactor MOD-02 Agent-Capability and MOD-03 Agent Persistence ONLY as needed to repair P0/P1 functional gaps, reusing existing ports, AgentRepository and single UoW. Then complete MOD-04 budget and Provider/Context/UI integration where it affects actual personal workflow.

## Deferred until a new Owner decision

Multi-user onboarding, organization dashboards, tenant sharding, distributed/multiworker horizontal scale, fleet-wide failover, enterprise policy/cutover, expansion-only complexity and AIC/AAT/TBO reserved programs. Existing safeguards and modules remain; this is not permission to delete them.

HMAC-v2 KMS/rotation source work, migration 32i and broad PostgreSQL multiworker test wave are no longer automatic NEXT priorities. The previously approved HMAC policies and V2-RED-01 receipts remain VALID; future activation requires security assessment for actual personal deployment, explicit approval and relevant release gates.

## Non-negotiable safety and compatibility

Keep Owner authentication, appropriate local/remote access controls, secret protection, Tool/Capability grants, HITL, Idempotency/replay fencing, Task/lease atomicity, SQL transaction and backup integrity. Single-user does NOT imply unauthenticated APIs, downgrade of database guarantees, or bypass of permission policy. ENFORCED remains OFF. Do not change Main Host, deploy migration, merge, push or turn on new features under this goal record.

## Recommended next engineering slice

Read-only exact-HEAD functional inventory for P0-01..P0-05: trace Client, Gateway, Workflow, Agent, Capability, Persistence and Provider callers; mark WORKING/PARTIAL/BROKEN/HOLD with source evidence, minimal RED-first repair and acceptance. Complete core modules in small approved slices, then run single-owner real workflow verification on authorized environments. Multi-user expansion comes only after personal-server baseline works.

Exit: OWNER_PRIORITY_RECORDED / NO_SOURCE_CHANGE / PRODUCTION_RELEASE_HOLD.
