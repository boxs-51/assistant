### 2026-12-24 — Historical PG01 Windows runtime identity decision (approval withdrawn 2026-12-25)

The following account inspection and approval record is historical only. The Owner subsequently withdrew approval for `CodexSandboxOffline` and paused PG01. Do not use `CodexSandboxOffline` or `CodexSandboxOnline` as a PostgreSQL runtime identity unless new explicit approval is given.

Historical inspection of `CodexSandboxOffline`: enabled; SID recorded in the local historical inventory (value intentionally omitted); member of BUILTIN\Users; not found in BUILTIN\Administrators; PasswordRequired=true. No LastLogon or existing profile observed. This established group membership only, not effective runtime token/logon ability. Windows OS identity is distinct from PostgreSQL database role `r14_pg01_runner` in historical receipts.

`PG01Runtime` was separately created as a standard local account. This is an inventory fact only, not authorization to run PostgreSQL, provision binaries, or change ACLs. PG01 remains HOLD pending renewed explicit identity/execution approval and an available isolated OS sandbox.

Existing PG bin directory is writable by BUILTIN\Users and must not be used as trusted runtime binary path. Verify vendor SHA-256 ead0bbc27fb678fa24dcf86b738981323042abd073c744103bf7f3aed23f9a33; stage protected binaries, grant runtime read/execute only; grant Modify only on fresh PG data dir. No account, ACL, cluster or database changed.

HEAD 59b5c3fe; index remains clean; 54 dirty paths preserved. Gates unchanged: AGENT Memory public CLOSED; B4 HOLD; RELEASE HOLD; ENFORCED OFF.
### 2026-12-24 - PG01 least-privilege continuation at HEAD 59b5c3fe

Read-only inventory and offline tests only. No source, PostgreSQL cluster, account, ACL, service, firewall or database changed.

At HEAD 59b5c3fe715cfbed2c21686b0ac2b16d6fe98241:
- asyncpg and retained PostgreSQL 18.7 binaries exist under .test-runtime/r14_pg01/pgsql/bin.
- Preflight uses shutil.which; a process-local PATH prepend is needed to discover those binaries. No machine-wide PATH change was made.
- Preflight remains HOLD because mandatory-backend flag, opt-in and dedicated DSN are absent. No DB contact, DDL or PG race tests.
- No PostgreSQL process/listener or fresh PG01 data directory found.
- Historical account inventory only: CodexSandboxOffline and CodexSandboxOnline were standard local Users, not Administrators; their use is NOT authorized after the Owner withdrawal. PG01Runtime account creation is not runtime approval.
- Retained binary directory inherits BUILTIN\Users Write. It is not an acceptable trusted binary location until a verified copy has a narrow ACL.
- Bridge runs as non-elevated ADMIN, an Administrators member; it cannot satisfy the non-Administrators runtime identity.
- Offline integration: 24 PASS, 6 explicit PG-gated SKIP (7.74s). Preflight architecture: 5 PASS (0.29s).
- Index clean; all pre-existing dirty worktree changes preserved. No commit/push/merge/deploy.

Decision: Administrator elevation is NOT a blanket prerequisite. Validate an existing standard account, stage verified binaries outside BUILTIN\Users write access, grant runtime Modify only on a fresh data directory, and run initdb/postgres as that account. Do not create accounts, alter ACLs or collect credentials in chat. If a specific operation truly needs elevation, isolate and request authority for that operation only. R14 composed restart/HITL/K1-K2 and release gates remain HOLD.
### 2026-12-24 - UAR-01B4 child delegation, reconnect and accounting regression

Fresh isolated serial runs on the preserved main worktree, each with a unique `--basetemp`: `test_uar01b4_child_delegation.py` 29/29 PASS (402.65s); `test_uar01b4_child_reconnect.py` 20/20 PASS (409.40s); `test_uar01b4_tool_accounting_fence.py` 31/31 PASS (465.67s); `test_uar01b4_leased_resume_tcp.py -k test_leased_resume_real_tcp_dispatch_exactly_once_before_ack` 4/4 PASS, 6 deselected (67.74s). Scoped UAR-01B4 evidence: 84/84 PASS, zero failure/error/skip in executed cases. PostgreSQL grant-at-physical-send cases were deselected and remain NOT_RUN pending the dedicated PG01 environment.

These runs verify the current dirty worktree behavior; they do not create a source commit or establish full release acceptance. No production source changed during this pass. Preserve all existing dirty changes. Continue with the remaining UAR/PG parity gate only when the isolated PG01 DSN and explicit opt-in are available; otherwise resume MP-05 by expanding its temporary candidate to include the reviewed Skill guard producer/wiring dependencies before rerunning the 120-case matrix.
### 2026-12-24 - MP-05 temporary-tree RED; B5 client-ready continuation

MP-05 temp candidate: base HEAD `8214987cafb3d463404ad3cf9fffc3385f4137c5`, temp index tree `3301357b8fd907c52b141a11f0b18f7dff49f46c`, detached worktree `E:\DevCache\Temp\mp05-tree-3301357b`. It contains HEAD plus exactly three source blobs (`runtime.py`, `persistence.py`, `recovery_execution.py`); eight scoped tests were copied from the preserved worktree. 120-case run incomplete: SQL 1/1 PASS; Skill authority 3/6 FAIL + 3/6 PASS; Memory revision 6/6 PASS; owned-Skill 15-case group interrupted/canceled after prolonged no-output; remaining 92 NOT_RUN. Thus 10 PASS, 3 behavioral RED, 15 interrupted/unverified, 92 NOT_RUN. No source commit.

RCA for the three Skill REDs: temp tree omitted the dirty MP-05 dependency hunks in `assembly.py` and `adapters/context.py` that create and transfer `context_pre_attempt_guard`; related Skill source revalidation also uses `capabilities.py` and `capability/local_support_loader.py`. The runtime blob consumes the snapshot guard but the isolated tree omitted its producer/wiring. This is an incomplete staged boundary, not proof the full dirty MP-05 implementation is defective. Expand the temporary index with reviewed MP-05-only dependency hunks before a full rerun. The interrupted owned-Skill group remains unverified.

