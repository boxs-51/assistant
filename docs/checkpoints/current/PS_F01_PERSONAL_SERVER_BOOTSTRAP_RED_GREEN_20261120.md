# PS-F01 — Personal Server Bootstrap RED-first (2026-11-20)

Artifact: PS-F01-PERSONAL-SERVER-RED-GREEN v1.0
Project: E:\assistant; branch feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3
Authority: Implement PS-F01 bootstrap, routing, auth, readiness and safe normal shutdown; preserve original dirty files and ENFORCED OFF. No release/merge/deploy.
Goal: One Owner personal server before multi-user or advanced recovery.
Verdict: PASS_WITH_LIMITATIONS for PS-F01; whole personal server remains PARTIAL/HOLD.

## Baseline and production changes

Baseline receipt: .test-runtime/ps_f01_20261120/baseline.json
Baseline SHA256: 71081950dc56e2a4e820225180a8aca13af8547e5b39e7e7c429507413e08101
Exactly 108 original Git status entries pinned with SHA256. All protected pre-existing files preserved byte-for-byte; specifically dirty se/src/main.py, se/src/infrastructure/config/schemas.py, other Client, Agent, migration and output-recovery work. Zero staged, unchanged HEAD.

Added:
- config/routing_rules.yaml, SHA256 827700fd8ff35260d9fb7b25f31de6a4a14c51f94eb8bddf32d4355b4bda6f30
- se/src/personal_server.py, SHA256 2fbeb1fc14fb9436e317670e4d07052eba86b37c52b603ba504b32bb06b41082
- se/tests/architecture/test_ps_f01_personal_bootstrap.py, SHA256 aee38090861c2114a447ed172ef84a5ed7fece76aaf26baf0cd78d67daca83b7
- se/tests/transport/test_ps_f01_readiness.py, SHA256 8fe35b816d60a370a48bc9e2d75b80967b006f1103602b861a45ef10e4823041
Changed formerly clean:
- se/src/transport/gateway/api/v1/health_router.py, SHA256 882768a593304662ae666f30621a61dbbc258ad973399d56a7f8b520b9714bce
- se/tests/e2e/test_v1_offline.py, SHA256 3303aeb1bfd7431a77a594a66b3799ddb8e9a5e6007cf5e4c91389d4446037aa
The offline test file only adds a SQL-ready UoW stub required by the stronger readiness contract; all prior assertions retained.

## Implemented contract

Opt-in launcher: venv\Scripts\python.exe -B -m se.src.personal_server

Uses existing ConfigLoader, production FastAPI create_app, existing secret entropy validator, Provider runtime and canonical UoW; no new Auth/DB services. Owner supplies distinct secret values through GATEWAY_AUTH__JWT_SECRET_KEY and GATEWAY_AUTH__SESSION_SECRET_KEY using environment variables. Never store keys in repo.

Personal profile forces 127.0.0.1, explicit localhost origins, auth.enable true, guest false, reload false, one worker; fails closed on missing default configuration, weak/identical auth secrets, missing or invalid routing YAML, disabled provider priority or Agent ENFORCED/durable/post-audit mode. create_personal_app also validates caller-supplied config. Paths for SQLite, object-local assets and Chroma are pinned relative to repo root, not shell cwd; absolute Owner paths remain unchanged.

The existing default YAML points to config/routing_rules.yaml; newly created file defines an empty explicit rules list, retaining existing ProviderSettings priority/fallback algorithm. Separate ConfigSchema bare default path divergence remains untouched due protected dirty schema source. Legacy main entrypoint behavior remains unchanged.

GET /health remains independent liveness. GET /ready now requires initialized Provider runtime/chat handler, a real canonical SQL UoW read against sessions and messages tables and optional cache ping. Any failure yields 503 with sanitized, constant public detail; no raw DSN, SQL, cache URL or secret echo. This tests core table presence, not migration revision or Provider Internet connectivity.

## RED then GREEN proof

Initial test-only RED before production patch: 12 failed, 2 passed. Routing YAML absent; personal entrypoint absent; DB was not checked; missing chat handler was ignored; Redis exception was echoed. Receipt red_baseline.txt, SHA256 d50316d5e260ce3c15c2ba25baaf4ceea73c66e96ce60b44d63b5f77fb15f8d5.

