# B5 bound grant-epoch fail-closed (2026-12-10)

Base: 36b3b8899b61df36c7a7de9bfdef714f31381fd0.
Branch: integration/personal-20261210; development only.

## Scoped evidence

- New SQLite test uses a synthetic grant-bound marker and matching immutable resume receipt. It exercises genuine R12-E takeover, R12-F1 planning and R12-F2 activation denial.
- Bound recovery without canonical current PostgreSQL CR-02 grant witness rejects RECOVERY_GRANT_REPROOF_REQUIRED, without activating a runner or changing TaskBudget.
- Positive F2 and F3 unbound paths still work. JUnit: .test-runtime/b5-bound-grant-gate-regression.xml, 3/3 PASS, zero FAIL/ERROR/SKIP.
- Test is negative-only, NOT evidence for PostgreSQL grant revoke/regrant ABA.
- PG01 preflight HOLD: missing isolated dedicated loopback DSN, opt-in flags, and server binaries. Eight PostgreSQL parity tests remain NOT_RUN/SKIP; see PS_B5_PG_PARITY_PREPARED_20261210.md.

## Next gates
Complete current SQL grant-epoch reproof within F2 with restricted PostgreSQL fixtures and revocation/ABA races before enabling grant-bound recovery. Prove true Uvicorn Gateway PID crash mid Tool frame and complete B3/B4 regression separately.

B4 HOLD; ENFORCED OFF; RELEASE HOLD. No merge, push or deploy. Main E:/assistant working tree preserved.