B5 client-ready/orphan R6 continuation on the main worktree, fresh basetemp and serial runs: `test_b5_client_ready_reconciliation.py` 3/3 PASS; `test_b5_orphan_r6_takeover.py` 12/12 PASS; Gateway Client-register auto-reconcile + missing-terminal fail-closed 2/2 PASS; pre-terminal orphan R6 full Gateway PID F1/F2/F3 1/1 PASS on fresh retry (first attempt hit the helper's 16s READY stdout timeout); Gateway crash hold + post-terminal full-chain controls 2/2 PASS. Scoped final evidence 20/20 PASS; the startup-timeout attempt is infrastructure-only. B5 PostgreSQL parity remains NOT_RUN: dedicated empty PG01 DSN/opt-in unavailable.

No test/Gateway worker remains. Main branch `development/personal-20261210`, HEAD `8214987cafb3d463404ad3cf9fffc3385f4137c5`, real Git index empty, 74 pre-existing dirty paths preserved. No source file changed by this pass; no source commit, push, merge, deploy or live migration. Temp index/worktree and artifacts retained. AGENT Memory public gate CLOSED; B4 HOLD; RELEASE HOLD; ENFORCED OFF.
# CHECK_POINT_ACTION — assistant Project Work Ledger
### 2026-12-24 — MP-05 isolated SQL regression and Skill source revalidation

Verified on development/personal-20261210, HEAD 27f776c83566e6ddad0876cbb9811f59f4bb98f3 with the existing MP-05 dirty source diff; no production source was edited in this verification pass.

Isolated test evidence (each pytest invocation used its own fresh --basetemp; all background jobs reached state=exited, exit_code=0, stdout complete, stderr empty):
- test_ps_agent_memory_sql.py: 1/1 PASS.
- test_ps_agent_context_retry.py: assigned Skill authority 6/6 PASS; Memory revision retry/fallback 6/6 PASS; owned loaded Skill source revalidation 15/15 PASS.
- test_skill_context_integration.py: 4/4 PASS.
- test_skill_contract_v2.py: 22/22 PASS.
- test_t9_e_projection_cleanup.py: 20/20 PASS.
- test_r12_f1_recovery_plan.py: 21/21 PASS.
- test_r12_f2_recovery_activation.py: 10/10 PASS.
- test_r12_f3a_recovery_execution.py: 15/15 PASS.
Total scoped isolated evidence: 120/120 PASS.

Skill adversarial cases cover current source, revoked visibility, changed instruction body, changed manifest/version, missing instruction file, retry/fallback and cold-worker historical Skill result revalidation. Memory cases cover stale revision denial, accepted current revision, correction/revoke during provider retry, durable checkpoint readback, and denial of Memory-bearing recovery at F1/F2/F3A boundaries.

The earlier combined MP-05 run (68 PASS, 30 pytest setup ERROR/WinError 32) is not reclassified as a behavioral RED. The isolated matrix above did not reproduce WinError 32; this does not prove the concurrent/stale-handle race is fixed. No pytest process remained after the isolated jobs. No process was killed; no temp directory, ACL or TEMP/TMP configuration was changed.

Commit boundary: no MP-05 source commit was created. runtime.py, persistence.py and recovery_execution.py contain mixed MP-05/UAR/B5 hunks; whole-file staging would incorrectly pull unaccepted workstreams into the MP-05 commit. The Git index is clean and all 74 pre-existing dirty paths are preserved. A selective-hunk commit requires a separately reviewed patch boundary. No source/test assertion was changed by this verification pass.

MP-05 scoped SQL/Skill verification: PASS. Full MP-05/composed acceptance: IN_PROGRESS / NOT YET VERIFIED. AGENT Memory public gate CLOSED; B4 HOLD; RELEASE HOLD; ENFORCED OFF. No push, merge, deploy or live migration.
### 2026-12-24 — dependency graph 82-file worktree, S1/S2 commits, S3/S4 test blocker

Current development branch: development/personal-20261210. Starting point for this audit: 09bd5fa9; after two isolated local commits HEAD is cc2ce668. The initial 82 dirty paths were classified into 15 behavior-root source files, 10 wiring/contract files, 34 regression/test files and 23 documentation/checkpoint files. Shared dependency roots are se/src/runtimes/agent/runtime.py, se/src/runtimes/agent/persistence.py, se/src/infrastructure/storage/repositories/agent.py and se/src/transport/gateway/api/v1/events_router.py; do not split their dependent hunks across commits without a reviewed staged-diff boundary.

Local commits:
- 65121386 — fix(client): fence terminal replay and lifecycle; 4 files, 23/23 focused tests PASS.
- cc2ce668 — fix(policy): scope tool risk prompt to user turn; 3 files, 15/15 focused tests PASS.

MP-05 combined focused run: 68 PASS, 30 setup ERROR. UAR child delegation focused run: 29 setup ERROR. The errors are pytest fixture/temp cleanup WinError 32 on SQLite files, not established behavioral RED. Both invocations left pytest Python processes alive after the terminal command returned; process inspection later confirmed those exact PIDs had exited naturally. No process was killed; no temp artifact, ACL, TEMP/TMP or source cleanup was performed. MP-05 and UAR/B5 remain unaccepted pending serial isolated reproof and handle-lifecycle resolution. PostgreSQL B5 parity and the broader composed regression remain NOT_RUN.

The A5CDF9A1 and 094C3353 checkpoint receipts refer to separate historical candidate SHAs/worktrees and are not current-HEAD proof. Keep the AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD and ENFORCED OFF. No push, merge, deploy or live migration.

Current track: Personal AI Server / PS-COMPLETE-V1 / AOS-2 UAR.
Updated: 2026-12-24 (+07).
Current parent: cc2ce668e4d1856039a1f45f89043973a0ec64f4 (S1/S2 committed; remaining mixed worktree preserved).
Branch: development/personal-20261210.
Historical source custody: 300ce84f875976ffa8c1528858efe01e08159f06 on feature/mod01-s2-server-default-red-first.
Verified historical baseline: 1fda1e6f (189/189 full enumerated B3 regression PASS). Frozen regression source: 6d88ea44 (191/191 PASS). Prior source: 8a3f88b8 (post-commit result grant, 3 new + 6 baseline PASS). Frozen ba1c0f27: SQLite 194/194 PASS at checkpoint 24bc61da. Prior f0877d2c: SQLite 13/194 PASS. Prior 3da9674a: SQLite 23/194 PASS. Historical frozen source: 24128acf (lineage/ResumeClaim epoch and owned capacity recovery; SQLite 194/194 PASS, final receipt). Current frozen source: 0167ddc2 (grant organization continuity; PG 24/73 scoped PASS, full PG attempt timeout; transport 63/63, SQLite 191/194 PASS).
Status: DEVELOPMENT / SINGLE DEVELOPER; PS-00 complete; PS-01 R03 PARTIAL; PS-02 R02 PARTIAL (offline provider and dispatcher scoped PASS); PS-03 R06 PARTIAL (Client selection and signed HTTP scoped PASS); PS-04 R04 partial (shared convergence); UAR-00 DOC VERIFIED; ADR-004 DOC VERIFIED; UAR-01 PARTIAL / 01A scoped PASS / 01B1 scoped PASS / 01B2 scoped PASS / 01B3 PARTIAL; RELEASE HOLD; ENFORCED OFF constraint.

## Current action — read this first

### 2026-12-22 — MP-05 venv runner recovery and focused reproof

Parent/HEAD `09bd5fa9dca4202def9812800a2b07a592d1c839`, branch `development/personal-20261210`. Restored the supported test invocation through the registered Host Python runner to the project interpreter `venv\Scripts\python.exe` (Python 3.12.10); verified `pytest`, `structlog` and `sqlalchemy` imports.

Focused same-worktree evidence: `test_ps_agent_memory_fresh_red.py` 14/14 PASS; `test_ps_agent_memory_sql.py` 1/1 PASS; the six `test_agent_memory_revision_at_provider_send` retry/fallback selectors in `test_ps_agent_context_retry.py` 6/6 PASS across isolated invocations; `test_r12_f2_recovery_activation.py -k durable_memory_binding` 2/2 PASS; `test_ps_memory_selection_red.py` 3/3 PASS. Total 26 focused PASS; this is not a full regression verdict.

A combined run and the full `test_ps_agent_context_retry.py` run hit pytest setup/temporary-directory cleanup `WinError 32` on `agent-retry.sqlite`; 21 cases in that full-file attempt errored before test bodies. The memory revision selectors were rerun separately and passed. Treat remaining setup errors as unresolved test-harness/SQLite lifecycle evidence, not behavioral RED. No ACL, TEMP/TMP, or permission changes were made.

`git diff --check` PASS (existing LF/CRLF warnings only). HEAD and branch unchanged; existing dirty diff preserved. No application source changes and no commit. MP-05 remains IN PROGRESS pending diagnosis of the SQLite temp cleanup lifecycle and the remaining relevant regression selectors. AGENT Memory public gate CLOSED; B4/PG01/release HOLD; ENFORCED OFF.

#### WinError 32 trace — 2026-12-22

The failing stack is in pytest fixture setup, before `test_agent_memory_revision_at_provider_send` enters its body: `pytest_asyncio` setup -> function-scoped `tmp_path` -> `tmp_path_factory` base-directory cleanup -> `shutil.rmtree` -> `os.unlink(agent-retry.sqlite)` -> `PermissionError [WinError 32]`. The affected base directory already contained numbered `test_agent_memory_revision_at_0..5`; `_5` contained `agent-retry.sqlite` and `agent-retry.sqlite-journal`. Therefore this particular failure is not raised by the current test's `_database()` call or its `engine.dispose()` finally block: the test body has not started.

The same-time process inventory showed the nested Python/pytest command for that `--basetemp` still alive after the error output; a later poll no longer found the pytest command. This supports a stale-temp-root / overlapping-or-not-yet-exited test-process cleanup race, but no Windows handle-level owner was captured, so the exact holder is not proven.

SQL path traced: the test helper `_database()` creates a file-backed `sqlite+aiosqlite` AsyncEngine with the default pool and an `async_sessionmaker`; AgentRuntime receives `_Uow(sessions)`; `_Uow.__aexit__` delegates to `AsyncSession.__aexit__` (session close); `PersonalMemorySelection.resolve()` executes explicit SQL `BEGIN` inside that UoW and returns through the context manager; test cleanup finally awaits `engine.dispose()`. No source-level missing close was established. Pool checkout/checkin instrumentation has not yet been obtained, so do not label this an SQLAlchemy pool leak.

The two unchanged retry/fallback selectors pass together on a fresh temp root (2/2), and all six revision selectors passed when run in isolated invocations. The six-selector batch fails during temp-root cleanup before the first selected test body. Current RCA: pytest temp-root cleanup collides with a still-open SQLite file from a prior/concurrent test process; SQLAlchemy connection ownership remains an unverified sub-cause. No ACL/TEMP changes, process termination, or source edits.



### 2026-12-16 — Personal Server sau rà soát trên a5cdf9a1

[Ứng viên và phạm vi rà soát](docs/checkpoints/current/PS_PERSONAL_A5CDF9A1_20261216.md) · [Nghiệm thu](docs/personal_server/ACCEPTANCE.md)

Checkout riêng `.test-runtime/ps16-wake`, SHA `a5cdf9a13281051b8d2613020eb8643794e59084`. Đối soát Tool khi Agent con chờ nhiều phụ thuộc, đăng ký sớm và backlog nhiều trang. Kiểm lại biên nhận quota ở từng cấp. Các ca WebSocket và Gateway sau sửa đạt 23/23. Kết quả CapabilityInvocation không tự chuyển thành quyền tiếp tục execution. M2–M5 mở. RELEASE HOLD, ENFORCED OFF, Multi-Channel đóng.

### 2026-12-16 — Personal Server trên 094c3353

[Ứng viên và biên bản](docs/checkpoints/current/PS_PERSONAL_094C3353_20261216.md) · [Nghiệm thu](docs/personal_server/ACCEPTANCE.md) · [Triển khai](docs/personal_server/IMPLEMENTATION.md)

SHA `094c3353f880f214a032e6b4de08a8a5a71d5595` trong checkout riêng `.test-runtime/ps16-rc`. Chín tệp thay đổi so với 83c10468. Đã xác minh bundle và 58 tệp se/cl so với nền. Khi Agent con mất phản hồi Desktop, cha chờ AGENT và không suy luận thêm. Đối soát sau ACK giữ nguyên quota, một attempt và số tác động đúng qua sáu PID. AgentToolResult còn PROVISIONAL. M2 còn tiếp tục chuỗi Agent, Skill thực thi, đối soát khi chưa biết tác động và activation. M3–M5 và quyết định Owner còn mở. RELEASE HOLD, ENFORCED OFF, Multi-Channel đóng.

[19 biên nhận, PID và hash tệp](docs/checkpoints/current/PS_PERSONAL_094C3353_RECEIPTS_20261216.json). Desktop 476/476, phạm vi cảnh báo 20/20. Server 4.884/4.917 sau ghép PostgreSQL, còn 23 FAIL lịch sử và 10 SKIP. Rà soát riêng REVISE. Sáu ca bổ sung ngoài tổng đã tái hiện lỗi ở lô hỗn hợp, đăng ký sớm, danh sách dài và thay đổi biên nhận TOOL_CALL.

### 2026-12-14 — Personal Server trên 83c10468

[Ứng viên và R01–R08](docs/checkpoints/current/PS_PERSONAL_83C10468_20261214.md) · [19 biên nhận](docs/checkpoints/current/PS_PERSONAL_83C10468_RECEIPTS_20261214.json) · [Nghiệm thu](docs/personal_server/ACCEPTANCE.md)

SHA `83c1046868993155188682b059ca4ccfb7a3dfad` ở checkout riêng. Agent con kiểm lại quyền của cha và Owner. Có kiểm thử cảnh báo trước driver ở nhiều cấp, MCP qua HITL, WebView2, Gemini, Memory và SQL/CAS. Phép thử SQLite riêng xác nhận thu hồi suất của cha và con sau khi lease hết hạn qua bốn PID. Desktop đạt 476/476. Server đạt 4.870/4.903 sau kiểm lại E2E và ghép PostgreSQL. Lần đầu có một timeout Gateway. Còn 18 FAIL HMAC V2, 5 FAIL mixed writer và 10 SKIP. M1 đạt trên dữ liệu thử. Còn WAITING và reconnect nhiều cấp, Skill thực thi, tác động chưa rõ và activation trước khi đóng M2. M3–M5, review độc lập và quyết định Owner còn mở. RELEASE HOLD, ENFORCED OFF, Multi-Channel đóng.

### 2026-12-14 — Personal Server trên a4ba3459

[Ứng viên và R01–R08](docs/checkpoints/current/PS_PERSONAL_A4BA3459_20261213.md) · [19 biên nhận](docs/checkpoints/current/PS_PERSONAL_A4BA3459_RECEIPTS_20261213.json) · [Nghiệm thu](docs/personal_server/ACCEPTANCE.md)

SHA `a4ba345914f887d736ab36572fb93775ce862192` ở checkout riêng. Tool chạy dài kiểm lại quyền tại dispatch. Skill cục bộ đổi nguồn bị chặn trước lần gửi tiếp theo. WebView2, Gemini, MCP ba nguồn, SQL/CAS và recovery có bằng chứng thử. Hủy Task sau khi execution hết lease đóng budget và giữ nguyên nhánh OPEN. Desktop 476/476. Server 4.841/4.874 sau kiểm lại và ghép PG. Còn 18 FAIL HMAC V2, 5 FAIL mixed writer và 10 SKIP. M1 đạt trên dữ liệu thử. M2 còn parity và activation, M3–M5 chưa đạt. Chờ review độc lập và quyết định Owner. RELEASE HOLD, ENFORCED OFF, Multi-Channel đóng.

### 2026-12-13 — Personal Server trên cb45fa43

[Biên bản cb45fa43](docs/checkpoints/current/PS_PERSONAL_CB45FA43_20261213.md) ghi sửa kiểm quyền sau HITL khi tiếp tục Tool qua R7 hoặc R12 và phát lại kết quả Desktop. [Sổ bằng chứng](docs/checkpoints/current/PS_PERSONAL_CB45FA43_RECEIPTS_20261213.json) đối chiếu 18 lượt thử chính, Desktop đạt 476/476, Server đạt 4.805/4.838 sau ghép PG theo ID. Còn 23 lỗi và 10 ca bỏ qua. M1 đạt trên dữ liệu thử. M2–M5, review độc lập và Owner còn mở. Kết quả trên be4aab42 giữ riêng. Giữ HOLD, ENFORCED OFF và Multi-Channel đóng.

### 2026-12-13 — Personal Server trên be4aab42

[Ứng viên và biên nhận](docs/checkpoints/current/PS_PERSONAL_BE4AAB42_20261213.md) có WebView2, Gemini, MCP ba nguồn, restart và restore SQL/CAS. Desktop 470/470. Server sau chạy lại E2E đạt 4.634/4.804, 23 lỗi lịch sử, 147 bỏ qua. PG chạy lại đạt 162/162, bao phủ 137 ca bỏ qua. [Đối chiếu UAR-01](docs/checkpoints/current/PS_PERSONAL_BE4AAB42_UAR01_20261213.json) xác nhận 194/194 ID B3 lịch sử. [Bổ sung kiểm thử tới 25a7bb5f](docs/checkpoints/current/PS_PERSONAL_BE4AAB42_B4_20261213.json) có 100/100 ID đạt qua hai backend, gồm kiểm quyền trên Tool chờ, Skill, Memory và recovery của fork qua TCP/PG. Giữ HOLD, ENFORCED OFF và Multi-Channel đóng. Các lượt dưới đây là kết quả riêng theo SHA.

### 2026-12-12 — Personal Server trên e8966d2d

[Biên bản R01–R08 và UAR](docs/checkpoints/current/PS_PERSONAL_E8966D2D_20261212.md) thay cho mốc ef446b34 bên dưới. Desktop 470/470, PostgreSQL tách biệt 157/157, Server 4.633 đạt, 24 thất bại, 142 bỏ qua trên 4.799 định danh. 132 ca bỏ qua đã chạy đạt trên PostgreSQL. Có WebView2, Gemini, xác nhận MCP với ba nguồn trước dispatch, restore SQL/CAS và kiểm tra lại trên Client. B5 có kiểm grant trong F2/F3, chưa mở quyền cho orphan R6 gắn grant. R07 và UAR còn mở. Giữ ENFORCED OFF, RELEASE HOLD, Multi-Channel đóng.

### 2026-12-12 — Personal Server trên ef446b34

[Biên bản R01–R08, U01–U15 và GA01–GA14](docs/checkpoints/current/PS_PERSONAL_EF446B34_20261212.md) ghi nguồn cô lập, Git bundle và bằng chứng từng lượt. Checkout chính vẫn ở `09bd5fa9` với các thay đổi chưa commit. Desktop 470/470 và PostgreSQL riêng 86/86 đạt. WebView2, Gemini, restart, Task/MCP/HITL và restore dùng cùng mã nguồn với dữ liệu tổng hợp. R07 còn mở. Giữ ENFORCED OFF, RELEASE HOLD và đóng Multi-Channel.

### 2026-12-11 - R07 F7-T leased SQL boundary oracle

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. Reused the existing B4 file-backed SQL graph and owned Task resume tests in `se/tests/integration/test_uar01b4_resume_committed_tools.py`. Added assertions that the shared publication hook receives the exact durable result IDs once per observed slot before ACK, in both all-committed and mixed continuation batches, and receives no call when the saved quota receipt is missing. Successful cases also check that every submitted coroutine is awaited; cleanup quiesces the sidecar. The canonicalizer and continuation transport remain fixtures. This is a test-only evidence extension, with no runtime change or independent review verdict.

Current regression (chunk `385a7d`): 31 collected, 27 PASS, 1 FAIL, 3 setup ERROR, zero skips, 6.99s. The existing A1 exact-two-seam architecture oracle still fails (three call sites); all three strengthened SQL cases fail before their bodies at `tmp_path` with `PermissionError: [WinError 5] Access is denied: E:\DevCache\Temp\pytest-of-ADMIN`. The new SQL assertions are therefore NOT_RUN. No change to temp configuration, ACL, enrollment or the A1 oracle. Source inspection confirms that the third seam schedules only durable row IDs after checkpoint and runner/plan checks, but does not substitute for independent shared-hook coverage and actual canonicalizer deduplication proof.

JUnit `.test-runtime/r07-f7t-sql-boundary-09bd5fa9.xml` SHA-256 `f271ee009e367eebfe96bc669f009bafa9bc77d8f9da0704f48e5843574c1c53`; test SHA-256 `79b0781ba070b07e0c553238cdc9a09afdf6c304bd8b4d8d5d6bf31a93d4cc88`; runtime SHA-256 `f904a53c67f1cd71ba28e63969012c289206d5055a3164dacf9f535c217db1a8` (chunk `36c398`). `git diff --check` passed with pre-existing line-ending warnings (chunk `2fe9b4`). R07 PARTIAL; B4 parity, A1 independent reproof or fresh PRE-CLAIM, and composed R01–R08/UAR acceptance remain open. No commit from the mixed working tree; RELEASE HOLD; ENFORCED OFF.

### 2026-12-11 - R04 pending HITL cancellation and late terminal

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. Extended the existing real TCP/WebSocket warning test with a third decision, cancellation while the Client's synthetic read awaits approval. After the Server execution is cancelled, the Client receives and handles the cancellation envelope before the fixture returns a positive decision. The original inbound handler processes the resulting late `capability.cancelled` envelope and returns false because the pending invocation has already been removed. Fresh SQL reads verify one cancelled attempt, a CANCELLED invocation with conservative OUTCOME_UNKNOWN, all three retained warning sources, and zero fixture effects. The pending Server multiplexer is empty. Existing approve/deny cases also check the empty multiplexer. Test-only change; no runtime defect reproduced or runtime behavior changed.

Initial focused three-decision run: 3/3 PASS in 7.45s (chunk `e468e2`), before strengthening the late-envelope oracle from client send observation to actual Server inbound handling. Final expanded regression including Client cancellation, invocation lifecycle, architecture HITL, Phase 6.10 and missing approval callback: 36/36 PASS in 7.33s (chunk `2f43fa`). JUnit has zero failures, errors and skips. Receipt `.test-runtime/r04-real-ws-cancel-regression-09bd5fa9.xml` SHA-256 `a4d468b014c8aec05d759e4bbb3a3e5cbd707a3ba0992895d9a1178a15fa95fe`; test source SHA-256 `8b38b04c94227e2e59ff62faa08fae612bac7486219dbfd583661484b1032a3e`. `git diff --check` passed with existing line-ending warnings (chunk `0be434`).

Scoped GA13/GA14 cancellation evidence only. Identity is overridden and SQL is in-memory; approval is a bounded legacy callback fixture. Disconnect/reconnect, signed JWT, durable restart, real MCP process, HITL V2 and Owner reconciliation remain unverified on the current candidate. Prior filesystem test setup and other UAR prerequisites remain open. R04 PARTIAL; RELEASE HOLD; ENFORCED OFF. Existing mixed working tree preserved; no commit.

### 2026-12-11 - R04 warning before real WebSocket HITL

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. Added two approve/deny cases to `se/tests/transport/test_personal_tool_risk.py`, reusing the existing owned MCP Task seed, SQL UoW and Phase 6.10 loopback gateway helpers. The tests use real TCP/WebSocket capability registration, routing and Client dispatcher, with a harmless synthetic read and a bounded fixture approval callback. A fresh SQL read verifies all three warning sources (Project, Session, persisted Task prompt) at the server dispatch guard and while the Client callback is awaiting a decision. Exactly one invoke envelope, one approval callback, one server attempt and zero effects while approval is pending are required. The approved case executes the fixture once and commits COMPLETED; denial returns HITL_DENIED with no retry and zero effects, commits FAILED, and retains the warning. The final SQL read checks the attempt and invocation terminal states. Cleanup releases the callback, drains the execution and closes the Client and gateway even on assertion failure.

Focused 2/2 PASS in 3.09s (chunk `94b512`); expanded 28/28 PASS in 8.62s (chunk `58a10a`), covering the risk suite, lifecycle, architecture HITL, four Phase 6.10 cases and missing callback guard. Counts overlap. JUnit confirms zero failures, errors and skips. `git diff --check` passed with line-ending warnings (chunk `3dc965`).

| Receipt under `.test-runtime/` (XML) | SHA-256 |
|---|---|
| r04-real-ws-warning-first-09bd5fa9 | 89c1aeca55840af3ca5cc40a16bde27625b6f0f55d58208bf0a1274d65d8e462 |
| r04-real-ws-warning-regression-09bd5fa9 | 22638463808510d2470ea6c1987c83f3cd17c3963c4e27d146bad2c35f8ea8c1 |

Test source SHA-256 `c195b177a72947dbfc357b5c641e22e1a57c4dd060dbbc2c418bda67de88fda3`. Test-only evidence extension, no runtime change or reproduced defect in this slice. The SQL database is in-memory, identity is dependency-overridden, Task is seeded, and MCP read and human approval are fixtures. No proof of signed JWT, real MCP process, independent process restart, durable file-backed persistence, HITL V2 fingerprint consent or Owner reconciliation from these tests. The prior standard tmp_path blocker was not re-tested or bypassed. R04 remains PARTIAL; retain all pending R01–R08/UAR work, RELEASE HOLD and ENFORCED OFF. No commit made from mixed working tree.

### 2026-12-11 - R04 warning persistence across connection failure

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. Added two synthetic read cases using the existing SQL risk fixture, shared owned MCP Task seed, actual capability catalog/routing, SQL invocation lifecycle and remote driver. Both cases use a conservative NON_IDEMPOTENT replay contract. A fresh SQL session observes the Project, Session and persisted Task prompt warning before each dispatch boundary. Pre-send connection rejection permits attempt 2 on the server, with one failed attempt, one completed attempt, one fixture effect and a separate committed warning per attempt. Post-send connection loss retains OUTCOME_UNKNOWN and WAITING, one failed attempt, one simulated remote effect, no automatic fallback and one retained warning. The fallback guard also observes the persisted warning before its effect. Existing allow/deny cases reuse the extracted Task seed. This is a test-only evidence extension, not a runtime fix or RED reproduction.

Focused risk suite 12/12 PASS in 3.44s (chunk `baa5ce`). Expanded lifecycle, risk, architecture HITL, four Phase 6.10 real TCP/WebSocket cases and missing HITL callback test: 26/26 PASS in 4.87s (chunk `fd3492`). Phase 6.9 and file-backed signed HTTP/HITL suites remain outside this run because the prior standard tmp_path setup blocker is unresolved. Counts overlap. `git diff --check` PASS with line-ending warnings (chunk `b8c4f8`).

| Receipt under `.test-runtime/` (XML) | SHA-256 |
|---|---|
| r04-warning-retry-first-09bd5fa9 | 8200699a203a6e3bbfe5ff5c0d9e17029f10abea9078217d59405e8c8e2ca792 |
| r04-warning-retry-regression-09bd5fa9 | 2d61791d4599722ca371d5acfbA7fd67fa82d4a694b35395d4082c166068c821 |

Test source `se/tests/transport/test_personal_tool_risk.py` SHA-256 `a7a1949f5153da783ff7cd119164a7042479077fad20c2f908493b9a9dc940a0`. GA05/GA09/GA14 have additional scoped evidence for automatic retry warning persistence and conservative handling of uncertain outcome. No proof of real MCP reconnect, durable process restart, Owner reconciliation, HITL V2 fingerprint-bound approval, or composed Personal acceptance. R04 remains PARTIAL, release HOLD, ENFORCED OFF. Preserve the existing mixed candidate and pending acceptance work.

### 2026-12-11 - R04 Phase 6.9 client fixture isolation

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. Traced the earlier Phase 6.9 initialization failure to the default `ClientInvocationLedger` path selection in `ClientRuntime`. The precise cause of the original SQLite error remains unverified. The test now injects its own file-backed `ClientInvocationLedger` and `AuthSessionStore` using the standard `tmp_path` fixture, consistent with the explicit test ledger convention in R7-J. Ledger initialization precedes gateway startup. The client constructor is inside the cleanup scope and gateway shutdown runs even if client construction or stop raises. Existing real TCP/WebSocket assertions are preserved. Test-only change, no Desktop runtime change.

Focused attempt (chunk `d556cd`): 1 setup ERROR in 2.19s. Expanded six-selector regression (chunk `7578ba`): 24 PASS, 0 FAIL, 1 setup ERROR in 4.82s. Both Phase 6.9 attempts stop before the test body with `PermissionError: [WinError 5] Access is denied: E:\DevCache\Temp\pytest-of-ADMIN`. Therefore the fixture fix is unverified at runtime. The prior temp-directory blocker remains, and neither permissions nor pytest base temp were changed. `git diff --check` passed with existing line-ending warnings (chunk `f47fed`).

| Receipt under `.test-runtime/` (XML) | SHA-256 |
|---|---|
| r04-phase69-fixture-09bd5fa9 | 8bd07498b42d717ad3f8236dff5e6a34829b836f28fb7db2d7606f3b11af58a8 |
| r04-phase69-fixture-regression-09bd5fa9 | 663419a68e296cc78aa134c1ef8329bf82e9f67604d6b605326f985f91441660 |

Test source `se/tests/e2e/test_phase6_9_real_tcp_websocket.py` SHA-256 `404b8a3d242658ea7882ad19faabfeab8c258090b55b4d76a3206f7b30721575`. R04 remains PARTIAL. Phase 6.9 requires a working standard test environment and a fresh successful run. Continue independent R04 acceptance evidence and other applicable UAR/R01–R08 work. Release HOLD; ENFORCED OFF.

### 2026-12-11 - R04 remote MCP warning persistence evidence

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. Reused the Personal risk SQLite fixture and actual `SqlCapabilityInvocationStore`, `AgentRepository`, `ToolRiskWarningService` and `RemoteClientDriver`. Added two cases for a harmless synthetic MCP read with persisted Project, Session and owned Task prompt rules. The simulated transport reads a fresh SQL attempt before the transport guard; the guard reads the owned Task warning through a separate UoW. Both allow/deny cases observe the three warning sources before the simulated effect, with effect counts 1/0 respectively, one terminal attempt, and the same warning after completion/failure. Denial is a dispatch authority guard denial, not an Owner HITL decision. No runtime source change in this slice.

Focused suite: 10/10 PASS in 3.19s (chunk `af2cb3`). Expanded lifecycle, risk, architecture HITL, TCP/WebSocket and missing HITL callback regression: 24 PASS / 1 FAIL in 5.92s (chunk `322b1f`). The four Phase 6.10 WebSocket tests passed; Phase 6.9 failed during `ClientRuntime` construction because `ClientInvocationLedger._initialize` could not open the SQLite database at `PRAGMA journal_mode = WAL`, before its fixture tool loop. The test uses the default ledger selection rather than an explicitly injected QA ledger; the precise filesystem cause is unverified. No changes to permissions or Desktop ledger configuration.

| Receipt under `.test-runtime/` (XML) | SHA-256 |
|---|---|
| r04-remote-mcp-warning-09bd5fa9 | ed90e9bc2ca9cd5172a4154bf722d23805443fb31ae9850eb1ffbc8f9e41bb4b |
| r04-remote-mcp-regression-09bd5fa9 | 73cf506a275ca54225b19f53667048f0f81c3d1d550ea90a0d5b984a74439e57 |

Test source `se/tests/transport/test_personal_tool_risk.py` SHA-256 `5211d52c6d2542791c96f066e94327778fb39b6fef967a0f46861a7077088ecb`. SQL is in-memory with fresh sessions, remote transport is simulated in the new cases. This does not establish signed HTTP/WS warning persistence across process restart or the composed Personal profile's real Owner approval/rejection, replay and uncertain-outcome reconciliation. R04 PARTIAL. Preserve dirty candidate and prior pending findings. Release HOLD; ENFORCED OFF.

### 2026-12-11 - U07 historical Skill instruction reproof

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. The prior descriptor guard did not compare the instruction body of historical `skill.load` results with the server-owned materialization. RED adds a synthetic changed body to the real loader result: 6 PASS / 2 expected FAIL (`DID NOT RAISE`, authorized cases with and without tool advertisement, chunks `bb8e39`, `ea4569`). `RegistryAgentSkillResolver.resolve_loaded` now requires a currently authorized trusted descriptor, reuses `LocalSupportLoader.load_skill`, verifies descriptor continuity and returns the full view for equality comparison before the provider attempt. Main wiring resolves the existing support loader lazily because builtin discovery follows Agent runtime composition. The private Agent Skill source remains distinct from DIRECT_CONTEXT publication. Missing loader/source and changed body fail closed through the existing typed guard.

The first expanded run (chunks `81789d`, `787eec`) produced 52 PASS, 2 FAIL (existing MP04-F2 created/consumed durable memory binding denials), 8 ERROR (tmp_path `WinError 5` at `E:/DevCache/Temp/pytest-of-ADMIN`). The final reproof (chunks `a6efea`, `73e8b5`, `0a72e8`) expands history coverage to warm/cold independent in-process runtime/catalog/loader instances x authorized/revoked x advertised/unadvertised x original/changed body. All 16 cases PASS; cold revoked requests leave the body unloaded and unrelated Skill stays lazy. The previous nine-suite regression scope is 104/104 PASS. Across twelve suites: 161 PASS, 0 FAIL, 1 setup ERROR, 0 SKIP, 24.698s. The error is `test_v2_discovery_reads_manifest_only_and_hint_creates_no_tool_authority` (`tmp_path` WinError 5). No temp permission or prior blocked persistence patch workaround.

| Receipt under `.test-runtime/` (XML) | SHA-256 |
|---|---|
| uar07-skill-body-red-09bd5fa9 | e3aa0b135d825bb0de8abd867b100eed4113b0d5710df82836cff629f3dc829b |
| uar07-skill-body-green-09bd5fa9 | 025162fb79518fe04958e358100a4e8ccecbafe01ff7ae0249d7b23e81b30f72 |
| uar07-skill-body-reproof-09bd5fa9 | c1d25a62badfa97e977fc46a84924da88e6cab0d44d8a294fa00b94f5ae9e236 |

Final source SHA-256: `main.py` `9a8bdd8740afa6e3c70a2b3cb4573bd57afb7838a9e71c60ce21eb96de882bd5`; `capabilities.py` `3ef2f63170a247b94f01b06cdfaf9f285bd9907167721b4d6af4c58f53b0bb35`; `assembly.py` `aab802ceb1848a3ad38e82ab180b92ebada5684b3ca31361f421fad23eee7954`; `test_t9_e_projection_cleanup.py` `ea75c61cf68ee5b5b10debfe940a914e6f9cb36fccaeee2764fe4ced5b4d4b30`. Diff check PASS (CRLF warnings only). This proves local body equality against the trusted loader materialization, including a fresh in-process loader. It does not establish on-disk hot reload, durable transcript/event provenance, independent process/SQL authority, atomic physical send or composed Personal startup acceptance. U07 PARTIAL. No commit of the mixed dirty candidate; preserve other changes. Release HOLD; ENFORCED OFF. R01-R08 and UAR acceptance remain open.

### 2026-12-11 - U07 Agent Skill context and historical load guard

Parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted candidate. Prior assigned-Skill RED/GREEN and provider recovery regression receipts rechecked, followed by descriptor regression 4/4 PASS (chunk `bf9d2b`). The Agent assembler captures model-visible assigned Skill views and advertised descriptors, revalidates them before provider attempts, and propagates the nonserialized callback through the context adapter. Fresh execution composes it with the lease guard; recovered next iteration retains the separate recovery guard.

The new local synthetic history regression uses the real server-managed `skill.load` driver and a previously authorized result. RED: authorized control PASS, revoked case FAIL because the expected typed denial was absent (chunk `138517`, 4.30s). The assembler now rechecks historical successful load descriptors against current authorized descriptors at the same pre-attempt boundary, including when `skill.load` is no longer advertised. History supplies no permission grant. GREEN: 74/74 PASS (chunk `4a0344`); expanded final reproof covers both advertised and unadvertised cases, 92/92 PASS, zero failures/errors/skips, 11.458s (chunks `7d2847`, `31fc7e`). The receipt counts overlap; do not sum them as unique tests.

| Receipt under `.test-runtime/` (XML) | SHA-256 |
|---|---|
| uar07-assigned-skill-red-09bd5fa9 | 78a6837dd662e7ce2c15b037e8349de3e0a6d1519e1cd7f9a7a734a4ab584ee3 |
| uar07-assigned-skill-green-09bd5fa9 | 00b33a23cc5bf186e66fef4d38e451ade2b81283f7e22ad20074a09898e70bff |
| uar07-provider-recovery-regression-09bd5fa9 | 717148fb4f03012d77cb317d83adca57d4fa894499e1d62ef48bcb5813d72fd6 |
| uar07-descriptor-regression-09bd5fa9 | 2973658af58bec9983938238cfc85d603621103cef7cd194e67c5531712436f5 |
| uar07-skill-history-red-09bd5fa9 | 9c8c68ca54410069f97d043f214e9eb88a3e485a148b3bbe1a074b8055034ae1 |
| uar07-skill-history-green-09bd5fa9 | e579d0e2d154db2fd1a746407cbedb95e12e794da42f714722bd6d4056ca3e78 |
| uar07-skill-history-reproof-09bd5fa9 | 1be87560c8b95c5c0e6dd837c5c94998e7c75e8a1b7d061cc82c47a57c1ad2fd |

Final `assembly.py` SHA-256 `3b004cfa428ba241a47938a02fe805a9b604c363b74ba6e3297553cb0c8e2c00`; `test_t9_e_projection_cleanup.py` SHA-256 `faf627f7dd5e0d349f2192d5a2be379b3c279f1b1f8c150433af7a37a3c75367`. Diff check PASS with existing LF/CRLF warning. Scope is local catalog authorization and descriptor continuity, synthetic attempt/recovery and event contracts. Historical body authenticity, durable transcript provenance, cross-worker publication authority and composed lease/Skill physical-send evidence remain open; the sequential checks do not prove atomic send. U07 PARTIAL. No new commit; preserve other dirty MP/R07 work and pending SQL/F2 gates. ENFORCED OFF, release HOLD, original R01-R08 and UAR acceptance scope intact.

### 2026-12-11 - R08 evidence custody and SQL test environment recheck

Current parent `09bd5fa9dca4202def9812800a2b07a592d1c839`, uncommitted worktree. Rechecked 11 current receipt files (chunk `8b47cc`): all present; the eight previously recorded SHA-256 values in the selected receipt set agree. This is a receipt custody audit, not a new test run. Counts below are per receipt, potentially overlapping, and must not be summed as unique tests. All paths are relative to `.test-runtime/` with `.xml` suffix.

| Receipt | Tests | Fail | Error | Skip | SHA-256 |
|---|---:|---:|---:|---:|---|
| r01-lifecycle-worktree-09bd5fa9 | 30 | 0 | 0 | 0 | b900146bbd3123eb6cb6c61893e4a1fe97102f22e3e02f023787f4b1016015e3 |
| r01-r04-worktree-09bd5fa9 | 21 | 0 | 0 | 0 | 593b0a86bbb31a050f0d8d882adebee7c28e9831eadd56ccc045ea04481cc8b6 |
| r03-r04-recovery-boundaries-09bd5fa9 | 43 | 0 | 0 | 0 | 0f7425fe53089f3bf46e0bd05a3583859f47bda49067fea4bd4da1bea22e603f |
| r02-r06-worktree-09bd5fa9 | 24 | 0 | 1 | 0 | 7d9657b6b67d6585410e90c3db2e14527ef658df5a25493450cda3451e5f5a88 |
| r06-context-memory-v1-reproof-09bd5fa9 | 67 | 0 | 0 | 0 | 5a951979dabf6d8bde257df34b127183441ce29f813b460bde1718a420efeb72 |
| r07-r11-contracts-09bd5fa9 | 18 | 0 | 0 | 0 | c4d3ffd31c53d262e3148149f8286cd7703e3ffee826d2423f79b918cd1ba67d |
| r07-f7t-batch-candidate-09bd5fa9 | 28 | 1 | 0 | 0 | 109ef1bcb9f92b80fd49b5f17b469f05406c1fc94d099aadbc1139df0984f5e6 |
| r07-desktop-worktree-09bd5fa9 | 469 | 24 | 99 | 0 | 69195449e5ccf28b74840221b0c0f2785e189529e7a9cac377a46202c3d07e36 |
| mp04-f2-memory-red-behavior-09bd5fa9 | 2 | 2 | 0 | 0 | dfc937f89ce283a46f9481d46f0da7ae76789de15f466c745d5b14447b314c0a |
| mp04-f1-f3-memory-green-09bd5fa9 | 71 | 0 | 0 | 0 | 88a2b1d820d77fba98d09b8cb861810d67013fb9fcf073e6ebc021a13ea92fad |
| r07-tv1-synthetic-09bd5fa9 | 1 | 0 | 1 | 0 | fbcbfa587b4e6d1880da8ee83c91becc78761fb4d835aba2d5d6d5e0d382c108 |

Compared with historical frozen acceptance tree `8a29a13e69da4e3be4497ad0b1643283dcbc83c0`, five production files under `se/src` or `cl/src` differ (179 insertions, 53 deletions, chunk `463cab`). Current byte hashes: `agent/recovery_execution.py` `4a32a2088af2cc2c2de903d103a78c70c89f56c7777af60c950a934e7e7d945f`; `agent/recovery_planning.py` `3f181d21f5a9d4c90e3415cc4ff50478fd26a429cc7dd35c25f6dcbd0c50e30c`; `agent/runtime.py` `ddd7b7c21a3bc94008027d1fa2f15e14b5aa5031cbf35c56c6069e2291d324a0`; `chat/direct.py` `262f7edae3be3d701936e9539cd1f4211693c8bbf0c0cbf03311a686dadceed5`; `context/memory_projection.py` `a8c52f45c9194ee222e251a4ef1e13e7b5d2ba13925638afb72c7c1b8f832737` (all under `se/src/runtimes/`). These hashes describe the worktree at inspection time; they do not establish a retrospective exact snapshot for each historical test run. Historical 18/18 frozen acceptance remains tied to its original tree. No new source commit or independent review.

Current TEMP/TMP still resolve to `E:/DevCache/Temp` (chunk `bb3bd0`). `Get-Acl` on `E:/DevCache/Temp/pytest-of-ADMIN` failed with `UnauthorizedAccessException: Attempted to perform an unauthorized operation` (chunk `7152a7`). This confirms the ACL could not be inspected in this session, not the root cause of every historical SQLite error. No permission changes, temp redirection, or repeated denied escalation. R05 backup/restore and B4/B5 file-backed fixtures still need a usable authorized test environment; no fresh execution of these fixtures. R08 PARTIAL; exact final candidate, composed acceptance, full regression, independent review and Owner verdict outstanding. ENFORCED OFF constraint; release HOLD.

### 2026-12-11 - R03/R04 recovery and HITL boundary regression

Parent `09bd5fa9`, current uncommitted worktree (chunk `1e7370`). Seven existing suites/selectors: 43/43 PASS, zero failures/errors/skips, 14.178s (chunk `480e5f`). JUnit `.test-runtime/r03-r04-recovery-boundaries-09bd5fa9.xml`, SHA-256 `0f7425fe53089f3bf46e0bd05a3583859f47bda49067fea4bd4da1bea22e603f`, counts and suite membership verified (chunk `b0cd1b`). Covers 6 R12-A, 26 R12-F0, 5 R12-G0 and 3 R14-C architecture contracts, 1 runtime-kernel recovery lifecycle test, 1 B5 simulated replaced-socket reconciliation rejection, and 1 local synthetic high-risk tool denial without HITL callback. The architecture contracts do not prove durable execution or actual dispatch. File-backed B4/B5 and Owner approve/deny persistence scenarios still require usable temporary-path infrastructure; no new run of those scenarios in this slice. No production code changes. R03/R04 PARTIAL, ENFORCED OFF, release HOLD.

### 2026-12-11 - R01 simulated lifecycle regression

Parent `09bd5fa9`, branch `development/personal-20261210`, uncommitted worktree verified (chunk `0c9792`). Five existing STAB03 suites covering lifespan failure matrix, partial container handoff, partial runtime initialization, partial kernel startup and eventing ownership: 30/30 PASS, zero failures/errors/skips, 73.014s (chunk `264b43`). JUnit `.test-runtime/r01-lifecycle-worktree-09bd5fa9.xml`, SHA-256 `b900146bbd3123eb6cb6c61893e4a1fe97102f22e3e02f023787f4b1016015e3`, counters verified (chunk `83fc21`). The selected cases exercise simulated acquisition, cancellation, cleanup ordering, partial ownership and proxy configuration. The eight STAB03 startup tests depend on `tmp_path` and were omitted due to the previously documented temporary-path failures. No production source edits or real Owner database, WebView2, or live Provider exercise in this slice. R01 PARTIAL; ENFORCED OFF; release HOLD.

### 2026-12-11 - R06 Context/Memory regression and V1 fixture reconciliation

Parent `09bd5fa9`, current uncommitted worktree. Initial eight-suite run: 32 PASS, 1 FAIL, zero errors/skips (chunk `382fd9`, 10.07s). Receipt `.test-runtime/r06-context-memory-worktree-09bd5fa9.xml`, SHA-256 `f8105b3a8c8d89883574e0b3c91f6a81a72de50f2a76e2197d278bc8041e8732`. The failing cached-summary regeneration test expected a bare `CONFIRMED_DB=SQLite` marker to be accepted as a V1 summary. The Owner-approved 2026-11-23 V1 semantic guard explicitly rejects this shape absent canonical first-person Owner decision evidence (see PS_CTX_V1_SEMANTIC_GUARD_RED_GREEN_20261123.md and its existing positive/negative database-decision tests). No runtime regression established.

Test-only reconciliation in `se/tests/transport/test_ps_summary_fact_source_red.py`: preserve generic structured-fact cache regeneration using a supported non-database fact, assert stale cached content is excluded from the inference prompt and replacement is committed, and retain the original database fixture as a separate denial test requiring no commit and UNVERIFIED readback. Existing V1 positive database-decision and poisoned-cache tests were included unchanged. Nine-suite reproof: 67/67 PASS, zero failures/errors/skips (chunk `646efd`, 2.34s). Receipt `.test-runtime/r06-context-memory-v1-reproof-09bd5fa9.xml` SHA-256 `5a951979dabf6d8bde257df34b127183441ce29f813b460bde1718a420efeb72`; edited test SHA-256 `d39aa05d075871eadc4453720bcb3dbb267b6d7468c7b517ede98108b0ecf2d4`. XML and diff checked (chunk `4beec9`). Covers simulated Memory projection/admission, Context compaction, summary provenance/fact checking, selected-model context limits, legacy path and V1 guard. No Context runtime edits, no external inference, no file-backed or WebView evidence; R06 PARTIAL, AGENT Memory public gate CLOSED, ENFORCED OFF, release HOLD. Existing unrelated source changes preserved; no commit yet.

### 2026-12-11 - R07 R11 contract reproof and remaining historical selectors

Parent `09bd5fa9`, current uncommitted source. Reconciled historical c2e9da61 failure IDs against the two current R07 receipts and the earlier five reproofs. Six additional historical cases remain without a successful re-run: four R11 persistence/workload cases require temporary-path infrastructure, and two TV1 cases require Pillow (one also requires a temporary path). Current historical duplicate-invocation selector was explicitly re-run on this worktree together with the full R11 F1c and G0 architecture contracts: 18/18 PASS, zero failures/errors/skips, one fresh-process workload deselected (chunk `14e2a5`, 7.50s). Receipt `.test-runtime/r07-r11-contracts-09bd5fa9.xml`, SHA-256 `c4d3ffd31c53d262e3148149f8286cd7703e3ffee826d2423f79b918cd1ba67d`. This is scoped architecture evidence, not workload or concurrency performance certification.

TV1 synthetic approval/producer reproof could not collect: project venv lacks `PIL` (`ModuleNotFoundError`, chunk `30db33`). Receipt `.test-runtime/r07-tv1-synthetic-09bd5fa9.xml`, SHA-256 `fbcbfa587b4e6d1880da8ee83c91becc78761fb4d835aba2d5d6d5e0d382c108`. Both historical TV1 behavioral verdicts remain NOT_RUN. The historical mock approval signature now accepts `cancellation_event` and the test asserts event identity, but source inspection is not execution evidence. No dependency installation or denied temporary-path escalation. The two R11 persistence baseline tests, large pending-batch test and fresh-process workload remain NOT_RUN on this candidate. F7-T third-seam independent coverage remains open. No production edits in this slice; R07 PARTIAL, release HOLD, ENFORCED OFF.

### 2026-12-11 - R07 F7-T leased mixed-batch publication candidate

Parent `09bd5fa9`; existing uncommitted MP-03/04 changes preserved. RED at actual pre-ACK preparation entrypoint with a synthetic store: checkpoint-success mixed batch returned all three committed results but scheduled only the two continued durable IDs. Rollback and changed-runner-seed cases passed. RED receipt `.test-runtime/r07-f7t-checkpoint-red-09bd5fa9.xml` (5 PASS, 1 FAIL, chunk `467768`), SHA-256 `a26d3a5ee7e1228ffc9bcc12d2d12901afb425f20289c75ea1b3b84b850c8ca`.

Candidate changes `AgentRuntime._execute_resume_plan_actions` to return the ordered model results and snapshot of saved durable source IDs. `_prepare_claimed_resume_activation` uses the existing post-checkpoint publication seam for both mixed and fully committed batches, after the existing runner-seed and plan-fingerprint checks. Independently committed continuation results still use the normal committed-read seam. SQL admission, lease and receipt guards, producer enrollment, canonicalizer and shutdown behavior remain unchanged. Both production callers of the private method were updated. Runtime SHA-256 `ddd7b7c21a3bc94008027d1fa2f15e14b5aa5031cbf35c56c6069e2291d324a0`; test SHA-256 `8edd413acdccbbfe1ebeff689c7de7dc3428bb9ea600627b02dffe0923b90520`.

Final candidate receipt `.test-runtime/r07-f7t-batch-candidate-09bd5fa9.xml` SHA-256 `109ef1bcb9f92b80fd49b5f17b469f05406c1fc94d099aadbc1139df0984f5e6` (chunk `aff559`, 28 collected, 27 PASS, 1 FAIL, zero errors/skips). F7-T live activation 11/11 (including both batch types and success/rollback/seed/plan fault injection); legacy R7-F4 5/5; F7-T architecture 11/12. Saved IDs are never scheduled before checkpoint completion or after its injected failure or seed/plan conflict. Ordered transcript, same durable IDs, unchanged tool-call counter and no ordinary execution verified. The mocked activation, store and continuation transport do not prove actual SQL lease admission, physical dispatch or CAS ingest deduplication. The exact-two-seams A1 architecture assertion remains deliberately unmodified and FAILS (three seams, third predates this candidate). Independent coverage reproof or fresh PRE-CLAIM per A1 remains necessary before adjusting that assertion. Prior tmp-path permission restriction still limits actual SQL tests; no retry of denied escalation. `git diff --check` PASS. R07 PARTIAL, no commit or release approval, ENFORCED OFF, release HOLD.

### 2026-12-11 - R07 historical contract reproof on current worktree

Parent `09bd5fa9`, uncommitted MP-03/04 candidate. Reconciled 15 exact historical failure selectors from the c2e9da61 JUnit. Current project venv: 10/10 PASS (migration lineage and default-off contracts, durable terminal ordering, committed result projection and R12 recovery contracts; chunk `611c65`, 5.050s), followed by 4/5 PASS (Provider timeout inventory/boundaries and PostgreSQL deployment gate; chunk `7ff278`, 0.772s). Both JUnit files inspected, zero errors/skips: `.test-runtime/r07-historical-contracts-worktree-09bd5fa9.xml` SHA-256 `219157ae67327ec4be3ddd81d6996caedda0cbae581776971a6431e2c5951f99`; `.test-runtime/r07-historical-boundaries-worktree-09bd5fa9.xml` SHA-256 `2b2a5029fc40c3edf24329e89e99ad18609022fbf4529cc1d827d3241d4a8300`. Pytest cache writes reported WinError 5; test results and XML were available.

Current FAIL: `test_cas_f7_t_activation_enrollment_boundary.py::test_a1_wires_exact_two_post_committed_seams_and_supervised_drain` expects exactly two publication call sites; runtime has three. Historical failure was `ValueError: substring not found`, so the current failure has a different cause. `git blame` traces the third call to `add4e6813`, leased committed-batch resume, after durable checkpoint and runner/plan checks (runtime.py:1276–1313, chunk `9d954d`). F7-T A1 contract explicitly prohibits an unreviewed third seam. Existing leased resume test checks transcript/ACK ordering, no dispatch and quota stability, but does not directly assert publication identity or duplicate ingestion. Reconcile A1 with the leased batch path and prove committed-source identity, stale/rollback denial and duplicate publication behavior before altering the count oracle or removing the call. Existing SQL graph fixture requires `tmp_path`; no fresh behavioral verdict for the third seam in this slice. No production edits. Remaining historical selectors and full current R07 regression are open; R07 PARTIAL, ENFORCED OFF, release HOLD.

### 2026-12-11 - UAR-02A detailed Goal contract candidate

Parent `09bd5fa9`, current uncommitted worktree. Previous GoalService discovery was interrupted before a deliverable. Added [Goal contract candidate](docs/checkpoints/current/AOS2_UAR02A_GOAL_CONTRACT_20261211.md), mapping G01–G08 and GA01–GA04 to existing Session/UoW, durable turn, invocation, execution, Asset and ContextBuilder boundaries. Source inspection chunks `8f7271`, `c4d692`, `529b5f`, `fb6c2d`, `598baa`, `c92498` identified physical Session deletion with Asset retention guard, Project/Organization FK cascade and guest Session claim ownership changes. Goal audit retention and ownership disposition require reconciliation before integrated migration. Contract proposes lifecycle, revision/idempotency, verified evidence versus semantic claim/Owner attestation, bounded context, and five RED-first slices. Limits, retention disposition and field-level authority are proposed design decisions; no runtime implementation, migration or acceptance test executed in this slice. UAR-01 and base UAR-02 prerequisites remain open; MP-03/04 and current regression blockers remain outstanding. GA01–GA04 UNVERIFIED, ENFORCED OFF, release HOLD.

### 2026-12-11 - R02 Provider adapter regression

Parent `09bd5fa9`, current uncommitted MP-03/04 candidate. Windows project venv: 70/70 PASS, zero failures/errors/skips (2.053s, exit 0, chunk `10f7a9`). JUnit `.test-runtime/r02-provider-worktree-09bd5fa9.xml`, SHA-256 `c7a7ca67c28b17ff472c26ad5a9899b128fba3c969e93005d17025f0657b7831`, independently inspected. OpenAI/Ollama streaming 17/17, Gemini terminal 9/9, Gemini stream integrity 21/21, Gemini response errors 10/10, deadline clock 2/2, public error handling 11/11. Offline simulated provider responses, including HTTP mock transport, incomplete/malformed streams, terminal preservation and deterministic timeout. No real provider request, no U15 performance acceptance, and no production source changes in this slice. `git diff --check` PASS. R02 remains PARTIAL pending actual provider and composed candidate proof. Prior goal turn produced scoped evidence; this turn adds independent adapter-level coverage. ENFORCED OFF, release HOLD.

### 2026-12-11 - R01/R04 readiness and warning regression

Parent `09bd5fa9`, current uncommitted MP-03/04 candidate. Project venv on Windows: 21/21 PASS, zero failures/errors/skips (9.802s; exit 0, chunks `8a403e` and `3fc934`). JUnit `.test-runtime/r01-r04-worktree-09bd5fa9.xml`, SHA-256 `593b0a86bbb31a050f0d8d882adebee7c28e9831eadd56ccc045ea04481cc8b6`, inspected. Scope: 8 readiness tests using simulated dependencies, 8 Tool-risk tests (in-memory SQLite Project/Session/persisted user prompt, pre-dispatch warning ordering, interrupted lookup and SSE owner/turn scope), 4 selected auth guard contracts, 1 Owner CLI argument contract. Selected tests avoid the known inaccessible temporary-directory fixture. Actual Owner login/refresh, physical Desktop/MCP, invocation-bound HITL V2 and composed acceptance remain unverified on this candidate. No production source changes in this slice. R01/R04 remain PARTIAL; ENFORCED OFF, release HOLD.

### 2026-12-11 - R02/R06 streaming and Memory regression

Parent `09bd5fa9`, current uncommitted MP-03/04 candidate. Windows project venv, pytest scoped to `test_streaming_p0_regressions.py`, `test_ubq5b_provider_timeout_boundaries.py`, `test_p0_02_sse_disconnect_barriers.py`, `test_p0_02_direct_chat_terminal.py`, `test_p0_02_direct_commit_emission.py` and `test_ps_memory_selection_red.py`. Receipt `.test-runtime/r02-r06-worktree-09bd5fa9.xml` re-read: 24 total, 23 PASS, zero behavioral failures, 1 setup ERROR, zero skipped (10.634s; exit 1, original chunk `3984a7`). Streaming 5/5, provider timeout boundaries 3/3, SSE disconnect 3/3, DIRECT terminal 5/5, commit emission 5/5, Memory selection 2/3. `test_direct_memory_selection_current_revision_and_guard` did not execute because pytest setup encountered WinError 5 at `E:/DevCache/Temp/pytest-of-ADMIN`. Evidence covers architecture and simulated transport behavior; actual provider, file-backed Memory and composed restart remain unverified on this candidate. Prior checkpoint update was interrupted by compaction before execution. R02/R06 remain PARTIAL, ENFORCED OFF, release HOLD.

### 2026-12-11 - R07 Desktop regression on current worktree

Branch `development/personal-20261210`, parent `09bd5fa9` with uncommitted MP-03/04 changes listed by `git status --short`. Project venv, Windows, `python -m pytest -q cl/tests --junitxml=.test-runtime/r07-desktop-worktree-09bd5fa9.xml -p no:cacheprovider`: 469 collected, 346 PASS, 24 FAIL, 99 ERROR, zero skipped (21.77s; exit 1, chunk `59f565`). JUnit inspected: all 99 setup errors are WinError 5 on `E:/DevCache/Temp/pytest-of-ADMIN`; 21 failures report SQLite unable to open database file (2 auth and 19 pending-resume cases); 3 failures are real MCP fixture registration. Independent diagnostic of MCP cp1252 startup with live INFO log: 1 FAIL (1.12s), chunk `97f89d`, `.test-runtime/r07-mcp-diagnostic-09bd5fa9.xml`; both synthetic servers report `PermissionError, phase=NEGOTIATING`. Exact failing OS operation is not established by that sanitized log. No application defect established from these environment-limited failures; full Desktop regression remains FAIL/incomplete, no assertions changed. `git diff --name-only 379b33fa -- cl` shows two Desktop runtime files changed since the historical 469/469 candidate; old receipt cannot certify current candidate. `git diff --check` PASS. Next obtain an authorized test environment with working SQLite/temp and subprocess permissions for full regression; retain MP-03 file-backed and MP-04 F2 gates, AGENT Memory CLOSED, ENFORCED OFF, release HOLD.

### 2026-12-11 - MP-03 SQLite diagnostic and MP-04 F2 outstanding

Parent `09bd5fa9`, uncommitted candidate. MP-03 diagnostic: added a temporary in-memory variant while preserving the file-backed oracle. Actual run: 1 FAIL (3.40s), `.test-runtime/mp03-real-sql-memory-09bd5fa9.xml`, chunk `e684a9`. The accepted execution encountered `LEASE_RENEW_UNAVAILABLE`, caused by `MemoryAdmissionTransactionError` in the SQLite shared-connection ownership guard during heartbeat renewal. The reused UAR fixture renews every 0.01s and normally uses a file-backed database. This diagnostic does not establish file-backed behavior or a production defect. Removed the temporary variant and helper change; retained original file-backed test and transaction protection. File-backed proof remains NOT_RUN following the earlier temp-directory permission failure and rejected escalation. F2 synthetic durable-binding activation tests: created and consumed cases both behavioral RED (2 FAIL, 2.60s, `.test-runtime/mp04-f2-memory-red-behavior-09bd5fa9.xml`, prior chunk `f62f0b`). Prior attempted persistence.py patch was blocked by the platform with message `This tool call was blocked by OpenAI because we couldn't determine the safety status of the request.` No F2 production fix or GREEN established. These are synthetic inconsistent-state fixtures, not public ingress proof. Preserve AGENT Memory gate CLOSED; R01–R08 and applicable UAR acceptance incomplete; ENFORCED OFF, release HOLD.

### 2026-12-11 - MP-04 recovery planning and active Tool batch admission

Parent `09bd5fa9`, uncommitted candidate. F3-A validates selected Memory before consumed-handoff verification, budget start, Tool continuation or inference handoff. F1 checks the durable execution request before constructing a recovery plan; fresh F2 activation re-proves this plan. Synthetic RED selectors each failed because the expected typed rejection was absent. GREEN F3-A/F3-B and architecture: 50/50 PASS; combined F1/F3 regression: 71/71 PASS (2.08s, zero errors/skips), including both new cases. The 50 tests overlap the 71. JUnit receipts `.test-runtime/mp04-f3a-memory-red-09bd5fa9.xml`, `mp04-f3a-memory-green-09bd5fa9.xml`, `mp04-f1-memory-red-09bd5fa9.xml`, `mp04-f1-f3-memory-green-09bd5fa9.xml` inspected. Runtime SHA-256: recovery_execution.py `4a32a2088af2cc2c2de903d103a78c70c89f56c7777af60c950a934e7e7d945f`; recovery_planning.py `3f181d21f5a9d4c90e3415cc4ff50478fd26a429cc7dd35c25f6dcbd0c50e30c`. Public AGENT Memory remains closed. Scope is internal denial, not positive Memory recovery parity. F2 consumed replay skips fresh planning; atomic durable admission and missing-context-binding cases remain unverified. Real SQL integration test `test_ps_agent_memory_sql.py` remains unverified after prior temp-directory WinError 5 and escalation usage-limit rejection; SHA-256 `1c9f038429af7b0b40ccdfb396c89af1be2fb71ce71377cfaf0935df547c5f02`. No retry of denied escalation this turn. Next verify durable F2 and same-execution recovery binding, SQL behavior and public admission before expanding profile. R01–R08/UAR full candidate acceptance remains open, B4/PG01/release HOLD, ENFORCED OFF.

### 2026-12-11 - MP-03 fresh Agent Memory and MP-04 resume fencing

Parent 3c316351 plus prior dirty MP-03. Commit 26a76937 integrates internal, explicitly injected AgentMemoryBinding/PersonalMemorySelection only; no composition-root or public DTO/workflow changes. Fresh root only, scoped proof before durable execution; no tools in model request even if snapshot offers tools; tool-call response rejected before transcript/checkpoint; Memory pre-attempt guard preserves lease guard; canonical checkpoint uses original messages and actual empty tool list. Memory timeout auto-extension disabled. Resume shared preparation and durable row binding reject with RESUME_MEMORY_SELECTION_UNSUPPORTED; F3-B rejects with RECOVERY_MEMORY_SELECTION_UNSUPPORTED. RED 3/4 resume selectors reached activation sentinel (F3-B control PASS), GREEN 13/13 fresh/admission/resume, 3/3 resume regression including persisted-row oracle, 3/3 lease/checkpoint, 8/8 DIRECT/admission. Five JUnit verified: .test-runtime/mp04-3c316351-resume-red.xml (3 failures), mp03-mp04-3c316351-green.xml, mp04-3c316351-resume-regression.xml, mp03-3c316351-lease-regression.xml, mp03-3c316351-direct-regression.xml (27 total PASS). Fresh tests use isolated SQL and fake inference/Memory authority, persisted-row oracle reuses synthetic R7 store. First commit attempt TIMEOUT; verified unchanged HEAD/index, bounded retry committed. MP-02 public admission remains partial; MP-03 internal scoped PASS; MP-04 denial only, full recovery lineage/claim/fork/retry not proven; MP-05 scoped checkpoint isolation only. Next real PersonalMemorySelection with isolated SQL, verify canonical turn binding and persisted refs across all recovery constructors before activation. AGENT Memory public gate CLOSED, B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - MP-01 shared projection and MP-02 admission control evidence

Parent f85c45a9. d2ca43db extracts DirectChatRuntime's existing Memory projection to runtimes/context/memory_projection.py, project_memory_reference; immutable revision refs, separate projected messages, existing PersonalMemorySelection and provider retry guard. RED 2/2 missing-module contract, GREEN 2/2, DIRECT selection regression 3/3 including revoke before provider fallback, signed HTTP corrected lifecycle 1/1 PASS. JUnit .test-runtime/mp01-f85c45a9-{red,green,direct,http}.xml. 0676d8f0 adds pre-persistence ingress test (5/5 PASS, .test-runtime/mp02-d2ca43db-admission.xml): unsupported AGENT, missing authority, stale/rejected proof and outage deny before Session write; DIRECT proof succeeds with refs only. This is MP-02 control evidence, not Agent parity activation. Trace: six AgentExecutionContext.create recovery/admission reconstruction sites in persistence.py (900,1551,4787,7370,7588,7727); Workflow :882 builds request input. Fresh runtime :3176 and checkpoint :3244 separate inference requests; recovery :2416 uses durable ownership guard. Provider adapter/handler already compose both pre-attempt guards; preserve existing grant/lease fences. Next MP-02 positive Agent admission with server-owned durable reference identity, MP-03 fresh inference-only projection and no-tool response denial, MP-04 reconstruction/retry/fork/recovery authority, MP-05 canonical checkpoint isolation. Keep AGENT selection deny until combined proof. B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - R06 composed Memory storage restore

Parent 5d79c990. Test-only 7f7d90cb adds test_ps_memory_composed_restore.py, reusing existing synthetic Owner/CAS and committed ToolResult fixtures. One new dataset across storage engine reopen, corrected SQL/CAS bundle restore and revoked bundle restore; original digest, current revision, stale/revoked selection denial, integrity/FK, ToolResult and exact asset bytes verified. First 48s attempt timeout/no JUnit; independent rerun 1/1 PASS 28.80s, exit 0, verified .test-runtime/r06-5d79c990-memory-restore-reproof.xml. Not the historical Owner/MCP bundle (absent in main workspace), not real Gateway PID restart. No behavioral RED or application changes. Agent parity trace: DTO/workflow intentionally deny AGENT; fresh runtime.py:3176 uses context guard, recovery :2416 uses recovery guard; transcript and :3244 checkpoint persistence must exclude injected reference text. Next RED-first shared inference-only reference projection and combined guards, preserve current deny gate until fresh/recovery authority, no-tool and persistence tests pass. B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - R06 storage dependencies

Parent 542c54c1. Isolated project-venv tests, no application changes: test_ps_memory_state_migration.py 1/1 PASS (4.57s), additive migration preserves original record and refuses downgrade with revoked state. test_ps_f05_sql_cas_bundle_red.py::test_p005_red_full_personal_bundle_restores_sql_and_canonical_asset 1/1 PASS (28.09s), restores canonical SQL and asset bytes. JUnit .test-runtime/r06-542c54c1-{memory-migration,bundle}.xml verified zero failures/errors/skips. Separate datasets: no claim of composed Memory restore on earlier Owner/MCP chain. Next composed Memory restore/restart with same synthetic dataset, then Agent/Tool parity. B4/PG01/release HOLD, ENFORCED OFF, no push or deploy.


### 2026-12-11 - R06 bounded Server and corrected HTTP lifecycle

Parent 5398ed58; E:/assistant clean development branch. Project venv isolated SQLite. Import probe 13.234s; lifecycle 1/1 PASS (22.82s), readback 1/1 PASS (31.79s, call 19.67s), signed HTTP original 1/1 PASS (31.38s, setup 22.84s). Prior grouped 45s timeout likely bounded execution cost, not proven deadlock; prior exact stop point unknown. Receipts .test-runtime/r06-5398ed58-{lifecycle,readback,signed-http}.xml. Test-only a2bbf640 adds corrected revision signed HTTP case using existing helper: correction revision 1, original digest retained, stale reference refused with no inference/history, current correction used once, canonical history excludes correction, revoke revision 2 and readback denied. New case 1/1 PASS (24.36s); original selector rerun 1/1 PASS (24.26s). Receipts .test-runtime/r06-5398ed58-{corrected-http,original-http-reproof}.xml. No behavioral RED or application source changes. Same real-process composed dataset restart/restore still NOT_RUN, as are Agent Memory parity and physical Desktop/provider UAT. Next Memory migration/restore, then R03/R04/R07. Keep B4/PG01/release HOLD, ENFORCED OFF, no push/deploy/multi-channel.


### 2026-12-11 - Main Issue/CI reconciliation and R06 resume

Main 2eff71ab; E:/assistant, development/personal-20261210. All 14 open Issue bodies reviewed; scope-level source/evidence mapping, not full Alpha acceptance. No Issue/PR mutations.

| Issues | Personal disposition and evidence/gap |
|---|---|
| #649 | PARTIAL: scoped SQL/CAS restore and Memory migration tests; full historical DB integrity matrix unverified. |
| #652, #663 | PARTIAL: client_invocation_ledger.py, HITL/ledger tests and composed MCP approval/deny/restart; complete cross-OS lifecycle proof missing. |
| #653, #664 | PARTIAL: UAR/Skill/identity contracts and scoped tests; Agent Memory parity and mixed-client matrix open. |
| #656 | PARTIAL DOC: README, index, Personal roadmap and this ledger; independent review not proven. |
| #650, #661 | HOLD: OTP/logout source/tests present; distributed Redis/PG17 proof deferred, auth guarantees preserved. |
| #651, #662 | SECURITY_HOLD: portable baseline is not physical Native proof; no activation. |
| #655, #665 | BLOCKED: exact-main CI failed before pytest; full regression and release evidence missing. |
| #654, #657 | DEFERRED: expansion and historical Alpha execution order; retain technical obligations. |

Totals 6 PARTIAL / 4 HOLD / 2 BLOCKED / 2 DEFERRED; 0 closed. CI run 48593781017: Linux setup Python FAIL, Windows 2 dependency install FAIL, all tests skipped. Raw logs unavailable. fb2d7b84 fixes conflicting asyncpg 0.31/0.32 pins; direct-pin scan RED -> GREEN {}, full install/CI unverified. R06 Client 2/2 PASS on fb2d7b84, JUnit .test-runtime/r06-main-2eff71ab-client.xml. Server lifecycle/readback timeout 45s, no JUnit, matching test processes 0. Alembic heads timeout 12s. No behavioral RED established. Next bounded R06 selectors then composed restore and R03/R04/R07. B4/PG01/release HOLD, ENFORCED OFF, no multi-channel or live DB/provider. No push in this slice.


Candidate `add4e68132906c81b7b74fc948711825766ee9d4` reuses the ordered committed Tool batch before the renewable Task resume ACK. Thirty R7/resume tests and seven Tool loopback tests passed. Missing Tool dispatch remains outside the current leased ResumeClaim path. ENFORCED OFF and release HOLD. [Resume evidence](docs/personal_server/IMPLEMENTATION.md#dùng-lại-kết-quả-tool-đã-commit-khi-agent-task-tiếp-tục)

Candidate `4f2a34e219729d31de90f81de667d150f17b9b67` rechecks Server authority before a new leased Remote Tool enters the Desktop driver after HITL. Thirty-eight Agent and risk tests, 45 transport tests and 469 Desktop tests passed. Three SQLite/loopback root Task scenarios covered approval, grant revocation and lease expiry during HITL. The current Personal profile passed signed MCP approval/denial, restart and six WebView2 restore checks. Pending Tool continuation and invocation-bound HITL V2 consent remain open. ENFORCED OFF and release HOLD. [Server authority evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-quyền-server-ở-bước-cuối-sau-hitl)

Candidate `379b33faa49c53ceb7c64244cc89e0f94b9c4d77` validates current Desktop registration after HITL and before the local callable. The same SHA passed 469/469 Desktop, 49/49 scoped Server, 4/4 Memory and six WebView2 restore checks from the Personal loopback MCP approval and denial run. The prior 45/48 Server run isolated three cancellation fixture failures, and `9f53c65c` passed all five lifecycle cases after fixing the test renewal handoff. [Desktop and cancellation evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-lại-đăng-ký-tool-trên-desktop-sau-hitl)

Candidate `d8ee710b2d16cbbe8578b2590cfad32743989751` binds the experimental Task's first Tool send to the current runner, grant, saved ToolCall and quota receipt. The preceding `2a0b0448` passed 15 SQLite accounting checks. On `d8ee710b`, MCP/HITL approval and denial, warning readback across restart, six WebView2 restore checks and 463 Desktop regressions passed. Tool continuation and Server authority at the Client driver boundary after HITL remain open. ENFORCED OFF and release HOLD. [Task Tool evidence](docs/personal_server/IMPLEMENTATION.md#quota-và-quyền-gửi-tool-của-task-có-lease)

Candidate `d5c1fd863f45749b228e751954c91868b2bb56ea` binds the experimental taskless Agent's initial Tool send to the live SQL lease and saved ToolCall. Fifty-seven scoped checks, two loopback TCP/WebSocket checks, Personal MCP/HITL and WebView2 restore passed. [Initial Tool dispatch evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-quyền-ngay-trước-lần-gửi-tool-mới)

Candidate `f24c86fd29d135d5d9ec668e9f2405afcb0e6d03` passed four signed Task API checks, five isolated PostgreSQL parity checks, and a two-process Personal loopback run that released an expired renewable root Task slot and returned `AGENT_EXECUTION_LEASE_EXPIRED` to the Owner. The preceding runtime candidate `64e37907` passed 29 SQLite recovery and release checks, including a resumed delegated fork and interruption before commit. The Task aggregate follows R8/R9 branch resolution. B4 novel Tool dispatch, remaining B5 parity and release remain open with ENFORCED OFF. [Task expiry evidence](docs/personal_server/IMPLEMENTATION.md#trả-suất-chạy-khi-lease-gia-hạn-của-agent-task-hết-hạn)

The selected R01–R06 matrix passed 71 tests on `f08c5c73`, with two skips where Windows denied symlink creation. The difference from `f24c86fd` is the Task readback fixture. Full Server acceptance remains open. [JUnit](.test-runtime/goal-personal-source-20261209-validation/.test-runtime/candidate-f08c5c73-personal-r01-r06-regression-20261209.xml)

Frozen runtime candidate `47ade18710a2826c9c8955751a0274af3ba49d2f` terminalizes an expired renewable taskless chat once and retains its authority receipt. A two-process Personal loopback run verified SQLite recovery and both listener shutdowns. Lease and recovery regressions passed 52/52, Desktop passed 463/463, and the composed MCP/HITL, SQL/CAS and WebView2 readback passed on the same SHA using a synthetic dataset. The preceding test-only commit `08063864` passed 9 workflow and diagnostic regressions. [Recovery, Desktop and composed evidence](docs/personal_server/IMPLEMENTATION.md#kết-thúc-chat-không-gắn-task-khi-lease-hết-hạn)

Test-only candidates `b4837f64` and `ce75f09a` passed 13 checkpoint and recovery checks and three source-contract checks respectively. `b4837f64` also passed 13 WebView2 Memory checks, Memory bundle readback, and the two-process Personal Task cancellation and capacity check. [Memory evidence](docs/personal_server/IMPLEMENTATION.md#memory-trên-webview2-sau-lượt-xử-lý-lease) · [R11 and R12 evidence](docs/personal_server/IMPLEMENTATION.md#đối-chiếu-phép-đo-checkpoint-và-kiểm-tra-r12)

Candidate `50417c9ad50611f6afe03d43b99ef892a8d0f39a` verifies recovery authority at the WebSocket send boundary and preserves the outcome of earlier Tool attempts. It passed 72 transport and recovery checks and 9 separate TCP/WebSocket and SQLite checks. New Tool dispatch on the experimental leased Agent path and release remain on HOLD. [WebSocket and Server evidence](docs/personal_server/IMPLEMENTATION.md#khôi-phục-tool-qua-websocket-và-kết-quả-server-diện-rộng)

Candidate `6a90959f867a42c372b804c22dd29bb4ee3fbf6e` passed 20 scoped checks for the Provider pre-send authority of the experimental leased Agent paths. A separate WebView2 loopback smoke passed six checks for the current Personal profile with the mock Provider. [Lease and Provider evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-lease-agent-tại-lần-gửi-provider)

Candidate `a7046a039a108a159214efecb413a6e57794fbc3` passed 79 scoped Provider, SSE, WebSocket, retry, cleanup and migration checks. The Provider event path preserves 504, turn correlation and typed timeout metadata. A failure to record Event Bus diagnostics preserves the original handler error. [Transport and migration evidence](docs/personal_server/IMPLEMENTATION.md#timeout-provider-và-lỗi-ghi-chẩn-đoán)

Operational candidate `c2e9da61f7bf58fc28e774a5cf36918bf6fde08e` passed 62 bootstrap and risk checks, six Agent admission checks, 463 Desktop regressions and the loopback MCP/HITL, restart, SQL/CAS and WebView2 restore. Separate process tests confirmed Owner cancellation releases an interrupted Task slot, and Memory revocation and provenance survive restart and restore. The broad Server verdict and remaining UAR gates keep release at HOLD. [Personal bootstrap and operation evidence](docs/personal_server/IMPLEMENTATION.md#khởi-tạo-profile-qua-application-factory)

The broad Server rerun on `c2e9da61` finished with 2,209 passes and 48 failures across 2,257 architecture and Memory transport checks. Every failed test ID also failed on `1e9464a4`. [JUnit](.test-runtime/goal-personal-source-20261208-skill/.test-runtime/candidate-c2e9da61-architecture-memory-20261209.xml)

Candidate `ed2fb85bcdb7a4456c9d293f927bc9a438cf4589` preserves the pinned Coordinator files on Windows. Its 94 scoped tests passed, including 18 cases reported failing on `1e9464a4`. [Windows policy evidence](docs/personal_server/IMPLEMENTATION.md#bảo-toàn-sha-256-của-agent-mặc-định-trên-windows)

Candidate `153749f0d84f15026e40cb84a3e1d7564be87361` passed 44 scoped tests, 463 Desktop regressions and the composed loopback MCP/HITL, restart, SQL/CAS and WebView2 restore. The restored dataset included the synthetic Gemini turn from `b66227f6`. `cb7f56af` removes a repeated Task lock during Fork, Retry and Aggregate activation and passed 66 scoped tests. [Candidate evidence](docs/personal_server/IMPLEMENTATION.md#kích-hoạt-nhánh-task-và-kiểm-chứng-agent-cùng-asset)

Candidate `a088b18627f66b2e15fbfbce5a0d5dbc6e714f57` rechecks bound DIRECT Skill instructions before Provider attempts and preserves authorized Asset projection. The clean checkout passed 54 focused tests for Skill, Asset, Provider recovery, Memory and offline behavior. [Skill guard evidence](docs/personal_server/IMPLEMENTATION.md#kiểm-quyền-skill-tại-điểm-gửi-provider-trên-a088b186)

Candidate `1e9464a4ec2bdcec287cdc9d7b0c19cbd3988478` adds warnings derived from the durable prompt of an owned Agent Task. It passed 40 focused tests and a signed loopback MCP proof. The warning was already available during HITL and persisted across restart. The broader composed run and B3 SQLite batches are recorded on its predecessor `b66227f6`. [Task prompt evidence](docs/personal_server/IMPLEMENTATION.md#quy-định-từ-lời-nhắc-agent-task-trên-1e9464a4)

The same candidate has a physical WebView2 receipt for Memory read, correction, single-turn selection, stale revision rejection, revocation and cold readback. SQLite retained both the immutable source and revocation state. [R06 proof](docs/personal_server/IMPLEMENTATION.md#vòng-đời-memory-trên-webview2)

On `b66227f6`, the SQLite B3 matrix finished with 191 verified passes across the exact-revision seed and 22 completed batches. The three previously held selectors remain without a verdict. On `1e9464a4`, PostgreSQL B3 passed 73/73 and the test cluster stopped. The Server architecture and Memory transport run passed 2,173 of 2,257, leaving 84 failures for R07 triage. [Final B3 SQLite receipt](.test-runtime/goal-personal-source-20261208-v2/.test-runtime/candidate-b66227f6-b3-matrix-20261208/progress.json) · [Server and PostgreSQL evidence](docs/personal_server/IMPLEMENTATION.md#hồi-quy-server-và-postgresql-trên-1e9464a4)

Personal Server candidate `b66227f6d5fd534d6c16153f2bf4a3a10d055e3b` records Tool risk warnings against active capability attempts for the Owner's Task detail and Agent Studio. It passed 19 targeted tests, 463/463 Desktop tests and a same-commit chain from Gemini/WebView2 through SQLite/CAS restore and MCP stdio HITL. Both approval branches exposed their warning during confirmation, after restart and in Agent Studio on the restored bundle. SQLite B3, remaining UAR parity, full Server regression, independent review and Owner acceptance still gate release. ENFORCED is OFF and release is HOLD. [Implementation and evidence](docs/personal_server/IMPLEMENTATION.md) · [Acceptance matrix](docs/personal_server/ACCEPTANCE.md)

Earlier evidence on `4249ae9a` includes 66 focused Personal tests and WebView2 restore readback. The terminal Task error changes on `d10ae929` have 49 scoped regressions plus a signed TCP/SQLite receipt. PostgreSQL B3 passed 73/73 on `96478e00`. [Evidence by commit](docs/personal_server/IMPLEMENTATION.md)

Owner request: "ban thuc hien cac chuoi cong viec tu kiem tra sua loi, va phat trien di dung tu dung lai tai moi buoc nua" (continuous local development, testing and fixing).
Goal: functional single-Owner personal server, not multi-user expansion or release certification. Autonomous local development authorized by [Owner decision](docs/checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md).

**Current Owner direction (2026-12-03):** eliminate independent online DIRECT runtime and converge on existing AgentRuntime. [UAR ADR-003](docs/agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) / [UAR-00 checkpoint](docs/checkpoints/current/AOS2_UAR_ARCHITECTURE_REVIEW_20261203.md). **UAR-01A:** [Agent Chat foundation checkpoint](docs/checkpoints/current/AOS2_UAR01A_AGENT_CHAT_FOUNDATION_20261203.md) — 9 RED→GREEN, 114 confirmed PASS across completed runs (one expanded run timed out; standalone legacy fixture import-order failure noted). Opt-in selection/admission implemented, default OFF. **UAR-01B1:** [Fresh lease checkpoint](docs/checkpoints/current/AOS2_UAR01B1_FRESH_LEASE_FOUNDATION_20261203.md) — atomic taskless lease, renewable SQL fence and cooperative heartbeat, 14 new tests + 40 regression PASS. Runtime activation HOLD. **UAR-01B2:** [Runtime lease integration](docs/checkpoints/current/AOS2_UAR01B2_RUNTIME_LEASE_INTEGRATION_20261203.md) — 14 new + 54 core regression PASS; additional 20 PASS, 3 fixture FAIL and rerun timeout. Internal root-taskless injection only; no activation. **UAR-01B3:** [Persistence fencing checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PERSISTENCE_FENCING_20261203.md) — 19 new + 68 core regression PASS; 12 additional PASS, 7 fixture FAIL, expanded rerun incomplete. Main activation HOLD. **B3 raw writer slice:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_WRITER_AUTHORITY_20261204.md) — 11 new behavioral RED→GREEN; fresh raw writes, exact WAITING replay and unowned continuation CAS predicates. **Renewable Task admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_ADMISSION_20261205.md) — 5 new scoped PASS; atomic root capacity/lease/reservations, exact replay without second runner authority, scoped renewal. **Renewable Task finish/WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_TASK_FINISH_20261205.md) — 7 new contract RED→GREEN + 35 regression PASS; atomic release receipt and normalized checkpoint. **Renewable ResumeClaim SQL:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RENEWABLE_RESUME_CLAIM_20261205.md) — 4 new + 10 regression PASS; next generation, capacity and claim CAS in one UoW, replay no runner authority. **Lineage activation/release:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LINEAGE_ACTIVATION_20261206.md) — 3 RED→GREEN plus actual delegated Fork PASS; scoped SQL only. **Marked-source admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_MARKED_SOURCE_20261206.md) — 2 RED→GREEN, Fork control PASS, 2 negative + 19 regression PASS. **Marked Retry chain:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_MARKED_RETRY_CHAIN_20261206.md) — marker-only Fork seed fingerprint and identity-only Retry replay 2 RED→GREEN + 10 regression PASS. **Descendant WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DESCENDANT_WAITING_20261206.md) — 4 RED→GREEN, 1 rollback + 8 root regression PASS. **Lineage-aware ResumeClaim:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DESCENDANT_RESUME_CLAIM_20261206.md) — 3 RED→GREEN + 2 controls + 4 root regression PASS. **Exact resume receipt:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXACT_RESUME_RECEIPT_20261206.md) — 2 RED→GREEN + 9 regression PASS. **Task projection/writer lease fencing:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_TASK_PROJECTION_FENCE_20261206.md) — 6 RED→GREEN, 9 new + 7 regression PASS (split rerun after timeout); raw outcome/snapshot authority remains open. **Raw R6 outcome/identity:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_R6_OUTCOME_20261206.md) — 8 RED→GREEN + 4 regression PASS. **Pending snapshot authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PENDING_SNAPSHOT_20261206.md) — 3 RED→GREEN + 1 positive + 2 regression PASS. **Released resume reproof:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RELEASED_RESUME_REPROOF_20261206.md) — 2 RED→GREEN (clean exit 0), 6 regression PASS markers (Host timeout after pytest summary). **Owned Task runtime runner:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_OWNED_RUNTIME_HANDOFF_20261206.md) — 7 RED→GREEN + 2 controls + 14 taskless regression PASS; **Durable single-use runner:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_SINGLE_USE_RUNNER_20261206.md) — 4 new + 9 owned runtime regression PASS; **Owned pre-start:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_OWNED_PRESTART_HANDOFF_20261206.md) — 5 new + 19 supervisor/R7-G regression PASS; **Inference/usage fencing:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_INFERENCE_ACCOUNTING_FENCE_20261206.md) — 3 new + 9 runtime regression PASS; R5-B rerun 9 PASS with canonical model registration; **Owned ResumeClaim pre-ACK:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RESUME_PREACK_20261206.md) — 4 new + 13 R7 regression PASS; **Root runtime admission:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ROOT_RUNTIME_ADMISSION_20261206.md) — 5 new + 10 regression PASS; **Exact context seed:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXACT_CONTEXT_SEED_20261206.md) — 6 scoped PASS; expanded SQL run timeout; **Direct preparation authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_DIRECT_PREPARATION_AUTHORITY_20261206.md) — 4 new + 38 architecture/B2 regression PASS; expanded SQL jobs timed out; **Immutable seed receipt:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_IMMUTABLE_RUNNER_SEED_20261206.md) — 5 new + 4 regression PASS; **Runner principal snapshot:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RUNNER_PRINCIPAL_SNAPSHOT_20261206.md) — 5 new + 9 root/pre-ACK regression PASS; **Runtime-local preparation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LOCAL_PREPARATION_OWNERSHIP_20261206.md) — 5 new PASS; pre-ACK cancellation SQLite lock observed, isolated rerun PASS; **Heartbeat drain:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_HEARTBEAT_DRAIN_20261206.md) — 2 new + 4 regression PASS; **Awaited preparation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_AWAITED_PREPARATION_20261206.md) — 3 new + 4 regression PASS; **Live grant revalidation:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LIVE_GRANT_REVALIDATION_20261206.md) — 8 new + 12 regression PASS; **Compensation claim:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_COMPENSATION_CLAIM_20261206.md) — 3 new + 19 regression PASS (11 additional on b69a3893); **Post-inference grant:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POST_INFERENCE_GRANT_20261206.md) — 2 new PASS; **Runtime publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RESULT_PUBLICATION_20261206.md) — 3 new + 3 regression PASS; **Explicit fixture authority:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_EXPLICIT_FIXTURE_AUTHORITY_20261206.md) — 3 new + 3 regression PASS; **Regression matrix:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_REGRESSION_MATRIX_20261206.md) — 189/189 frozen-source regression PASS (41 files, 0 pending); **Claimed runner raw publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RAW_PUBLICATION_PARITY_20261206.md) — 7 new + 9 regression PASS; **Publication payload proof:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_PUBLICATION_PAYLOAD_BINDING_20261206.md) — 2 new + 12 regression PASS; **Root preclaim publication:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ROOT_PRECLAIM_PUBLICATION_20261206.md) — 2 new + 4 regression PASS; **Admission publication mode:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_ADMISSION_PUBLICATION_MODE_20261206.md) — 6 new + 9 regression PASS; **Retry replay correction:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_RETRY_REPLAY_AUTHORITY_NORMALIZATION_20261206.md) — 2 RED to GREEN + 5 regression PASS; **Historical WAITING:** [Checkpoint](docs/checkpoints/current/AOS2_UAR01B3_HISTORICAL_WAITING_MODE_20261206.md) - 2 RED to GREEN + 10 regression PASS; supplemental R9-C 6/6 PASS. **Frozen regression:** 6d88ea44, 191/191 PASS. **Post-commit result grant:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POST_COMMIT_RESULT_GRANT_20261206.md) - 2 RED to GREEN + 1 control + 6 regression PASS. **PostgreSQL:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_POSTGRES_RENEWABLE_PARITY_20261206.md) - 4/4 scoped renewable SQL parity PASS, cluster cleanup verified. **Transport/PG grant:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_TRANSPORT_PG_GRANT_20261206.md) - ASGI and TCP each 2 RED to GREEN + 2 controls PASS; 13 regression PASS; PG grant/epoch/lock-order scoped 6/6 PASS, cleanup verified. **Cross-path/transport acceptance:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_CROSS_PATH_TRANSPORT_20261207.md) - 12 behavioral RED to GREEN across lock upgrade and egress; PG grant/TCP 13/13, transport 51/51, current SQLite 13/194 PASS. **R12/ABA/live egress:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_R12_ABA_LIVE_EGRESS_20261207.md) - 8 behavioral RED to GREEN, PG/TCP 53/53, transport 61/61, SQLite 23/194 PASS at 3da9674a. **Lineage/ResumeClaim ABA and recovery:** [checkpoint](docs/checkpoints/current/AOS2_UAR01B3_LINEAGE_RESUME_EPOCH_RECOVERY_20261207.md) - 11 behavioral RED to GREEN including 3 descendant, 3 resume, 5 capacity; PG/TCP 70/70, transport 61/61 on 24128acf. **Next:** complete superseding frozen-source regression after [grant organization continuity](docs/checkpoints/current/AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md): 3 behavioral RED to GREEN, 24/73 PG scoped PASS (49 without verdict after full-run timeout), transport 63/63, SQLite 191/194 PASS (3 without confirmed verdict); split PG serially and finish SQLite on 0167ddc2; historical 24128acf SQLite 194/194, PG/TCP 70/70, transport 61/61 preserved. Historical Alembic-head assertion outside matrix; keep B4 HOLD; B4/B5 before activation; ENFORCED OFF. UAR-02..08 pending. The PS backlog below is carry-forward, not current execution order; MCP structured result, Skill revoke, replay migrate to UAR-03. No source changes in UAR-00.

