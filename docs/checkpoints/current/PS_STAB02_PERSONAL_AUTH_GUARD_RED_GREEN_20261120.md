# PS-STAB-02 — Personal-only Auth safety / RED→GREEN — 2026-11-20

Artifact: PS-STAB-02-AUTH-GUARD-v1.0
Repository: E:\assistant
Branch: feature/mod01-s2-server-default-red-first
HEAD: dc123e92e7c3c925448ff4fad0eac225ded855a3 (unchanged)
Owner request: "tiep tuc"; continuation of personal-server-first stabilization. Focus: first Owner/Auth/OTP safety without multi-user expansion.
Verdict: Scoped behavior PASS_WITH_LIMITATIONS; personal-server release HOLD.
Authority: Keep pre-existing dirty files, ENFORCED OFF; no stage/commit/push/merge/Main Host replacement or production database enrollment.

## Frozen scope and preservation

Baseline recorded before writing test/code:
.test-runtime/ps_stab02_20261120/baseline.json
SHA256: cd995d7bd51bf21195c5af70ec910621ad94b5a712a5fa3b68e8335fe3f0e1ef.
There were 133 pre-existing Git porcelain paths. All those paths, statuses, and byte hashes of existing files reverified unchanged after this slice. Pinned source including se/src/personal_server.py, se/src/main.py, se/src/infrastructure/config/schemas.py, se/src/personal_owner.py and se/src/personal_storage.py remains byte-identical. No staged files; same HEAD.

Changed previously clean production:
1. se/src/transport/gateway/api/v1/auth_router.py — SHA256 db117a5a244bd4f4ee01cbffc4acc0a63b91a5a61e39ceb823e6cb221a0f489e
2. se/src/transport/gateway/authentication/services/registration_service.py — SHA256 3a9cc15b30107cb01b60aac89e6644d25e92c8416cb8968140703a9eea3e6b60
New tracked-scope test:
3. se/tests/transport/test_ps_stab02_auth_guard.py — SHA256 295196dd4727da7ae56f62232f0a7f0a74125a0406707cf99c89fac6debce6f7
No other code changes. The optional personal server launcher was NOT edited because it was already dirty. Git diff --check on the two source edits returned exit 0.

## Source trace and minimal patch

Registration: HTTP /v1/auth/register/initiate -> Authentication.initiate_registration -> RegistrationService.initiate_registration -> OTPStorageService. Existing code stored OTP and then called logger.info with code=otp and email. Reproducible plaintext challenge leak. Fixed only that log statement to "Registration challenge stored" with no challenge, email, hash or token fields; OTP storage/verification behavior is left unchanged.

Personal application uses prepare_personal_config from existing PS-F01 which consistently sets loopback host 127.0.0.1, debug off, allowed Origins [localhost:port,127.0.0.1:port], auth.enable true, auth.allow_guest false and LEGACY Agent/ENFORCED OFF. Since modifying that original dirty launcher is out of scope, added a narrow exact-profile matcher _is_personal_single_owner_profile in the previously clean auth_router.py. No broad "auth.enable" or "host loopback" rule. A matching profile is refused for the following self-service actions BEFORE calling the registration/reset/OAuth facade:
- POST /v1/auth/register/initiate
- POST /v1/auth/register/verify
- POST /v1/auth/password-reset/initiate
- POST /v1/auth/password-reset/confirm
- GET /v1/auth/oauth/login/{provider}
- GET /v1/auth/oauth/callback/{provider}

HTTP 403 public detail is constant, sanitized and does not contain OTP/email. Existing POST /v1/auth/oauth/{provider} was already 410 disabled and is not changed. Guest remains disabled by original PS-F01 checks; Owner CLI remains canonical first-Owner provisioning path. POST /v1/auth/login, refresh, logout, GET /me remain available.

Known contract caveat: Exact config signature matches can also classify a non-personal Gateway configured identically, because config has no dedicated personal_mode flag. This is an intentional narrow safety workaround while existing personal_server.py/config schema remain protected dirty. A future clean explicit personal_mode marker and route policy can replace it after Owner review. No change to unrestricted legacy OTP registration paths except the removed plaintext log field; those paths have no independently verified private OTP delivery and remain HOLD for real users.

## RED-first proof

Initial test suite on real source BEFORE patch:
.test-runtime/ps_stab02_20261120/stab02_red.txt
SHA256 b9e379ec200a2ef055082299a1d4dc77eab9503e6aad26f7716d3031645c1a9a
3 FAIL with genuine OTP leak in captured structlog metadata, missing exact profile matcher and missing personal route rejection policy.

