# B4/R7 leased resume — dispatch receipt gate (2026-12-10)

- Parent: 392c91e6f0aeda2c69118a665e04019c645f94ab; branch integration/personal-20261210.
- RED: test_leased_resume_not_dispatched_fails_closed_without_saved_quota initially failed (RENEWABLE_RESUME_PREACK_UNSUPPORTED).
- GREEN: SQL-backed runner lease/grant and existing Task TOOL_CALL receipt are checked in the owned pre-ACK stage; no additional quota is charged.
- Missing receipt fails closed before ACK or Tool dispatch; consumed claim enters existing compensation/recovery path, returns WAITING at expected revision + 2.
- Existing committed-only resume stays supported. Tool dispatch with valid receipt is still intentionally refused with RENEWABLE_RESUME_DISPATCH_NOT_YET_ENABLED pending R7 physical send authority and R6 reconciliation. B4 HOLD.
- Verified: 3/3 PASS in se/tests/integration/test_uar01b4_resume_committed_tools.py; 2/2 focused Resume pre-ACK + missing receipt.
- No production deployment, no main branch merge; ENFORCED OFF / RELEASE HOLD.
