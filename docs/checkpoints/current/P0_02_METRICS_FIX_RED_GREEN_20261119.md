# P0-02-METRICS-FIX — RED-first remediation and scoped LIVE acceptance

**Date:** 2026-11-19 (Asia/Ho_Chi_Minh)
**Goal:** eliminate Prometheus DuplicateTimeseries when the personal-server Gateway is restarted in the same Python process, without affecting existing dirty files.
**Repo:** E:\assistant
**Branch:** feature/mod01-s2-server-default-red-first
**HEAD:** dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)
**Authority:** production edit strictly confined to metrics initialization, test/fixture/checkpoint permitted. No migration, ENFORCED, Main Host change, staging, commit, merge, push or deployment.
**Scoped task verdict:** PASS — RED→GREEN + real loopback restart same process.
**Broader P0-02 release verdict:** HOLD — independent OS process restart and midstream crash remain NOT_RUN.

## 1. Root cause and trace-back

The real P0-02 SQLite acceptance had a complete first run, but its second app lifecycle in the same Python process raised prometheus_client.registry.DuplicateTimeseries.

Trace:
1. se/src/main.py lifespan -> bootstrap_observability;
2. se/src/transport/gateway/middleware/metris.py setup_gateway_observability;
3. se/src/infrastructure/observability/__init__.py init_observability unconditionally allocated GatewayMetrics;
4. se/src/infrastructure/observability/metrics.py BaseMetrics created Counter/Gauge in default, process-wide prometheus_client.REGISTRY;
5. second initialization registered the same names again and failed.

No SQLite migration or persistence corruption caused this startup failure.

## 2. Preservation baseline and minimal source delta

Initial dirty/untracked Git status: **94 entries**, of which **92 were regular files**. Baseline manifest:
.test-runtime/p0_02_metrics_fix_20261119/baseline.json
SHA-256 9bb3025dad1ba21e92ea27d216f0561ab95f39d3a33fb25c9ad51502b92c154f

**Only production source edited:** se/src/infrastructure/observability/__init__.py
- Before SHA-256: 88d416fd04fdbff3eb62a817b53ac19912466f907545ac935bd5c552bd93c026
- After SHA-256: 253973b5d040438f8c622621a12a7713657fe1d5fc0e7c06b8fc989fcc938c22
- Original byte copy: .test-runtime/p0_02_metrics_fix_20261119/__init__.py.pre-fix

Mechanism: process-wide registry of collector instances keyed by normalized service namespace, protected by threading.Lock. Identical namespace and metrics class reuses registered collector instance; different metric class on the same namespace raises a clear fail-closed RuntimeError. Keeps /metrics, metric names and cumulative values. Does not remove global REGISTRY or mutate old user code.

New test files:
- se/tests/architecture/test_p0_02_metrics_lifecycle.py
- se/tests/transport/test_p0_02_metrics_http_export.py

No previous dirty files were overwritten; all 92 original file hashes verified unchanged after the fix, 94 original Git entries preserved. Current status had 97 entries before writing this checkpoint = 94 protected + 3 new entries (one modified production source and two new test files). HEAD unchanged; Git staged changes = zero.

## 3. Frozen RED and GREEN receipts

All Python pytest invocations used the repo-local Windows venv, python -B, -p no:cacheprovider.

- **RED baseline:** 3 failed / 1 passed, exit 1, on unchanged production. Target failures:
  - M01: repeated sequential Gateway setup -> DuplicateTimeseries
  - M02: parallel setup -> DuplicateTimeseries
  - M04: incompatible metrics class for existing namespace -> unclassified DuplicateTimeseries
  - M03: unrelated namespaces PASS comparator
- Frozen RED test SHA-256: acf4fac91c5f0ff5f1f7189467b65287c22628fd672d41498f2b725ed1ea6573
- RED receipt: .test-runtime/p0_02_metrics_fix_20261119/red_baseline.txt
- RED receipt SHA-256: 082e69196d1fd496b2d301c4883826fe782183699f19384370616144cbf76677

**GREEN target:** exact same 4-test oracle, 4 passed, exit 0.
- .test-runtime/p0_02_metrics_fix_20261119/green_target.txt
- SHA-256: a2931f02fe1effddc501dde15fc98f3f2bd14e651152c2f749ecb3d25f01ae27

