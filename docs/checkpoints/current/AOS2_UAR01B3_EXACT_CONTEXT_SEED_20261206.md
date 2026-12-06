# UAR-01B3 — Exact durable context seed at runner handoff
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: 2b62e428.
## Contract
Before consuming a single-use runner claim, verify request, metadata, durable limits, remaining budget and monotonic deadline, request/trace/workflow/causation/connection identity, seed transcript/fingerprint and execution counters under the existing Task projection lock. ROOT has no branch/resume seed. FORK reproves base/overlay fingerprints from its immutable receipt and branch context. RETRY/AGGREGATE compare the prepared transcript and normalized durable runtime values. Resume compares plan transcript, binding, iteration and reuses the existing SQL counter reconstruction helper. No new schema or store.
## Evidence
- Behavioral RED 79220fd5f92ed401fa6400111440ec49: 4 FAIL (input drift accepted), 129.08s.
- GREEN 7815e229ebf92ec1c49489bdd7175e67: 4 PASS, 68.39s, exit 0.
- Deadline behavioral RED 31828ae0dc54ffd43a8fb25d046b592e: 1 FAIL (forged monotonic deadline accepted).
- Deadline GREEN d2f5b9aac8951ca41319e0844df53074: 1 PASS, 37.28s, exit 0.
- Expanded SQL regression 2e13c35ffcbd579338cb8654f0a915f8: 17 PASS markers, Host timeout 600s, exit 1; no complete suite claim. Includes initial seed and root runtime controls.
- Final isolated seed suite 609e8521a3f050e53e812ada828dec0e: 6 PASS, 147.73s, exit 0, complete (FORK/RETRY/AGGREGATE/ROOT/Resume and deadline controls).

## Limitations / remaining
Caller-to-durable seed comparison is scoped to handoff. RETRY/AGGREGATE/ROOT current SQL projection state is not a new immutable generation-bound seed receipt. Further reproof against raw pre-claim projection writes, same-name AgentDefinition and complete identity/grant snapshot, and mutable context between claim and first loop step remain open. No new provider or transport activation. Full B3 regression and PostgreSQL remain pending.
