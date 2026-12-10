# Personal R07 historical 48 failures — bounded same-source reproof

Date: 2026-12-10 (+07), personal-server-first DEVELOPMENT.
Parent checkpoint: 13e457ac7b809202e431dad59b287c2b35816173 (docs-only).
Source baseline: 2e7b01c155d0525ec762a71369a7c4798c6570aa.
Branch/worktree: integration/personal-20261210 / E:/assistant-sync-20261210.

## Historical provenance, not current acceptance
Historical 2026-12-09 architecture+Memory JUnit:
E:/assistant/.test-runtime/goal-personal-source-20261208-skill/.test-runtime/candidate-c2e9da61-architecture-memory-20261209.xml
At source c2e9da61 the suite had 2209/2257 PASS and 48 FAIL in 24 modules. This historical result must not be represented as a current-head failure count or as a new regression.

## Exact current-source reproof (fresh JUnit)
- DLQ event handler original failure preservation: .test-runtime/r07-historical-dlq-reproof-13e457ac.xml, **2/2 PASS**. Diagnostic enqueue failure does not mask original exception.
- Foreign-session Gateway sanitized terminal: .test-runtime/r07-historical-foreign-session-reproof-13e457ac.xml, **2/2 PASS**. Two parameter variants.
- R11-F1c duplicate invocation fence: .test-runtime/r07-historical-tool-duplicate-reproof-13e457ac.xml, **1/1 PASS**.
- Therefore **5 former FAIL are now 5/5 PASS** on this candidate's unchanged production source. All fresh JUnits zero failure/error/skip.

## Remaining 43 historical failures: current verdict NOT_RUN
- 18 were named HMAC V2 crypto/provider/resolver RED contract cases. HMAC V2 / new writer authority are not authorized as a Personal release prerequisite in this run; do not enable them or silently change V1.
- 5 mixed writer S2 FIX-02 cases explicitly document deliberately RED P1 legacy/durable receipt fences; ENFORCED OFF. The test source itself states keep RED until actual fix. They cannot be called fixed or exempted from a future writer activation gate.
- The other 20 historical failures span migrations/freeze contracts, performance, provider timeout, R12 recovery, screenshot/Tool context, deployment gate and others. None has a fresh current-source verdict in this slice; do not label them GREEN or RED.
- Reconcile each case by current behavior and release authority before deciding whether a narrow production patch is justified. Historical baseline failures are not automatically behavioral RED of this candidate.

## Next Personal release work
Composed same-SHA Owner WebView2 -> HTTP/SSE/Gemini or authorized provider -> Task -> Tool/HITL -> SQL/CAS -> restart/restore -> Memory readback remains UNVERIFIED. Full modern Client/Server regression, PostgreSQL PG01 isolated parity and CR-02 ABA remain HOLD, as recorded in PS_PERSONAL_R01_R08_FROZEN_ACCEPTANCE_20261210.md.

Source frozen; no behavioral RED found in the 5 checked historical candidates, so no production edits here. B4 HOLD, ENFORCED OFF, RELEASE HOLD. No multi-channel, main merge, push or deploy; original E:/assistant dirty worktree must be preserved.