**GREEN /metrics wire regression:** one additional new test confirms HTTP 200 Prometheus exposition with same Counter name/value after reinitialization.
- Together: 5 passed; 1 Starlette/AnyIO deprecation warning, not a failure.
- .test-runtime/p0_02_metrics_fix_20261119/green_metrics_http.txt
- SHA-256: c5abfe9ee6680f486183945c29351afd9f12690df9b01fe05016c07628b5eb25

## 4. Real Gateway + SQLite post-fix restart

Test fixture (copy; older harness preserved):
.test-runtime/p0_02_metrics_fix_20261119/test_tcp_sqlite_metrics.py

The test used production create_app and real Uvicorn loopback HTTP, Client GatewayLLMClient, real Session/Workflow/EventBus and isolated SQLAlchemy SQLite, deterministic offline mock Provider, temporary credentials, and Agent LEGACY with Durable Writer and post-audit lifecycle OFF.

**Result: 1 passed in 97.17 seconds; exit 0**.
Receipt: .test-runtime/p0_02_metrics_fix_20261119/live_restart_green.txt
SHA-256: 7697af867b41f8c390aac2139ca45119c2c6f073fdb2d77575e052b5af0642c7

Live evidence: .test-runtime/p0_02_chat_tcp_metrics_green_20261119/evidence.json
SHA-256: 828a75471489dc656b0413378d845870c074e56334b7543510b8ed1b8d850

Checks: first /ready 200; guest login 200; independent unauthenticated GET 401; DIRECT nonstream succeeded and returned Session ID; SSE chunk/DONE and ID parity; four messages in history; foreign principal 403; first Uvicorn stopped; offline POST/GET failed as connection refused; second /ready 200; original Owner token/session restored; exactly same four messages and session list after restart; new DIRECT turn grew history to six; second Uvicorn stopped.

Read-only SQLite witness after both shutdowns:
- DB: .test-runtime/p0_02_chat_tcp_metrics_green_20261119/live.sqlite
- SHA-256: 45d734eb2d83216b62f0ca199dc301b505de5ba5bdd1df8c78045e87b300f864
- PRAGMA integrity_check: ok
- Six Messages: user/assistant repeated three times; sequence 1..6; each paired user/assistant shares one turn ID. All belong to the isolated database.

## 5. Regression

Four complete selector batches on current source, all PASS:
- Client: 83 / 83. Receipt regression_client.txt SHA 14a8272457d19985d31780064feda45aff02f029598daf60a1a4f6fda506bee5
- Transport including /metrics: 40 / 40. Receipt regression_transport.txt SHA 787b79b060c7b4ca7fe4ff285ed185d192bd2449484b957520cbecd70392b510
- Architecture including RED-first metrics: 74 / 74. Receipt regression_architecture.txt SHA 126fe66b04e5208d4da6c4fa060982fae172f2391ac52cbce557190926bff02b
- Legacy: 74 / 74. Receipt regression_legacy.txt SHA 1c1e2f3ab91b1047afeb4a68ee09d266beebcae24b2c39da05e7f206d4041a99

**Total: 271 / 271 PASS** (includes the 5 new metrics tests).
Python AST compile check PASS; git diff --check PASS. Git emitted only LF/CRLF normalization warning.

## 6. Remaining risk, decision and handoff

The cache is process-wide for the default Prometheus registry, matching preexisting cumulative counter semantics. Multiple independent applications with the same normalized namespace share metrics; concurrent apps using different namespaces have separate collectors but the existing exported global pointer still points at the last setup (preexisting architecture). This scope does not promise per-app isolated registries or restart within a new OS process.

Independent OS-process restart still NOT_RUN; safe job orchestration was blocked in previous P0-02 LIVE audit. Network failure in active SSE and the crash window between SQL commit and transport terminal are also not tested and remain under P0-02/P0-05 HOLD. This patch changes neither DIRECT replay/idempotency nor capability/security logic.

**Task-specific P0-02-METRICS-FIX: PASS / VERIFIED.**
**Whole P0-02 LIVE acceptance: PARTIAL / HOLD.**
**Production merge/deploy:** NOT AUTHORIZED.
**Independent reviewer:** NOT PERFORMED; code/diff reviewed locally, not independent review.