**Owner-approved ADR-004 extension:** [Goal / Risk / HITL V2](docs/agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) / [checkpoint](docs/checkpoints/current/AOS2_ADR004_GOAL_RISK_HITL_20261203.md). Persistent Session Goals, Agent/User CRUD and evidence, advisory scanner, versioned restrictions, L1 always ask / L2 MEDIUM+ or UNKNOWN / L3 scoped opt-in no risk-based prompt. UAR-02A/B and UAR-03A/B/C pending; UAR-01B3 remains PARTIAL; finish remaining B3 gates first. ADR-004 implementation not started; no authority bypass.

| Priority | Action | State / acceptance |
|---|---|---|
| 1 | PS-04 Capability/Tool/MCP/HITL | IN_PROGRESS: MCP error 26 PASS; transport expiry/reconnect 35 PASS; WS ownership/cleanup 16 PASS; HITL cancel 28 PASS + TCP/SQLite approve/deny 3 PASS; next MCP structured result, Skill revoke and replay; automatic ClientRuntime reconnect unverified |
| 2 | PS-02 Provider Runtime | PARTIAL: shared Model/File/Embedding dispatcher cleanup 31 PASS; actual provider, publication deadline/work cancellation and direct error gaps remain |
| 3 | PS-01 Recovery | PARTIAL: cold start/cancel, H1-A expired lease scoped PASS; fresh execution lease/heartbeat and uncertain invocation recovery open |
| 4 | Session/Execution persistence | SCOPED PASS: fdaa43d8, d7c9f9dc; taskless provenance and history bounds open |
| 5 | PS-03 Context/Memory | PARTIAL: Client selection 56 PASS; signed HTTP canonical turn 1 PASS; physical WebView/Provider and expanded bounds/races deferred to composed acceptance |
| 6 | PS-05 through PS-07 | Storage, Client, composed acceptance |

