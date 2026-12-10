# B5-E marked renewable Task expired-lease takeover — 2026-12-10

Parent: 41d970f66aa3745b4a21aafbd8badcfdbae8e952.
Branch/worktree: integration/personal-20261210 / E:/assistant-sync-20261210.

## RED-first authority repair

- RED reproduced FRESH_LEASE_FENCE_REQUIRED in R12-E when a marked renewable Resume Task reached expired-lease takeover after a client Tool/R6 continuation.
- R12-E now asks AgentRepository to arm a *transaction-local* proof, after locking Task -> Budget -> Branch -> Execution, before any budget release or checkpoint write. It validates the persisted renewable marker and its consumed ResumeClaim, lineage/reservations, owner, generation, incarnation, expiry, and an actually expired wall-clock lease.
- Only this transaction may stage a normalized R11-D REF_BACKED recovery checkpoint and pending R6 snapshots. The existing raw-writer fence remains enforced everywhere else.
- Final R12-E CAS matches the exact observed lease again, verifies staged R12 receipt, revokes old runner seed/claim/live marker and records the original source lease in _uar_recovery_source as provenance. It clears the owner, bumps generation, releases budget, saves RELEASE_EXECUTION receipt and commits atomically.
- Unmarked R12-E continues using its existing authority and behavior.

## RED/GREEN, open dependencies

- SQLite isolated RED -> GREEN: marked takeover with receipt, replay once, rollback on final CAS loss, ABA generation mismatch; R12-F1 can reconstruct a read-only plan after fixture includes canonical AgentSession and inference request identity.
- The next B5-F2 slice MUST issue a new renewable execution runner authority, never silently downgrade the recovered marked Task to legacy R12 lease. F3 must prove the same source and new lease before any continuation dispatch.
- Separate-PID server crash, concurrent recoverer, grant revoke/regrant, PostgreSQL parity and full F3 dispatch remain NOT VERIFIED in this slice.

B4 HOLD / ENFORCED OFF / RELEASE HOLD. No merge/push/deploy. Original E:/assistant working tree preserved.