Additional isolated RED after real QA discovery:
- red_schema_only.txt, SHA256 91a3c657eabb04448b1e1f877d7ae85c1593617fde72cb97606a22088acb9c09: connected DB with missing sessions still returned 200.
- red_messages_schema.txt, SHA256 2a73cf7796a1ccbaec1e2e3be7e56f60dbf571d32f81cda7b5d54e7ba75ea8ad: missing messages table still returned 200.
- red_storage_path.txt, SHA256 7497bacf21612c0505881cedc8152036f023baff5cff72df0ecc9c4ea75d9427: relative SQLite path drifts with cwd.
- red_factory_bypass.txt, SHA256 c14190b9223a96eab71f9ae4172f3dc990812472d6d4bf70b1dafdad88a09687: direct factory accepted public bind/guest profile.

Final targeted tests: 21/21 PASS, exit 0, command venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short se/tests/architecture/test_ps_f01_personal_bootstrap.py se/tests/transport/test_ps_f01_readiness.py. Receipt psf01_final_v2.txt, SHA256 d2f8068c2c56edb72f9b111388c3fdcc6a6a7bc8a017831e9c5b8a780ff11111.

Scoped baseline/compatibility: 82/82 PASS, exit 0, 1 nonblocking AnyIO/Starlette deprecation. Receipt scoped_final_v2.txt, SHA256 fe4a6c1f286a5e57e006f2335a4ec54851b5bf53197b5b15d939b40d691c76a4. Offline health/admin test 1 PASS, receipt offline_ready_final.txt SHA256 0223dd64cdd50d19031fadb621011ffc71280a8e2f42d9f77e513c6d372a7409.

UNRESOLVED control: se/tests/e2e/test_v1_offline.py::test_v1_provider_apis_are_offline still FAIL with Gateway mock response 504 at 5 seconds. Receipt offline_provider_control.txt SHA256 a32d82ff52779d85bcc6932f3914ca853ab72f194e5c42caf9967b04f01171c0. There was no original baseline run of this precise selector before PS-F01, so prior existence and root cause are NOT_VERIFIED. No blanket all-tests-green claim.

## Actual isolated lifecycle

QA-only script .test-runtime/ps_f01_20261120/lifecycle_smoke.py uses real production create_app and SQLAlchemy SQLite with all ORM models, TestClient real lifespan and synthetic auth secrets, no Main DB.
Final v4 EXIT 0, receipt lifecycle_smoke_v4_run.txt SHA256 366e0d011ef80559126aab4fef6d05e36ff31bee0b4e557a9e59a263b8427c13.
- GET /health: 200
- GET /ready: 200
- POST /v1/auth/guest: 403
- GET /v1/sessions without auth: 401
- GET /metrics: 200
- Normal lifespan exit and SQLite PRAGMA integrity_check: ok; schema tables present.
Evidence personal_lifecycle_v4_evidence.json SHA256 1365d60ea7516dc18a57b564b5f3b1fa2a56f0efcc7931820b4ff62bcb05c6b0.
Previous QA errors were harness import path, wrong model registration order and no-clobber receipt collision; corrected in ignored QA harness only and preserved in intermediate receipts.

## Remaining gates

Not run: real Owner registration/login/relogin on a personal server; the profile disables anonymous guest without provisioning a first account.
Not run: cleanup if main.py startup fails mid-bootstrap, because resources are created before its final try/finally and this dirty production source is protected.
Not run: independent Windows OS process launch/restart with new opt-in profile. TestClient validates lifespan, not external TCP service or real Owner deployment.
Readiness is a core schema probe, not a complete Alembic migration checksum, full Agent/Tool readiness, or a remote Provider health check.
The legacy fixture-only Provider timeout remains OPEN. No independent review was performed.
Keep P0-02 advanced SSE recovery, HMAC-v2, ENFORCED, PostgreSQL multiworker and multi-user work on HOLD.
Next: review Owner onboarding and startup-failure cleanup constraints; then PS-F02 minimum chat safety and PS-F03 Agent task completeness.

Outcome: RED_GREEN_CONFIRMED for PS-F01 scoped source + safe normal shutdown; release and whole personal-server goal remain HOLD.