Latest verified slices: e9bc75b0 physical expiry/explicit reconnect 35 PASS; a63b30e2 WS registration ownership and exceptional cleanup 16 PASS. Automatic ClientRuntime reconnect probe timed out; prior connection and HITL evidence retained. Counts overlap; no pending jobs. No physical WebView/actual Provider/live migration.
Next action does not authorize live DB migration, push, merge, deploy, external Provider request or ENFORCED change. Preserve historical evidence and source; local commit per slice.

## Current entry points
- [Active roadmap and Goal Ledger](docs/checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md)
- [PS-00 baseline](docs/checkpoints/current/PS_COMPLETE_V1_PS00_BASELINE_20261124.md)
- [Owner objective](docs/checkpoints/current/PROJECT_PERSONAL_SERVER_FIRST_20261119.md)
- [P1-08C Phase A RED](docs/checkpoints/current/PS_P1_08C_A_TASK_AUTHORITY_RED_20261124.md)

- [PS-01.01 and PS-02.01 continuation](docs/checkpoints/current/PS_COMPLETE_V1_CONTINUATION_20261125.md)

- [Signed HTTP RED and embedding regression](docs/checkpoints/current/PS_COMPLETE_V1_SIGNED_HTTP_RED_20261125.md)

- [Owner development authority](docs/checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_AUTHORITY_20261125.md)

