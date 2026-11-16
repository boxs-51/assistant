# SYS-10 — Observability, Security Diagnostics & Operations

| Field | Value |
| --- | --- |
| ID | AOS2-SYS-10 / v0.1 / 2026-10-29 |
| Status | PROPOSED / NOT FROZEN / no release certification |
| Owner | Infrastructure observability, Gateway, Security and AE operations |
| Code baseline | Local main 858004fae17732f3b388383c28146c12b36ecdb9 |
| Parent | [System Atlas](../AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md), [Cross-System Gates](../AOS_2_CROSS_SYSTEM_TEST_AND_RELEASE_MATRIX.md) |

## 1. AS-IS

The repository has se/src/infrastructure/observability/{config,logging,metrics,tracing}.py, event_bus/{bus,manager,registry,subscribers,ws_manager}.py, a runtime kernel in se/src/kernel, and API health_router.py with /health, /ready, /metrics and /stats. se/src/main.py wires bootstrap storage, security, kernel and other runtime dependencies. These source files show **available hooks**, not evidence that current production tracing, alerting or SLOs have passed.

AE checkpoints and CapabilityInvocation state are durable authorities. Logs/metrics are **projections**, not replacements for the owner ledger. Runtime health is not equivalent to release certification.

## 2. Authority matrix and observability envelope

| Signal | Producer | Owner/validator | Privacy guard |
| --- | --- | --- | --- |
| Auth principal admission | Auth middleware | Auth/Security | Trace pseudonymous owner ID, never bearer/refresh token |
| Chat request/stream/terminal | Gateway & Session | Gateway/Session | No private transcript in generic metrics |
| Task/iteration/checkpoint | AgentRuntime/AE | AE canonical store | Correlation only, no sensitive reasoning/tool arguments |
| Tool invocation/attempt/WAITING | Capability and AE | Durable invocation ledger | No credentials/host secrets |
| Remote client generation/HITL | ClientRuntime / realtime | Client/Capability | Avoid desktop screenshots/keystroke data in logs |
| Provider failure, retry, usage | Provider/UBQ | Provider and budget owner | No API keys or prompt logging by default |
| Memory/source/asset access denial | CTX/CAS | Owning access authority | No asset byte content in audit events |

**Proposed correlation:** request_id → session_id → task_id → execution_id → iteration → invocation_id → attempt_id → connection generation, with canonical source and owner from server-validated identity. Missing optional IDs remain missing; never manufacture a fake chain.

## 3. TARGET telemetry and failure contract

- Emit one **terminal** request-level outcome for HTTP/SSE including authorized denial, provider/model failure and crash-driven WAITING, preserving canonical correlation.
- Track **dispatch admission decision** (CR-02): committed order/grant revision, decision ALLOW/DENY and invocation/attempt IDs; never log the token/grant secret. Distinguish admitted-before-revocation in-flight from denied-after-revocation.
- Distinguish timeout classes: provider timeout, tool budget deadline, remote connection loss, uncertain external effect, auth/session denial, DB transaction/unavailable and quota exhaustion. Do not collapse into generic 500.
- Trace transitions rather than leaking tool arguments or raw Context. Structured logs carry redacted identifiers, source revision, result class, latency and error category.
- Health/ready must distinguish running process from **actual subsystem readiness** and migration/schema compatibility. A green /health is not proof of AE-R14 production exit.
- Define owner-scoped dashboards: HTTP/SSE terminal error rate, Task WAITING depth, repeated invocation conflicts, remote tool unknown outcomes, quota refusals, reauthentication/reconnect faults, provider cost/timeout. Thresholds and retention values require operator input and are not invented here.

## 4. Operational sequence and rollback

Deployment starts from inspected HEAD with config/DB/permission snapshots (per owner's runbook) → staged bootstrap with feature flags → smoke isolated Auth/Chat/WS/Tool → monitor result ledger and metrics → enable progressively only after release sign-off. On abnormal owner mismatch, duplicate side effect, missing terminal event or unsupported DB admission ordering, disable the **new routing/adapter**; preserve durable Tool/AE state and never replay side effects as rollback.

Security review must inspect JWT validity versus refresh logout, API-key principal type, cross-tenant access, Skill/tool prompt injection, CAS byte exposure and late client invocations. Existing backup/rollback gates remain authoritative.

## 5. Verification matrix

| ID | Target proof |
| --- | --- |
| OPS-01 | Correlation joins HTTP/SSE/Agent/Capability and active client generation without tokens |
| OPS-02 | Denied session emits terminal event, no indefinite stream or hidden timeout |
| OPS-03 | Crash at Tool dispatch boundary yields correct WAITING/UNKNOWN and audit lineage |
| OPS-04 | Multiworker revocation vs admission records a consistent L/R order, no false grants |
| OPS-05 | Provider timeout, tool quota exhaustion and DB deadlock have distinct typed errors |
| OPS-06 | Metrics contain bounded labels; no user prompts, credentials or raw asset content |
| OPS-07 | /health and /ready reflect configured readiness; do not certify release from process status |
| OPS-08 | Feature-flag rollback does not repeat or erase remote effects |

## 6. Dependencies and gates

Cross-system E2E in isolated Test Host is mandatory before operations certification, along with owner-specific Linux/Windows, DB parity and reviewer evidence. AE-R14 remains HOLD; this file cannot grant production authority. Sources: se/src/infrastructure/observability/*; se/src/infrastructure/event_bus/*; se/src/kernel/*; se/src/transport/gateway/api/v1/health_router.py; se/src/main.py.
