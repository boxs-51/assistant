# UAR-01B3 — Compensation-only runner claim separation
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 46384cc9.
## Contract
A single-use compensation claim carries server-owned purpose COMPENSATION. Existing exact normal runner claim shape remains unchanged. Live grant and inference accounting require normal claim; cleanup accepts exact compensation claim only for recovery. All renewable runner revalidation, including synthetic descendant mode, checks claim and principal before the optional current grant check. Release removes claim in the existing atomic lifecycle transaction.
## Evidence
- Behavioral RED e7767a168bab9b93b0fca5a3106ffc38: 2 FAIL, 33.54s; compensation claim accepted by grant and inference accounting.
- GREEN 8bb1bfb4ab1b7ada26a385f71af91313: 2 PASS, 64.77s, exit 0; no inference reservation, unchanged budget, terminal cleanup succeeds.
- Resume pre-start recovery control ca158e59edf30312ccce8c1dbc986455: 1 PASS, 40.66s, exit 0; WAITING/RECOVERY and exact capacity release after synthetic supervisor start failure.
- Pre-start regression 27e8ef87bfd38089ecd55df52643e9c7: 5 PASS, 120.43s, exit 0.
- Inference accounting regression b01a4760f4b7304eb1fc24da064b1fb2: 3 PASS, 58.11s, exit 0.
- Additional regression on b69a3893: owned runtime controls 5d55f8dc4bf9bedfd73d46a514242f07: 6 PASS, 145.43s, exit 0; immutable seed da70d3908db604e827c0a97e1a3d61a7: 5 PASS, 132.27s, exit 0.
## Remaining
This separates normal claim from compensation authority at the tested boundaries; it is not universal raw projection write isolation. Post-inference grant/publication checks, explicit SQL-only fixture authority, PostgreSQL and complete B3 regression remain open. No activation, B4 tool dispatch, live DB migration, provider, push, merge or deploy.
