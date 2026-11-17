# MOD-01 S2 — Implementation action checkpoint

**Artifact:** MOD01-S2-IMPL-ACTION-20261117 / v1.0
**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Branch:** feature/mod01-s2-server-default-red-first
**Base commit:** 3971f7376701fd9fbb48ea58827e339de4a3fe72
**Phase:** S2_SERVER_POLICY_CODE_READY / LEGACY_DEFAULT / DEPLOYMENT_HOLD / AOS2_NOT_FROZEN

| Step | Progress | Evidence |
|---|---|---|
| Read MOD-00/S1/S2, inspect caller and owner | PASS | Gateway→Workflow→AgentResolver→AgentRuntime, LocalSupportLoader/catalog/registry, ConfigSchema.agent |
| RED create policy schema, selector semantics | PASS | ImportError before adding AgentSelectionPolicySettings; versioned default and alias tests |
| RED/green prevent downgrade and mismatch | PASS | Canonical selection, both selectors, typed 400/403, no Direct/Agent dispatch on deny |
| RED/green owner and permission admission | PASS | user_id required, API key with no owner rejected, catalog denied before registry |
| RED/green manifest/driver provenance | PASS | two SHA pins, real support loader/catalog, shadowed registry, swapped driver/foreign implementation |
| RED/green revision and config immutability | PASS | alias map cannot mutate; mappingproxy deep-copy RED then GREEN |
| RED/green race after provenance | PASS | missing registry from prechecked source returns 503, not legacy 404 |
| Bootstrap opt-in preflight | CODE_PRESENT / NOT_E2E | bootstrap_runtime_kernel checks ENFORCED and fails with typed policy guard; not exercised in full real server startup |
| LEGACY/Direct/Multi-Agent compatibility | SCOPED_PASS | old unit/architecture tests; public endpoints unmodified |
| 41-scenario evidence classification | SCOPED | 27 scoped tests, 8 component-only, 6 HOLD; not full HTTP/SSE/Windows E2E |
| Combined current-source regression | PASS_SCOPE | 18 selected test files, 157 PASS / 0 FAIL / 0 SKIP in 12.58 seconds via repo venv |
| Exact-commit verification and docs | PENDING_POSTCOMMIT | Check source, SHA, link and 18-file tests on implementation commit |
| Full AOS-2 release/admission gates | HOLD | Auth CR-01/02, Gateway terminal E2E, client UI policy discovery, R14 combined, user/owner approval |

**Current engineering priority:** close MOD-01 S2 source implementation with exact-commit regression and independent review. Do not change deployment config, Main Host, release, public Multi-Agent API or R14 test environment.

**Future gates:** real Gateway HTTP/SSE, verified UI default label + policy discovery, live Auth scope, foreign owner/session, actual grant-revoke L/R ordering, per-user concurrent session and throughput benchmark for per-request SHA checks; evaluate release policy explicitly before enabling ENFORCED. Backend restart/recovery remains deferred.

**Preserve:** two pre-existing dirty R14 docs were not authored by this slice and must not be staged.

[Implementation report](MOD01_S2_RED_FIRST_IMPLEMENTATION_20261117.md) | [41-case traceability](MOD01_S2_IMPLEMENTATION_TRACE_20261117.csv) | [S2 proposed policy ADR](MOD01_S2_DEFAULT_AGENT_ALIAS_POLICY_20261117.md).
