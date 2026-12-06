# UAR-01B3 — Direct preparation authority hardening
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: f0ca92ff.
## Contract
Public legacy prepare/recover entrypoints reject renewable receipts and projection fences. Owned runtime internally uses the shared preparation/recovery implementations. Readback verifies marked provenance, owner/generation and consumed runner claim before context mutation; forged legacy receipt cannot fall back on a marked row. Legacy fail path also rejects marked rows before freezing context. No tool dispatch activation.
## Evidence
- Behavioral RED 995fab9d9d0954f665074e99185ab711: 3 FAIL, 110.41s: direct preparation and recovery accepted; forged legacy receipt changed local resume revision before SQL rejection.
- Additional after-claim control 5ae966ef192fc58d341c81aeaf226b74: 1 PASS, 45.05s, exit 0.
- Final isolated direct tests 19892e3900baee690e09cbf3ffe76f05: 4 PASS, 176.28s, exit 0.
- R7-F4/R7-G architecture regression eda02f293f3f1f221d094bc86935d21d: 13 PASS, 2.23s, exit 0.
- B2/Supervisor regression 19eef89cb033c554fbbb9f8f45eec94f: 25 PASS, 138.32s, exit 0.
- Combined direct/resume/R7 run 0f1b4155cfeae4c8a6a43a757e919a11: 6 PASS markers before 300s Host timeout, exit 1; no complete suite claim. No observed failure markers.
## Remaining
Full current-source SQL pre-ACK regression, immutable seed snapshot and runtime-local proof across all internal methods, PostgreSQL, real transport ACK/provider/UBQ integration and B4/B5. Private method split is an application boundary, not a Python security sandbox. No Main/Gateway wiring, push, merge, deploy, live migration or ENFORCED activation.
