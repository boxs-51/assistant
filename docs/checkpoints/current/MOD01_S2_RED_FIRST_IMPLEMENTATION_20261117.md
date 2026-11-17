# MOD-01 S2 — RED-first implementation and scoped acceptance

**Artifact:** MOD01-S2-IMPL-20261117 / v1.0
**Date:** 2026-11-17 (Asia/Ho_Chi_Minh)
**Source baseline:** 3971f7376701fd9fbb48ea58827e339de4a3fe72
**Branch:** feature/mod01-s2-server-default-red-first
**Scope:** Opt-in product Chat Agent selection/alias, operator config, source provenance gate, Workflow adapter and scoped tests only.
**Disposition:** IMPLEMENTED_ENFORCED_OPT_IN / LEGACY_DEFAULT / DEPLOYMENT_NOT_AUTHORIZED / AOS2_CROSS_OWNER_GATES_HOLD

References: [S2 design ADR](MOD01_S2_DEFAULT_AGENT_ALIAS_POLICY_20261117.md), [41 design scenarios](MOD01_S2_SELECTION_ACCEPTANCE_MATRIX_20261117.csv), [implementation evidence coverage](MOD01_S2_IMPLEMENTATION_TRACE_20261117.csv), [S1 acceptance](MOD01_AGENT_SELECTION_ROUTING_RED_FIRST_20261117.md), [MOD-00 ownership](MOD00_AGENT_CAPABILITY_PERSISTENCE_ARCHITECTURE_20261117.md).

## 1. What changed, which owner remains authoritative

| File | New/reused feature | Boundary and status |
|---|---|---|
| se/src/infrastructure/config/schemas.py | AgentSelectionPolicySettings nested under existing ConfigSchema.agent; LEGACY default; ENFORCED validates version/canonical/two SHA-256 pins; immutable, serializable and deep-copy-safe aliases | Only operator-owned server config; no request override |
| se/src/runtimes/agent/resolver.py | AgentResolver.select_product, with validation of BOTH explicit and metadata selectors; selects canonical or approved alias; typed nonleaking errors | Reuses AgentResolver, does not create another selector or Agent Loop |
| se/src/runtimes/capability/local_support_loader.py | verify_product_agent: SHA/provenance for manifest and instruction; exact SYSTEM implementation, enabled driver identity; registry shadowing and alias collision guard | Reuses existing LocalSupportLoader, CapabilityCatalog and AgentRegistry; no shadow store |
| se/src/runtimes/workflow/runtime.py | ENFORCED branch uses trusted policy; checks nonempty verified Identity.user_id and catalog permission before lazy load; structured errors and policy version in Agent context | Legacy behavior untouched; no Direct fallback for ENFORCED errors |
| se/src/main.py | Bootstrap preflight for ENFORCED only; fail before serving bad policy | Main Host not restarted/reconfigured; default LEGACY |
| se/tests/architecture/test_mod01_s2_server_agent_policy.py | RED-first config, selector, owner, mock Workflow and real server manifest/catalog/driver tests | No live model/DB/GUI/HTTP server in this test file |

**No edits** to public Multi-Agent endpoints, client AgentEngine/LOCAL_OFFLINE, DIRECT core, TaskBudget, SQL, Auth token parser or Capability grant logic. Selecting a manifest with terminal/file.write tools **does not grant those tools**; current Capability authorization and HITL remain independent. Existing AOS-2 CR-02 L/R grant-revocation gate remains unresolved.

## 2. Behavioral contract

ENFORCED (explicit operator mode only): request AGENT with no selector picks server canonical agent-coordinator; explicit/metadata selectors are validated **both** and must match the canonical or a versioned approved alias; mismatch returns AGENT_SELECTOR_NOT_APPROVED/403, invalid types/blank/routing structure return AGENT_INVALID_SELECTOR/400; ownerless principal receives AGENT_OWNER_REQUIRED/403, catalog denial AGENT_NOT_PERMITTED/403, absent/unpinned/overwritten Agent or lost registry returns AGENT_DEFAULT_UNAVAILABLE/503. AgentRuntime missing remains AGENT_RUNTIME_UNAVAILABLE/503 from S1. All failures prevent Direct downgrade, registry execution and inference/tool calls.

LEGACY (the deployed default in code): S1 explicit > metadata default > UNSPECIFIED fallback DIRECT, unchanged. DIRECT, LOCAL_OFFLINE, Multi-Agent tasks and specialist APIs remain compatibility routes. Neither UI behavior nor server config was enabled for ENFORCED at deployment.

Operator mode version mod01-s2-v1 permits **only** canonical agent-coordinator and an EMPTY alias set. Future versioned alias entries can point directly to that canonical name but cannot shadow another catalog ID or bind a different/system-replaced driver. No policy is accepted merely because an arbitrary request asserts a version.

The existing manifest and instruction content are both pinned; the current checked-in baseline receipts are:
- agents/v1/coordinator/manifest.json: f983334e88c701743dd28e8992d7158e1e4aeddf202816a7f96b9a4f68ca0456
- agents/v1/coordinator/instruction.md: 6da8fb9b83c2060971d115471047c846725f4b7795a706a86f2c04f1cb603d4d

These are **source verification fingerprints**, not approval to enable them in production. An operator still needs explicit authority to configure ENFORCED.

