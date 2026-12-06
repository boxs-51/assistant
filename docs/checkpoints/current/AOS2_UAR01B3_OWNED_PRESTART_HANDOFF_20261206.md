# UAR-01B3 — Owned pre-start Task handoff
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 1396f6fb.
## Contract
Internal runtime reserve-before-activation; shield/drain the activation and runner claim across cancellation. Compensate unstarted activation only after consuming its exact durable single-use claim; a duplicate cannot terminalize the winner. Reuse existing renewable lifecycle release and supervisor start/cancel; guard supervisor cancellation by exact local task identity. Remove registry handles even if cancelled before coroutine entry. Legacy control-plane wiring unchanged.
## Evidence
- Behavioral RED c7b55309f3fd004c16e6d711b082f61a: 1 FAIL (RUNNING instead of CANCELLED after runner claim commit), 23.65s.
- GREEN 3d429dfdfb7c1954b456f0fa36fe3e9d: 1 PASS, 32.65s.
- Contract RED 55113622e537bb8bd212ab7c5997eaa2: 3 FAIL, missing owned activation entrypoint, 40.06s.
- GREEN de9ebc0687e7c61b7a38524a809e003d: 4 PASS in 60.65s.
- Final scoped regression a21224d01428f891e4eb760689a0940d: 24 PASS in 99.74s, exit 0, complete (5 new + 19 supervisor/R7-G architecture). Real isolated SQLite, synthetic inference. Duplicate supervisor reservation rejected before activation, independent duplicate cannot compensate winner. No B4 dispatch.
## Remaining
ResumeClaim pre-ACK/ACK barrier with exact consumed receipt and no pending tools; inference/usage accounting fence, root runtime admission, exact context seed binding, full regression, PostgreSQL and live integration remain open. No Main/Gateway activation, push/merge/deploy, migration, external provider or ENFORCED activation.
