# PS-CLIENT P0-02 Sidebar Owner history gate — 2026-11-21

Branch feature/mod01-s2-server-default-red-first @ dc123e92. Architecture: existing ClientRuntime, UIBridge and Sidebar only. ENFORCED OFF; no merge/deploy or production data.

RED: first boot in Owner-only mode returns AUTH_REQUIRED, yet UIBridge.get_sessions continued GET /v1/sessions and get_session likewise. Two new tests in cl/tests/test_ps_client_owner_auth_start.py: 1 FAIL/1 PASS before fix. Mock history leak is not evidence of server SQL disclosure.

GREEN: Only cl/src/ui/bridge.py patched; _owner_sign_in_required checks existing allow_guest/state. get_sessions returns [] and get_session raises PermissionError before network call when Owner is not authenticated. After login Owner history still works; legacy Guest unchanged.

Proof: 50/50 targeted PASS; 112/112 Client/Server Auth regression PASS (1 Starlette deprecation warning). git diff --check PASS, AST PASS, staged empty, HEAD unchanged.
Hash before bridge 0237db2fa6089e3919332da451788c159d04620cfd025accef896028952f93c3; after a51d7acd41f23d4b18e1490f99dd48379a14839d784d332abc6e5326f8f5d009. Test SHA256 64f9b6d136bd04864a07fa3c412e290f7bfb2d046ff632c9a442744dcf978321.

Existing TCP QA script refused reuse of fixed prior output files by design; inspected only, NOT_RUN. WebView, fresh combined real Client-ASGI Auth and external Provider remain HOLD. P0-02 PARTIAL. No new service or schema; dirty diff preserved.
