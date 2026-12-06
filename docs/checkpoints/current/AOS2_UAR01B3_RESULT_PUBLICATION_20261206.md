# UAR-01B3 — Runtime result publication fencing
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 3be1c48c.
## Contract
Reuse the active claim/principal/current grant check inside locked checkpoint response and COMPLETED Task finish UoWs via internal runtime publication guard. Move renewable Task execution completion event after successful terminal commit. Usage accounting remains before result authorization. Existing SQL-only low-level writers retain their explicit lease contracts; this is not a universal raw writer grant gate.
## Evidence
- Behavioral RED d8a2a72229263365172797e16a4b41b3: 2 FAIL, 56.58s; revoke before checkpoint/terminal writer still completes.
- GREEN 300bf9c9b5ce0f19f754953df7539a6c: 2 PASS, 68.51s, exit 0.
- Completion event order e0b6f66b680a11b0a36774f72325aabe: 1 PASS, 29.62s, exit 0; publisher observes COMPLETED revision 2 and released lease.
- Inference accounting regression 57cdc61aefa470d09e486b786af7f205: 3 PASS, 64.82s, exit 0.
## Remaining
Trusted runtime guard is optional for existing low-level SQL contracts. External event delivery and post-commit revocation, raw writer parity, non-COMPLETED result states, PostgreSQL lock ordering, fixture authority and full B3 regression remain open. No Main/Gateway activation, provider, migration, push/merge/deploy.
