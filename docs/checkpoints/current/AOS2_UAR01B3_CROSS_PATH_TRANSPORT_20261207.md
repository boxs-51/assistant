# UAR-01B3 cross-path lock and transport acceptance (2026-12-07)
Base checkpoint 24bc61da; frozen baseline ba1c0f27 194/194 PASS, 43 files. Production f0877d2c, test commit a35e4065. Development only; B3 PARTIAL; B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## Cross-path Owner lock upgrade
- Task fence -> User SHARE -> Member UPDATE -> owned Task/Session/User UPDATE versus Chat User SHARE -> Member UPDATE reproduced a real PostgreSQL deadlock with pg_blocking_pids observation.
- RED 59534a033dcfe6082d05395898400cf3: 1 failed (DeadlockDetectedError), 6 passed, 14.53s, exit 1; receipt SHA256 463873fd946632b6ecbf5b5c895b0b55ec787de595adb38e6715ce3491ac0191.
- Commit 846cd93e: existing ChatGrantEpochAuthority locks User FOR UPDATE initially instead of FOR SHARE, then Member FOR UPDATE; avoids lock upgrade. GREEN a662b280463b6c818cf29c363e58dcd2: 7 passed, 13.67s, exit 0; SHA256 2b16b48231fa169d64532f13c840eda8268f3ad85c00eff774e29bcb65563264. Both runs used isolated PG 18.7, preflight 0, stopped/readback, port free, owned ephemeral data removed. No schema change. Tradeoff: same-user grant operations serialize earlier; multiuser throughput not certified.
- Specific lock-upgrade proof, not all cross-path orders. Chat R12 recovery locks grant before Agent execution; renewable Task projection locks Task/execution before grant. Whether both authorities can legitimately overlap on the same execution still requires a targeted eligibility/lock oracle. No speculative fix.

## Waiting, committed failure, SSE replay
- RED 5d2be09c4e89a63e305ed2af74200cd5: 4 failed / 4 passed (ASGI HTTP/SSE waiting and failed after revoke); exit 1, 11.51s. GREEN e86dd419a91c93d9f5414ce973f403b9: 12 passed, 3.59s, exit 0. First run 56ea579db5e06955ba7da62fb8593507: 35 passed, 2 failed due old test-only stub signature; updated stub to assert exact pending execution witness, not relax correlation.
- RED 4723a20dda6fe1e647c08b9d1262c267: 3 failed / 3 passed, 5.38s, exit 1; loopback TCP, real SQL receipt preflight, synthetic grant revoked at ASGI response-start before first body for completed/waiting/failed replay.
- Commit 6614ba4f: revalidate claimed waiting and committed failure before HTTP/SSE delivery, canonical failure detail from SQL, preserve waiting metadata after authority check. Shared read helper; replay generator reproof before first body, fail closed on changed snapshot. GREEN 532dd20ec37adec39672e7690cf058de: 43 passed, 14.90s, exit 0.

## Duplicate pending canonical pointer
- RED 3b76f41bca332c1839d907c50202f7eb: 4 failed / 4 passed, 5.21s, exit 1. HTTP/SSE ASGI/TCP leaked canonical leader Session/Turn after grant revoke.
- Commit f0877d2c: reuse status service to verify canonical pointer and current grant for unclaimed pending; reject changed claim/expired result. GREEN 8282bc3f3e3ffd3ec7ffe40094163cc6: 51 passed, 22.14s, exit 0. No provider/tool dispatch or production activation.

## Combined PostgreSQL -> TCP replay
- Commit a35e4065 (test-only) extends existing isolated PG grant fixture with seven explicit Chat tables (FK closure checked); shared replay oracle uses existing Gateway TCP helpers. Real role_permission revoke triggers grant epoch 2 -> 3 before first body; three revoked and three current controls, no replay dispatch. Synthetic owner/agent, real SQL and real loopback network, fixture rollout flags only.
- 5852c855c015fb94d1ea507097a8788e: 13 passed (7 grant/lock + 6 PG/TCP replay), 34.98s, exit 0, no skips. PG 18.7, preflight 0; stopped/readback, port free, temp password file absent, data removed. Receipt SHA256 9086aad115dc09a24bc04f6df357ad72ea41e1db2beed669318622da9dd2cbf6.
- Post-fixture transport rerun 05332e8bf88719d9db4c83286a2f3289: 51 passed (38 delivery + 13 related), 18.63s, exit 0. One existing pytest import-rewrite warning; not a behavioral failure.
- Scope limits: combined PG/TCP proves replay before first body only; real PG live queue delivery not independently tested, no atomic check+network-send guarantee; HTTP replay response serialization gap and revocation after first SSE frame remain unproven. No R12 cross-path eligibility or renewable admission revoke/regrant ABA proof. No B4 activation.

## Regression policy
Frozen 194/194 at ba1c0f27 preserved; historical 189/189 at 1fda1e6f, 191/191 at 6d88ea44, supplemental R9-C 6/6, post-commit 9/9 at 8a3f88b8, PG SQL 4/4, PG grant 6/6 and transport 8/8 + 13 remain separately scoped. Source changed only for confirmed behavioral RED; do not relabel historical evidence as current-source PASS. New SQLite rerun to be recorded separately in regression matrix. No live DB, migration, provider, push/merge/deploy.

## Current-source SQLite
Job 70260811c6586477a19e645467c31321 exited 0, complete, 158047 ms. Post-commit revocation 3/3 (33.92s), post-inference grant 2/2 (25.66s), live grant 8/8 (92.62s). 13/194 PASS, 181 NOT_RUN on f0877d2c. See superseding-source matrix. All jobs exited, no live test cluster. Historical frozen 194/194 retained.
