# Personal Server · cb45fa43 · 13/12/2026

**RELEASE HOLD · ENFORCED OFF · Multi-Channel đóng.** [Mốc trước](PS_PERSONAL_BE4AAB42_20261213.md) giữ kết quả riêng theo SHA. Không chuyển tuyến chat hay bật writer.

## R08 · nguồn

Ứng viên `cb45fa435fad29d9ef05bd24193fde30405639cf`, tree `eca1be65d27069a8dce39f31e202dd6bd2b6c71b`, parent `a57327874d8c153313511904932481db8a387137`. Checkout riêng `.test-runtime/ps13-hitl`. [Git bundle](../../../.test-runtime/personal-cb45fa43.bundle) SHA-256 `871b5018fd4bdc0eb4d37c9ac82f18deeebdf4950161b8518a522d135bcaf971`, đã kiểm với nền `09bd5fa9dca4202def9812800a2b07a592d1c839`. Giữ nguyên HEAD chính và dữ liệu vận hành.

## R03/R04 · kiểm quyền sau khi Desktop duyệt

- [Trước sửa trên f5c20812](../../../.test-runtime/r14_pg01/personal-uar-2cb05c6e6795/pytest.xml) có 8 ca thất bại trong 36. Ở bốn ca thay quyền, Tool đọc thử đã chạy khi quyền vừa bị thu hồi hoặc cấp lại trong callback HITL. Bốn đối chứng còn lại chỉ ghi nhận một lần kiểm quyền. Cả R7 tiếp tục sau reconnect và R12-F3 recovery đều bị ảnh hưởng.
- [Sau sửa trên 7071badc](../../../.test-runtime/r14_pg01/personal-uar-aa8ffa5ac865/pytest.xml) đạt 36/36. Hai PostgreSQL thử đều đã dừng. [Hồi quy liên quan](../../../.test-runtime/ps13-hitl-guard/.test-runtime/final-hitl-server.xml) đạt 127/127.
- [Adapter](../../../se/src/runtimes/agent/adapters/tool.py) yêu cầu xác nhận cuối cho continuation có bước kiểm quyền. [CapabilityRuntime](../../../se/src/runtimes/capability/runtime.py) từ chối Desktop thiếu hỗ trợ trước khi cấp attempt. Khi gửi frame và khi Desktop xin quyền ngay trước lệnh gọi, Server kiểm lại invocation, execution, fingerprint, kết nối và implementation, cùng quyền runner hoặc recovery hiện hành. Kiểm lần hai không tạo attempt mới. Không cấp quyền từ cảnh báo.
- [R7](../../../se/tests/e2e/test_uar01b4_leased_resume_tcp.py) và [R12](../../../se/tests/e2e/test_b5_marked_recovery_tcp.py) dùng TCP/WS, PostgreSQL có grant thật, sổ SQLite của Client, Tool đọc và quyết định HITL thử. Khi mất quyền trong lúc chờ, không gọi driver, không tạo kết quả Tool đã commit và không tính thêm quota. Kiểm thử R7 còn xác nhận không ACK, không vào vòng Agent tiếp theo và trả suất chạy. Chưa xác nhận mọi Agent con, Tool chạy dài hoặc consent V2.

## R04 · đọc lại kết quả đã lưu

[Bốn ca trên a5732787](../../../.test-runtime/ps13-replay-red/.test-runtime/final-replay-red.xml) hết hạn khi Desktop trả kết quả đã lưu trước quyết định của lượt gửi mới. [Dispatcher](../../../cl/src/core/capability_dispatcher.py) nay xác nhận lại trên worker có giới hạn, giữ luồng nhận WebSocket để nhận quyết định. Không chạy lại Tool hoặc ghi đè kết quả cũ. Lượt bị hủy, đổi danh tính, thay kết nối hoặc mất đăng ký không được trả kết quả cũ.

[Nhóm kiểm tra trên cb45fa43](../../../.test-runtime/ps13-hitl/.test-runtime/final-hitl-checks.xml) đạt 25/25. Gồm [TCP đọc lại trong bộ nhớ và sau mở lại SQLite](../../../se/tests/e2e/test_r6_e_remote_reconciliation_faults.py), [hủy và thay đổi đăng ký](../../../cl/tests/test_ps_hitl_cancellation_red.py) và [Desktop chưa hỗ trợ](../../../se/tests/architecture/test_r7_e_existing_invocation_continuation.py).

