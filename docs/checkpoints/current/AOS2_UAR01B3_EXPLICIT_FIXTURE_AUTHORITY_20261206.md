# UAR-01B3 — Explicit SQLite fixture runner authority
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | B4 HOLD | RELEASE HOLD | ENFORCED OFF
Base: e623d2b9.
## Contract
Default DurableAgentStore requires current grant for renewable execution. The explicit constructor-only allow_sqlite_fixture_runner=True opt-in permits the existing synthetic descendant API-key contract only with SQLite, no catalog, and non-ROOT activation. Claim/principal/fence checks remain mandatory. Existing graph fixture opts in; no application/Main configuration enables it.
## Evidence
- Behavioral RED 64746535bd4f4cf1e32d5c34a67da510: 1 FAIL, 34.29s; default store accepted descendant API-key execution.
- GREEN 1c3525aeddb7a3beeb479530ba0d6194: 1 PASS, 14.62s, exit 0.
- Explicit fixture controls fa61dda5656e5ab8e84dbf88858e9022: 2 PASS, 67.26s, exit 0; no claim/catalog bypass or revoked root Owner bypass.
- Descendant loops cc2db7e65399544e16fc6c73d401bcd4: 3 PASS, 81.91s, exit 0.
## Remaining
Constructor opt-in is trusted development configuration, not a security sandbox. No PostgreSQL verification; raw writer parity and external publication remain separate gates. Full B3 regression pending. B4 HOLD, ENFORCED OFF. No live migration, provider, Main/Gateway activation, push, merge or deploy.
