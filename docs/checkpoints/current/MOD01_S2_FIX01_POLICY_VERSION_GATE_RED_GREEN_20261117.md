# MOD-01 S2-FIX-01 — ENFORCED policy version gate RED → GREEN

**Date/timezone:** 2026-11-17 / Asia/Ho_Chi_Minh
**Branch:** feature/mod01-s2-server-default-red-first
**Starting HEAD:** a1fc7eba78cd9019805ba3977bee353a879066d9
**Status:** SCOPED_GREEN / ENFORCED_OFF / LIVE_ASGI_AND_RELEASE_HOLD
**Authority:** Owner instructed S2-FIX-01 implementation only. No main/deploy/push/merge, no enabling ENFORCED, no SQL writes or new Agent policy version.

## Root cause / caller trace

- ConfigLoader.load_config merges default/YAML, dotenv and environment, then calls ConfigSchema.model_validate before returning runtime config.
- ConfigSchema.agent.selection_policy uses AgentSelectionPolicySettings.validate_selection_policy.
- Previous validator applied canonical/alias restriction only if version == mod01-s2-v1, but allowed every other nonblank ENFORCED version to proceed with any canonical Agent and signed SHA, opening an operator-configurable version bypass. This was reproduced in MOD01_S2_INDEPENDENT_AUTH_GATEWAY_AUDIT_20261117.md.
- Main bootstrap verifies product Agent source in ENFORCED mode, but correct specialist SHA can satisfy provenance without enforcing an approved policy version. The version gate belongs at config validation, not by duplicating checks in Gateway or Workflow.

## RED

New focused file: se/tests/architecture/test_mod01_s2_fix01_enforced_version_gate.py.
Initial source unchanged. Ran:
venv/Scripts/python.exe -B -m pytest -q se/tests/architecture/test_mod01_s2_fix01_enforced_version_gate.py
Result: 7 FAILED / 2 PASSED in 7.76 s, exit 1 (expected RED).
Failing negative cases: unsupported v2/no aliases, v2/alias, specialist unknown-version, suffixed v1, uppercase v1, nested ConfigSchema and ConfigLoader rejection-before-return.
Positive cases: approved canonical v1 with immutable alias map; default LEGACY preserved.

## Minimal code change

- se/src/infrastructure/config/schemas.py::AgentSelectionPolicySettings.validate_selection_policy now refuses mode ENFORCED unless exact version is mod01-s2-v1, with clear structural config error. Existing v1 canonical agent-coordinator, aliases {}, 2 pinned SHA requirements remain unchanged.
- No standalone parser, new Agent ownership layer, runtime toggle or permission relaxation.
- Historical v2-alias test in se/tests/architecture/test_mod01_s2_server_agent_policy.py now expects failure until future version has an approved separate contract.
- Existing loader collision test still verifies internal loader defense using a LEGACY-mode synthetic policy (not production ENFORCED selection). An arbitrary LEGACY version is not a route authorization and LEGACY remains default; deliberate to preserve legacy configuration compatibility.

## GREEN / scoped regressions

- Focused S2-FIX-01 + existing S2 policy + previously frozen IA-01 oracle: **56 PASSED / 0 FAILED** in 8.81 s.
- Broader 8-file suite of S2, R2.1 Gateway, SSE, S1 Agent routing, builtin support, Session Phase 2 and S2-FIX-01: **114 PASSED / 0 FAILED / 0 SKIP**, in 3.70 s; one Starlette HTTP 422 deprecation warning.
- Frozen independent four-oracle suite, intentionally run to show remaining failures: **2 PASSED + 2 FAILED** in 2.13 s. IA-01 unsupported version now GREEN. IA-02 early Session persistence and IA-03 silent foreign owner denial intentionally remain RED and are NOT FIXED here. The fourth proof of current persistence-before-admission remains PASS.
- Git diff --check exit 0; only scoped source and test changes; two unrelated dirty R14 docs protected.

## Risk and limitations

- Unknown ENFORCED policy version now refuses bootstrap config validation instead of silently selecting an unreviewed Agent. This is the intended fail-closed operator behavior. Existing deployments with custom version values would need explicit review, not an alias workaround.
- Current signed files/provenance must still pass loader checks; version gating does not prove current Tool authorization, session admission ordering or revocation atomicity.
- ConfigLoader diagnostics may include config validation inputs; log redaction of broader secrets requires separate review, not part of this slice.
- No real HTTP/SSE/ASGI, PostgreSQL, concurrent owner/restart, UI discovery or Main Host activation test conducted. ENFORCED mode stays OFF (LEGACY default).
- Baseline two dirty documents CHECK_POINT_ACTION.md and docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md were neither staged nor edited.

## Next / exit

S2-FIX-01 source and focused regression: PASS, with live release gates HOLD.
Next: S2-FIX-02A RED-first single-ingress, admitted-before-persist ordering from MOD01_S2_ADMISSION_BEFORE_PERSISTENCE_ADR_20261117.md; S2-FIX-03 terminal foreign-owner failure separately. Existing frozen IA-02/IA-03 failures remain unchanged and should not be treated as regression from this slice.

## Exact committed-source receipt

- Source + two focused test files: commit 92d2d4f3b890213f599ceda506ef9fd431a5345d.
- Re-executed the exact 8-file scoped matrix on this committed source: 114 PASS / 0 FAIL / 0 SKIP in 3.41 s; process exit 0, one existing Starlette HTTP_422 deprecation warning.
- Re-ran pinned independent audit oracle for unknown ENFORCED version only: 1 PASS in 1.76 s; process exit 0.
- Previously frozen full audit oracle suite remains 2 PASS / 2 intentionally RED: message persistence before admission and silent foreign-session denial are for S2-FIX-02 and S2-FIX-03, not changed by this fix.
- No deployment, Main update, push, merge, runtime ENFORCED activation, real network/SQL acceptance or Tool execution; unrelated dirty R14 docs remain outside commit.