- [Development fixes and test evidence](docs/checkpoints/current/PS_COMPLETE_V1_DEVELOPMENT_FIXES_20261125.md)

- [Cancel authority and compatibility](docs/checkpoints/current/PS_COMPLETE_V1_CANCEL_AUTHORITY_20261125.md)

- [Start/Execute admission](docs/checkpoints/current/PS_COMPLETE_V1_START_ADMISSION_20261125.md)

- [Start verification and branch authority](docs/checkpoints/current/PS_COMPLETE_V1_BRANCH_AUTHORITY_20261125.md)

- [Branch verification and Fork/Retry scope](docs/checkpoints/current/PS_COMPLETE_V1_FORK_RETRY_SCOPE_20261125.md)

- [Branch activation Owner authority](docs/checkpoints/current/PS_COMPLETE_V1_BRANCH_ACTIVATION_20261125.md)

- [Agent version selection foundation](docs/checkpoints/current/PS_COMPLETE_V1_AGENT_SELECTION_20261125.md)

- [Explicit selected Task admission](docs/checkpoints/current/PS_COMPLETE_V1_SELECTED_TASK_ADMISSION_20261125.md)

- [Physical Agent Disable and Session Join](docs/checkpoints/current/PS_COMPLETE_V1_PHYSICAL_AGENT_DISABLE_20261125.md)

- [Chat and Capability Agent disable](docs/checkpoints/current/PS_COMPLETE_V1_AGENT_EXECUTION_DISABLE_20261125.md)

- [Cold Task start and Session restore](docs/checkpoints/current/PS_COMPLETE_V1_COLD_TASK_START_20261125.md)

- [Durable lifecycle chain](docs/checkpoints/current/PS_COMPLETE_V1_DURABLE_LIFECYCLE_20261125.md)

- [Recovery and Provider egress](docs/checkpoints/current/PS_COMPLETE_V1_RECOVERY_PROVIDER_EGRESS_20261125.md)

- [Provider public errors and Gemini file operations](docs/checkpoints/current/PS_COMPLETE_V1_PROVIDER_ERRORS_FILES_20261125.md)

- [Dispatcher and Memory readback](docs/checkpoints/current/PS_COMPLETE_V1_DISPATCH_MEMORY_READ_20261125.md)

- [Memory lifecycle and Client management](docs/checkpoints/current/PS_COMPLETE_V1_MEMORY_LIFECYCLE_CLIENT_20261203.md)

- [DIRECT Memory selection](docs/checkpoints/current/PS_COMPLETE_V1_MEMORY_SELECTION_20261203.md)

- [Client Memory selection and signed HTTP acceptance](docs/checkpoints/current/PS_COMPLETE_V1_CLIENT_MEMORY_SELECTION_20261203.md)

- [MCP tool result status](docs/checkpoints/current/PS_COMPLETE_V1_MCP_RESULT_STATUS_20261203.md)

- [Connection and HITL cleanup](docs/checkpoints/current/PS_COMPLETE_V1_CONNECTION_HITL_20261203.md)

- [WS expiry/reconnect and registration ownership](docs/checkpoints/current/PS_COMPLETE_V1_WS_RECONNECT_20261203.md)

## Prior PS handoff (carry-forward under UAR)
PS-00: source custody committed; documentation reconciliation and final Git readback.
PS-01.01: P1-08C Phase B; historical 13 FAIL/5 PASS; signed HTTP aggregate RED mismatch/orphan/inactive=200. Scoped read fix b6c71cf8; Cancel writer fix e5fc9752, 42 selected PASS. Start/execute and branch mutation/activation addressed in later slices below; residual SQL and transport checks remain.
PS-02.01: cleanup fix 4f45e25b; targeted GREEN. See continuation checkpoint.
PS-01.02: durable Start/Execute admission fixed at 4727fd0c, 7 selected PASS plus 2 follow-up PASS at 2e055848; branch writer 39feb998: 14 architecture PASS and 3 SQL denial PASS markers (suite timed out); Fork/Retry replay/consume scope 0bf56f2b: 21 architecture PASS + 1 real SQLite Fork positive/replay PASS; activation scope f5b9759c: 6 RED -> GREEN, 30 architecture PASS + 1 SQLite revoke/restore Fork PASS; next Agent lifecycle/versioning, residual branch SQL checks retained. PS-01.03: version selection SQL/API b6c91f1a, 19 selected PASS; selected root Task admission b5569cf4, 13 selected PASS; physical Agent disable/Session join 7075746f, 21 pre-Join + 10 final targeted PASS (overlap); Chat/Capability/Workflow admission 50e446f3, 4 RED -> GREEN, 93 selected PASS; cold Task start/Session restore 54ed9b07, 10 selected PASS; next interrupted execution and orphan RUNNING recovery, Session/Execution durable readback. Provider, Context/Memory, Capability, Storage, Client and integration remain open. Owner explicitly authorizes autonomous development within roadmap, no canonical Issue prerequisite; release gates unchanged.

Every work slice: inspect current source/authority, trace root cause, test, record exact evidence and gaps, update checkpoint, commit explicit paths locally, verify clean status. WIP is not release. No push/merge/deploy or ENFORCED activation implicit.

---

## Historical ledger (2026-11-17 and earlier)
The original ledger below is retained for provenance, not current priorities or authority.

# CHECK_POINT_ACTION — assistant Project Work Ledger

**Document role:** current local work ledger and handoff, not a release/Owner authority override.
**Repository:** boxs-51/assistant
**Historical source baseline:** main @ 858004fae17732f3b388383c28146c12b36ecdb9.
**Current audit branch baseline:** audit/repo-readiness-20261116 @ 6a542f45138df0ecf3fe74f6619d7ed4c8b23955; local main clean; origin/main not pushed.
**Date / timezone:** 2026-11-16 / Asia/Ho_Chi_Minh (calendar date only).
**Status:** DOCUMENTATION NORMALIZATION VERIFIED; PROJECT DEVELOPMENT READINESS = SCOPED PLANNING ONLY / PRODUCTION HOLD.

## 1. Current objective and scope

Normalize Agent Execution R14 through R0 evidence, close audit findings AUD-01..AUD-07 where authorized, and independently inspect the codebase and development gates. Keep old evidence immutable and preserve unrelated dirty files. This work is documentation/verification only; no production code, migration, service restart, merge, deployment or release was authorized here.

## 2. Source of truth and work rules

1. Confirm current user instruction, Git HEAD/upstream, Git dirty state and exact workspace.
2. Read current source, callers, data persistence and tests before proposing code changes. Trace backward from symptoms to entrypoints, dependencies and authority boundaries.
3. Reuse existing utilities and tests before introducing new ones. Scope each change, risk and rollback.
4. For development slices, alternate RED-first automated tests with real application/backend/transport acceptance evidence when applicable; never make historical CI a fresh PASS.
5. Keep test execution, independent review, code implementation, staging, merge and release as **separate decisions**. A green unit test is not the production exit gate.
6. Record failures with full selectors, environment, SHA, evidence and unresolved HOLD. Never publish credentials, signed URLs or local secret contents.
7. Update the affected phase record, current reconciliation, readiness audit and this ledger after every slice.
8. The retired Policy #85 / former Developer Harness is historical only (AGENT.md); do not reactivate it from old R13/R14 documents.
9. Protect pre-existing staged renames, README modifications and untracked AOS-2/Project Index work. No broad git add/restore/reset/commit.

## 3. Task and finding register

| ID | Work | Status | Evidence / gap |
|---|---|---|---|
| DOC-01 (AUD-01) | Full R14→R0 phase evidence overlays | DOC_FIXED | 15 phase pages with requirements, status, source-line SHA, reported tests and current gates; old sources unchanged |
| DOC-02 (AUD-02) | Strict historical status parsing | DOC_FIXED | No arbitrary status_code/data text treated as formal checkpoint status; unavailable claims marked NOT_EXTRACTED |
| DOC-03 (AUD-03) | Project Documentation Index navigation | DOC_FIXED | Index routes to checkpoint entry point and this ledger |
| DOC-04 (AUD-04) | Distinguish verification from exit | DOC_FIXED | R14 verification not comprehensive; overall exit HOLD |
| DOC-05 (AUD-05) | R0 plan vs phase artifact accounting | DOC_FIXED | R0: 1 R0 checkpoint + 1 shared R0–R2 plan; global unique corpus 130 |
| DOC-06 (AUD-06) | Git persistence of new docs | CLOSED_LOCAL | Checkpoints committed in 220638da, older docs in ab3d3ca; main clean, origin not pushed |
| DOC-07 (AUD-07) | Template escaping and date metadata | DOC_FIXED | Placeholders rendered as literal code; date and timezone explicitly distinguished |
| READY-01 | Code syntax inventory | PASS_STATIC_ONLY | 1018/1018 Git-tracked Python files parsed via ast.parse |
| READY-02 | Focused R9-H race check | PASS_SCOPED_ONLY | Windows venv: 1 passed in 18.96s; remaining SQLite races and PostgreSQL parity NOT_RUN |
| READY-03 | R14 architecture meta-check | PASS_SCOPED_ONLY | Windows venv: 1 passed in 1.26s; this does NOT execute 13 real fault boundaries |
| READY-04 | Full CI, restart, multiworker, PostgreSQL | HOLD / NOT_RUN | No fresh exact-HEAD CI or real composed backend proof |
| READY-05 | Project development readiness report | COMPLETED_SCOPED_AUDIT | See linked audit; not a full security/release certification |
| PRECOMMIT-01 | Checkpoint-only Git diff and dependency closure | COMMITTED / VERIFIED | Fixed two links; checkpoint commit 220638da (25 paths), previous-doc integration ab3d3ca (32 paths); snapshot validator RED then GREEN on new HEAD |
| AUDIT-REPO-01 | Repository audit and priority selection | AUDIT_COMPLETE / NO_FIX | Branch audit/repo-readiness-20261116; P1 priority R14-PG-01 real PostgreSQL Task/ResumeClaim parity; full R9-H matrix timeout |
| R14-PG-01 | RED-first PostgreSQL Task/ResumeClaim parity candidate | REAL_PG_SCOPED_PASS / COMPOSED_HOLD | PostgreSQL 18.7 on localhost in project venv: 30/30 PASS twice, 0 SKIP; SQLite R9-H 3 PASS; stopped/cleaned; no runtime change |
| R14-PG01-IA | Independent audit of 2f43e0f3 | SCOPED_PASS_WITH_LIMITS | Redacted PG receipt SHA verified, 6 SQL selectors PASS; fresh separate HITL/K1/K2 3 PASS, R7-J 1 PASS but in-process restart only |
| R14-COMP-02 | Composed SQL process restart + Agent HITL + K1/K2 | A1_REAL_PROCESS_SQL_PASS / A2_B_C_HOLD | Code commit 3878ab6d; real Windows S1/S2 PID + PostgreSQL durable state PASS, exact-SHA rerun 2/2 PASS in 13.90s; R7-J SQLite 1 PASS; runtime unchanged |
| R14-COMP02-IA | Independent Phase A audit of 3878ab6d + 3f3fce26 | A1_SCOPED_PASS / P1_CLEANUP_HOLD / A2_BLOCKED | Fresh PostgreSQL 2 PASS in 36.63s; PID/claim SQL receipt SHA verified; simulated server.wait timeout bypasses launcher cleanup; early launcher exit branch unguarded |
| R14-COMP02-P1-FIX | RED-first cleanup repair for Windows server/launcher PIDs | EXACT_SHA_TEST_GREEN / INDEPENDENT_REVIEW_PENDING / A2_NOT_OPENED | Commit f3a0fee5: Job Object ownership; 7 Windows fault PASS, real PostgreSQL 2 PASS/0 SKIP in 13.00s; PostgreSQL stop/port readback PASS; runtime unchanged |

## 4. History (non-destructive)

| Date | Event | Outcome |
|---|---|---|
| 2026-11-16 | Initial checkpoint system and R14 reconciliation created | Historical R14-E HOLD retained; reports uncommitted |
| 2026-11-16 | Navigation-only R14→R0 normalization | 130 sources linked; semantic audit found AUD-01..AUD-07 |
| 2026-11-16 | Evidence normalization and test audit | Full source-line register, roadmap gates and historical/fresh separation |
| 2026-11-16 | Windows current-HEAD focused tests | One R9-H selector and one R14 architecture selector passed; comprehensive gates remain HOLD |
| 2026-11-16 | Development readiness inspection | Static code, CI, dependency and Git scope reviewed; production exit not certified |
| 2026-11-16 | Postcommit validator RED to GREEN | Previous SHA-equality check falsely rejected 15 phase snapshots after docs-only commits. Ancestor/source-diff validation corrects it; R14 HOLD remains |
| 2026-11-16 | Precommit checkpoint scope review | Initial 31 dependencies traced; two direct links repaired, closure PASS; checkpoint and previous docs committed separately via isolated indexes |
| 2026-11-16 | Main cleanup and branch handoff | Three local commits 220638da, ab3d3ca, 6a542f45; clean main; audit/repo-readiness-20261116 opened; no push |
| 2026-11-16 | Scoped code/recovery audit | AST 1018 PASS, R14 architecture 6 PASS, R14-D E2E 1 PASS, focused R9-H 1 PASS; full 24-test job timed out, real PostgreSQL still NOT_RUN |
| 2026-11-16 | R14-PG-01 RED-first candidate | Initial safety guard RED (NameError), then 10 PASS. Five real PostgreSQL tests SKIP due absent isolated PG and driver; SQLite comparator 2 PASS. Runtime code untouched |
| 2026-11-16 | Independent PG01 test-harness audit | RED-first DDL scope and CI-required-backend guards corrected; deterministic ADOPT scan barrier added; 12 local PASS, 6 real PG SKIP; no source fix |
| 2026-11-16 | PG01 local backend preparation | No service/CLI/asyncpg. Added read-only preflight, exclusive advisory lock, dedicated port, limited DB owner role; 28 local PASS, 6 PG SKIP, strict readiness exit 2; no install |
| 2026-11-17 | Real PostgreSQL PG01 direct repo tests | E:\assistant\venv + asyncpg 0.31, portable PostgreSQL 18.7; RED 5 fixture/setup failures then 30/30 PASS twice with 0 SKIP; 3 SQLite R9-H PASS; server stopped and test DB/archive cleaned |
| 2026-11-17 | Independent PG01 audit and COMP02 planning | Audited archived receipt SHA and six SQL selectors; fresh HITL APPROVE/DENY + K1/K2 3/3 PASS, R7-J 1/1 PASS in 106.73s but same-process restart only; composed RED-first execution plan prepared |
| 2026-11-17 | COMP02 Phase A actual process SQL restart | S1/S2 actual Windows server PIDs, PostgreSQL Task/checkpoint/ResumeClaim rehydration; first RED exposed launcher PID mismatch, then 2 PASS with enhanced SQL/auth/cleanup witnesses; original R7-J SQLite 1 PASS |
| 2026-11-17 | COMP02 Phase A exact-commit rerun and cleanup | After commit 3878ab6d, fresh PG cluster 2 PASS in 13.90s, 0 SKIP; server stop readback and port free; temporary 48.6 MiB DB removed, sanitized receipt SHA-pinned |
| 2026-11-17 | Independent audit of COMP02 Phase A PID / SQL / cleanup | New clean PG 2 PASS in 36.63s and stop/port readback PASS. Fault-injected server.wait timeout bypassed launcher cleanup; early launcher-exit skipped subtree cleanup. Report P1 HOLD before A2, no runtime fix |
| 2026-11-17 | COMP02 Windows Job cleanup RED to GREEN | Suspended launcher assigned to kill-on-close Job before resume; 7 fault tests PASS, real PostgreSQL 2 PASS in 15.74s, R7-J SQLite 1 PASS; server stop and port readback PASS; no runtime source changed |
| 2026-11-17 | COMP02 P1 cleanup exact commit verification | Test helper commit f3a0fee5, 7 Win32 fault PASS, fresh PostgreSQL E2E 2 PASS in 13.00s; exit 0, stop readback and port free; 48.6 MiB DB removed, sanitized SHA evidence |

## 5. Next handoff and gates

**Documentation cleanup evidence:** separate isolated-index commits: `220638da2e222a8588f4cd4739f7316ea28c97e3` (checkpoint) and `ab3d3ca2ab44aef77afa02d819591f4fe1dd328d` (previous documents). Historical inventory is pinned to `858004fa`; documentation commits do not re-certify R14. Main status was confirmed clean before branching.

1. **P1 CLEANUP REVIEW GATE:** R14-COMP02-P1-FIX exact committed-SHA fault and PostgreSQL tests PASS. Conduct independent audit of owned Windows Job lifecycle and error-path cleanup, then consider A2. A2 remains NOT_OPENED.
2. **P1:** Revalidate #409 through full SQLite race matrix plus PostgreSQL Task/ResumeClaim parity, negative rollback and multiworker race evidence.
3. **P1:** Compose real server SQL restart + Agent HITL + K1/K2, prove safety and run Linux/Windows Architecture at exact approved HEAD.
4. **P1:** Independent review of current source/code/test/security evidence; record Owner decisions for production implementation and integration.
5. **P2:** For each new feature slice, open a dedicated checkpoint with source baseline, RED-first tests, real-world evidence, risk and rollback.

