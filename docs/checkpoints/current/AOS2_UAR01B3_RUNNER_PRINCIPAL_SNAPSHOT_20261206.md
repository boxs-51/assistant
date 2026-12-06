# UAR-01B3 — Runner AgentDefinition/Identity snapshot
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 9540952a.
## Contract
Canonical SHA-256 of full AgentDefinition and authenticated Identity model (sorted scopes) is bound into the active generation seed receipt. Root runtime supplies the admitted snapshot, descendant bootstrap carries a frozen fingerprint checked against context and activation identity, and prepared resume supplies its snapshot to claim consumption. SQL-only admission may omit snapshot but cannot consume runner claim. This binds trusted internal inputs, not an independent grant issuance/revocation authority. Raw rollback fixture passes exact principal fingerprint; direct root/resume fixtures now supply their actual prepared snapshot.
## Evidence
- Behavioral RED 02b8a3dcaaa1ce11e0ccf2883d011d50: 3 FAIL, 75.20s (same-name mutated definition accepted).
- GREEN 36b3958f16a5645a7e6922881ca0c12e: 3 PASS, 62.12s, exit 0 (definition, roles and scopes drift; valid claim).
- Root/Resume controls 2beec750b0938672b274572ff11a2c64: 2 PASS, 24.16s, exit 0.
- Resume pre-ACK regression 1f3b3dbd37a5025161c5a828379a0420: 4 PASS, 53.41s, exit 0.
- Root runtime regression 29e990d20abd296bbd9016ce506d699a: 5 PASS, 86.60s, exit 0.
## Remaining
Local ownership/private-call protection and post-claim context drift remain open; RED 1951e459f359f6cb5d8158794e932629: 4 FAIL, 77.16s. Current snapshot is not a live grant/revocation proof. Full regression and PostgreSQL pending; no Main/Gateway activation, B4 dispatch, provider call or migration.
