# UAR-01B3 — Owned renewable ResumeClaim pre-ACK
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 31d856f4.
## Contract
Internal supervisor reserve precedes renewable claim consume. The exact consumed receipt, plan fingerprint, generation, revision, principal and checkpoint must match before durable single-use runner acquisition. No pending tool actions or IDs accepted. Pre-ACK preparation persists under full projection fence inside the owned heartbeat; readiness callback runs before the execution loop. Cancellation before readiness completes uses fenced WAITING/RECOVERY release, rather than ordinary terminal cancellation. Duplicate/replayed receipt cannot start a second runner.
## Evidence
- RED c3e6e0299641c222c715766b8a161434: 2 FAIL, missing run_owned_task_resume, 52.91s.
- GREEN 35cc41f9775b8b3f15b977310326fba1: 2 PASS, 25.07s, exit 0.
- Final scoped regression 57859f7a621b912ca32564254932a44c: 17 PASS, 50.12s, exit 0, complete (4 new + 13 R7-F4/R7-G regression). Pending tool rejection, forged/replayed receipt, single-use duplicate, completion and pre-ACK cancellation; SQLite isolated, synthetic loop and readiness callback.
- Prior accounting R5-B rerun 57046e7e014ee1f9640e459195a39d10: 9 PASS after canonical UoW model registration, no source/fixture change. Standalone fixture issue documented in accounting checkpoint.
## Remaining
Root Task admission runtime wiring, exact activation/continuation context seed binding, direct preparation entrypoint hardening, broader cancellation/lease-loss matrix, full regression, PostgreSQL, UBQ and real provider/transport integration remain open. Readiness callback is not proof of actual WebSocket ACK delivery. No Main/Gateway activation, push/merge/deploy, migration, external provider, B4 dispatch or ENFORCED activation.