After patch:
.test-runtime/ps_stab02_20261120/stab02_green_final.txt
SHA256 8cd9ec12314d8dc09edd2b8877707663d7b046a11fd437bcf57d756a725b1ebb
10 PASS, 1 nonblocking AnyIO/Starlette deprecation warning, exit 0. Tests include captured logger no plaintext OTP/email, profile matcher negative controls (public bind, guest enabled, wildcard origins), 403 policy, SIX authentic FastAPI routes with VALID request bodies and no SQLite writes: users=0 and pending_registrations=0 after each request, plus unchanged Owner login/refresh/logout endpoint presence.

## Real ASGI SQL E2E

Ignored QA scripts and outputs, all with NEW synthetic isolated SQLite:
.test-runtime/ps_stab02_20261120/auth_guard_e2e.py
.test-runtime/ps_stab02_20261120/auth_guard_e2e_v2.py
.test-runtime/ps_stab02_20261120/auth_guard_refresh_logout_e2e.txt
Log SHA256 8eaabee0c43c5ab74567c9cba7e1a2a1c2fc00b389f224682054dc75f44fd650.
JSON receipt auth_guard_e2e_v2_receipt.json
SHA256 5579c884543f152cbe6be4a99795422f975e7faf9497bea3b1ddde4d4ba28e10.

Actual create_personal_app + real FastAPI TestClient lifespan, canonical SQLAlchemy+SQLite, first Owner created with prior manual-Owner API, genuine login JWT/refresh/logout service and synthetic local Mock Provider. Before backup and after fresh-path restore with new FastAPI application:
- /health and /ready HTTP 200
- /v1/auth/guest HTTP 403
- All SIX self-service registration/reset/OAuth endpoints HTTP 403
- bad-password login HTTP 401
- correct Owner login HTTP 200, /v1/auth/me HTTP 200
- refresh token HTTP 200, logout HTTP 204
- online backup + manifest/restore maintains Owner credential and SQLite integrity; login successful on restored DB.
Provider real Internet and Windows physical desktop NOT tested. No real Owner account created, no live database touched; test-only synthetic credentials not present in summary receipt. No auth dependency bypass.

## Regression

Auth + personal launch + OTP service:
39/39 PASS; 2 nonblocking dependency deprecations; receipt stab02_scoped_auth_regression.txt SHA256 acadca11d3c8927df743c45544187bfb03566933e46c7312d3d7dd1b72322b29.
Server PS-F01/PS-F03/PS-F05 and Owner:
66/66 PASS + 2 existing Windows physical-symlink SKIP; receipt stab02_server_personal_regression.txt SHA256 ba294aa3894a15c55f42616502278ee9b80e001a6a336ecad302b18bcede48df.
Client PS-F02 + UI Bridge:
36/36 PASS, receipt stab02_client_regression.txt SHA256 443459d54523b6f7340303afeefb5c4083ffe42217487241ce22e9c9330ba614.
The dedicated PS-STAB-02 final suite re-ran after adding SQL no-mutation guards. Larger regression suites were run before the no-mutation test assertion only; production source unchanged since they ran.

## Remaining personal-server readiness blockers

HOLD PS-STAB-03: first-run real SQLite schema provisioning, supervised startup-failure teardown and bounded Windows OS-process restart, especially the existing dirty se/src/main.py lifespan.
HOLD PS-STAB-04: real Provider chat and Agent functional round-trip, previously observed Mock Provider 504 timeout diagnosed separately; no claims for real credentials.
HOLD PS-STAB-05: external object-local assets/Chroma/config/secrets backup and restore, physical Client/WebView Owner/HITL acceptance.
HOLD advanced SSE loss, cross-process idempotency and in-flight crash recovery; NOT needed to certify PS-STAB-02 basic Auth result.
HOLD nonpersonal OTP registration because there is no verified user-private challenge-delivery system. Removing OTP logging deliberately does not create a new delivery path; do not reintroduce log-based OTP. Owner-only CLI continues to work without that path.
HOLD full release/merge/production activation and ENFORCED. No independent review.

Decision: PS-STAB-02 Auth security scope RED_GREEN_CONFIRMED and PASS_WITH_LIMITATIONS. Proceed PS-STAB-03 next, maintaining the baseline and focused evidence gates.
