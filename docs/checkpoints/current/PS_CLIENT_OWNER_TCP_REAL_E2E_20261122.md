# PS-CLIENT P0-02 Owner-only real TCP E2E (2026-11-22)

Branch: feature/mod01-s2-server-default-red-first; HEAD dc123e92.
Authority: personal-server-first, existing ClientRuntime / GatewayLLMClient / GatewayRealtimeClient / Server Personal Auth / Mock Provider / SQL. ENFORCED OFF, no merge/deploy, no Main Host changes.

## Test boundary
QA-only root: .test-runtime/ps_client_tcp_owner_20261122
Fresh copy of prior synthetic seeded SQLite and existing QA Uvicorn worker, not production data. Worker root resolved to its own QA directory; no production edit or external Provider. Host job ID 2b4196752006eba19032292a03e43145, loopback 127.0.0.1:63646. Owner account synthetic and existing in copied QA DB.

## Actual TCP result
ClientRuntime(allow_guest=False) -> AUTH_REQUIRED without initial token; real HTTP /v1/auth/login returned an authenticated synthetic Owner; real /v1/auth/session established Owner identity; real WebSocket /v1/events/ws completed connection.register and capability.register ACK; ClientRuntime READY; DIRECT nonstream mock Chat returned answer+canonical session; SSE stream produced content; authenticated GET Session readback showed >=4 messages; logout cleared ClientRuntime Owner/Authorization/local AuthSessionStore and returned AUTH_REQUIRED, without Guest bootstrap; unauthenticated GET /v1/sessions returned HTTP 401.
Client test process exit 0; machine-verifiable receipt .test-runtime/ps_client_tcp_owner_20261122/owner_tcp_receipt.json, SHA256 f8b4997b44f0f567b8734c9e46839530654377826c4713fd40d1c3ec984c6327. Receipt contains no bearer token, passwords, private JWT keys or witness.

## Independent SQLite audit
Before: 1 synthetic user, 1 Session, 4 Messages. After: 1 user, 2 Sessions, 8 Messages, 4 distinct turn IDs, exactly 4 messages per Session; PRAGMA integrity_check=ok and foreign_key_check=0. Direct and streamed turns preserved.

## Cleanup boundary (not graceful)
QA runner attempted authenticated-only /_ps03/shutdown AFTER Owner logout, but passed QA witness without Authorization; server responded HTTP 401. Separate manual credentialed shutdown tool request was blocked; no alternate credentialed action attempted. Host-managed terminal_job_cancel applied ONLY to this own QA job: state=canceled, exit_code=1. Independent TCP probe confirmed port 63646 CLOSED; SQL integrity retained, QA private jwt/witness file removed; temporary Client Owner session cleared. Do NOT claim graceful process stop; product Client logout succeeded, QA harness shutdown ordering requires correction before future repeated runs.

## Regression and limitations
Fresh focused regression 41 PASS, exit 0: cl/tests/test_ps_client_owner_auth_start.py, test_ps_client_owner_logout.py, test_ps_client_gateway_config.py, test_ps_client_owner_gateway_ui.py and test_client_auth_session.py. No production code modified in this slice; stage empty, HEAD unchanged; no feature flags or migrations activated.

Verdict: P0-02 real ClientRuntime + Personal Gateway + Mock Provider + Owner Auth + WS + SSE + SQL history/logout = WORKING_SCOPED, E2E PASS. Whole Desktop Client and release remain PARTIAL/HOLD until physical WebView/actual human Owner local use, live external Provider, and separately verified graceful cleanup. Existing P0-01 Eventing F-01 RED and P0-03 dynamic Agent restart remain open and untouched.
