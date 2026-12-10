# Personal Server composed Owner/Gateway/Provider/Agent/MCP/SQL-CAS

Date 2026-12-10. Candidate source 616529fdfea66ab85fd8842108ba46202755affb.
Integration/personal-20261210 at E:/assistant-sync-20261210. Single synthetic Owner; Windows 10, Personal loopback, isolated SQLite/CAS, mock Provider. No live secrets.

## Same-data lineage: real processes (PASS)

Stage A: .test-runtime/personal-compose-20261210/run-4d891fee34e4/receipt.json (PASS).
Uses read-only historic *synthetic* Owner seed, copied to a fresh isolated SQLite. Three real Gateway PID startups/clean shutdowns. Authenticated Owner HTTP, mock Provider chat, two canonical SQL messages, Agent Task finish and cold pending Task. After restart the pending Task finishes exactly once; duplicate start returns HTTP 422. SQL/CAS backup+restore into a third independent Gateway/DB preserves the exact Task, chat and Asset bytes. Bundle SHA256 aa1fbbd96be9d9d554633b3bb4fc27c576ff197a34049b6e6126d2c38455b613. Schema 33e_personal_memory_state.

Stage B: .test-runtime/personal-compose-20261210/hitl-f6c07a90e3e9/receipt.json (PASS).
Restores Stage A bundle into another isolated DB **on the same source SHA**. Two further real Gateway PID lifecycles. Owner JWT registers mcp__ownership__echo via real TCP/WebSocket. Deterministic mock Provider requests an Agent Tool. Approve: 1 HITL and exactly 1 real MCP stdio driver effect, invocation COMPLETED/TERMINAL_COMMITTED. Deny: 1 HITL and 0 driver effects, invocation FAILED/TERMINAL_COMMITTED. Risk warning sources project+prompt or project-only verified before dispatch and again after restart. Two Task outputs durable, duplicate start HTTP 422; MCP child reaped. Bundle SHA256 8c3bf7175b834eacfbd3ad00b8e22e686438656111266650182deb14f737769a. Asset SHA256 1c27aaec60c55eca8361f4213f2a6b28c6e6a32c94d1e890ab7a124718b04f63, matches Stage A.

Independent readback: both bundle hashes and ZIP CRC PASS; databases integrity_check=ok, foreign_key_check=[]; 1 Owner and 2 messages, 2 Task after A, 4 after B. All 11 recorded launcher/Gateway/MCP PIDs absent after cleanup.

## Desktop and R01-R08 verdict

Client UI fallback .test-runtime/personal-composed-owner-ui-fallback-616529fd.xml: 3/3 PASS, 0 failures/errors/skips. Owner login screen, logout/identity cleanup and authenticated Gateway+WebSocket startup. These are Client tests, NOT a real WebView2 renderer.

R01: scoped PASS, single Owner/JWT, loopback readiness, five Gateway PID lifecycles; physical WebView2 Owner UAT UNVERIFIED.
R02: scoped PASS, mock Provider chat and canonical history after restart; live Gemini/real configured Provider NOT_RUN.
R03: scoped PASS, four Agent Task rows and cold restart, duplicate start refused; full B3 and CR-02 still HOLD.
R04: scoped PASS, MCP stdio Tool via real WebSocket, HITL approve/deny and one effect; B4 remains HOLD.
R05: scoped PASS, SQL/CAS backup/restore and Task, Message, Asset byte integrity.
R06: NOT_RUN within this single dataset; prior Memory tests are separate evidence.
R07: PARTIAL; not the broad Server/Client/PostgreSQL regression matrix.
R08: current-source E2E receipts, process cleanup and checkpoint recorded; release approval HOLD.

## Blockers and test-harness attribution

An attempt to run automated hidden physical WebView2 readback was BLOCKED by the tool safety gate **before execution**. We did not bypass it. This is UNVERIFIED, not product FAIL and not PASS.
The historical test harness expected acceptance-bundle.zip, while new Stage A produces personal-bundle.zip: changed the ignored test harness input only. No production behavioral RED surfaced.
All code/data created for E2E is synthetic and under ignored .test-runtime. Do not interpret selected tests as complete Personal R01-R08 acceptance.
Remaining: approved physical WebView2/Gemini/Memory composed Owner UAT, full Client+Server B3/B4, Compensation Claim, PG01 isolated parity and CR-02 revoke/regrant ABA.
B4 HOLD, ENFORCED OFF, RELEASE HOLD. No multi-channel, merge, push or deploy. Original E:/assistant dirty worktree must remain intact.
