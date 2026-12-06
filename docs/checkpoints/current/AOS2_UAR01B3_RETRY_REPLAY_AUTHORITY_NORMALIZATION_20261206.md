# UAR-01B3 — Retry replay authority normalization
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 9a05be93.
## Regression defect
Marked Retry identity-only replay compared server-owned runner seed/claim to ordinary admitted business context. Normalize only those three reserved authority keys after require_retry_replay_lease validates marked provenance; preserve request, checkpoint transcript, branch and source comparisons. No runner or write authority minted.
## Evidence
- Frozen mode source 9a05be93: 15 initial scoped PASS plus lineage activation 4, descendant resume claim 3 (job 7bd3e803f40b9fda3571c955b9459120), root runtime 5, resume pre-ACK 4, root preclaim 2 (job 7dd8b6ca69bf95368dacc3f195b67d9b), total 33/189.
- Regression RED marked_retry_chain in 7bd3e803f40b9fda3571c955b9459120: 2 FAIL, 164.66s; RETRY_ADMISSION_CORRUPT after activation.
- GREEN 6ec57d607dc8ea14b9e447d8ce15c7b8: 2 PASS, 30.35s, exit 0.
- Marked source 00c0d1ec52962adfde93907c24fd85a3: 5 PASS, 152.38s, exit 0.
- Supplemental legacy R9-C d6ec9a6e710d24d6fc2da875c649f2a4: 6 setup failures (users table not registered). Canonical UnitOfWork bootstrap e77794a01ae92f008868890005becf83: timeout after five PASS markers, no accepted PASS count. Split rerun required.
## Remaining
Freeze corrected source. 7 direct B3 PASS on correction, 33 historical on mode source, 149 cases not yet exercised across either source. No full final-source regression claim. Historical WAITING mode repair and PostgreSQL/transport remain separate. No activation, provider, migration, push/merge/deploy.