## Phạm vi

Đang đối chiếu toàn bộ R01–R08 trên cùng SHA. Các gate UAR, GA, profile dữ liệu đại diện, ngưỡng hiệu năng và phục hồi, review độc lập và quyết định Owner còn mở.

## Personal trên Windows · cùng SHA

Cả 46 tệp thay đổi trong `cl` và `se` so với nền khớp worktree chính sau chuẩn hóa CRLF. Windows 10 build 19045, Python 3.12.10, SQLite 3.49.1, Alembic `33e_personal_memory_state`, CAS cục bộ. Profile thử có một Owner, một worker trên 127.0.0.1, Redis và Chroma tắt. Chat dùng DIRECT. Dữ liệu tổng hợp tách khỏi DB vận hành. Các liên kết tới `.test-runtime` trỏ vào máy thử.

| ID | Bằng chứng | Giới hạn |
| --- | --- | --- |
| R01 | [WebView2](../../../.test-runtime/goal-personal-native-20261208/run-c1e85ae9c9/receipt.json) đăng nhập và đăng xuất. [Strict start, restart, restore](../../../.test-runtime/goal-personal-process-proof-20261208/composed-2d0fbac8594e/receipt.json) có PID 27952, 15736, 27760, sẵn sàng sau 21,047 / 11,390 / 6,844 giây, đều đã dừng. [Kiểm tra khóa](../../../.test-runtime/goal-personal-process-proof-20261208/guard-aaaab5b82cf8/receipt.json) chặn launcher thứ hai và mở lại được sau khi tiến trình giữ khóa dừng đột ngột. | [Lượt trước](../../../.test-runtime/goal-personal-process-proof-20261208/guard-c4c690985f7c/receipt.json) chưa xác minh được nguyên nhân launcher thứ hai chưa ready. Cả hai tiến trình đã dừng. Giữ FAIL cho lượt đó. |
| R02 | [WebView2 và Gemini](../../../.test-runtime/goal-personal-native-20261208/run-c1e85ae9c9/receipt.json) gọi thật `gemini-3.5-flash-lite` một lần, render SSE và đọc lại SQLite. Hai lượt Tool tiếp theo có cảnh báo trước dispatch và trước nội dung stream. Chỉ thị của lượt đầu không lan sang lượt sau. JWT đọc lại bốn tin. | Hai lượt Tool dùng Provider giả lập. Không suy ra độ trễ Gemini hay parity của Agent từ fixture. |
| R03 | [Restart và restore](../../../.test-runtime/goal-personal-process-proof-20261208/composed-2d0fbac8594e/receipt.json) giữ đúng một execution hoàn tất cho từng Task trong cặp thử. [Lỗi SQL và Provider](../../../.test-runtime/goal-personal-process-proof-20261208/task-error-d89008ff2f2c/receipt.json) trả DURABLE_EXECUTION_FAILED và PROVIDER_UNAVAILABLE, về FAILED, nhả suất, đọc lại được cả hai sau restart. | Lỗi chủ động tạo bằng fixture. Xem thêm nhóm recovery bên dưới. |
| R04 | [MCP có quy định Session](../../../.test-runtime/goal-personal-process-proof-20261208/hitl-b61ec70fbe7d/receipt.json) và [đối chứng](../../../.test-runtime/goal-personal-process-proof-20261208/hitl-c63296c6f9aa/receipt.json) dùng Owner JWT, TCP/WS, tiến trình MCP stdio thật. Mỗi nhánh có một attempt. Duyệt gọi driver một lần, từ chối không gọi. Cảnh báo đọc được trong lúc chờ. Gọi start trùng trả 422. | Tool đọc thử, quyết định HITL lập trình sẵn. Cả hai Task hoàn tất, invocation bị từ chối ở FAILED. Chưa có nghiệm thu Owner hoặc consent V2. |
| R05 | [WebView2 sau restore](../../../.test-runtime/goal-personal-process-proof-20261208/webview-restore-c74335898ff3/receipt.json) hiển thị lại hội thoại, kiểm bytes Asset và hiển thị đúng các nguồn Project + Session + prompt cho lượt duyệt và Project + Session cho lượt từ chối. [Đối chứng sau restore](../../../.test-runtime/goal-personal-process-proof-20261208/webview-restore-b2434cbf3eef/receipt.json) cũng qua sáu kiểm tra. SHA-256 Asset `1c27aaec60c55eca8361f4213f2a6b28c6e6a32c94d1e890ab7a124718b04f63`. | Chưa dùng khối lượng dữ liệu đại diện. |
| R06 | [WebView2 Memory](../../../.test-runtime/goal-personal-process-proof-20261208/webview-memory-093b2145e7fe/receipt.json) qua 13 kiểm tra. Sửa lên revision 1, từ chối revision cũ, chỉ một trong ba lượt suy luận nhận Memory được chọn. [Restore vào đích mới](../../../.test-runtime/goal-personal-process-proof-20261208/memory-restore-e40abe1bfbba/receipt.json) giữ sáu tin và nguồn gốc, trạng thái REVOKED tại revision 2. Chuỗi R01 còn lưu digest nguồn Summary. | Provider chứng kiến đầu vào dùng fixture. Goal và restrictions còn mở. |

