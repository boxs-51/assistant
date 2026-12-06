# UAR-01B3 — Durable single-use Task runner authority
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 7bb91a73. Prior dirty slice resumed without reset.

## Contract
Consume a server-owned runner claim under the existing Task/budget/branch/execution writer lock, bound to lease generation and execution revision. Independent runtimes sharing owner identity cannot consume the same activation. Preserve claim on normal projection updates; reject caller claim injection in repository and store entrypoints, including ordinary CAS. Clear claim atomically with terminal/WAITING release; no new table or migration.
## Evidence
- Initial default Python collection failed (structlog missing); use repository venv.
- Initial GREEN f0b3fad0a3bc042a4bf1d35bac3752fc: 2 PASS in 40.48s. Previous session RED job unavailable in this turn; do not claim independently verified prior RED.
- Additional rollback/stale/release test passed; first raw CAS test had fixture TypeError (null context_state). Corrected fixture. Behavioral RED b9101a40268ed56cf5a37694af8dd397: 1 FAIL, DID NOT RAISE, 17.49s.
- GREEN + regression 7276d115aa72f8881dcf966764ffc417: 13 PASS in 204.66s, exit 0, output complete (4 new + 9 owned runtime regression). SQLite isolated, synthetic inference. Git diff check clean.
## Remaining
Cancellation during claim commit and reserve-before-activation/start compensation are separate pre-start slice; ResumeClaim pre-ACK, exact seed binding, root runtime admission, inference/usage fencing and broader regression remain open. No PostgreSQL, live provider, Main/Gateway activation, push/merge/deploy or migration. B4 HOLD.
