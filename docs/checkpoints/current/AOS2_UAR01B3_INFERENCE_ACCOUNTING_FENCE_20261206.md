# UAR-01B3 — Inference and usage accounting fence
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 87a8e71d.
## Contract
Runtime forwards full Task projection fence and persisted iteration ID to reserve/usage. SQL locks current renewable Task authority, checks exact consumed runner claim, generation, revision and request identity, and rechecks before commit/replay. Usage requires matching inference receipt. Known marked request cannot fall back to unfenced legacy accounting. Request identity cannot be overwritten. Fresh dual-accounting legacy path fails closed.
## Evidence
- Behavioral RED f5dcdbe94b6ff7ff97ea8305965162b1: 2 FAIL (expired reserve still dispatched inference; expired usage wrote receipt).
- GREEN 9e88c8f913d3e32da4c55395772d67a2: 2 PASS, 24.12s.
- Additional RED f50fac4e46fae2113e98cd639f74666b: unfenced raw accounting accepted.
- Scoped regression a8762fe2f3e89ca92211ae22d5ff65f4: 12 PASS (3 accounting + 9 owned runtime); 9 legacy R5-B fixture FAIL at metadata.create_all (users table not registered); exit 1. Import-only rerun c8b16af8d49ccbf2a0d37863cba59476 confirmed missing Application mapper before service logic. Canonical UoW import rerun 57046e7e014ee1f9640e459195a39d10: 9 PASS, 235.60s, exit 0, output complete (one pytest import-rewrite warning). No source or fixture changes for the rerun. Scoped combined evidence: 21 PASS; standalone fixture registration defect remains.
- Resume pre-ACK RED c3e6e0299641c222c715766b8a161434: 2 FAIL, missing run_owned_task_resume; 52.91s. Test-only next slice.
## Remaining
Resume pre-ACK barrier and exact receipt, root runtime admission, seed binding, broader fixture regression, PostgreSQL/UBQ live integration and external provider boundary remain unverified. SQL accounting is not an atomic external provider egress fence. No Main/Gateway activation, push/merge/deploy, migration, external provider or ENFORCED activation. B4 dispatch HOLD.
