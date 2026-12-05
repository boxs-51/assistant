# AOS-2 UAR-01B3 — Lineage-aware renewable activation
2026-12-06 (+07) | DEVELOPMENT | B3 PARTIAL | RELEASE HOLD | ENFORCED OFF
Base: 2240f2ba7795598bd1aba5e345f3182aa75f8f3e
Authority: [development authority](PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md); [ResumeClaim checkpoint](AOS2_UAR01B3_RENEWABLE_RESUME_CLAIM_20261205.md).

## Scope
- Reuse R8-F/R9-C/R9-F immutable admission/bootstrap checks and their existing RUNNING@1 -> RUNNING@2 CAS. Internal opt-in owner/duration only; no runtime/gateway route changes. Mint generation 1 in the CAS transaction, never acquire capacity a second time.
- Extend RenewableTaskLease for descendant activation kind, execution and source lineage, parent branch, admission fingerprint. Preserve root marker shape and root generation semantics. Recheck Task/Branch/budget incarnation, reservations, per-kind receipt and lineage during renewal/finish. Task writer lock precedes budget/branch/execution; old default path is preserved.
- Atomic terminal release decrements active executions and, only when the durable parent edge proves delegation, active parallel agents. Exact release receipt replay must not decrement twice. Caller delegated flag must match durable lease.
- Descendant WAITING/resume explicitly denied (root-only continuation contract). Task runtime raw projection writes remain held; no new route or Main activation enabled.

## Evidence
- Incoming dirty file: se/tests/integration/test_uar01b3_lineage_activation.py (pre-existing untracked). RED job 4eb20e768b7d2ed7603a858686603f46: 3 FAIL, 75.01s, exit 1, missing lease_owner_instance_id at all three store activation methods. Feature-contract RED.
- Initial GREEN job af92c8141853bd8c850a141ea5798e49: 3 PASS, 47.99s, exit 0, output complete. Real SQLite isolated fixture; concurrent winner, marker lineage, no capacity change on activation, renewal, wrong delegated flag, raw CAS denial and exact release replay.
- After first GREEN added actual delegated Fork fixture using existing admission helper, loser domain-error assertion, foreign owner denial and post-release inactive check. Expanded regression job eb5ef8190df03b39ce022cd1b13a787f: 29 collected; timed_out at 300.108s, exit 1, output_complete true. 16 explicit PASS markers: 4 lineage (including delegated Fork), 8 root finish, 4 root ResumeClaim. First root admission test was in progress; 5 admission and 8 architecture selectors in that job have no final result. No FAIL marker before timeout; not a suite PASS.
- Separate contract regression command venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider se/tests/architecture/test_r8_c_fork_contracts.py se/tests/architecture/test_r9_a_retry_contracts.py se/tests/architecture/test_r7_f_resume_claim_contracts.py --tb=short: 10 PASS in 1.79s, exit 0. Separate control-plane selection test_r8_f_control_plane.py, test_r8_f_branch_control_plane.py, test_r9_g_control_plane.py timed out at 30s, no result. Counts are scoped, not release certification.
- Final source verification: AST and git diff --check. Expanded run evidence is partial; finish remaining admission and control-plane regressions in the next slice.

## Next RED-first slice (source provenance transfer)
1. Create a renewable root, release terminal or WAITING through existing SQL authority, and exercise real Retry/Fork/Aggregate planners. Verify immutable source marker remains attached to its own execution.
2. For Retry/Aggregate, keep full source context fingerprint and admission revalidation; derive a new server-owned seed from validated durable source, excluding only prior lease authority. Fork explicit seed should remain independent. No generic input-normalizer bypass.
3. Negative tests: forged caller context marker, mismatched source lineage/receipt/incarnation, replay and cross-execution owner. New execution has no owner until its own activation CAS, then new lease binds new id.
4. Keep descendant WAITING/resume and runtime projection/handoff closed until tested independently; use exact existing admission/finish helpers and isolated SQL fixtures.

## Remaining gates
- Source provenance transfer: retry_planning._runtime_proof binds whole context_state; TaskBudgetService.consume_retry_plan copies snapshot.runtime_context_state and aggregate_branches copies target context_state. _normalize_execution_store_values rejects copied _uar_fresh_lease. Existing new tests start from legacy sources. Keep old source marker/receipt and source fingerprint intact; RED-first safe seed derivation for marked source (including retry/fork/aggregate) before runtime enablement. No arbitrary marker stripping from request payload.
- Descendant WAITING/ResumeClaim and Task projection/raw writer parity; owned heartbeat/prepare/dispatch/ACK/finish handoff; B4/B5 stale recovery and cancel; physical Provider/transport and PostgreSQL parity, expanded fixture/legacy regression and independent review remain open.
- No push, merge, deploy, live migration, external Provider/tool or ENFORCED change. Not release evidence.
