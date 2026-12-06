# UAR-01B3 — Root preclaim publication denial
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: dd02678f.
## Contract
Runtime-capable ROOT admission with a prepared principal cannot publish transcript/response or COMPLETED/result before durable runner claim. Preserve principal-free SQL-only root contracts and fenced cleanup without result. ROOT marker deliberately omits activation_kind; use canonical ROOT default.
## Evidence
- Behavioral RED dfe744aa8099e28db2e04f4a4e422c97: 2 FAIL, 22.46s.
- Initial GREEN 292a162662cc42053acab1de04ef79ef: 2 FAIL, 37.79s; incorrect marker default. Corrected using RenewableTaskLease.marker contract.
- Corrected GREEN cd41e4faa1b6ed5726e7d0a457fbb77f: 2 PASS, 38.97s, exit 0.
- Final release/replay regression 93ddec94c7f4c6d85e79ee0d92b268a9: 4 PASS, 34.05s, exit 0.
- Current-source collection: 183 tests, 40 files, exit 0 (7.35s).
## Remaining
Unclaimed descendant/resume admission needs explicit durable SQL-only versus runtime publication classification; no guessing from auth type or SQLite alone. Full B3 regression, post-commit revocation/transport, PostgreSQL and B5 remain open. No activation, provider, live migration, push/merge/deploy.
