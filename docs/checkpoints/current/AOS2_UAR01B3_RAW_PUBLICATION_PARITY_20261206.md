# UAR-01B3 — Claimed runner raw publication parity
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 6ef70d0d (source 211c7f66).
## Contract
For a marked Task generation with a consumed runner claim, require a transaction-local, single-use proof of canonical live grant validation before raw response/transcript publication or COMPLETED/result-bearing finish. Proof is local to AgentRepository, current SQL transaction, execution ID, generation and revision. Compensation-only claim cannot publish. Runtime reuses its canonical grant callback; a noop callback is insufficient. Cleanup without result and existing unclaimed SQL-only writer contracts retain prior semantics.
## Evidence
- Baseline regression 090577b68474f2d44ffb4de765c63560: 5 PASS, 147.26s, exit 0 (result publication and post-inference grant).
- Baseline Owner/Session grant 8dabdf4829743878f136033edf4c5138: 4 PASS, 134.17s, exit 0.
- Behavioral RED 2238cc4dad978af22be00ad21180e0ee: 4 FAIL, 62.51s; revoked Owner could publish via Store, raw checkpoint, TaskBudgetService and raw finish.
- GREEN 46bfc06acd7095df2b4e06e28ed1ae9b: 4 PASS, 100.02s, exit 0.
- Proof controls 7b127fec9872e918c54065d35fd0b53a: 3 PASS, 78.95s, exit 0 (one use, rollback, noop callback, compensation).
- Publication/post-inference regression afb9c70732dc382739655649194f0bae: 5 PASS, 113.14s, exit 0.
- Resume pre-ACK regression 155802d0641fc9f046d858d63f7a4751: 4 PASS, 105.73s, exit 0.
## Remaining
32/172 baseline cases verified before this source change. 16 distinct cases on this slice; denominator 179 including 7 new tests. Proof is transaction/revision-bound, not payload-bound; direct Python/SQL access is a trusted infrastructure boundary, not a sandbox. Unclaimed runtime-capable admission versus explicit low-level SQL-only publication, external event delivery, post-commit revoke and full B3 regression remain open. PostgreSQL integration unverified. No Main/Gateway activation, provider calls, live migration, push, merge or deploy.
