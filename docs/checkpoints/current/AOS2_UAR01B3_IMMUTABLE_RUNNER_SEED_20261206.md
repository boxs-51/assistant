# UAR-01B3 — Generation-bound runner seed receipt
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 5e1be1c4.
## Contract
Server-owned SHA-256 seed receipt is created in root INSERT, descendant activation CAS and renewable ResumeClaim CAS. It binds the durable request, transcript, context projection, scope, budget, checkpoint/bindings, generation and revision. Reprove before consuming runner claim. Projection writers cannot replace the receipt; release removes it atomically, preventing inheritance or reuse in the next generation. No new schema. Existing in-flight marked rows without receipt fail closed at claim; no read-time minting.
## Evidence
- Behavioral RED 87916271cc9c8d878cce4b3f527350e1: 3 FAIL, 39.96s (rewritten retry/aggregate seed accepted and reserved receipt injection accepted).
- GREEN 2a456fc74680a2852c209623fbf1f6ad: 3 PASS, 75.35s, exit 0.
- Root metadata and resume rotation/release ab0a64eebe31e3b924cdcc1d84305b27: 2 PASS, 83.45s, exit 0.
- Single-use runner regression 921f5ce31c00ac91299c2fd31e5412e8: 4 PASS, 116.98s, exit 0.
## Remaining
Receipt is immutable within active generation, not an append-only historical ledger. Definition/identity grant snapshot, local preparation ownership and post-claim context mutation remain separate; direct DB privileged writes are outside the application trust boundary. No live migration, Main/Gateway activation, B4 dispatch or provider egress.