## 6. Documents

- [Checkpoint standards](docs/checkpoints/README.md)
- [R14→R0 evidence index](docs/checkpoints/tracks/AE_CHECKPOINT_INDEX.md)
- [R14 current reconciliation](docs/checkpoints/current/AE_R14_HEAD_RECONCILIATION_858004FA.md)
- [Project development readiness audit](docs/checkpoints/current/PROJECT_DEVELOPMENT_READINESS_AUDIT_858004FA.md)
- [Documentation remediation and independent audit](docs/checkpoints/current/DOCUMENTATION_REMEDIATION_AUDIT_858004FA.md)
- [Checkpoint verifier](docs/checkpoints/verify_checkpoint_docs.py)
- [Checkpoint-only precommit manifest](docs/checkpoints/current/CHECKPOINT_PRECOMMIT_MANIFEST_858004FA.md)
- Project Documentation Index: `docs/PROJECT_DOCUMENTATION_INDEX.md` (integrated separately in ab3d3ca; intentionally a non-clickable checkpoint-only reference).

- [Repository audit and development priority](docs/checkpoints/current/REPO_AUDIT_PRIORITIES_6A542F45.md)
- [R14-PG-01 test-first checkpoint](docs/checkpoints/current/AE_R14_PG01_RED_FIRST_426E3627.md)
- [R14-PG-01 Windows isolated PostgreSQL runbook](docs/checkpoints/current/AE_R14_PG01_LOCAL_POSTGRES_RUNBOOK.md)
- [R14-PG-01 real PostgreSQL receipts, RED to GREEN](docs/checkpoints/current/AE_R14_PG01_REAL_PG_20261117.md)
- [Independent audit of PG01 commit 2f43e0f3](docs/checkpoints/current/AE_R14_PG01_INDEPENDENT_AUDIT_2F43E0F3.md)
- [R14-COMP-02 RED-first process restart / HITL / K1-K2 plan](docs/checkpoints/current/AE_R14_COMP02_RED_FIRST_PLAN_2F43E0F3.md)
- [R14-COMP-02 Phase A real OS-process PostgreSQL evidence](docs/checkpoints/current/AE_R14_COMP02_PHASEA_REAL_OS_PG_20261117.md)
- [Independent R14-COMP-02 Phase A PID / SQL / cleanup audit](docs/checkpoints/current/AE_R14_COMP02_PHASEA_INDEPENDENT_AUDIT_3878AB6D_3F3FCE26.md)
- [R14-COMP-02 RED-first Windows Job cleanup P1 remediation](docs/checkpoints/current/AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md)
- Read-only environment preflight: tools/r14_pg01_preflight.py (project venv, --strict).

**Last change:** 2026-11-17; Windows Job Object cleanup P1 exact-SHA tests PASS; independent review pending, no A2, Main unchanged.


---

## 2026-12-10 — B5 marked renewable Task / active development handoff

**Active integration branch:** integration/personal-20261210; **frozen code/test source:** 1b269a29efd9d680c80758a7812a1a9081fd7e41.
**Development only:** B4 HOLD / ENFORCED OFF / RELEASE HOLD, no merge, push or deploy.
**Main E:/assistant:** untouched dirty WIP; saved Git-status SHA-256 matched before/after work.

- B5-E R12 expired marked Task takeover: c98bbb2d (exact transaction-local SQL lease/receipt/budget proof).
- B5-F1/F2 renewable recovery: 4652c7b7 (source authority and new marked runner claim/lease; grant-bound epoch still HOLD).
- B5-F3 physical Tool continuation: a85be804 (R6 terminal/reuse, TCP dispatch, receipt tamper and generation ABA guarded).
- B5 real worker PID death/restart: 1b269a29 (OS kill worker A, R12 takeover, independently restarted worker B, no second Tool charge).
- **Fresh 18/18 PASS, 0 FAIL/ERROR/SKIP on frozen source**, seven bounded serial SQLite batches. Evidence: docs/checkpoints/current/PS_B5_FINAL_ACCEPTANCE_20261210.md; XML .test-runtime/b5-final-acceptance-01.xml through -07.xml.
- **Still HOLD:** PostgreSQL parity; kill actual Uvicorn Gateway mid Tool frame; grant-epoch revoke/regrant reproof; full B3/B4 release matrix; cooperative R7-G RECOVERY without canonical R12-E receipt.

**Next checkpoint action:** bounded PostgreSQL RED-first and grant-epoch authority proof, then true Gateway-PID in-flight crash/reconnect before any B4 release proposal.

- B5 PostgreSQL parity prepared: 36b3b889; 5 preflight PASS, 8 PG cases SKIP/NOT_RUN (no dedicated PG backend).
- B5 bound grant-epoch: SQLite negative plus F2/F3 positive, 3/3 PASS; keep RECOVERY_GRANT_REPROOF_REQUIRED and B4 HOLD.
- Next: isolated PostgreSQL grant revoke/regrant ABA, in-flight Gateway PID crash, full B3/B4 regression.


## 2026-12-10 — B5 Gateway PID crash, physical R6 boundary

- Base: 3fd59e12; isolated integration branch; original main dirty tree protected.
- Real Uvicorn Gateway PID killed after client Tool effect/SQLite ledger terminal, before WebSocket terminal receipt. Fresh Gateway PID receives TERMINAL but R6 refuses RUNNING -> COMMITTED (correct HOLD).
- Test-only validated PID-death + existing lifecycle CAS yields WAITING/OUTCOME_UNKNOWN; third Gateway PID reconciles terminal, effect count still one. This is NOT production auto takeover.
- Frozen source scoped 3/3 PASS: .test-runtime/b5-gateway-pid-r6-crash-final.xml.
- Full details: docs/checkpoints/current/PS_B5_GATEWAY_PID_CRASH_R6_20261210.md.
- Next RED-first: authoritative R12-E expired Task receipt -> orphan R6 invocation CAS within a SQL transaction; duplicate, ABA, PG parity; B4 HOLD, ENFORCED OFF, RELEASE HOLD.

## 2026-12-10 - Unified B5 Gateway PID crash / R12-E to F1 hold
- Base cbe7cd27. Real Gateway PID dies after ClientInvocationLedger terminal, before receipt for the SAME B5 marked Task/R6 ToolCall.
- R12-E takeover succeeds with SQL recovery receipt and unchanged used_tool_calls; F1 correctly defers RECOVERY_RECONCILIATION_REQUIRED, so F2/F3 do not run on this orphan.
- Scoped tests: 3 TCP E2E PASS and 3 F1/F2/F3 clean-input controls PASS; no PG run or production edits.
- Checkpoint: docs/checkpoints/current/PS_B5_GATEWAY_PID_R12_E_F1_F2_F3_CHAIN_20261210.md.
- Next authority: bind orphan R6 CAS and terminal projection to R12-E expired Task receipt before F1; RED-first duplicates, ABA, rollback and PG parity. B4 HOLD / ENFORCED OFF / RELEASE HOLD.


## 2026-12-10 - Gateway post-terminal PID crash R12-E/F1/F2/F3 GREEN
- Parent c5fbed95. Real Gateway continues the same B5 R6 invocation over TCP; Tool effect and R6 terminal are committed while original renewable Task lease is still valid.
- Original runner projects canonical COMMITTED ToolResult via existing fresh-lease fence; Gateway PID is then killed. R12-E takes over expired Task, F1 finds no pending actions, F2 remints runner and F3 reuses both committed results; one Tool effect / no quota drift.
- Frozen source 3/3 PASS in .test-runtime/b5-gateway-pid-two-windows-final.xml, including pre-terminal R12-F1 HOLD and R6 Gateway PID crash control.
- Checkpoint: docs/checkpoints/current/PS_B5_GATEWAY_PID_POST_TERMINAL_FULL_CHAIN_20261210.md.
- Pre-terminal orphan R6 STILL HOLD: RECOVERY_RECONCILIATION_REQUIRED; no SQL-bound R12-E orphan reconciling/projection authority. B4 HOLD, ENFORCED OFF, RELEASE HOLD.

## 2026-12-10 - B5 orphan R6 receipt-scoped arm CAS
- Base c411016d; R12-E receipt + checkpoint + TaskBudget incarnation verified under SQL locks. RUNNING/IN_FLIGHT invocation + current RUNNING attempt CAS to WAITING/OUTCOME_UNKNOWN and FAILED marker, atomically.
- RED-first stale Gateway update_attempt overwritten FAILED marker; fixed with invocation serialization and terminal-attempt state CAS.
- Frozen 5/5 B5 arm/replay/ABA/rollback/stale writer PASS; R6 SQL lifecycle and Gateway crash 2/2 PASS.
- Checkpoint: docs/checkpoints/current/PS_B5_ORPHAN_R6_ARM_CAS_20261210.md. F1 still HOLD until R6 terminal + ToolResult committed by canonical SQL proof.

## 2026-12-10 — B5 canonical orphan R6 terminal
- Parent 75b0f5f8. Canonical originating-client read-only R6 probe through CapabilityRuntime, followed by a single R12-E receipt-fenced SQL transaction for terminal invocation CAS and COMMITTED AgentToolResult. Ordinary R6 terminal bypass is denied for orphan-marked attempts.
- Real Gateway A PID death before R6 receipt, Gateway B connects to same client ledger; explicit arm + terminal reconcile unlock F1/F2/F3 and reuse committed results with one Tool effect and no TaskBudget drift. Unarmed F1 remains HOLD.
- Frozen-source matrix: 14/14 PASS (3 Gateway E2E, 6 terminal positive/duplicate/ABA/rollback, 3 R6 regression, 2 arm CAS regression). No test Gateway workers left.
- Checkpoint: docs/checkpoints/current/PS_B5_ORPHAN_R6_ATOMIC_TERMINAL_20261210.md. PG01/CR-02 cross-process parity and automatic startup orchestration remain HOLD / NOT_RUN. B4 HOLD; ENFORCED OFF; RELEASE HOLD.

## 2026-12-10 - B5 marked Task startup takeover via existing H1-A
- Parent 9e3c1e3b. Reuse H1ARecoveryControlPlane and bounded D1 scanner; revived marked Task with consumed ResumeClaim proof and lease generation >1 enters canonical R12-E WAITING, not blanket FAILED. Initial renewable root and fresh taskless retain old H1-A terminal behavior.
- RED-first initial H1-A terminalization, narrowed after historical root regression; frozen JUnit 3/3 startup+legacy and 2/2 concurrent/rollback PASS.
- Checkpoint: docs/checkpoints/current/PS_B5_H1A_MARKED_STARTUP_TAKEOVER_20261210.md. Follow-on WAITING orphan R6 discovery and client-ready reconciliation still HOLD. B4 HOLD, ENFORCED OFF, no merge/deploy.

## 2026-12-10 - B5 H1-A WAITING orphan admission
- Parent 91b27e56. Same H1-A lifespan worker, bounded read-only ordered WAITING/RECOVERY pending R6 observations, then existing receipt-validated arm_marked_recovery_r6_orphan. No extra scheduler, no network Tool dispatch or terminal result.
- RED: startup failed to arm an eligible orphan R6 still RUNNING/IN_FLIGHT. GREEN: positive, two competing startup admissions, stale observation ABA fail-closed, and full single-start R12-E -> orphan R6 arm; 11/11 bounded scoped tests PASS across 4 JUnits.
- Checkpoint: docs/checkpoints/current/PS_B5_H1A_WAITING_R6_ORPHAN_ADMISSION_20261210.md; client-ready reconciliation still explicit, PG01 and CR-02 HOLD, ENFORCED OFF.

## 2026-12-10 - Personal Desktop client-ready R6 automatic reconciliation
- Personal-server-first, no multi-channel: complete Gateway PID crash/restart R12-E+H1-A arm, Desktop capability ACK -> original client ledger R6 read-only probe -> receipt-fenced SQL terminal+ToolResult COMMITTED, followed by F1/F2/F3 replay without Tool re-dispatch.
- RED first missing post-registration callback; fixed with bounded one-shot 16 probes per socket, single in-flight task, detached WebSocket receiver, exact user/client and connection generation fences. Socket replacement ABA RED->GREEN. Missing ledger stays F1 HOLD.
- Source-frozen 10/10 scoped PASS across TCP E2E, SQL origin isolation, WebSocket registration, R6 foreign principal and real R7-J TCP server restart regression.
- Checkpoint docs/checkpoints/current/PS_PERSONAL_CLIENT_READY_ORPHAN_AUTORECONCILE_20261210.md. PostgreSQL, CR-02, full personal UAT and B4 release HOLD. ENFORCED OFF.

## 2026-12-10 - Personal Windows WebSocket Unicode/log guard
- Parent 8716760b. RED: raw WebSocket frame logger leaked Owner Tool metadata and raised UnicodeEncodeError on cp1252; optional R7-H SQL failure logger.exception also killed registered socket on Windows stdout.
- Remove raw inbound frame logging; emit ASCII exception class only for R7-H waiting ticket, validation and B5 reconciliation boundaries. Keep SQL/auth/R6 authoritative behavior unchanged. Test worker no longer requires UTF-8 stdout workaround.
- Frozen 6/6 PASS (Unicode and R7-H optional failure 3; physical cp1252 two-Gateway E2E 2; R7-J restart 1). Checkpoint docs/checkpoints/current/PS_PERSONAL_WINDOWS_WS_UNICODE_LOG_GUARD_20261210.md.
- Personal Owner acceptance R01-R08, PostgreSQL/CR-02 and B4 release remain NOT_RUN/HOLD, ENFORCED OFF, no multi-channel.

## 2026-12-10 - Personal Server frozen P0 scoped smoke
- Head b353a17c; same-source scoped 12/12 P0 PASS: R01 startup/Owner, R02 Chat/Provider, R03 Task start/cold, R04 real Agent TCP, R05/R06 persistence/memory.
- Checkpoint docs/checkpoints/current/PS_PERSONAL_SERVER_P0_SCOPED_SMOKE_20261210.md. Full Owner WebView2/provider UAT, backup/restore, PG/CR-02 and broad B3/B4 remain HOLD/NOT_RUN; no multi-channel.

## 2026-12-10 - Personal Owner Tool/HITL and WAL backup-restore smoke
- Source 8d686652; 9/9 bounded PASS: real Client/Gateway Agent Tool HITL approve/deny, Owner login/history + Session Summary after SQLite restart, committed-WAL backup/restore/tamper refusal.
- Checkpoint: docs/checkpoints/current/PS_PERSONAL_R04_R05_OWNER_HITL_RESTORE_20261210.md. Full composed Owner UAT, PG01/CR-02, B3/B4/Compensation remains HOLD; no multi-channel.

- 2026-12-10 PG01 read-only preflight on 8969a14a: HOLD (asyncpg available, isolated DSN/opt-in missing, local pg_ctl/initdb/psql unavailable on PATH). No database contact, no DDL. Personal P0 further work stays SQLite/loopback; PG parity NOT_RUN. See PS_PERSONAL_R04_R05_OWNER_HITL_RESTORE_20261210.md.

## 2026-12-10 - Personal R01-R08 frozen-source scoped acceptance
- Parent 2e7b01c1, tree 8a29a13e: R01 3/3, R02 3/3, R03 1/1 real TCP server restart, R04 2/2 real WebSocket HITL approve/deny, R05 2/2 SQL/CAS bundle, R06 2/2 Owner Memory/HTTP summary, R07 5/5 cross-module and signed JWT HTTP; 18/18 selected PASS on same frozen source.
- No observed behavioral RED in these bounded tests, so no production source change. Checkpoint: docs/checkpoints/current/PS_PERSONAL_R01_R08_FROZEN_ACCEPTANCE_20261210.md with 7 JUnit paths, environment and exact open acceptance gates. R08 evidence commit only, not full final acceptance.
- Full composed Owner WebView2/Provider/MCP+restore UAT, broad B3/B4 failures, Compensation Claim, PG01/CR-02, U01-U15/GA01-GA14 remain HOLD/UNVERIFIED. Personal-server-first, B4 HOLD, ENFORCED OFF, no multi-channel, no merge/push/deploy.

## 2026-12-10 - R07 historical failure reconciliation / same-source reproof
- Historical c2e9da61 JUnit: 2209/2257 PASS and 48 FAIL in 24 modules. Compared exact test identifiers; current source 2e7b01c1 / parent checkpoint 13e457ac reproof: 5 former FAIL now 5/5 PASS (DLQ 2, foreign-session 2, duplicate Tool invocation 1), each with current JUnit.
- Remaining 43 historical tests current NOT_RUN; 18 HMAC V2 design RED and 5 S2 mixed-writer explicitly intentional RED at release HOLD must not be silently forced into Personal Server. Other 20 require triage. No current behavioral RED in checked cases; no production edits.
- Checkpoint docs/checkpoints/current/PS_PERSONAL_R07_HISTORICAL_FAILURE_TRIAGE_20261210.md. Continue Personal single-Owner R01-R08 composed acceptance, PG01/CR-02 and broad Server matrix before release. B4 HOLD, ENFORCED OFF.

## 2026-12-10 - Personal composed Owner/Gateway/Provider/Agent/MCP/SQL-CAS
- Parent 616529fd. Actual synthetic 5-Gateway-PID continuous lineage: Owner JWT + mock Provider chat + 2 Task -> restart -> SQL/CAS restore -> JWT Desktop capability registration, MCP stdio Tool + HITL approve/deny -> Task/warning readback and second SQL/CAS bundle. Both process harness receipts PASS on same source; 11 launcher/Gateway/MCP PIDs fully reaped.
- Independent verification: SQL integrity/foreign keys, ZIP CRC/SHA256 and Asset bytes; initial database 1 Owner/2 messages/2 Task, continuing database 1/2/4. Client Owner UI logic JUnit 3/3 PASS. Historical harness input bundle filename mismatch corrected only in ignored test copy. No production behavioral RED.
- Hidden WebView2 automation was blocked by tool safety gate before execution: UNVERIFIED, not product FAIL/PASS. Live Provider, composed Memory, complete B3/B4/PG01/CR-02 remain HOLD. Checkpoint docs/checkpoints/current/PS_PERSONAL_COMPOSED_OWNER_MOCK_MCP_20261210.md. B4 HOLD; ENFORCED OFF; no multi-channel, merge/push/deploy.

## 2026-12-10 - Personal composed R06 Summary continuity after MCP/HITL
- Parent 44121693 (documentation only), production source still 616529fd. Reuse exact Stage B synthetic Owner/MCP-HITL SQL/CAS bundle, run 3 new Gateway PIDs through authenticated Session Summary generate -> SQL readback after restart -> independent SQL/CAS restore/readback. Receipt PASS, source digest unchanged and four Task plus two chat messages and Asset bytes verified.
- Chained 3 ZIP bundle SHA256/CRC and SQLite integrity/FK checks PASS; all 17 test-owned Gateway/launcher/MCP PIDs absent after E2E. No production behavioral RED and no source edits. Checkpoint docs/checkpoints/current/PS_PERSONAL_COMPOSED_SUMMARY_R06_20261210.md.
- WebView2 physical automation safety BLOCKED/UNVERIFIED, live Provider and Owner Memory correction/revoke in this composed dataset still NOT_RUN; full R01-R08/PG01/CR-02/B3/B4 gates remain HOLD, ENFORCED OFF, no multi-channel.

## 2026-12-24 - MP-05 temporary tree regression reproof
- Candidate tree: `4b8dc865f1cafd14675205253403d3e65805239c`, materialized separately at `E:\DevCache\Temp\mp05-tree-4b8dc865f1cafd14-v2`; 10 candidate source paths over HEAD `8214987cafb3d463404ad3cf9fffc3385f4137c5`. Eight regression test files copied from the current worktree to preserve the exact dirty test cases.
- Serial regression result: **119/120 PASS, 1 FAIL, 0 ERROR, 0 SKIP**. Groups: Memory SQL 1/1; Context retry 27/27; Skill context 4/4; Skill contract v2 22/22; T9-E projection 20/20; R12-F1 20/21; R12-F2 10/10; R12-F3A 15/15.
- Behavioral RED: `test_r12_f1_selected_memory_rejects_before_recovery_plan` expected `RecoveryPlanRejected(RECOVERY_MEMORY_SELECTION_UNSUPPORTED)` but `RecoveryPlanningService.build_recovery_plan()` did not reject the `_server_memory_binding` on the loaded execution. Trace: `build_recovery_plan` -> `uow.agents.get_execution` -> `_validate_recovery_execution`; the planner has no Memory-binding fence before checkpoint/principal/lineage/safe-point work. The candidate's `recovery_planning.py` blob is identical to HEAD; existing Memory fences in activation (`persistence.py`) and execution (`recovery_execution.py`) are downstream and do not close F1 planning. The failing test was added in the dirty F1 test file; this is an exposed missing F1 guard, not a Skill guard regression.
- JUnit evidence: `E:\DevCache\Temp\mp05-tree-4b8dc865f1cafd14-v2\.test-runtime\mp05-120-rerun` (`01-memory-sql.xml` through `08-r12-f3a.xml`). First import-path-only attempt is excluded from the verdict; corrected run used candidate root + `se/src` on `PYTHONPATH`.
- No production source changes or source commit. Main HEAD remains `8214987cafb3d463404ad3cf9fffc3385f4137c5`; real Git index clean; 75 pre-existing dirty paths preserved. `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF` remain unchanged. Next: isolate and implement the missing F1 Memory guard RED-first in a separate candidate, then rerun the affected F1 set and full 120 matrix before any MP-05 source commit.

## 2026-12-24 - MP-05 F1 Memory recovery guard RED -> GREEN
- Continued only in isolated candidate `E:\DevCache\Temp\mp05-tree-4b8dc865f1cafd14-v2`; original MP-05 temporary index preserved. Created derived temporary index `E:\DevCache\Temp\mp05-index-f1guard-20261224` and source tree `b27553a10d1acb7c1a77ae80f9d6c7d313678194` (11 source paths: original 10 candidate files plus `se/src/runtimes/agent/recovery_planning.py`). No source commit.
- RCA: `AgentRecoveryPlanningService.build_recovery_plan()` loads execution and calls `_validate_recovery_execution()` before reading checkpoint. That validator omitted `_server_memory_binding` admission. Existing persistence/activation and recovery-execution fences use `RECOVERY_MEMORY_SELECTION_UNSUPPORTED`, but run downstream of F1 planning. F1 must reject selected Memory before checkpoint access, lineage reads, safe-point reconstruction or later recovery work.
- Candidate-only fix: `_validate_recovery_execution` now checks `"_server_memory_binding" in (getattr(execution, "request", None) or {})` and raises `RecoveryPlanRejected("RECOVERY_MEMORY_SELECTION_UNSUPPORTED", ...)`. `getattr` preserves compatibility for legacy/test execution records without `.request`. F1 test helper records checkpoint reads and asserts zero reads on rejection, retaining zero-commit and zero-runtime-resolve/reconcile assertions.
- RED: prior candidate full matrix `06-r12-f1` was 20/21 PASS; `test_r12_f1_selected_memory_rejects_before_recovery_plan` failed because expected `RecoveryPlanRejected` was not raised. First patch attempt exposed `SimpleNamespace` executions without `.request` (19 failures); after compatibility correction focused F1 passed 21/21 in 1.33s. JUnit `.test-runtime/mp05-f1-guard-rerun.xml`.
- Final updated-candidate regression: **120/120 PASS, 0 FAIL, 0 ERROR, 0 SKIP**. Groups/JUnit: Memory SQL 1/1 (`mp05-final-01-memory-sql.xml`); Context retry 27/27 (`mp05-final-02-context-retry.xml`); Skill context 4/4 (`mp05-final-03-skill-context.xml`); Skill contract v2 22/22 (`mp05-final-04-skill-contract-v2.xml`); T9-E projection 20/20 (`mp05-final-05-t9-e-projection.xml`); R12-F1 21/21 (`mp05-final-06-r12-f1.xml`); R12-F2 10/10 (`mp05-final-07-r12-f2.xml`); R12-F3A 15/15 (`mp05-final-08-r12-f3a.xml`). Context retry used actual path `tests/integration/test_ps_agent_context_retry.py`; initial wrong-path attempt (0 tests, pytest exit 4) excluded. Runs serial, unique basetemp.
- Candidate index `git diff --cached --check` PASS. Main repo unchanged: HEAD `8214987cafb3d463404ad3cf9fffc3385f4137c5`, real Git index clean, 75 dirty paths preserved. No main worktree production source edits, no source commit, push/merge/deploy. This is scoped candidate regression evidence; independent review and MP-05 commit gate remain outstanding. `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF` unchanged.

