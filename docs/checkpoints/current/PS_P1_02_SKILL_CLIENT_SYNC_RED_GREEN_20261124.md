# P1-02 Skill Client synchronization / personal authority remaining
Date 2026-11-24 Asia/Ho_Chi_Minh. HEAD dc123e92e7c3c925448ff4fad0eac225ded855a3.
Owner approved sequential P1 implementation. Status CLIENT_SYNC_GREEN / PERSONAL_SQLITE_PUBLICATION_HOLD / ENFORCED_OFF / RELEASE_HOLD.
Prerequisite P1-01 completed scoped; checkpoint PS_P1_01_CLIENT_ASSET_IDENTITY_RED_GREEN_20261124.md.
Canonical docs/security/SEC408_STAGE_A_SKILL_PUBLICATION.md and docs/agent_platform/systems/AOS2_SYS_07_SKILLS_PUBLICATION.md: PostgreSQL authority is separate, immutable origin/namespace, digest replay, visibility, revision CAS, permanent tombstones. No caller-origin Catalog fallback, automatic SYSTEM promotion or revoked ID reuse.
Trace: UI activate -> registry.load_skill -> Gateway POST /v1/capabilities/skills -> runtime.publish_caller_context_skill -> required authority; no configured PostgreSQL => 503. Previous failed local load remained true. UI treated every remote Skill as server-managed and local unload did not revoke remote publication.
New cl/tests/test_ps_p1_skill_consistency_red.py baseline 2 FAIL / 2 PASS exit 1. Reuse authenticated request scope and serialize Skill actions; rollback newly loaded local Skill on unconfirmed publication; preserve preexisting local load. No POST replay; ambiguous outcome prompts refresh. Deactivation consults authenticated visible Skill list, refuses server-managed revoke, requires explicit bool true to invoke existing DELETE /v1/capabilities/skills/{id}; only unload local after server confirmation. UI distinguishes caller publication, prompts explicit permanent revoke confirmation. No change to tombstones, repository, server schema or grants.
Evidence: first combined 41 PASS. Final ten Client suites 90 PASS in 24.65s exit 0 (P1-01 13 tests, P1-02 10 tests, CAS-F6, SSE, Owner auth/logout, UI and lazy loading). No physical WebView, live PG or real credentials, no actual revoke executed. SQLite publication not implemented.

## Remaining P1-02 design
One durable authority per personal profile, never fallback when configured PG fails. Reuse canonical publication model/repository semantics where portable; evaluate explicit SQLite schema mapping and additive canonical Alembic revision, serialize writes for personal single-process scope, verify active Owner, origin/digest, collision with trusted namespace/Owner Agent/Client Tool, owner-only read, tombstone and restart. Canonical security review of SQLite transaction and startup reservations needed; Stage-A PG path stays unchanged. No resurrection. Reversible selection preference must be separate from permanent publication revocation.
RED acceptance: personal SQLite signed synthetic Owner publish -> DIRECT mock provider sees exact authorized instruction; foreign identity sees no marker; system/Agent/Tool collision denied; restart preserves publication; revoked row excluded, same ID cannot republish; conflicting writes fail closed; backup includes publication SQL. No permission expansion or actual migration.
P1-03 Agent lifecycle, P1-04 Memory runtime, P1-05 Provider pending. No claim all P1 GREEN.

## Current hashes (shared files include P1-02 changes)
- cl/src/ui/bridge.py: e70b6934d8c42e2c9736943d23dda6dfc66d7a11f7c00dd8473766f9b4033d69
- cl/src/core/gateway_client.py: 94a75c5753b21c13772ed8030daa4efbd854d367e57cc05b413f40a115418a6d
- cl/src/ui/web/js/components/gatewayPanel.js: a45d1f61c9fbc10dff68d35d5c127c866dd05afa00760d9aee2ab11a5d2e3cfb
- cl/tests/test_ps_p1_skill_consistency_red.py: a118742b44a7a9e2263724d1786ccfe41fcf1a29a01b6c9aaccc5d504352ce47
- se/src/main.py: d53ef27e4dae6acfbefdb742a0308c1ab2bd4d428eb12678dc7e4cec963f5b0d
- se/src/infrastructure/storage/repositories/capability_publications.py: 542706908637803f450eede3f1fa712b74dd8582a6ffd41a9f69face28359419
- se/src/runtimes/capability/runtime.py: 2aabff23a82a71992f859a32f637daafdab6955c3afefdc7d96bb59d298ee45a
