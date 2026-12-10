# B5 marked renewable Task recovery — final scoped acceptance (2026-12-10)

**Frozen source:** 1b269a29efd9d680c80758a7812a1a9081fd7e41.
**Branch/worktree:** integration/personal-20261210 / E:/assistant-sync-20261210.
**Original main tree:** E:/assistant, dirty WIP preserved; status SHA-256 matched saved baseline.

## Committed slices from 41d970f6

1. c98bbb2d — R12-E atomic expired marked Task takeover: transaction-local proof, exact owner/generation/expiry, normalized REF_BACKED checkpoint/R6 snapshots, budget release and rollback.
2. 4652c7b7 — R12-F1 source reproof; R12-F2 new renewable runner marker/seed after atomic SERVER_RECOVERY claim and renewable RESUME_EXECUTION quota receipt.
3. a85be804 — R12-F3 full scoped lease readback before Tool result reuse/physical dispatch; guarded projection/promotion, receipt hash integrity, localhost TCP E2E, legacy R12 compatibility.
4. 1b269a29 — first server-side Agent worker PID genuinely killed by OS, later R12-E/F1/F2 takeover, second worker PID resumes committed F3 without repeating Tool.

## Frozen-source acceptance matrix

Seven bounded serial batches (1–3 tests each), fresh verdicts at the same frozen source. Each JUnit path is relative to .test-runtime/.

| Batch | JUnit XML | PASS | Fail/Error/Skip |
| --- | --- | ---: | --- |
| 01 | b5-final-acceptance-01.xml | 3 | 0/0/0 |
| 02 | b5-final-acceptance-02.xml | 3 | 0/0/0 |
| 03 | b5-final-acceptance-03.xml | 3 | 0/0/0 |
| 04 | b5-final-acceptance-04.xml | 3 | 0/0/0 |
| 05 | b5-final-acceptance-05.xml | 1 | 0/0/0 |
| 06 | b5-final-acceptance-06.xml | 2 | 0/0/0 |
| 07 | b5-final-acceptance-07.xml | 3 | 0/0/0 |
| **Total** | | **18** | **0/0/0** |

13 B5 integration tests plus E2E TCP + OS-killed two-PID worker tests and 3 legacy R12-E/F1/F2 regressions. No double Tool execution or Task TOOL_CALL charge.

## Limits and release gates

- **NOT production acceptance.** B4 HOLD, ENFORCED OFF, RELEASE HOLD. No merge, push, deploy, external Tool enablement or Main Host replacement.
- Two-PID test kills a genuine server-side Agent worker OS process, not Uvicorn Gateway. It tests committed F3 recovery after OS death; it does **not** verify kill during an in-flight WebSocket Tool frame. The physical localhost TCP E2E is an independent case.
- SQL lease expiry in two-PID test is set deterministically after worker A is killed, rather than waiting through wall-clock TTL.
- B5 PostgreSQL parity and complete B3/B4 baseline on this source remain NOT_RUN.
- Bound grant-epoch recoveries deliberately HOLD with RECOVERY_GRANT_REPROOF_REQUIRED until exact current SQL grant epoch is re-proven; revoke/regrant ABA requires additional proof.
- R7-G cooperative pre-ACK RECOVERY checkpoints lack R12-E expiration receipt; preserve fail-closed, do not route them through R7 CONNECTION resume.

## Next engineering gate

RED-first PostgreSQL parity, current grant-epoch reproof, then kill the real Uvicorn Gateway process during an active Tool frame and reconcile across separate worker processes. Revalidate duplicate recovery, R6 terminal receipt, Task quota, rollback, committed transcript and actual grant authority, then rerun full B3/B4 before proposing release.