## 2026-12-24 - MP-05 personal review and source commit
- Personal review completed on candidate tree `b27553a10d1acb7c1a77ae80f9d6c7d313678194` (11 source paths). Reviewed all staged hunks and traced the Skill pre-attempt guard from assembler -> context adapter -> AgentRuntime -> InferenceRequest; verified provider lease guard is composed before Skill authority guard. Reviewed loader manifest/instruction revalidation, descriptor authorization and historical loaded Skill reproving. Reviewed Memory recovery planner -> durable activation/claim consume -> recovery execution fences. No critical/high-severity issue found in this personal review; no independent review was run, per instruction.
- Created isolated source commit `0313019f58ef6c116da6f918a529c82137d9068a`, tree `b27553a10d1acb7c1a77ae80f9d6c7d313678194`, parent `8214987cafb3d463404ad3cf9fffc3385f4137c5`, ref `mp-05/source-20261224`. Exactly 11 source paths; commit summary 157 insertions / 12 deletions. Commit is isolated on its own branch ref; `development/personal-20261210` was not advanced.
- Evidence carried forward: updated candidate serial regression 120/120 PASS, 0 FAIL/ERROR/SKIP; candidate `git diff --cached --check` PASS. Main HEAD remains `8214987cafb3d463404ad3cf9fffc3385f4137c5`; real index clean; 75 dirty paths preserved. No push/merge/deploy.
- Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`. Next: inspect MP-06 dependency/authority in canonical project notes before selecting the next slice; do not treat this source commit as release approval.

## 2026-12-24 - MP-05 integrated into main worktree; temporary worktree cleanup
- Advanced `development/personal-20261210` from `8214987cafb3d463404ad3cf9fffc3385f4137c5` to MP-05 source commit `0313019f58ef6c116da6f918a529c82137d9068a` using `git reset --mixed`; the worktree file contents were preserved and the real index is clean. Remaining unstaged/untracked work is now 69 paths; no dirty content was staged or committed by this operation.
- Removed only the registered temporary worktree `E:\\DevCache\\Temp\\mp05-tree-3301357b`. Before removal, preserved its exact dirty tracked/untracked snapshot in archive commit `be7e575a776e11f55ad17cc7a1a02a1f18498435` under `refs/archive/mp05-temp-3301357b-20261224`. Other MP-05 candidate/regression directories remain as test evidence; they are not registered Git worktrees and are not deleted in this cleanup pass.
- Began UAR-01B4 Owned Child Delegation discovery. The first combined test attempt is NOT a behavioral verdict: an earlier `terminal_run` returned an internal tool error after spawning pytest processes, then a second launch reused the same `--basetemp` path. Observed overlapping pytest process trees and `WinError 32` on `lineage.sqlite` during pytest temp-directory cleanup. No source changes made for this failure. Re-run only after all prior pytest processes exit, using one process at a time and a fresh unique basetemp per run.
- Main HEAD is `0313019f58ef6c116da6f918a529c82137d9068a`; MP-05 source commit is integrated. No push/merge/deploy. `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF` unchanged.

## 2026-12-24 - UAR-01B4 Owned Child Dispatch / Authority Fence committed
- Main branch `development/personal-20261210` advanced from MP-05 `0313019f58ef6c116da6f918a529c82137d9068a` to `04c4feb0c2685c73be7075f566e137b21a4c037a`. Commit tree `e29efd86671e179a7b1266a73ce621c9b741280c`, parent MP-05. Scope: 13 paths for renewable CHILD lease/admission, child lineage/capacity charge, parent dispatch proof, AgentRuntime child runner, capability dispatch/authority guard, and focused integration tests. B5 client-ready child-chain reconciliation and R12 recovery hunks were excluded.
- Candidate index was isolated at `E:\\DevCache\\Temp\\uar01b4-child-index-20261224`; candidate source tree exported to `E:\\DevCache\\Temp\\uar01b4-child-candidate-e29efd86`. Verified six key candidate file hashes against the tree. Candidate `git diff --cached --check` PASS.
- Candidate-tree serial regression: `test_uar01b4_child_delegation.py` **29/29 PASS** in 400.62s; `test_uar01b4_tool_accounting_fence.py` **31/31 PASS** in 438.55s. JUnit: `.test-runtime/uar01b4-child-candidate.xml` and `.test-runtime/uar01b4-tool-accounting-candidate.xml`. Main-worktree supporting runs also passed: child delegation 29/29 (401.32s), child reconnect TCP E2E 20/20 (456.06s), accounting fence 31/31 (438.55s). The E2E run is supporting evidence for the still-dirty reconnect slice, not part of this commit tree.
- After commit, `git reset --mixed` preserved remaining dirty work. Main HEAD `04c4feb0c2685c73be7075f566e137b21a4c037a`; real Git index clean; 61 dirty paths remain. No push/merge/deploy. Next slice to isolate: UAR-01B4 child reconnect / B5 client-ready reconciliation; keep R12 and R7 continuation changes separate. Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`.

## 2026-12-24 - B5 client-ready child reconciliation candidate review
- Main branch remains `development/personal-20261210` at `04c4feb0c2685c73be7075f566e137b21a4c037a`; real Git index clean; 61 dirty paths preserved. No candidate changes copied into the main worktree and no commit created for this slice.
- Candidate index `E:\DevCache\Temp\b5-client-ready-index-20261224` -> tree `806db8a8bf8fecd7cfc15587304ff92d1a3c2090`, 10 paths / 999 insertions / 35 deletions. Candidate tree materialized separately at `E:\DevCache\Temp\b5-client-ready-candidate-806db8a8`.
- Serial candidate regression: `se/tests/e2e/test_uar01b4_child_reconnect.py`, `se/tests/transport/test_b5_client_ready_reconciliation.py`, `se/tests/integration/test_b5_orphan_r6_takeover.py`, `se/tests/integration/test_b5_orphan_postgres_parity.py`: **34 passed, 20 skipped, 1 failed** in 804.08s. JUnit `.test-runtime/b5-client-ready-final-806db8a8.xml`. Failure: `test_child_remote_effect[hitl-deny]`; runtime raises `LeaseAuthorityConflictError(FRESH_LEASE_TOOL_FENCE_LOST)` while the test expects the terminal `HITL_DENIED` result after `_CloseBeforeErrorRealtime` loses the error frame. Do not count this candidate as green. Need trace the child -> remote Tool -> HITL denial -> lost terminal frame -> R6 ledger probe -> parent/child projection, and determine whether the error is a genuine authority-fence regression or an invalid test assumption. Keep B5 uncommitted until resolved and rerun affected test plus full scoped matrix.
- Self-review of current failure path found the `CapabilityRuntime` branch converting `RemoteDispatchAuthorityUnavailable` / `CapabilityInitialDispatchGuardError` to `CAPABILITY_DISPATCH_AUTHORITY_LOST`, and AgentRuntime deliberately converts that code to `FRESH_LEASE_TOOL_FENCE_LOST`. Do not weaken this fail-closed guard without proving which authority check failed; user denial must remain distinct from actual lease/dispatch authority loss.
- Temporary Git worktree metadata cleanup: dry-run identified five already-missing/prunable worktrees; `git worktree prune --verbose` removed only their stale metadata. Remaining registered worktrees are `E:\assistant` (active development branch) and `E:\assistant-sync-20261210` (active integration branch); neither was removed. Candidate directories and JUnit evidence are not registered Git worktrees and were retained.
- Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`; no push/merge/deploy.

## 2026-12-24 - B5 child Client-ready reconciliation reviewed and committed
- Personal review completed for the isolated candidate tree `806db8a8bf8fecd7cfc15587304ff92d1a3c2090`: 10 scoped paths, 999 insertions / 35 deletions. `git diff --cached --check` and committed-tree `git show --check` PASS. `main.py` change is one `recovery_catalog` injection; no unrelated lifespan/startup refactor was included.
- Review of the path: Client local HITL denial is persisted as terminal before `send_error`; a dropped error frame is recovered by the originating-client R6 ledger probe. The Gateway probe is outside SQL; the commit transaction re-locks and revalidates the Owner/session, Task/budget/branch, released child-to-parent lease chain, checkpoint pending slots, invocation/attempt, ToolCall/PROVISIONAL ToolResult, quota fingerprint and grant witnesses before terminal CAS. This slice commits the R6 fact only; it deliberately does not promote AgentToolResult or resume a child/parent without a live runner. Child/parent remain WAITING and ToolResult remains PROVISIONAL until a separately authorized runner projection.
- HITL RCA: `LocalExecutionDenied` was observed in the Client dispatcher and maps to `HITL_DENIED`. The earlier combined-matrix failure (`FRESH_LEASE_TOOL_FENCE_LOST`) did not reproduce: focused instrumented and uninstrumented HITL-deny reruns passed; the complete child reconnect file passed 20/20; the complete scoped B5 matrix passed **35 passed, 20 skipped, 0 failed, 0 errors** in 575.11s. Final JUnit: `.test-runtime/b5-client-ready-final-rerun-806db8a8.xml`. All 20 skips explicitly report `PG01 HOLD: isolated PostgreSQL not explicitly enabled`.
- Guard review: `CAPABILITY_DISPATCH_AUTHORITY_LOST` is produced by `CapabilityRuntime._dispatch_authority_error` and consumed by AgentRuntime as `FRESH_LEASE_TOOL_FENCE_LOST`. Its entry paths include current-dispatch/child-run and initial-dispatch authority checks. The earlier failing JUnit captured only the outer AgentRuntime fence exception, not the originating guard stack; because the failure did not reproduce under instrumentation, do not claim a particular sub-guard or weaken it. No CapabilityRuntime/authority-guard source change was made.
- PostgreSQL boundary remains HOLD: no `R14_PG01_TEST_ENABLED` / DSN was configured and no local PostgreSQL toolchain was available. The grant-specific PostgreSQL suite `se/tests/integration/test_b5_grant_recovery_postgres.py` remains untracked for the next R12/grant slice; its PG-only revoke/regrant and cross-transaction lock behavior are not certified by this run. Keep B5 PostgreSQL parity and CR-02 grant race proof NOT_RUN/HOLD; this is a source slice commit, not production acceptance.
- Source commit: `59b5c3fe715cfbed2c21686b0ac2b16d6fe98241`, parent `04c4feb0c2685c73be7075f566e137b21a4c037a`, tree `806db8a8bf8fecd7cfc15587304ff92d1a3c2090`; message `feat(agent): reconcile delegated child client terminals`. Main development branch advanced to this commit via mixed reset; working files were not overwritten. Real Git index is clean; 53 dirty paths remain, including R7/R12 and documentation work, all preserved.
- Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`; no push, merge or deploy.

