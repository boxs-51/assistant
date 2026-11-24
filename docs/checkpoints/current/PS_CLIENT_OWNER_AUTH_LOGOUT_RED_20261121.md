# PS-CLIENT Owner-only auth/logout RED (2026-11-21)
Branch feature/mod01-s2-server-default-red-first, HEAD dc123e92.
Goal: usable personal server; ENFORCED OFF, no source edits, merge or deploy.

Fresh QA:
- 48 PASS, 1 warning: Client Auth/UI/PS-F02 plus Server PS-STAB02 guards.
- 1 PASS characterization: ignored .test-runtime/ps_client_auth_20261121/test_owner_only_client.py. Synthetic 403 Guest denial; Owner login still succeeds; logout clears credentials, then raises HTTP 403.
- 1 FAIL behavioral RED: ignored test_owner_only_logout_red.py. Expected logout without guest; actual ClientRuntime.logout -> start -> _restore_or_create_identity -> create_guest -> HTTP 403.
- UI bridge probe: exit 0, identity changed callback skipped on logout error.

Trace: personal_server.py forbids guest; gatewayPanel.get_app_snapshot invokes ClientRuntime.start which defaults to guest without token. UIBridge.logout resets conversation identity only on success; stale UI history is possible. cl/src/main.py fixes Gateway URL at localhost:8000; server port may differ. GatewayPanel offers guest-after-logout text and register/reset even though personal backend denies these.

Next minimal scoped patch (approval required): opt-in owner_only ClientRuntime, no Guest creation or Guest-after-logout, clean AUTH_REQUIRED + JS identity reset, legacy Guest behavior preserved; tested loopback URL configuration; personal UI hide unsupported account actions. RED-first tests, then isolated WebView/TCP acceptance. Preserve dirty cl/src/main.py and cl/src/ui/bridge.py. P0-02 Desktop PARTIAL; P0-03 dynamic Agent restart BROKEN, P0-01 F01 RED unchanged. No real Owner data or live Provider touched.
