# P1-08C Phase A — Task authority behavioral RED
2026-11-24 +07 | HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3 | ENFORCED OFF / RELEASE HOLD
Predecessor: PS_P1_08B_OWNER_TASK_HISTORY_REOPEN_RED_GREEN_20261124.md.
Scope: Owner-approved test-only, synthetic SQLite; no production mutation.
Test: se/tests/transport/test_ps_p1_08c_task_authority_red.py
SHA256 d8670952d12adc5269b4d614a3a5673716e993f6452cbe2e3caec51479d6db63
Reuse P1-08B Uow, real AgentRepository and DurableAgentStore; per-case temporary SQLite. Mock cancel/executors stop dispatch, no live Agent or Tool.
Receipt: ac6104e9892bf636b71102bdb7dcb745, exited 1, output_complete true, 118719ms host duration.
venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_p1_08c_task_authority_red.py se/tests/transport/test_ps_p1_08_task_history_red.py
13 failed, 5 passed, 1 warning in 101.58s. Initial system Python collection failed (missing fastapi/pytest_asyncio); corrected with existing venv. Warning: Starlette 422 constant deprecated.
A01 valid, A02 foreign denial, A10 cold readback PASS; 2 P1-08B controls PASS.
A03 orphan, A04 mismatched session, A05 inactive, A06 guest/api_key (2), A08 branch list/detail (2): DID NOT RAISE HTTPException.
A07 cancel and A09 fork/retry/adopt/discard/aggregate (5): sentinel awaited once despite expected deny; A07 status/revision unchanged because mock intercepted, not proof of real unauthorized SQL mutation. A09 direct coordinator, not wire validation.
Root: coordinator._load_owned_task_record checks created_by only; history repo joins Session and active User, requires JWT at coordinator. Shared gate affects detail, branch read and control. No signed HTTP, real cancel/exec, live Owner DB, revocation races or workflow/delegation coverage.
Integrity after test: 327 original dirty paths aggregate SHA256 063af2f461d79037069ea2d2ef2a7076e9a891e0c55843a702aad2200321d69e unchanged; tracked binary diff SHA256 36960a1e9b47b65911c45dfb257242f86803714b76ba14ea3d5555f48b96f69a unchanged; HEAD unchanged, index empty, git diff --check 0.
Next: design minimal scoped owned-task repository read reusing history predicates; preserve internal raw reads and legacy caller contracts; examine mutation authorization transaction and compatibility; separate canonical production approval required. No migration, stage, commit, merge, deploy. Phase A RED VERIFIED, production fix HOLD.