## 2026-12-24 - R12 grant / Memory recovery candidate regression checkpoint
- Continued after B5 source commit `59b5c3fe715cfbed2c21686b0ac2b16d6fe98241`. Main branch remains at this commit; real Git index clean; 53 dirty paths preserved. No branch movement or source commit for R12 in this step.
- Built isolated candidate Git index `E:\DevCache\Temp\r12-index-20261224`, tree `f583f0f617f3f7dfba72b852b9a1367654000a64`, and materialized it at `E:\DevCache\Temp\r12-candidate-f583f0f6`. Scope: 10 paths (R12 persistence/recovery execution, F1/F2/F3A/H0 tests, B5 marked recovery/lease/grant tests, grant PostgreSQL parity test, and two narrow shared test-helper hunks). Candidate `git diff --cached --check` PASS; source blobs verified against tree. Main worktree files/index were not changed by candidate staging.
- Serial candidate regression on the exact candidate tree: **65 passed, 25 skipped, 0 failed, 0 errors** in 408.98s. JUnit: `E:\assistant\.test-runtime\r12-candidate-final-f583f0f6.xml`. All 25 skips explicitly state `PG01 HOLD: isolated PostgreSQL not explicitly enabled`; therefore SQLite/in-process coverage is green, but PostgreSQL grant revoke/regrant and cross-transaction lock behavior remain unverified. The prior main-worktree R12 run is supporting evidence only; candidate-tree run is the controlling result.
- No R12 commit yet: retain the isolated candidate and evidence while resolving whether the canonical R12/CR-02 gate permits a non-PostgreSQL source slice commit or requires PG01 proof first. Do not mark R12 complete or release-ready from 65/90 executed tests. Next: reconcile R12 grant/Memory dependencies and required matrix against canonical checkpoint/goal contract, then either run PG01 with explicit isolated backend enablement or split out a clearly bounded non-PG slice if authority permits. After gate decision, commit only the exact reviewed source paths; keep unrelated R7 and remaining dirty hunks out.
- Current safety state unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`; no push, merge, deploy. Candidate tree/index and JUnit evidence are retained; temporary artifact cleanup is deferred until the slice is finalized.

## 2026-12-24 - Canonical R12 / CR-02 / PG01 gate reconciliation
- Reviewed PS_B5_PG_PARITY_PREPARED, PS_B5_GRANT_EPOCH_FAIL_CLOSED, PS_B5_F2_MARKED_RECOVERY_LEASE, PS_B5_GATEWAY_PID_R12_E_F1_F2_F3_CHAIN, AE_R14_PG01_LOCAL_POSTGRES_RUNBOOK, MOD01_S2_CR02_FIX04, MOD01_S2_S_FREEZE02 and MOD01_S2_S_FREEZE03.
- Canonical decision: real PG proof is mandatory before enabling grant-bound recovery / lifting RECOVERY_GRANT_REPROOF_REQUIRED and before claiming R12-F2/F3 + CR-02 lock-order/revocation parity. Docs do not categorically prohibit every isolated source-only commit, but such a commit must retain fail-closed behavior and cannot be called PG-accepted or release-ready.
- PG01 admission: postgresql+asyncpg only; loopback localhost/127.0.0.1/::1; port 55000-55999; DB `r14_pg01_[a-z0-9_]{6,}`; no DSN query options; dedicated DB-owner role with same naming and NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOREPLICATION/NOBYPASSRLS; empty DB with no user relations/functions/types/extensions/custom schemas; fixture verifies actual DB/IP/owner, holds exclusive DB-scoped advisory lock, and bounds statement/lock timeouts. Local SCRAM-only, durable fsync/synchronous_commit/full_page_writes; secrets injected only into test process. No shared/production/remote DB or SQLite fallback.
- Current read-only preflight: asyncpg=true. PG binaries exist in `.test-runtime/r14_pg01/pgsql/bin` but are not on default PATH; adding that existing directory to child-process PATH makes pg_ctl/initdb/psql checks true. Required-backend flag=false, opt-in=false, valid dedicated DSN=false; status HOLD. No DB contact/DDL/test. No postgres.exe process or listener in 55000-55999; no fresh canonical PG01 cluster data directory under r14_pg01. Unrelated personal-* data directories were not reused.
- Candidate PG coverage: 14 grant-bound selectors in `test_b5_grant_recovery_postgres.py` (F2 missing catalog/revoke/regrant, positive/replay/F3 and post-activation revocation, organization binding, both F2-vs-revocation lock orders, five orphan R6 grant-revalidation boundaries). Existing `test_b5_marked_postgres_parity.py` adds 8 R12-E/F1/F2/F3 selectors. Neither set has a PostgreSQL PASS verdict yet; 65 PASS/25 SKIP is SQLite/in-process only.
- Wider CR-02 gate exceeds those 22 selectors: applicable 32b/32c/32d grant-epoch chain, 32f recovery binding and 32g lock-helper migrations; runtime/Auth-mutator least-privilege grants and SECURITY INVOKER privileges; epoch monotonicity and canonical Member lock order; two-mutator and revoke-vs-Chat-commit races; R12-F2/F3 Task/Agent -> Auth/Member -> Session -> Receipt/output lock interaction; lock timeout/40P01/cancellation/rollback; generation replacement and F2-commit-before-Chat-binding crash gap. MOD01 docs explicitly leave these PostgreSQL checks HOLD.
- Next permitted step: only after explicit owner authorization, provision a fresh disposable local PG cluster/DB/role and securely inject test-only DSN. Run 14 grant selectors, 8 marked parity selectors and exact CR-02 migration/ACL/lock-order selectors serially; require zero PG skips, backend PID/blocking-edge receipts, migration/ACL readback, rollback and verified stop/cleanup/port readback. Triage any behavioral RED before source edits. Until then retain fail-closed grant-bound recovery.
- No provisioning, credentials, env flags, server start, DB connection, DDL, source edit or commit in this review. HEAD `59b5c3fe715cfbed2c21686b0ac2b16d6fe98241`; index clean; 53 dirty paths preserved. Candidate and JUnit retained. AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD, ENFORCED OFF.

## 2026-12-24 - PG01 provisioning authorization received; host identity gate HOLD
- Owner explicitly approved provisioning a local isolated PG01 cluster. Re-read the canonical Windows runbook and historical real-PG receipt before effects. Verified the existing PostgreSQL 18.7 portable binaries and their historical vendor-verified archive SHA-256 receipt; no new download/install required.
- Safety gate blocked before any provisioning: Computer Bridge runs as `DESKTOP-D2TE8OM\ADMIN`. `whoami /groups` shows `BUILTIN\Administrators` (SID S-1-5-32-544) as a deny-only group, and the account is also identified as a local account/member of Administrators. The token is medium integrity / non-elevated, but the Windows account itself is still an Administrators member. Canonical runbook requires the temporary cluster to run under a non-administrative Windows account. A filtered UAC token does not satisfy that account-level requirement.
- Verified port 55432 has no listener; no PostgreSQL service exists; intended fresh cluster/log/secret paths do not exist. No cluster files, credentials, roles, databases, environment flags, DDL, service, firewall or source changes were created. No PostgreSQL process was started. This is a deliberate fail-closed stop, not a PG test failure.
- To proceed, reconnect/restart the Computer Bridge Host under a dedicated standard (non-Administrators-member) Windows account with access only to the project and ignored `.test-runtime/r14_pg01` paths; then rerun host_status/permission_status and identity/group preflight. Do not create a new Windows user or alter local group membership under the current provisioning approval. Once that prerequisite is met, continue with the already-approved isolated PG01 setup.
- HEAD remains `59b5c3fe715cfbed2c21686b0ac2b16d6fe98241`; main index clean; 53 dirty paths preserved. Candidate R12 and JUnit retained. AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD, ENFORCED OFF.

## 2026-12-24 - PG01 profile decision
- Owner selected Windows profile A: elevated Host Administrator provisions; PostgreSQL runtime must use a dedicated restricted identity outside Administrators. Direct PostgreSQL execution as Administrator (profile B) is excluded.
- WSL2 Ubuntu is a future independent test profile only. Installation, distro creation, PostgreSQL installation and Linux execution are deferred; no WSL system changes are authorized.
- Current Host token is Medium Integrity with Administrators SID deny-only; not elevated. PG01 remains HOLD until an explicitly elevated provisioning process and restricted runtime identity are verified.
- No provisioning, WSL changes, database/role creation, DDL, source changes or Git staging/commit performed.
- HEAD remains 59b5c3fe715cfbed2c21686b0ac2b16d6fe98241; dirty worktree preserved; real index clean. Gates: AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD, ENFORCED OFF.


## 2026-12-24 - PG01 Windows A runbook completed; elevated session unavailable to Bridge
- Owner approved Windows profile A only: Administrator provisions, PostgreSQL runs under a dedicated restricted identity outside Administrators. Profile B rejected. WSL2 Ubuntu is design-only; installation and Linux execution deferred.
- Updated docs/checkpoints/current/AE_R14_PG01_LOCAL_POSTGRES_RUNBOOK.md §7 with UAC/elevation boundary, restricted runtime identity, ACL/process constraints, prohibited fallbacks, WSL2 design-only profile and per-OS CR-02 parity requirements.
- Host status: inherited Host process token, no elevation broker. Current DESKTOP-D2TE8OM\ADMIN token has Administrators SID deny-only, Medium Integrity, IsInRole(Administrator)=false. Thus the terminal cannot provision privileged resources.
- Do not spawn an unobservable elevated process: Computer Bridge cannot attach to or inherit the interactive UAC-elevated terminal in this Host profile. The approved next handoff is for the Owner to open a local elevated PowerShell via normal UAC, then provide an authorized elevated execution channel or run the signed-off preflight there. No UAC bypass.
- No local account, cluster, DB, role, DDL, WSL feature/distro, package or process was created/started. No production source touched.
- HEAD remains 59b5c3fe715cfbed2c21686b0ac2b16d6fe98241; dirty worktree preserved; index clean. PG01 remains HOLD. Gates unchanged: AGENT Memory public gate CLOSED; B4 HOLD; RELEASE HOLD; ENFORCED OFF.


### 2026-12-24 — MP-06 canonical discovery / first offline R12 slice
- Canonical search: repository-wide `git grep -n -i MP-06` found only the self-referential next-action sentence in the MP-05 checkpoint (line 745 at inspection); no MP-06 contract, Issue, scope, acceptance criteria or dependency document exists. Do not treat MP-06 as an authorized roadmap phase.
- Reconciled active documents: Project Documentation Index, Roadmap Namespace Registry, PS-COMPLETE-V1 roadmap, UAR ADR-003, ADR-004, UAR-02A candidate contract, B5/R12/CR-02 checkpoints. UAR-02A remains gated by UAR-01 and base UAR-02; do not start its implementation. Canonical R12/CR-02 permits only fail-closed offline work while PostgreSQL grant-epoch proof remains HOLD; grant-bound recovery must continue to reject with RECOVERY_GRANT_REPROOF_REQUIRED.
- First offline slice selected: verify existing R12 F1/F2/F3A Memory-recovery fail-closed boundaries and offline activation/claim controls. No source edits, no assertions weakened, no grant-bound recovery enabled.
- Exact current revision: branch development/personal-20261210, HEAD 59b5c3fe715cfbed2c21686b0ac2b16d6fe98241; Git index clean before/after. Preserve all 34 tracked dirty paths and 18 untracked paths; no stage/commit/push/merge/deploy.
- Verification on current dirty worktree using project venv Python 3.12, Windows, serial isolated basetemp:
  - se/tests/architecture/test_r12_f1_recovery_plan.py: 21/21 PASS; JUnit .test-runtime/r12-offline-first-f1-20261224.xml.
  - se/tests/integration/test_r12_f2_recovery_activation.py: first whole-file invocation encountered 8 pytest setup ERROR due WinError 32 while tmp_path cleanup tried to remove r12_f2_mutable_revision_drift.sqlite; 2 cases executed PASS. This is infrastructure/handle-lifecycle evidence, not behavioral RED. The implicated mutable-lineage case passed in isolation (1/1). Re-ran all 10 F2 selectors in four bounded serial batches with unique basetemp: 3/3, 3/3, 2/2, 2/2 PASS. JUnit .test-runtime/r12-f2-batch01..04-20261224.xml.
  - se/tests/unit/test_r12_f3a_recovery_execution.py: 15/15 PASS; JUnit .test-runtime/r12-offline-first-f3a-20261224.xml.
  - Offline slice total: 46/46 PASS across bounded final runs. No PostgreSQL tests executed; this does not certify PG parity, CR-02, B4 or release.
- RCA status for WinError 32: failure occurs during pytest tmp_path cleanup of a SQLite file after a full-file invocation; same mutable-lineage test passes alone and all F2 tests pass in bounded batches with fresh basetemp. No source fix justified yet; shared-connection/fixture lifetime root cause remains unproven. No process was killed; final process inspection found no pytest process. `git diff --check` PASS (existing LF/CRLF warnings only).
- Gates unchanged: AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD, ENFORCED OFF. PG01 paused at Owner request.

### 2026-12-24 — RCA-02 Windows SQLite handle-owner capture
- Re-read the prior 2026-12-22 trace and the 2026-12-24 R12-F2 incident. The existing call-chain trace was not repeated. Host readiness confirmed `USER_CONTEXT_NO_OS_SANDBOX`; no privilege, ACL, `openfiles` tracking, or system configuration changes were made. `openfiles /query` was unavailable for local handles because Windows local object tracking is disabled; it was not enabled.
- Current process baseline: no pytest runner existed before reproduction; only the two long-lived Computer Bridge Host Python processes were present. The stale historical pytest roots/files remained on disk, but no current process was reported as using the old `agent-retry.sqlite` or prior `r12_f2_mutable_revision_drift.sqlite` paths.
- Reproduced the complete R12-F2 file serially with a fresh isolated basetemp `E:\\DevCache\\Temp\\rca02-f2-whole-20261224`. During `test_r12_f2_mutable_lineage_revision_drift_is_not_activation_identity`, Windows Restart Manager identified PID 7880 (`Python`, pytest child) as a current user of both `r12_f2_mutable_revision_drift.sqlite` and its `-journal`; process tree showed PID 7880 launched by PID 6308, the project-venv pytest launcher. This is a live in-test handle observation, not by itself evidence of a leak.
- After the mutable-lineage test completed, its journal disappeared; after the full pytest job exited, Restart Manager reported `NEED=0` for the SQLite database and no pytest processes remained. The complete file finished **10 passed in 146.98s**, exit code 0, with no WinError 32. The test's `finally: await engine.dispose()` was confirmed in source and the post-test handle check is consistent with the engine closing the file handle.
- RCA conclusion: the current holder during an active F2 test is the pytest child process (PID 7880), and that handle was no longer present after test completion. The historical WinError 32 remains **not reproduced**; the captured live handle does not prove that the historical cleanup failure had the same owner or that SQLAlchemy leaked a connection. The earlier overlapping/still-running pytest process explanation remains plausible but unproven for the historical event. No source fix is justified.
- Evidence boundary: Restart Manager identifies the process using the registered file, not the exact Python object/SQLAlchemy connection or thread. No Windows kernel handle table was inspected; no Sysinternals handle utility was installed. Do not upgrade RCA to root-cause-proven.
- No source edits, stage, commit, process termination, ACL/configuration change, or PostgreSQL operation. Existing dirty worktree preserved; HEAD remains `59b5c3fe715cfbed2c21686b0ac2b16d6fe98241`; Git index remains clean. Gates unchanged: AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD, ENFORCED OFF; PG01 paused.

### 2026-12-24 — RCA-02 historical-vs-clean process lifecycle comparison
- Compared the 2026-12-22 historical trace, retained pytest temp artifacts, source-level test lifecycles, and the 2026-12-24 full-file reproduction. Historical trace: `test_agent_memory_revision_at_provider_send` is parametrized over 2 routes × 3 changes (six file-backed cases), calls shared `_database(tmp_path / "agent-retry.sqlite")`, and has `finally: await engine.dispose()`. The shared helper creates a file-backed `sqlite+aiosqlite` AsyncEngine with the default pool and no explicit SQLite timeout. The recorded `WinError 32` happened during pytest `tmp_path` fixture setup/base-directory cleanup before the affected test body, so that invocation did not reach its own engine creation or `finally`.
- Retained historical temp evidence: `pytest-3770` (created 2026-12-23 16:07) contains numbered `test_agent_memory_revision_at_0..3`; `_3` contains `agent-retry.sqlite` plus an 8,720-byte `agent-retry.sqlite-journal`, with the directory/file last written at 16:08:30. Its `.lock` file remains. These artifacts establish an incompletely cleaned/possibly active historical temp root at that time, but current Restart Manager/process inspection finds no owner now; they do not identify the historical handle owner. `pytest-3762` (2026-12-22 12:37–12:39) is a separate root with sequential R12-F2 temp directories and a remaining mutable-lineage SQLite journal; do not conflate it with the `agent-retry.sqlite` failure.
- Clean reproduction source/lifecycle: R12-F2 `_setup` creates one file-backed engine per test with default pool plus `connect_args={"timeout": 5}`; file-backed tests use `try/finally: await engine.dispose()`. The whole file ran serially once with a fresh unique basetemp `E:\\DevCache\\Temp\\rca02-f2-whole-20261224`; 8 file-backed temp dirs were created in order, and no SQLite journal remained after the run. During the mutable-lineage body, Restart Manager identified the pytest child PID 7880 as the live database and journal user; after the test the journal disappeared, and after the full process exit the DB had no reported holder. Result: 10 passed in 146.98s, exit 0, no WinError 32.
- Lifecycle comparison: both test families have explicit engine disposal in `finally`; therefore a blanket missing-`engine.dispose()` explanation is unsupported. The historical error is specifically a fixture/base-temp cleanup race, not an exception raised by the current test's database code. The historical numbered directory and journal plus the contemporaneous nested pytest process that remained alive after error output support an overlapping/still-running process or stale `--basetemp` lifecycle as the leading explanation. The clean run's unique basetemp, serial single process, and observed handle release correlate with success. This is stronger evidence for process/temp-root overlap than for an SQLAlchemy pool leak, but the historic process PID/handle was not captured, so causation remains unproven.
- No source changes or further tests. No process terminated, no historical files deleted, no ACL/configuration changes. HEAD unchanged `59b5c3fe715cfbed2c21686b0ac2b16d6fe98241`; real index remains clean; existing dirty worktree preserved. RCA remains `PARTIAL — HISTORICAL OVERLAP/TEMP-ROOT RACE LEADING HYPOTHESIS / HISTORIC HANDLE OWNER UNPROVEN`. Gates unchanged.

### 2026-12-25 — R12 H0 offline RED-first evidence refresh
- Re-read the canonical AE-R12-H0 freeze contract (Issue #107 / Issue #85 v2.5). H0 remains ACTIVE REFRESH / FINAL PENDING; authority is contract/integration/architecture evidence only. Production/runtime, schema, provider/capability, lease, ResumeClaim and TaskBudget deltas remain zero; no production repair authority, merge authority or FINAL closure authority was exercised.
- Preserved the pre-existing dirty change in se/tests/integration/test_r12_h0_full_fault_exit_matrix.py (+7 lines), which replaces a direct recovery_control_plane.quiesce() source-text assertion with assertions that the generic cleanup helper invokes recovery-control-plane quiesce before supervisor quiesce and storage disconnect. No source or test assertion was changed during this task.
- Windows current-worktree command: uv run --python venv\Scripts\python.exe python -m pytest -q --tb=short --basetemp .test-runtime/r12-h0-evidence-20261225 --junitxml .test-runtime/r12-h0-evidence-20261225.xml followed by H0 binding test module and canonical executable selectors for H0-01..H0-18 and H0-20 (including H1-A lifecycle). Result: 31 passed, 0 failed, 0 errors, 0 skipped in 449.88s; exit code 0. JUnit: .test-runtime/r12-h0-evidence-20261225.xml (5,367 bytes; 31 tests, 0 failures/errors/skips). Exact-head H0-19 Linux + Windows Architecture CI was not run here.
- This was an evidence-only verification pass; no implementation fix was attempted and no RED-to-GREEN claim is made. The selected test oracles passed on the current dirty Windows worktree. This does not establish Linux parity, PostgreSQL grant-epoch parity, CR-02, B4 or release acceptance.
- H0 remains FINAL-PENDING: H0-19 requires fresh exact-head Linux + Windows Architecture CI; current-main/dependency refresh and independent FINAL audit remain required. The canonical changed-files restriction also cannot be certified from this shared worktree because it currently contains 34 tracked modified paths and 18 untracked paths, including unrelated in-progress work. Preserve all of them; do not stage, commit, clean or cherry-pick as part of this evidence refresh.
- git diff --check passed (only existing LF/CRLF warnings); pytest process exited and no pytest runner remained. HEAD unchanged 59b5c3fe715cfbed2c21686b0ac2b16d6fe98241; index clean; existing dirty worktree preserved. No PostgreSQL, ACL, process termination, source edit, stage, commit, push, merge or deploy. Gates unchanged: AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD, ENFORCED OFF; PG01 paused.

### 2026-12-25 — R12 H0 current-main and dependency drift comparison
- Read-only remote verification: `git ls-remote origin refs/heads/main` returned `2eff71abc2ecf20a610b28e42937fe2d601e6976`, matching local `origin/main`; this is the verified current remote main at comparison time. Local branch `main` is stale (269 commits behind origin/main). H0 freeze document still pins `d967165a5c8cda6ffaf9a172f14b9dc0696bf140`; that anchor is 416 commits behind current main.
- Current H0 candidate is `59b5c3fe715cfbed2c21686b0ac2b16d6fe98241`, 20 commits ahead of current main and 0 behind. The 20-commit delta includes MP-01..MP-05, Memory projection/admission/resume changes, client/policy changes, and UAR-01B4/delegated-child runtime work. Current-main-to-candidate diff touches Agent persistence, runtime, TaskBudget, recovery planning/execution, capability runtime, and `se/src/main.py`; these are material to the H0 Agent recovery dependency surface, not documentation-only drift. Current main itself also changed Agent recovery/runtime/TaskBudget and startup wiring since the stale d967 anchor. H0-20's H1-A dependency is present in the canonical history, but the replacement candidate includes additional Agent runtime deltas that need an explicit dependency re-anchor.
- H0 freeze contract file is unchanged between current main and candidate. The tracked H0 binding test module is also unchanged between those refs; however, its existing worktree delta (+7 lines) remains dirty and was preserved. H0 freeze gate still requires exactly the three released NEW docs/tests paths; the shared candidate branch/worktree cannot currently certify that restriction.
- Dependency comparison: current main pins `asyncpg==0.32.0` in `requirements-runtime.txt` and separately pins 0.31.0 in `requirements-test.txt`. Candidate commit `fb2d7b840736b076629116bdf233c3ecb30c0c00` consolidates to `asyncpg==0.31.0` in runtime requirements and removes the duplicate test pin. The project venv currently has asyncpg 0.31.0, matching candidate but not current main. `requirements.txt` is unchanged; no tracked uv/poetry/Pipfile lockfile was found. This pin change is not exercised by the offline H0 test slice, but it is a real runtime/PG dependency drift and cannot be treated as PostgreSQL evidence.
- Whole-venv `uv pip check --python venv\\Scripts\\python.exe` reports one incompatibility: installed pyautogui requires `pygetwindow>=0.0.5`, which is absent. This was already documented as pre-existing in the 2026-11-17 PG01 evidence; no package was installed or changed. Do not label the complete environment dependency graph clean.
- Verdict: current-main/dependency refresh is NOT CLOSED. H0 remains FINAL-PENDING; H0-19 exact-head Linux + Windows CI and independent FINAL remain outstanding. The H0 offline 31/31 result remains valid only for its tested Windows worktree/revision and does not establish current-main parity or PG parity.
- No fetch/ref update (remote main was checked with read-only ls-remote), source edit, dependency install/update, test rerun, stage, commit, push, merge, deploy, ACL change, or PostgreSQL operation. Existing dirty worktree preserved; HEAD and index unchanged. Gates unchanged: AGENT Memory public gate CLOSED, B4 HOLD, RELEASE HOLD, ENFORCED OFF; PG01 paused.


### 2026-12-25 — PG01 runtime-identity approval withdrawal / F-001 correction
- Corrected `docs/checkpoints/current/AE_R14_PG01_LOCAL_POSTGRES_RUNBOOK.md` section 9: the prior `CodexSandboxOffline` approval is explicitly historical and superseded by the Owner withdrawal; `CodexSandboxOffline` and `CodexSandboxOnline` must not be used absent new explicit approval.
- `PG01Runtime` account creation is recorded as a fact only, not as authorization to run PostgreSQL or change ACLs. PG01 remains HOLD pending renewed explicit identity/execution approval and an available isolated OS sandbox.
- Documentation-only correction. No account, ACL, process, cluster, DSN, source, test, or Git index operation performed by this correction.
- Runbook slice committed locally as `37d5262649f27039a869cd5b094a2b5b4f804da8` (`docs(pg01): revoke withdrawn runtime identity approval`); no push, merge, or deploy. This checkpoint ledger remains a separate uncommitted documentation slice.
### 2026-12-30 - Dirty-path partition and R12 grant-reproof candidate
- Starting point was `4afe29ce` on `development/personal-20261210`. Audited all dirty paths and separated: H0 current-main evidence refresh; B5 resume helper; Personal Agent Skill/Memory authority tests; R12 marked-recovery grant reproof. Removed only a newline-only `recovery_planning.py` diff. No other pre-existing work was discarded.
- Local commits, in order:
  - `4afe29ce` `test(r12): refresh H0 matrix for current-main B5 recovery` — refreshed H0-02/04/07/08/12/13/15/16/17/20 bindings and documented current-main dependency/CI evidence.
  - `48fca384` `test(r12): pass grant context through B5 resume helper` — helper change; `test_b5_marked_lease_takeover.py` 13/13 PASS.
  - `31ba5e0f` `test(agent): cover Skill and Memory authority on retry` — two new Personal Agent SQL/integration test modules. Initial full run: 26 passed, 2 failed due SQLite `database is locked` during 50ms lease-heartbeat renewal while Skill Tool SQL was active. The two affected Skill/provider selectors passed 2/2 after the test-only heartbeat interval was set to 30s; 28 unique selectors therefore have PASS evidence across runs, but a clean full-suite rerun after this test-harness adjustment remains outstanding.
  - `ebf610b4` `feat(r12): reprove grant authority across marked recovery` — five paths covering durable grant reproof at F2/F3/orphan R6 and PostgreSQL-specific tests. `test_b5_bound_grant_hold.py` + `test_b5_orphan_r6_takeover.py`: 13/13 PASS; `test_b5_marked_lease_takeover.py`: 13/13 PASS. The new PG01 grant suite and PG-bound TCP selectors were not run.
- Syntax verification: `py_compile` passed for all nine initially dirty source/test paths and the final staged grant-reproof paths. `git diff --check HEAD` and staged diff checks passed. H0 current-main local evidence remains 59/59 PASS as recorded above. Architecture run `48593781017` failed before tests due runner Python `3.12.10` resolution and conflicting `asyncpg` pins; it is a setup failure, not a behavioral Architecture verdict.
- PostgreSQL authority boundary is unchanged: PG01 remains HOLD because the approved elevated provisioning channel and dedicated non-Administrators runtime identity are not available in this Host session. No PostgreSQL cluster/role/DB/DSN was created or contacted. The grant-reproof commit is a local source candidate only; it is not PG-accepted, not a grant-bound recovery enablement verdict, and not release approval. Keep `RECOVERY_GRANT_REPROOF_REQUIRED` fail-closed until exact PG01 and CR-02 migration/ACL/lock-order/revocation-race evidence passes.
- Current branch HEAD is `ebf610b4`; `origin/main` comparison is 0 behind / 45 ahead. Working tree and index are clean. No push, merge or deploy. H0-19 still needs fresh exact-head Linux + Windows GREEN/GREEN and independent FINAL; RCA-02 historical WinError 32 owner remains unproven. Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`.

### 2026-12-30 - Personal Agent authority clean full-suite rerun
- Re-ran both authority test modules together on branch `development/personal-20261210`, HEAD `dc1c4000a04b1956fab1dd0c629cf9f8344c4d15`, using the project Python venv and a fresh isolated pytest basetemp `.test-runtime/agent-authority-clean-rerun-20261230`.
- Exact command: `venv\Scripts\python.exe -m pytest -q --tb=short --basetemp .test-runtime\agent-authority-clean-rerun-20261230 se\tests\integration\test_ps_agent_context_retry.py se\tests\integration\test_ps_agent_memory_sql.py`. Result: **28 passed in 433.83s; exit code 0; no failures, errors or skips**. This closes the previously outstanding clean full-suite rerun after the test-only heartbeat interval adjustment.
- No production source changes were made for this rerun. PostgreSQL-specific tests were not run; no PostgreSQL process, cluster, role, database, DSN or server operation was used. PG work remains limited to future dependency/test work in an isolated venv; this run is SQLite/in-process evidence only.
- H0-19 exact-head Linux + Windows Architecture CI and independent FINAL remain outstanding. PG/CR-02 grant-epoch, ACL, lock-order and revocation-race proof remain HOLD. RCA-02 historical WinError 32 handle owner remains unproven. Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`. No push, merge or deploy.

### 2026-12-30 - B5 offline orphan admission and process-death recovery regression
- Ran the bounded serial offline suite on the same branch after the Personal Agent authority rerun: `test_b5_h1a_orphan_admission.py`, `test_b5_h1a_orphan_discovery.py`, `test_b5_recovery_two_pid.py`, and `test_b5_gateway_pid_crash.py`, using the project venv and fresh basetemp `.test-runtime/b5-offline-process-20261230`.
- Result: **10 passed in 156.22s; exit code 0; no failures, errors or skips**. This adds current local evidence for H1-A orphan admission/discovery, actual two-PID Task recovery after worker death, and Gateway PID crash/reconciliation lifecycle. These are local Windows/SQLite-process proofs, not PostgreSQL parity or production auto-recovery approval.
- PostgreSQL-specific suites were excluded. No PostgreSQL server, cluster, role, database or DSN was created or contacted. PG test/dependency work remains constrained to an isolated venv and cannot substitute for the canonical PG01/CR-02 database proof.
- No production source changes were made. H0-19 exact-head Linux + Windows Architecture CI and independent FINAL remain outstanding; PG/CR-02 grant-epoch, ACL, lock-order and revocation-race proof remain HOLD; RCA-02 historical WinError 32 owner remains unproven. Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`. No push, merge or deploy.

### 2026-12-30 - B5 Gateway recovery-chain and CR-02 source/preflight regression
- Ran `se/tests/e2e/test_b5_gateway_pid_recovery_chain.py` serially with a fresh isolated basetemp. Result: **5 passed in 102.84s; exit code 0**. This covers Gateway PID loss/restart across R12-E receipt, F1 reconciliation hold, F2/F3 recovery, client-register reconciliation and fail-closed missing-terminal behavior using local test fixtures. It does not establish PG parity or authorize production auto-recovery.
- Ran `se/tests/architecture/test_mod01_cr02_auth_grant_epoch_source.py` and `se/tests/architecture/test_r14_pg01_preflight.py` together. Result: **13 passed in 8.55s; exit code 0**. These are source-contract/SQLite and synthetic preflight checks; the PG01 preflight test verifies validation and secret non-disclosure only, not a live PostgreSQL backend.
- Combined with the prior B5 offline process batch, current additional local evidence is 10/10 B5 H1-A/two-PID/Gateway-crash PASS, 5/5 Gateway recovery-chain PASS, and 13/13 CR-02 source/PG01 preflight PASS. All used the project venv and isolated pytest basetemp; no PostgreSQL-specific integration suite was run. No PostgreSQL process was present at the post-run process check.
- No production source changes were made. PG01/CR-02 real database migration/ACL/lock-order/revocation-race evidence remains HOLD; H0-19 exact-head Linux + Windows Architecture CI and independent FINAL remain outstanding; RCA-02 historical WinError 32 handle owner remains unproven. Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`. No push, merge or deploy.

### 2026-12-30 - B5 marked recovery real-TCP offline selector
- Ran the explicitly non-PostgreSQL real-TCP selector `se/tests/e2e/test_b5_marked_recovery_tcp.py::test_b5_f3_marked_recovery_real_tcp_continuation_commits_without_double_charge` with the project venv and fresh basetemp `.test-runtime/b5-marked-recovery-tcp-offline-20261230`. Result: **1 passed in 19.79s; exit code 0**. This proves the local SQLite-backed marked-recovery continuation path over physical localhost TCP only; it does not cover the adjacent PostgreSQL grant-revocation selectors in the same module.
- No source changes, PostgreSQL test execution, PostgreSQL process, cluster, role, database or DSN operation. PG01/CR-02 real database proof and H0-19 Linux + Windows exact-head CI/independent FINAL remain outstanding. Gates unchanged: `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF`. No push, merge or deploy.

### 2026-12-30 - H0-19 Ubuntu 24.04 runner pin and RCA-02 disposition

- Owner approved pinning the Linux Architecture Baseline runner. The workflow used `ubuntu-latest` (resolved by GitHub to `ubuntu-26.04`); changed only `linux-full-suite.runs-on` to `ubuntu-24.04`, retaining Python `3.12.10`, dependencies, test command and Windows jobs unchanged. YAML parse and `git diff --check` passed. Commit `39de89fd7f99d0cbba2adbe8606475ea8667f9b7` pushed to `ci/h0-19-architecture-20261230`; PR #674 run `52698989122` started. At checkpoint, all three jobs had completed setup-python and were installing dependencies; final test verdicts pending.
- RCA-02 historical WinError 32 process/handle owner disposition is **UNKNOWN - DEFERRED UNTIL NATURAL REPRODUCTION** per Owner instruction. Do not continue speculative historical owner tracing. If WinError 32 recurs, capture contemporaneous PID/handle/file/stack evidence and trace that reproduction only. Existing current lifecycle reproduction evidence remains separate and must not be treated as historical attribution.
- Owner requested PG01 execution against self-generated disposable data using `.test-runtime/pg01-cr02-venv-20261230`. Venv remains ready and 150 PG01/CR-02 tests have been collected (collection-only). Actual backend execution is not started: canonical runbook requires PostgreSQL `initdb`/server under a dedicated standard non-Administrators runtime identity, protected read-only binaries, narrowly ACL-scoped fresh data directory and an isolated OS execution boundary. Current Computer Bridge reports `HOST_USER_UNSANDBOXED` / `sandbox_status=NOT_IMPLEMENTED` and inherits `DESKTOP-D2TE8OM\ADMIN` (Administrators SID deny-only; Medium integrity); this is not the approved restricted runtime boundary. `PG01Runtime` exists as a local standard user, but its use was not separately reauthorized in this instruction and the current Host cannot switch its process identity. No PostgreSQL process, cluster, DB, role, DSN, ACL or account change was made. Keep PG01/CR-02 HOLD pending the exact approved runtime boundary; do not run PostgreSQL under the current Host identity.
- No merge/deploy. `AGENT Memory public gate CLOSED`, `B4 HOLD`, `RELEASE HOLD`, `ENFORCED OFF` unchanged.
