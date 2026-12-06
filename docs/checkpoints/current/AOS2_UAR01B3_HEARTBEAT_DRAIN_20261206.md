# UAR-01B3 — Heartbeat renewal cancellation drain
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: fa4a43e8.
## Contract
Signal heartbeat stop before cleanup; cancel/drain worker but do not cancel a renewal already in its bounded SQL transaction. Shield ticker join on normal completion, reuse the existing repeated-cancellation-resistant owned task drain (extracted to lease_heartbeat). Preserve late caller cancellation during cleanup. No new renewal after stop.
## Evidence
- Behavioral RED 76c713106fb0be81316631fbe5ed5f65: 2 FAIL, 32.67s; a real isolated SQLite Task writer lock is acquired then cancellation interrupts renewal. Single and repeated cancellation.
- GREEN 931c483a5b1a4383736c1d74ddfeb5ed: 2 PASS, 23.29s, exit 0; renewal transaction commits before caller returns; subsequent terminal compensation succeeds.
- Heartbeat regression f0fee094b797e777d82fc4cd727456c5: 3 PASS, 6.71s, exit 0.
- Resume cancel pre-ACK regression 2c6362c673f1d0a595fc6ce65994f668: 1 PASS, 22.55s, exit 0.
## Remaining
Controlled test reproduces interrupted SQL renewal, not the exact earlier intermittent SQLite OperationalError. Driver timeout and worker-side SQL cancellation remain separate risks. Awaited preparation drift, live grant and broader regression pending. No migration, external provider, Main/Gateway activation, push/merge/deploy.
