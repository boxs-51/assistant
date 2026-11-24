# P0 source/doc reconciliation + minimal ClientRuntime fix — 2026-11-21 v1

Repo E:\assistant; feature/mod01-s2-server-default-red-first @ dc123e92. Goal: ONE Owner personal-server-first. ENFORCED OFF; no merge/deploy/migration, no Main Host changes.

Authority/architecture: docs/PROJECT_DOCUMENTATION_INDEX.md says current request > current source > released subsystem contracts; AOS-2 is PROPOSED, not implementation authority. docs/checkpoints/current/PROJECT_PERSONAL_SERVER_FIRST_20261119.md defines P0-01..05. APR contract is documentation-only (Agent identity; no AgentRuntime replacement). Reused ClientRuntime, GatewayLLMClient, UIBridge and existing registry; no new service, registry, SQL store, package or multi-user work.

Current P0 matrix (read docs then source paths):
- P0-01 PARTIAL: personal_server.py + personal_preflight.py health/Owner/SQLite checks WORKING_SCOPED; main.py F-01 pre-Kernel Eventing shutdown 3 RED (old untouched), real server release HOLD.
- P0-02 WORKING_SCOPED Mock DIRECT Chat TCP with SQL/Owner; Desktop PARTIAL. ClientRuntime guest-after-logout BROKEN before slice, FIXED_SCOPED now. First launch still attempts forbidden Guest and shows 403 until Owner sign-in; main.py fixed localhost:8000 and desktop WebView unverified; external Provider unverified.
- P0-03 PARTIAL: coordinator SQL Task readback stable; HTTP caller AgentDefinition process-local lost across restart, while trusted manifest Agent reload works; no new publication scheme authorized.
- P0-04 PARTIAL: real TCP WebSocket test Tool HITL allow/deny and SQL ToolResult PASS, physical desktop approval unverified.
- P0-05 PARTIAL: SQLite backup/restore/Owner auth PASS, external assets/Chroma/config/secrets and crash-in-flight HOLD.
- P1 MOD-02..07: respect existing owner and module contracts; not automatically open new architectures.

RED-first defect: cl/src/core/client_runtime.py logout -> start -> _restore_or_create_identity -> gateway.create_guest returns HTTP 403 because personal_server.py sets allow_guest=False. Bridge.logout then returns success=false and skips identity-change event; late WS disconnect/reconnect may retry guest without Owner identity.
New cl/tests/test_ps_client_owner_logout.py: initial 1 behavioral FAIL, 2 PASS; then two additional disconnect/reconnect tests RED (2 FAIL). Final seven new tests GREEN; regression 57 PASS + 1 dependency deprecation warning, and independent broader 97 PASS, exit 0.
Minimal existing-source change ONLY cl/src/core/client_runtime.py: detect actual Guest POST 403 with requests.HTTPError.response, let Owner signout succeed with cleared tokens/session and DISCONNECTED state, allow UIBridge's existing identity-change notification, do not swallow non-guest 403/503, suppress stale reconnect if no identity+access_token. Default legacy Guest logout remains unchanged. New test file only; existing dirty main.py and UI bridge untouched. No guest auth bypass, no auth-scoped Tool action.

Risks/limits: initial no-token start still raises Guest 403 until Owner logs in; UI still offers Register/Reset and 'continue as guest' message incompatible with personal-only profile; main.py Gateway URL fixed to localhost:8000. No physical WebView, live Provider or actual Owner DB test in this slice. Next bounded work requires explicit scope for protected dirty entrypoint/UI, or continue P0-03 manifest acceptance with existing architecture. No new system.

Tests run against repo venv; no staging/commit/push/merge/deploy; ENFORCED OFF.