## R07 · tách môi trường kiểm thử

[Lượt PostgreSQL gộp](../../../.test-runtime/r14_pg01/personal-uar-0e9a3685cf34/receipt.json) thất bại với [162 đạt, 5 lỗi handshake và 17 lỗi setup](../../../.test-runtime/r14_pg01/personal-uar-0e9a3685cf34/pytest.xml). Cấu hình publication dùng nguồn authority riêng và để lại đối tượng trong database mà PG01 yêu cầu trống. Đã dừng cluster, giữ nguyên điều kiện DDL và chạy lại trên hai cluster loopback khác nhau. [B4/B5 TCP và grant](../../../.test-runtime/r14_pg01/personal-uar-df63df6f6e20/pytest.xml) đạt 36/36 và [đã dừng](../../../.test-runtime/r14_pg01/personal-uar-df63df6f6e20/receipt.json).

Ba [log trước gián đoạn](../../../.test-runtime/ps13-hitl/.test-runtime/incomplete-1527/) thiếu JUnit, cluster `0a2603817679` đã dừng nhưng thiếu biên nhận, lượt MCP `hitl-4d7b6364ef82` thiếu kết quả cuối. Không cộng các lượt này vào kết quả.

Nhóm [PG và publication](../../../.test-runtime/r14_pg01/personal-uar-df43810aae3b/pytest.xml) đạt 162/162 và [cluster đã dừng](../../../.test-runtime/r14_pg01/personal-uar-df43810aae3b/receipt.json). Hai nhóm PostgreSQL tách riêng dùng harness [run_personal_hitl_20261213.py](../../../.test-runtime/r14_pg01/run_personal_hitl_20261213.py) với `--tcp` hoặc `--matrix --publication`. Không bật đồng thời `--publication` và `--hitl-regression`.

## R03 · recovery và R05 · vận hành

- [Task có lease hết hạn](../../../.test-runtime/goal-personal-process-proof-20261208/lease-recovery-a503df4bcb56/receipt.json) và [chat không gắn Task](../../../.test-runtime/goal-personal-process-proof-20261208/lease-recovery-8b7864fdd165/receipt.json) kết thúc execution ở FAILED sau restart, revision 2, không còn lease và không tạo iteration. Với Task, số execution đang chiếm suất giảm từ 1 về 0, số lượt đã dùng vẫn là 1. API trả AGENT_EXECUTION_LEASE_EXPIRED cho execution. **Task vẫn RUNNING**, còn một nhánh hoạt động. Phải đối soát nhánh và thực hiện quyết định R8/R9 trước khi tiếp tục theo [runbook](../../personal_server/RUNBOOK.md).
- [Dừng đột ngột giữa Task](../../../.test-runtime/goal-personal-process-proof-20261208/crash-9fae777932b1/receipt.json) kiểm tra từ chối start lại, Owner hủy, đóng budget, execution CANCELLED và nhả suất. Hủy lần nữa không đổi bộ đếm và Task mới hoàn tất.
- [Đo DIRECT](../../../.test-runtime/goal-personal-process-proof-20261208/baseline-1204085d6c3b/receipt.json) trên 20 mẫu mock-chat có median/p95 đến nội dung đầu là 209,516 / 277,262 ms và đến kết thúc là 369,815 / 504,181 ms. Từ dừng đến đọc lại tất cả mất 9,108 giây. [Diễn tập SQL/CAS](../../../.test-runtime/goal-personal-process-proof-20261208/run-eb6eb91f685d/receipt.json) mất 0,422 giây để sao lưu và 0,312 giây để restore bộ nhỏ. Chưa chốt ngưỡng U15, RPO hoặc RTO.