## 3. RED-first receipts, independent behavior proofs

- RED: new S2 policy class missing from configuration (pytest import failure). GREEN: policy added to existing ConfigSchema.
- RED: S2 v1 accepted specialist canonical or a nonempty alias list (2 FAIL). GREEN: v1 hard gate.
- RED: Pydantic frozen policy allowed in-place alias-map writes (1 FAIL). GREEN: immutable map and JSON serializer.
- RED: ConfigSchema.model_copy(deep=True) crashed on MappingProxyType (1 FAIL). GREEN: policy-specific deep-copy reconstruction from validated data, no writable aliases.
- RED: canonical registry resolution disappearing after provenance check returned legacy AGENT_NOT_FOUND/404 (1 FAIL). GREEN: AGENT_DEFAULT_UNAVAILABLE/503.
- RED: disabled system binding with competing routable client implementation, or rebound SYSTEM driver, escaped the provenance check (2 FAIL). GREEN: require exact SYSTEM server implementation and its LazyAgentCapabilityDriver bound to this loader.
- Additional tests use real checked-in manifest + catalog + loader to validate canonical execution, no registry load on preflight, wrong pins, alias collisions and registry shadow. An isolated temporary copy of instruction.md is mutated after a valid preflight: subsequent verification denies, without changing source files.

No test was deleted to make GREEN. Test proof is scoped unit/component behavior, not an actual production rollout.

## 4. Design oracle coverage and deferred acceptance

[41-case implementation trace](MOD01_S2_IMPLEMENTATION_TRACE_20261117.csv) preserves the [original 41-case design matrix](MOD01_S2_SELECTION_ACCEPTANCE_MATRIX_20261117.csv) as NOT_RUN_DESIGN_ORACLE, and explicitly distinguishes:
- 27 cases: SCOPED_TEST_PASS (unit/architecture; not real deployed E2E)
- 8 cases: COMPONENT_ONLY (e.g. HTTP/SSE adapter metadata, future alias v2, policy revision or preflight wiring; integrated evidence still missing)
- 6 cases: HOLD_NO_SCOPED_PROOF (foreign-session/owner isolation, ENFORCED UI label and discovery, LOCAL_OFFLINE UI parity, grant/physical attempt and concurrent owner sessions)

**Not a claim of 41/41 E2E PASS.** This slice deliberately does NOT run Windows GUI, real provider, direct HTTP/SSE server matrix, PostgreSQL restart or multiworker. Several cross-owner AOS-2 and R14 exit gates remain HOLD; no release authority is inferred from scoped green tests.

## 5. Risk controls and remaining work

1. **Authorization:** Trusted Identity.user_id is required in ENFORCED, not inferred from API key/org; catalog current authorization and system provenance required before lazy-load. Never use client-sent policy version, identity or metadata to select a different Agent.
2. **Registry/driver race:** Recheck file/canonical binding on every ENFORCED request. A concurrent external writer/registry mutation is not proven linearizable by this source-only change; broader admission/freeze and concurrency acceptance remain separate.
3. **Blocking I/O:** Manifest and instruction SHA are read synchronously in ENFORCED preflight and each request. This is defensive against post-bootstrap replacement but performance overhead requires focused load benchmark before enabling high-throughput traffic. LEGACY path has no extra file I/O.
4. **HTTP/SSE:** Workflow publishes typed provider.failed and existing Chat Gateway forwards supported metadata. Negative HTTP/SSE live request tests, correlation and bounded terminal completion remain explicit acceptance gates.
5. **Client:** First-party Gateway Panel still labels null as fallback to DIRECT because LEGACY remains default. UI must be updated using authenticated server policy discovery BEFORE enabling ENFORCED, not patched by hardcoded client assumptions.
6. **Task integration:** Public assigned_agent_id and coordinator path remain unchanged. Product UI Task cutover to approved default is a distinct gate; do not rewrite durable Task IDs.
7. **Rollback:** No migration. Do not enable ENFORCED without owner signoff and isolatable release/rollback. When policy changes, stop new admissions and preserve in-flight AE/checkpoint/Tool replay semantics, never dual dispatch.
8. **Compatibility:** Selector invalid/unknown errors intentionally change under ENFORCED only. All S1 legacy tests must pass unchanged with default LEGACY.

## 6. Validation receipt and source comparison

Combined pre-commit source verification: **157 PASS / 0 FAIL / 0 SKIP in 12.58 seconds** across 18 selected files in the repository venv. Record exact post-commit counts, tool exit statuses, source diff, commit hashes and remaining gate statuses in [action checkpoint](MOD01_S2_IMPLEMENTATION_ACTION_20261117.md). Avoid carrying a stale PASS count forward as exact-commit evidence.

**Implementation commit exact-readback:** e7ae49b02d05c36a750809a834496fa4ac595318, 18 selected files, **157 PASS / 0 FAIL / 0 SKIP in 4.34s** in the repo venv. No runtime change is intended in the following evidence-only commit. All S2 cases remain scoped according to the 41-row traceability CSV.

**Two pre-existing unrelated R14 dirty documents** CHECK_POINT_ACTION.md and AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md must remain byte-identical and uncommitted. Do not change main branch; preserve historical checkpoint validator HOLD from source inventory pin 858004fa unless separately reconciled.
