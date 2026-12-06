# UAR-01B3 — Runtime-local preparation ownership
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 1adafacc.
## Contract
Renewable private prepare/activate/recover require exact runtime-local task, context, plan, consumed receipt, fence and operation. Scope is installed only on owned execution/compensation paths after durable claim, removed in finally. Compare canonical local seed before claim, before loop and around readiness callback; no new dispatch or provider path. Legacy entrypoints unchanged.
## Evidence
- Behavioral RED 1951e459f359f6cb5d8158794e932629: 4 FAIL, 77.16s (private prepare/recover/activate accepted, post-claim input mutation reached loop).
- Intermediate 91cbd242c489ab4543772ff24bf79327: 3 PASS, 1 FAIL before complete call-site wiring.
- GREEN 7087bb99425b108889be108c9edff227: 4 PASS, 84.65s, exit 0.
- Additional ACK callback mutation/foreign recovery control 1927a10c0af1d1401ed4dbdffcd59ff4: 1 PASS, 24.51s, exit 0.
- Resume pre-ACK regression f326cb8d773b0df8cf5c5dc33539a9be: 3 PASS, 1 FAIL (SQLite database locked during cancellation compensation), exit 1. Isolated cancel rerun 51fdf4d4311411356dcb2dfc44466c21: 1 PASS, 12.83s, exit 0. Root cause not proven resolved; heartbeat renewal drain/cancel race needs targeted RED.
- Remaining pre-ACK regression split 66ef4393bcb0904df23f366768e605f9: 3 PASS, 37.33s, exit 0. All 4 pre-ACK cases passed in split reruns; intermittent lock remains open.
## Remaining
Local proof is application-scoped, not arbitrary Python code isolation. Drift during awaited preparation internals and after loop entry still needs targeted proof; on authority conflict existing policy leaves durable owner for recovery rather than guessing terminal authority. Full regression, live grant revalidation, PostgreSQL, real provider/ACK and B4/B5 remain open. No Main/Gateway activation, push, merge, deploy, live migration, external provider call or ENFORCED change.