## R01/U12 · tương thích offline

[Desktop](../../../.test-runtime/ps13-hitl/.test-runtime/final-desktop.xml) đạt 476/476, gồm kiểm tra FileEncoder cục bộ. [Lượt WebView2 đầu](../../../.test-runtime/goal-personal-process-proof-20261208/webview-offline-ca64505fa9b3/receipt.json) qua bảy kiểm tra nhưng pywebview báo `ObjectDisposedException` trong evaluate_js lúc đóng cửa sổ. [Lượt chờ terminal](../../../.test-runtime/goal-personal-process-proof-20261208/webview-offline-5d87f988c0d8/receipt.json) qua tám kiểm tra, không có traceback. Cùng execution đi từ BUSY đến TERMINAL. Người dùng thử đăng nhập, chọn LOCAL_OFFLINE qua bridge, gửi bằng nút trong WebView2, đọc phản hồi và đăng xuất. Engine mock chạy một lần, hai đường chat qua Gateway bị chặn trong harness và không được gọi. SQL Server giữ sáu tin. [Harness](../../../.test-runtime/goal-personal-process-proof-20261208/webview_offline_terminal.py) đặt `mock_mode=True`. Client vẫn dùng loopback để đăng nhập. Chưa xác minh suy luận không có Gateway trong cấu hình mặc định hay khả năng khởi động hoàn toàn mất mạng.

## R07 · kết quả theo ID

[Chỉ mục Server](../../../.test-runtime/ps13-hitl/.test-runtime/server-matrix/index.json) SHA-256 `2f682288215199de95bdee39b0862816d280db3c067bec6fcd351b8853dd8c67`. [Danh sách ca](../../../.test-runtime/ps13-hitl/.test-runtime/server-selectors.txt) gồm 4.838 ID. [Harness](../../../.test-runtime/personal_matrix_cb45fa43.py) chạy 10 nhóm độc lập qua venv dự án, bổ sung gói hệ thống sau venv, thư mục tạm riêng, `-B -q -p no:cacheprovider --tb=short --show-capture=no --disable-warnings`. [Đối chiếu](../../../.test-runtime/personal_junit_cb45.py) kiểm ID duy nhất và SHA từng nhóm, không thay bất kỳ kết quả FAIL nào bằng kết quả PG.

| Phạm vi | Đạt | Thất bại | Bỏ qua | Lỗi setup |
| --- | ---: | ---: | ---: | ---: |
| Mặc định | 4.651 | 23 | 164 | 0 |
| Sau ghép PG theo ID | 4.805 | 23 | 10 | 0 |

