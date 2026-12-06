# UAR-01B3 — Released resume receipt reproof
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: 60caea1b1e30f93d0e20a56018909b2b484cecaa
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [pending snapshot](AOS2_UAR01B3_PENDING_SNAPSHOT_20261206.md).

## Scope
Reuse consumed claim and exact RESUME_EXECUTION fingerprint proof for latest released generation. Bind claim to preceding checkpoint for WAITING or retained checkpoint for terminal, same Task/Branch/Session/execution revision and principal/client. Release replay and subsequent resume reject corruption without capacity mutation. No schema or external runtime changes.

## Evidence
- RED c220a586b8931a85f11d7133e6855f0e: two released source corruption cases FAIL (5 total with 3 pending snapshot tests).
- GREEN/regression e9ca33f84d018f91ffb367bb9f8d10d7: pytest reported 8 passed in 89.32s (2 new + 6 regression), all 8 PASS markers; Host timed_out/exit 1 at 704202ms despite complete pytest output, tunnel had disconnected. Not a clean process exit.
- Clean focused rerun 60763b624d0e169cdb70e60a8f626001: 2 passed in 77.31s, exited 0, output complete. Both corruption cases, release replay denial, subsequent resume denial, recovery after restoring receipt and generation 3. SQLite isolated SQL; git diff --check PASS.
- No production edits since preceding run; recovered HEAD and dirty diff checked.

## Limits
Latest consumed generation only: earlier owner markers and full release payload not retained, so full historical chain/release hash reproof is not claimed. PostgreSQL, full legacy regression and physical dispatch unverified. Next: owned runtime handoff, B4/B5. Keep ENFORCED OFF; no push, merge, deploy, live migration or external provider.
