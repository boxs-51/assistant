# UAR-01B3 — Live Task runner grant revalidation
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: f0cb7d74.
## Contract
Revalidate current Owner/Session at JWT/ROOT and catalog-bound handoff, loop entry, pre/post ACK and before inference. Reuse personal Agent definition and Session membership, preserving admission-disable versus revoke semantics. Reuse AuthorizationService and existing PostgreSQL-only ChatGrantEpochAuthority for catalog permission/scope requirements; unsupported scope-backed authority fails closed. Exact compensation may clean an already-owned activation without current execution grant.
## Evidence
- Behavioral RED 28d76d21b24dbef907d54a0caebff53a: 4 FAIL, 58.93s.
- GREEN 3ebb74fb676a944453cd6567369d45d1: 4 PASS, 116.86s, exit 0 (Owner/Session revoke before claim, after claim, before inference).
- Catalog controls a9f7c40400531cf8d11d0115fd697815: 4 PASS, 119.31s, exit 0 (revoked Agent, removed member, admission disabled, unsupported scope).
- Root runtime 020ebfbb2e03922f2d2c578e5f2f6815: 5 PASS, 181.56s, exit 0.
- Resume pre-ACK 1a332bb8a3c9a72d381f51e23e53ad78: 4 PASS, 160.11s, exit 0.
- Descendant real loops 7a5802432f946e9db9e704ce1cae648b: 3 PASS, 131.22s, exit 0.
## Remaining
This is boundary revalidation, not atomic provider dispatch or live grant epoch proof. Catalog-free SQL-only descendant API-key mode remains synthetic compatibility, not server authorization. PostgreSQL lock ordering/epoch verification, post-inference publication, compensation-only claim separation and remaining B3 regression are open. No Main/Gateway activation, migration, provider calls, push, merge or deploy.