- Hai nhóm PG có 14 ID chung. Hợp gồm đúng 184 ID của lượt gộp thất bại, 154 ID bù skip và 30 ID đã đạt ở mặc định. Kiểm thử lại giữ nguyên SHA và tách môi trường.
- [Kiến trúc](../../../.test-runtime/ps13-hitl/.test-runtime/server-matrix/architecture.xml) còn 18 lỗi hợp đồng HMAC V2 và 5 lỗi S2 mixed writer, đều trong [48 lỗi lịch sử](PS_PERSONAL_R07_HISTORICAL_FAILURE_TRIAGE_20261210.md). Có 24 ID cũ đạt. Một ID DLQ đã chuyển thành hai ca tham số hóa `queued` và `unavailable`, cả hai đạt. Không thay oracle hoặc bật writer. Năm ca symlink thiếu quyền Windows, [năm ca Ollama](../../../.test-runtime/ps13-hitl/.test-runtime/final-local-qa.xml) vẫn bỏ qua khi thử bật opt-in vì không có chat model ở endpoint loopback.
- 194 ID B3 lịch sử đạt trong nhóm mặc định. Phân theo tiền tố tệp, B3 đạt 244 mặc định + 78 PG, B4 đạt 21 + 6, B5 đạt 56 + 53. Nhóm `test_personal_tool_risk` đạt 15, `test_ps_agent_context_retry` đạt 12. Các nhóm này nằm trong tổng, không cộng lần nữa.

## R08 · kiểm tra chéo

[Sổ biên nhận đã khử định danh](PS_PERSONAL_CB45FA43_RECEIPTS_20261213.json) SHA-256 `f5e1c474af7ef7eefb8728e19dc1bb9537ba98776f08556d3298274509245899`. [Bộ đối chiếu](../../../.test-runtime/custody_cb45.py) kiểm tra 18 lượt chính, 89 hash tệp, PID và cổng theo log launcher, trạng thái dừng và năm ZIP SQL/CAS qua CRC, digest DB và manifest. Đối chiếu chỉ đọc trước và sau restore bộ MCP ba nguồn cho thấy cùng ba turn có đủ cặp user/assistant, bốn execution hoàn tất đã nhả lease, hai invocation đã commit ở attempt 1. Cả hai SQLite đạt integrity, không có lỗi khóa ngoại. Các bảng chat_turn_receipts, chat_turn_outputs, chat_turn_outbox, chat_request_idempotency và agent_resume_claims đều trống. DIRECT chưa chứng minh U09 trên tuyến hội tụ.

## Gate còn mở · HOLD

| Gate | Kết luận trên ứng viên |
| --- | --- |
| [U01–U04](../../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) | Chọn mặc định và chỉ định Agent, một inference, không tạo Task hoặc Branch và từ chối khi vô hiệu đã qua trên LEGACY opt-in. Cần chứng minh sau hội tụ online. |
| U05–U08 | Đã kiểm Tool đọc khi tiếp tục, grant thay đổi trong lúc chờ, đọc lại không lặp tác động và các guard Context. Cần parity của restricted/batch, Skill, Memory, Asset và retry. M2 còn mở cho Agent con, Tool chạy dài, Skill và kích hoạt runner trên các đường cần lease. |
| U09–U11 | Thiếu chứng cứ canonical commit, idempotency, deadline, cancel và restart trên đường hội tụ. Giữ ENFORCED OFF. |
| U12–U15 | Còn đối chiếu Client cũ/mới, hồi quy Task và multimodal sau hội tụ, so với ngưỡng Owner trên dữ liệu đại diện. Đã đo cặp Agent và DIRECT trên mock-chat. Không chuyển tuyến UAR-05–07 khi parity chưa đạt. |
| [GA01–GA04](../../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) | [Hợp đồng Goal](AOS2_UAR02A_GOAL_CONTRACT_20261211.md) còn ở mức đề xuất. Cần CRUD, lịch sử, revision, compaction và kiểm chứng tiêu chí hoàn tất. |
| GA05–GA09 | Quy định tất định theo Project, Session và dòng `@warn` có bằng chứng. Còn scanner, báo cáo batch/nested/retry, restrictions và kiểm lại khi fingerprint đổi. |
| GA10–GA14 | Cần ma trận ba chế độ, consent V2 gắn invocation và đích, timeout, thay đổi quyền, reconnect và xử lý tác động chưa xác định trên mọi tuyến. |

M1 đạt phạm vi thử nghiệm. M2–M5 chưa đạt. R07 và UAR-08 giữ HOLD đến khi xử lý lỗi, bổ sung bằng chứng trên dữ liệu đại diện, chốt ngưỡng, review độc lập và có quyết định Owner. Multi-Channel vẫn đóng.

## B4 · đối chứng ngoài ma trận

