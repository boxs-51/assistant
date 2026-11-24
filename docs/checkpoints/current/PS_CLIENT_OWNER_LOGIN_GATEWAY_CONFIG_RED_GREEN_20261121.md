# PS-CLIENT P0-02 Owner login / configurable Gateway — 2026-11-21 v1

Repo E:\assistant, feature/mod01-s2-server-default-red-first @ dc123e92. Authority: Owner explicitly approved minimal RED-first Client login and Gateway configuration repair within existing architecture. ENFORCED OFF; no merge, deploy, push, migration or real Owner access.

Architecture reconciled: docs/PROJECT_DOCUMENTATION_INDEX.md, docs/checkpoints/current/PROJECT_PERSONAL_SERVER_FIRST_20261119.md, prior PERSONAL_SERVER_DOC_SOURCE_CLIENT_LOGOUT_FIX_20261121.md and current ClientRuntime, AuthSessionStore, GatewayLLMClient, UIBridge, DynamicRegistry, ConfigLoader, gatewayPanel.js. No new login service, config engine, registry, storage layer or dependency.

RED cases: ClientRuntime did not accept allow_guest=False (five new tests failed); desktop entrypoint had fixed localhost:8000 and no gateway URL resolver (16 tests RED after fixing independent WebView fake fixture); UIBridge snapshot lacked owner_only/auth_required marker (one RED); Owner-only JS panel showed Disconnected and offered unsupported Guest/registration (one Node behavioral RED); AuthSessionStore did not bind saved Owner token to Gateway address (one RED). All source defects had test evidence before fixes.

Minimal source scope:
- cl/src/core/client_runtime.py: optional allow_guest=False with AUTH_REQUIRED state, no Guest POST before Owner login or after logout, preserves legacy allow_guest=True, retains existing Auth login/refresh and WS capability generation; late reconnect without Owner identity blocked.
- cl/src/core/auth_session.py: persist optional gateway_url; Owner-only restore uses token only for matching exact gateway URL. Legacy/unbound token file is preserved but requires fresh Owner login, preventing token forwarding across ports.
- cl/src/main.py (dirty): preserve existing PersonalChatBridge diff; source-local URL validator + existing registry.settings gateway_url; env ASSISTANT_PERSONAL_GATEWAY_URL may override. Only http://127.0.0.1:PORT or http://localhost:PORT; rejects remote host, credentials, path, query, fragment, invalid port and whitespace. Inject allow_guest=False.
- cl/config/setting.json: gateway_url default http://127.0.0.1:8000, all prior keys preserved.
- cl/src/ui/bridge.py (dirty): emit owner_only/auth_required in existing Gateway snapshot without changing Auth API.
- cl/src/ui/web/js/components/gatewayPanel.js: show Sign in required, hide unsupported register/reset in Owner profile, use Sign out without guest; legacy UI unchanged.

New tests: cl/tests/test_ps_client_owner_auth_start.py, test_ps_client_gateway_config.py, test_ps_client_owner_gateway_ui.py. Prior Owner logout tests untouched.

## Verification and evidence
RED-first: 5 initial auth tests failed (missing allow_guest opt-in); 16 config tests failed after fixture correction (missing URL resolver and Client wiring); 1 bridge snapshot test RED (missing owner_only marker); 1 Node UI behavior RED (showed Disconnected instead of Sign in required); 1 token-binding RED (missing gateway_url). A first WebView synthetic fixture had missing Window type; corrected before interpreting config RED.

GREEN: targeted Owner Auth+Gateway+UI+legacy suite 38 PASS. Broader Client/Session/WS/Chat and Server PS-STAB-02 Auth regression: 164 PASS, 1 nonblocking Starlette/AnyIO deprecation warning, exit 0 (61.35s). After adding one signed-in Owner UI regression test, four focused suites 33 PASS, exit 0 (2.53s). Node --check UI, Python AST, JSON parse and scoped git diff --check all exit 0. No current source changes after these runs.

SHA256 final:
- setting.json a137aa324c0209ff7ec79d30350ff8bc8ee0a46d3437862192abe7f9b53ef869
- auth_session.py afbbf1de79adf933a446c2e2724aa5fcd958d03114665e99305896ef50c146c1
- client_runtime.py 16ed0dc93dce9d349896d24e78a8d0ce9fd2626fcb71a666fedc935ccec3444e
- main.py dfe12bbb99c1a94e6291ca08b368295bdaa6b803274d1b71d8196c5ba6b8d9c4
- ui/bridge.py 0237db2fa6089e3919332da451788c159d04620cfd025accef896028952f93c3
- gatewayPanel.js b5204f93d6abd2d0897322d6aad49521d8bb164c1bdad69fa34f859e3032c85e

Protection: prior dirty main.py PS-F02 PersonalChatBridge and UI/bridge untouched except narrowly pinned changes; se/src/main.py and all Server dirty source untouched. No files staged, HEAD dc123e92. No Main Host change or real Owner secrets.

Operator configuration: edit the existing cl/config/setting.json gateway_url, e.g. http://127.0.0.1:8765 for a personal server on port 8765; or set ASSISTANT_PERSONAL_GATEWAY_URL to an allowed loopback HTTP URL. Align with actual Gateway port. Existing unbound local session requires one new Owner sign-in; credentials are never silently sent to a different configured port.

Limits: real Owner Auth Server unit/integration regressions PASS separately; new Client login tests use synthetic/mock network and real Node ES-module synthetic DOM. A new combined ASGI Client test was attempted but tooling blocked its fixture authoring; incomplete test file removed. Do NOT claim a new real Client-to-ASGI integration run, actual WebView click or Provider credential acceptance. Existing P0-02 prior real TCP Client DIRECT Mock Chat stands as earlier separate evidence. New combined physical WebView/Owner/Provider/stream acceptance remains HOLD. Overall personal-server PARTIAL, not release-ready.
