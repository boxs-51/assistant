# PS-COMPLETE-V1 — PS-01.01 and PS-02.01 continuation
2026-11-25 (+07) | baseline 0453d7b7fce0195eda8ec1aefa53eaf3d435dd73
Goal R03/R02/R08; RELEASE HOLD; ENFORCED OFF constraint.

## Owner delta and scope
Owner authorizes autonomous work across roadmap stages without repeated routine approval. Preserve canonical production scope and release gates; no push/merge/deploy, real migration or external Provider call. Fresh GitHub searches P1-08C, personal server, PS-COMPLETE-V1 returned no matching Issues; old policy #85 is retired. Production edits held pending applicable canonical scope. Safe independent test/design continues; no false phase exit.

## PS-01.01 Task authority (design, not a fix)
Baseline clean. Historical Phase A 13 FAIL/5 PASS is not a new test run.
- coordinator.py:313-347 history requires JWT and active Owner/Session join (repository agent.py:224-238); detail gate only compares created_by after raw persistence.py:369-373.
- coordinator.py:373-467 branch reads and five control operations reuse the weak gate.
- coordinator.py:557-609 cancel checks ownership before separate budget cancellation; cancellation call does not receive identity. Do not claim atomic revoke protection from a stronger read alone.
- coordinator.py:611-642 start uses in-memory get_task; router execute/start/execution paths at 405-452 are distinct; require separate admission/legacy review.
Preferred design: share SQL Owner/Session/active predicate between list and scoped detail; keep raw internal load_task intact. Require JWT before scoped lookup; missing/invalid scope fail closed, retain 403/404 contract. Avoid creating a parallel authority service. Add mutation-side revalidation within actual existing UoW/CAS boundary, not a second independent read. Inspect lock ordering and revoke semantics before implementation. No schema change assumed.
Acceptance: original A01-A10, signed isolated HTTP, revoke between preflight and mutation (no SQL/runner effects), legacy compatibility, branch/cancel/recovery regression. Status BLOCKED: authority and transaction design incomplete.

## PS-02.01 Embedding subscription lifetime (RED verified)
Trace: embeddings_router.py:21-69 -> EventBus.publish (Future) -> EventRegistry. Two temporary callbacks are registered before publication; cleanup finally begins only after publication completes.
New test se/tests/transport/test_ps_embedding_subscription_red.py
SHA256 11e421094f76b776945dfb268d183eb6cf25a65f99eccc6ef67cf4a465931691
Command: venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/transport/test_ps_embedding_subscription_red.py
Host terminal exit 1, duration 17921 ms; pytest 2 failed, 3 passed in 11.43s.
RED: publish_error, publish_cancel leave an extra _on_responded callback in real EventRegistry. Controls: success, provider failure (503), wait timeout (504); preserve pre-existing handlers.
Real EventBus/registry; test manually settles publication Future, not live dispatcher/Provider. No network, credentials or live DB. Proposed fix: enclose publication in existing try/finally, preserve timeout/error behavior and other subscribers; examine pending/failed response Future cleanup separately. Test late reply, cancellation while waiting, parallel correlation before exit. Rollback via scoped revert of future code commit.
Status RED_VERIFIED / production fix HOLD. No production source edits or phase completion. Independent review NOT_RUN.

Next: applicable canonical scope for PS-01.01 and PS-02.01 fixes; continue independent verification within roadmap bounds. Do not mark PS-01 or PS-02 exit PASS.