[Harness](../../../.test-runtime/ps13-hitl/.test-runtime/test_cb45_guarded_kinds.py) giữ nguyên AgentRuntime và adapter của ứng viên, dùng SQLite, suy luận giả lập và một capability thử trong mỗi ca. [JUnit](../../../.test-runtime/ps13-hitl/.test-runtime/final-guarded-kinds.xml) đạt 10/10 trên Task gốc và fork ủy quyền. Tool đọc thông thường được đánh giá rồi gọi một lần. Bốn trường hợp Agent con, Skill, LONG_RUNNING và agent.budget.configure trả AGENT_TOOL_POLICY_DENIED trước driver, không có lần gọi đánh giá tại dispatch. Mỗi đề xuất tính một lượt Tool trong batch, execution nhả đúng suất. Đây là bằng chứng từ chối trên đường có lease, chưa chứng minh chạy thành công các loại bị chặn. Không cộng vào 4.838 ID. SHA-256 harness `8f3d0d4284fccf0df80abc825a65b254ccf021decc13a9087f48d6449fa33b32`, JUnit `e8a758210e29f96ec554543457c5ecb56a002a66304284e703c5cad8e1e11b6f`.

## U01–U04, U13, U15 · Agent opt-in qua TCP

Trên cùng checkout, cấu hình thử bật `server_default_enabled` trong LEGACY, giữ hai writer tắt. Chỉ worker thử dùng cấu hình này. [Lượt chuẩn bị](../../../.test-runtime/goal-personal-process-proof-20261208/selector-5ed2ab106517/receipt.json) dừng khi harness gán trực tiếp vào cấu hình bất biến. Harness sau tạo bản cấu hình mới qua model_validate, giữ nguyên validator ứng dụng.

- [Kiểm tra lựa chọn Agent](../../../.test-runtime/goal-personal-process-proof-20261208/selector-f3d4f32fde3a/receipt.json) dùng Owner JWT và mock-chat thật trong Personal. [Harness](../../../.test-runtime/goal-personal-process-proof-20261208/agent_selector_proof.py) ghi nhận mỗi lần vào inference và chặn có ghi dấu nếu rơi xuống DIRECT. Mười lượt dùng mặc định và mười lượt chỉ định Agent, mỗi lượt có một inference, đúng một SSE done và một cặp tin. Cả 20 execution COMPLETED không gắn Task hay Branch. Agent thiếu trả 503. Sau Owner tắt, mặc định và chỉ định đều trả 403. Không ghi nhận DIRECT.
- [Phép đo xen kẽ](../../../.test-runtime/goal-personal-process-proof-20261208/paired-71788b966660/receipt.json) dùng [cả hai đường thực thi](../../../.test-runtime/goal-personal-process-proof-20261208/agent_paired_proof.py) trong một tiến trình. Lặp 10 lần thứ tự DIRECT, Agent chỉ định, Agent mặc định, DIRECT. Dùng cùng model giả lập và cùng yêu cầu không Tool, mỗi lượt tạo Session mới. SQL kiểm 20 execution Agent và không có hàng Task hoặc Branch. Tất cả 40 lượt khớp ledger inference, SSE, SQL và API. Từ dừng tới đọc lại 40 Session là 7,250 giây. Sau restart, Agent đã vô hiệu vẫn trả 403. Bật lại với revision cũ trả 409 và Agent vẫn bị chặn. Bật với revision 2 thành công, revision mới là 3.

| Tuyến | n | Nội dung đầu median / p95 (ms) | SSE done median / p95 (ms) |
| --- | ---: | ---: | ---: |
| DIRECT | 20 | 189,974 / 224,987 | 321,237 / 364,900 |
| Agent | 20 | 1.312,649 / 1.378,440 | 1.318,440 / 1.383,975 |

Trung vị nội dung đầu của Agent chậm hơn 1.122,675 ms trên workload này. Hàm đo quan sát nội dung SSE tới Client. Chưa tách riêng thời gian Provider và thời gian đợi ghi terminal. Không quy kết nguyên nhân từ hai mốc này. Chưa có ngưỡng Owner, model thật cho phép so cặp, canonical writer hay chuyển tuyến online.
