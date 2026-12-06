# UAR-01B3 — Awaited preparation context fencing
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 1794be6d.
## Contract
Recheck local seed and ResumePlan fingerprint across durable execution read and preparation checkpoint await, before ACK and first loop. Detach checkpoint JSON from mutable context before handing values to SQL writer. Do not bless a new seed after an unchecked awaited mutation. Legacy path unchanged.
## Evidence
- Initial test 37525b91a8b065d558ddef232fbd656a: 2 FAIL reaching mocked loop then invalid mock result. Corrected mock to valid result, no production edit.
- Behavioral RED cbc8c8914f4ea1faeefc256450265c28: 2 FAIL, 34.72s; no authority rejection for read/checkpoint drift.
- GREEN 5f55bc26ad797b358e785903cd1b1629: 2 PASS, 55.50s, exit 0.
- Detached metadata alias control bb83ef54da8b0147de0a140e454e3c58: 1 PASS, 36.25s, exit 0.
- Resume pre-ACK regression 3eabe17569060a6d8af6a7f606df3122: 4 PASS, 95.59s, exit 0.
## Remaining
Scope covers preparation and no ACK/loop on detected drift; arbitrary mutation after loop entry, recovery-side awaited writes, live grant and full regression remain separate. No new tool dispatch, provider calls, migration, activation, push/merge/deploy.
