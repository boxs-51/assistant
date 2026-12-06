# UAR-01B3 - Transport egress and PostgreSQL grant parity
Base 05f9a12d; production source ba1c0f27; test commit 1d0a91f6.
DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF

## PT-01..03
Canonical ChatTurnStatusService.find reused at Gateway egress, with exact Session/Turn/Execution/Epoch under existing grant authority. Success HTTP response from canonical SQL; SSE queued frame/terminal revalidated outside producer callback, stale queue witnesses dropped. No activation or schema change.
- RED dc22bc500339db976a430d8b769dd804: 2 failed, 2 passed, exit 1, 1.83s on old router in process. Revoked HTTP/SSE emitted synthetic result.
- GREEN 2826699916df170fb906b42be3c762b3: 17 passed, exit 0, 4.16s. Four ASGI controls + thirteen existing terminal/correlation and epoch contracts.
- Initial test write rejected by argument length; no collection. Initial dependency override copied fixture values; fixed with zero-argument closure, reran RED and GREEN. Old source-only correlation tests now inject scoped status stub asserting expected execution witness.
- Real SQLite and ASGI, synthetic grant authority; no physical TCP proof. Check then network-send is not atomic. Cached replay and pending/error delivery not covered by this scoped slice.

## PG-01..03
- Job e5c9fad9fdbdd1dcd348b87e17d312c3: 6 passed in 17.20s, exit 0, no skips. Owner/Session post-commit denial and legitimate control; both grant/revoke orders serialized by real 32d role_permissions trigger; pg_blocking_pids proves waits; User lock precedes Member lock (NOWAIT probe).
- PostgreSQL 18.7, isolated loopback 55432, existing PG01 fixture plus seven explicit auth tables and existing migration trigger statements. Test-only root fixture checkfirst. No behavioral RED, no PG production fix.
- Preflight 0, shutdown/status/port free/password file absent verified; owned ephemeral data removed. Receipt SHA256 bb1f836b6252697791f9073fd1fce400b8fb543563b76b98646540f1b2a398e8. Previous PG 4/4 preserved separately.
- Scope excludes full Task/Chat cross-path lock ordering, scope-backed grants (explicit fail closed), revoke/regrant ABA across renewable admission, real TCP and activated Gateway Task integration.
- Frozen SQLite 191/191 at 6d88ea44 and 9/194 at 8a3f88b8 retained. Production now ba1c0f27; rerun 194 SQLite integration cases excluding two PostgreSQL-only files. ASGI 17/17 and PG 6/6 separate. No activation, provider, live migration, push/merge/deploy.

## Loopback TCP and final rerun receipt
- Test commit 589c0dc2 reuses existing R7-J loopback Gateway helpers; no Main activation. TCP standalone GREEN 0521aa2e534bbacf272798294c976834: 4 passed, 4 deselected, 51.32s, exit 0. Old-router replay RED 6d62cb58ca67106b680330f32f50174d: 2 failed (revoked HTTP/SSE leaked synthetic content), 2 passed, 18.53s, exit 1. Concurrent attempts 06179876d139a9917b6cd4f65a821c9c and 543d5c4dd60715d51114b062161c586c timed out without pytest results; excluded. Real loopback TCP, actual Gateway route, isolated SQLite and synthetic epoch authority; not production PostgreSQL-to-wire combined proof or atomic network send.
- Frozen production ba1c0f27: 30/194 SQLite integration PASS, 164 NOT_RUN. Six batches of five exited 0; two aggregate jobs canceled after receipt collection due throughput. No behavioral failure in completed batches. See regression matrix exact 30 node selectors. PG 6/6 and historical PG 4/4 separate, transport 8/8 + 13 regression separate. B3 remains PARTIAL; B4 HOLD; ENFORCED OFF. No pending jobs.
