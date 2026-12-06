# UAR-01B3 — Post-inference grant revalidation
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 4f2aedeb.
## Contract
Persist incurred provider usage with existing exact inference reservation/lease accounting before revalidating current runner grant. If revoked, reject before inference completion event, response checkpoint and final result. Existing authority-loss recovery policy retains durable RUNNING owner; no guessed terminal release.
## Evidence
- Behavioral RED 29cb82f82c68bf17d92f626d786ea3b2: 2 FAIL, 27.86s, revoked response/accounting still completed.
- GREEN 795d60b47320c087b03b45f63899a9ca: 2 PASS, 24.99s, exit 0; seven tokens accounted, no result/transcript/response or completion event.
## Remaining
This is boundary revalidation, not an atomic SQL publication guard. Revocation during later checkpoint or terminal writes, external event delivery, fixture authority and full regression pending. No provider calls, Main/Gateway activation, push/merge/deploy or migration.
