# Personal Server · 13/12/2026 · be4aab42

**RELEASE HOLD · ENFORCED OFF · Multi-Channel đóng.** Đối chiếu [ACCEPTANCE](../../personal_server/ACCEPTANCE.md) và [IMPLEMENTATION](../../personal_server/IMPLEMENTATION.md). Bằng chứng của [e8966d2d](PS_PERSONAL_E8966D2D_20261212.md) giữ nguyên theo SHA.

## Nguồn

Ứng viên `be4aab42f40223795db9dac92e2daf556c17337f`, tree `1e6e48ff60aec1b57ceda936cf82d76ac8567212`, parent `18a382ffcf5593c8605b6311462478f74fe2703d`. Checkout sạch tại `.test-runtime/ps12-orphan`. [Git bundle](../../../.test-runtime/personal-be4aab42.bundle) đã xác minh với nền `09bd5fa9dca4202def9812800a2b07a592d1c839`, SHA-256 `266f03843fc42b08c6bc686f9655012f5d3534c7cd3019ea877dd9eee592dd20`. Cả 38 tệp thay đổi dưới cl và se trong ứng viên trùng Git blob trên worktree chính khi đối chiếu. Giữ nguyên HEAD chính và thay đổi cục bộ.

## B5 · đối soát sau khi mất chủ

Kiểm lại nguồn và grant trước khi chuẩn bị đối soát và trước khi thăm dò. Sau thăm dò, đọc lại quyền trong giao dịch mới. Bằng chứng cho bước ghi gắn với giao dịch, execution, invocation, epoch và fingerprint. [Bộ thử PostgreSQL](../../../se/tests/integration/test_b5_grant_recovery_postgres.py) dùng fork ủy quyền thật và thăm dò giả lập. Bao gồm thu hồi rồi cấp lại trong lúc thăm dò.

- [Trước sửa](../../../.test-runtime/r14_pg01/personal-uar-0d0d3533212e/pytest.xml) trên `18a382ff` có 4/14 ca lỗi. [Sau sửa](../../../.test-runtime/r14_pg01/personal-uar-cb6288a0a04d/receipt.json) trên `be4aab42` đạt 14/14 và cluster đã dừng.
- [Nhóm B5](../../../.test-runtime/ps12-orphan/.test-runtime/orphan-b5-1797091126346.xml) đạt 43/43. Chưa chứng minh reconnect qua mạng thật cho toàn bộ đường ủy quyền.
- [Bổ sung TCP với PostgreSQL](../../../.test-runtime/r14_pg01/personal-uar-ac5bf5bbdbfc/pytest.xml) đạt 18/18, [cluster đã dừng](../../../.test-runtime/r14_pg01/personal-uar-ac5bf5bbdbfc/receipt.json). Commit `8f9e020f0abbe5e5991a074051ae51a4457ce8ee` nối tiếp `bd416ec8`, chỉ thay đổi test so với ứng viên. [Bundle](../../../.test-runtime/personal-8f9e020f.bundle) SHA-256 `527ad3880681a19153b7d1db8c9434d870151be3b4a37d7e95891319d35fa1d8`. Gồm 14 ca kiểm lại grant, 1 ca SQLite và [3 ca continuation của fork](../../../se/tests/e2e/test_b5_marked_recovery_tcp.py). Kiểm soát thời điểm commit thay đổi quyền ngay trước bước kiểm cuối của F3. Khi epoch đúng, driver nhận một lần gọi và lưu kết quả terminal. Thu hồi hoặc cấp lại đều chặn driver, không ghi kết quả mới. Số lượt Tool tính vào budget giữ nguyên. Đây là Tool đọc idempotent trên Gateway thử.

### B3–B5 theo từng ID

[Bảng đối chiếu](PS_PERSONAL_BE4AAB42_UAR01_20261213.json) SHA-256 `d17c7524a57db81b9183c9c0ada42e34fa052ea2b5207e76bb07c2ecfb3c6a86`. Dùng 19 ID từ JUnit gốc và 172 ID theo batch của [b66227f6](../../../.test-runtime/goal-personal-source-20261208-v2/.test-runtime/candidate-b66227f6-b3-matrix-20261208/progress.json) cùng ba ID compensation trong [ma trận lịch sử](AOS2_UAR01B3_REGRESSION_MATRIX_20261206.md). Cả 194 ID đều có kết quả đạt ngay lượt đầu trên `be4aab42`. Các tệp `test_uar01b3_*` hiện có 244 ca mặc định đạt và 78 ca PG đạt khi chạy lại. Các tệp `test_uar01b4_*` có 21 ca đạt. Các tệp `test_b5_*` có 52 ca đạt ngay, 4 ca đạt sau chạy lại E2E và 42 ca đạt trên PG. Tất cả nằm trong ma trận 4.804 ID.

[Lượt kiểm tra đối soát TCP](../../../.test-runtime/r14_pg01/personal-uar-6284c7ca0346/pytest.xml) đạt 23/23 trên `db4a55d0a81b65194eb7e88ca75da159a3ceffe8`, gồm 18 ca trên và 5 ca mới. [Cluster đã dừng](../../../.test-runtime/r14_pg01/personal-uar-6284c7ca0346/receipt.json). [Git bundle](../../../.test-runtime/personal-db4a55d0.bundle) SHA-256 `e3e70bc927e66c8295b2290ab24ebd4922a53f109fb0053d13002a75705b04df`. Qua Gateway thử, WebSocket thật và sổ SQLite Desktop được nạp sẵn kết quả tổng hợp, Server chỉ ghi kết quả khi quyền còn hiệu lực. Thiếu biên nhận, mất quyền trước khi thăm dò, thu hồi hoặc cấp lại sau phản hồi đều giữ OUTCOME_UNKNOWN. Quyền mất từ trước thì không phát frame thăm dò. Cả năm ca không gửi lại Tool và giữ nguyên budget. Lượt này mô phỏng trạng thái sau sự cố, chưa kết hợp sự cố PID thật với fork gắn grant trên PG trong cùng một ca.

### B4 · tiếp tục Tool sau khi Client kết nối lại

Trên commit chỉ thay đổi kiểm thử `25a7bb5f949299ae3713a7e4adcbed4ea5e48ac7`, tree `f67262c78357e7b218478bcb008847c04a1d3185`, [Git bundle](../../../.test-runtime/personal-25a7bb5f.bundle) SHA-256 `e0ab59cc3fa24a4f8abafdf3c9321c6e771485c94f752d8968d0e1e5252cae25`, có thêm [3 ca B4 qua TCP/WS](../../../se/tests/e2e/test_uar01b4_leased_resume_tcp.py). Sau khi Client thay kết nối, runner nhận lại fork có lease trên PG. Quyền hợp lệ cho phép đúng một tác động và hai kết quả Tool có thứ tự trong transcript trước ACK. Thu hồi hoặc cấp lại ngay trước bước kiểm cuối đều chặn tác động, ACK và vòng Agent tiếp theo. Bộ đếm active execution, active parallel agent và lượt Tool giữ giá trị trước resume. Tool đọc và Agent loop sau ACK dùng fixture.

[Nhóm mặc định](../../../.test-runtime/ps13-b4/.test-runtime/final-b4-aggregate.xml) đạt 75/100, bỏ qua 25 ca PG. [Nhóm TCP/PG](../../../.test-runtime/r14_pg01/personal-uar-fc5458f84e20/pytest.xml) đạt 30/30, gồm đúng 25 ID bỏ qua và 5 ID đã đạt. [Cluster đã dừng](../../../.test-runtime/r14_pg01/personal-uar-fc5458f84e20/receipt.json). [Đối chiếu 100 ID](PS_PERSONAL_BE4AAB42_B4_20261213.json) SHA-256 `befcfea7f26230615502f99096e303dd466c1fc64214da109935e8e95f2248f1`. Các lượt bổ sung không cộng vào R07. Chưa chứng minh mọi Tool chạy dài, Agent con, Skill và xác nhận lại sau HITL trên cùng tuyến có lease.

## R01–R05 · chuỗi Personal

Windows, Python 3.12.10, SQLite 3.49.1, Alembic `33e_personal_memory_state`, CAS cục bộ. Một Owner thử dùng JWT, một worker trên 127.0.0.1. Redis và Chroma tắt. Các lượt PostgreSQL dùng cluster riêng. Dữ liệu tổng hợp, không đụng DB Owner vận hành. Đường dẫn trong `.test-runtime` là bằng chứng cục bộ.

| ID | Quan sát |
| --- | --- |
| R01 | [WebView2](../../../.test-runtime/goal-personal-native-20261208/run-afd951a8d8/receipt.json) đăng nhập và đăng xuất. [Khóa SQLite](../../../.test-runtime/goal-personal-process-proof-20261208/guard-f110ead02272/receipt.json) chặn launcher thứ hai và cho phép mở lại sau khi dừng đột ngột. [Strict start, restart, restore](../../../.test-runtime/goal-personal-process-proof-20261208/composed-d437cc59ae86/receipt.json) qua PID 29176, 24328, 29812, sẵn sàng sau 7,719 / 7,672 / 9,422 giây. Cả ba đã dừng. |
| R02 | Một lượt Gemini thật `gemini-3.5-flash-lite` qua DIRECT và SSE hiển thị trong Desktop. SQLite khớp. Hai lượt Tool với Provider giả lập có cảnh báo trước dispatch và trước nội dung stream. Chỉ thị không lan sang lượt sau, JWT đọc lại 4 tin. [Mốc DIRECT](../../../.test-runtime/goal-personal-process-proof-20261208/baseline-ee99c2d69e6b/receipt.json) dùng mock-chat với 20 Session, một inference mỗi lượt. Trung vị/p95 tới nội dung đầu 437,857/724,963 ms, tới DONE 820,739/1.284,793 ms. Từ bắt đầu dừng tới đọc đủ lịch sử mất 9,219 giây. Máy đồng thời chạy các kiểm thử khác, chưa có so sánh U15. |
| R03 | Hai Task trong chuỗi có một execution hoàn tất mỗi Task. [Sau crash](../../../.test-runtime/goal-personal-process-proof-20261208/crash-1f1e3a1ec9d0/receipt.json), hủy lặp giữ bộ đếm và Task mới chạy được. [Lỗi công khai](../../../.test-runtime/goal-personal-process-proof-20261208/task-error-73de9d6eb600/receipt.json) giữ qua restart. [Lease tạo qua store](../../../.test-runtime/goal-personal-process-proof-20261208/lease-recovery-293154d9fc5f/receipt.json) hết hạn, trả suất chạy và báo AGENT_EXECUTION_LEASE_EXPIRED. Execution FAILED, Task còn RUNNING. Cần đối chiếu vòng đời Task sau lỗi này. [Taskless](../../../.test-runtime/goal-personal-process-proof-20261208/lease-recovery-80f92a561fa3/receipt.json) giữ biên nhận hết hạn riêng. |
| R04 | [MCP theo Project và Session cụ thể](../../../.test-runtime/goal-personal-process-proof-20261208/hitl-0c65c26050da/receipt.json) và [Project mặc định](../../../.test-runtime/goal-personal-process-proof-20261208/hitl-54843484179a/receipt.json) dùng TCP/WS và MCP stdio echo thật. Provider và quyết định HITL giả lập. Session được liên kết Project trong bản SQLite thử khi Server dừng. Khi chờ duyệt, API Task cho thấy project/session/prompt. Driver chạy đúng một lần. Lượt từ chối có project/session, driver chạy 0 lần. Mỗi invocation một attempt, start trùng trả 422, hai cảnh báo giữ sau restart. |
| R05 | Lịch sử 2 và 4 tin, nguồn summary và tệp giữ qua restore vào đích mới. [WebView theo phạm vi](../../../.test-runtime/goal-personal-process-proof-20261208/webview-restore-31f864fd2366/receipt.json) render đúng cả hai tập nguồn. [WebView mặc định](../../../.test-runtime/goal-personal-process-proof-20261208/webview-restore-1bb89c3ec155/receipt.json) đọc lại hội thoại, bytes và cảnh báo Task. SHA-256 tệp `1c27aaec60c55eca8361f4213f2a6b28c6e6a32c94d1e890ab7a124718b04f63`. [Diễn tập riêng](../../../.test-runtime/goal-personal-process-proof-20261208/run-6b29f9f3c01f/receipt.json) ghi backup 0,531 giây và restore 0,297 giây trên mẫu nhỏ. |

Trong cả hai DB của chuỗi MCP ba nguồn, [đối chiếu SQL](PS_PERSONAL_BE4AAB42_B4_20261213.json) ghi 6 tin, 3 turn, 3 tin assistant, 4 execution hoàn tất đã nhả lease. Các bảng `chat_turn_receipts`, `chat_turn_outputs`, `chat_turn_outbox`, `chat_request_idempotency` và `agent_resume_claims` đều trống. Bằng chứng này xác nhận readback tuyến hiện hành. U09 và tính duy nhất terminal trên tuyến hội tụ còn mở.

## R06 · U06 và U07

[WebView2 Memory](../../../.test-runtime/goal-personal-process-proof-20261208/webview-memory-1a0af5b9e33a/receipt.json) đạt 13/13 kiểm tra qua bộ thử riêng, gồm sửa revision 1, chặn bản cũ, chỉ một trong ba lượt inference nhận Memory và từ chối chọn sau thu hồi. [Restore Memory](../../../.test-runtime/goal-personal-process-proof-20261208/memory-restore-d67ea380599f/receipt.json) đọc lại 6 tin, trạng thái REVOKED revision 2 và provenance. [Chạy riêng trên bd416ec8](../../../.test-runtime/ps13-context/.test-runtime/final-ctx-frozen.xml) đạt 12/12.

[Bộ thử bổ sung](../../../se/tests/integration/test_ps_agent_context_retry.py) có [12/12 ca đạt](../../../.test-runtime/ps12-orphan/.test-runtime/final-ctx-retry.xml) khi nạp từ thư mục thử của checkout `be4aab42`. Tệp này được đóng băng riêng trong commit chỉ thêm test `bd416ec8a992c2905e38f1314a25547869ba1850`, [bundle](../../../.test-runtime/personal-bd416ec8.bundle) SHA-256 `59f35b375d15576f6b564ea292c795ae2c34ac80730b1accd226723c264eeeb6`. Không cộng 12 ca này vào ma trận Server.

- Agent dùng bộ lắp Context thật cho Skill được gán. Qua ProviderInferenceAdapter, ChatExecutionHandler và ProviderExecutor thật với hai Provider giả lập, thu hồi trước lần gửi đầu cho 0 lần gửi. Thu hồi sau lỗi kết nối chặn lần thử tiếp và Provider dự phòng. Các đối chứng giữ quyền đi đúng cả ba đường.
- Với Memory, Taskless Agent có lease, SQLite và revision 1 thật. Sửa nội dung hoặc thu hồi sau lần gửi đầu đều chặn retry và fallback, kết thúc FAILED, không được retry, không ghi phản hồi giả. Giữ nguyên revision cho phép gửi lại đúng Provider. Không có Tool trong yêu cầu. Nội dung tham chiếu không lọt vào request bền vững, transcript, inference request đã lưu hay context state. Phạm vi này dùng Agent nội bộ và context builder thử.

## R07 · hồi quy

[Desktop](../../../.test-runtime/ps12-orphan/.test-runtime/final-desktop.xml) đạt 470/470. [Local LLM](../../../.test-runtime/ps12-orphan/.test-runtime/final-local-qa.xml) bật opt-in, 5 ca bỏ qua vì không truy cập được model Ollama tại địa chỉ loopback yêu cầu.

[E2E lần đầu](../../../.test-runtime/ps12-orphan/.test-runtime/server-matrix/e2e.xml) đạt 124/131, 3 bỏ qua và 4 timeout 16 giây khi chờ Gateway PID báo sẵn sàng. [PostgreSQL lần đầu](../../../.test-runtime/r14_pg01/personal-uar-9a0e414d884d/pytest.xml) đạt 161/162. Ca `test_pg_epoch_lock_serializes_revocation[grant]` không quan sát được quan hệ chờ khóa. [Biên nhận](../../../.test-runtime/r14_pg01/personal-uar-9a0e414d884d/receipt.json) xác nhận cluster đã dừng.

[Chạy lại toàn E2E](../../../.test-runtime/ps12-orphan/.test-runtime/final-e2e-repeat.xml) trên cùng commit, giữ timeout và selector, đạt 128/131 và 3 bỏ qua. [Chạy lại PostgreSQL](../../../.test-runtime/r14_pg01/personal-uar-81575c4c4268/pytest.xml) đạt 162/162 trên cluster mới, [preflight và dừng cluster đạt](../../../.test-runtime/r14_pg01/personal-uar-81575c4c4268/receipt.json). Hai lượt này có ít nhóm chạy đồng thời hơn. Chưa xác định nguyên nhân duy nhất của lỗi lần đầu.

[Chỉ mục Server](../../../.test-runtime/ps12-orphan/.test-runtime/server-matrix/index.json) SHA-256 `5976f0004ab2ed264b248f499bb940dc7ce2b548b0ea9604780d244fcd76e375`. Đối chiếu 4.804 ID duy nhất từ 10 nhóm pytest độc lập. Dùng venv với gói Desktop hệ thống bổ sung sau venv, thư mục tạm riêng, `-B -q -p no:cacheprovider --tb=short --show-capture=no --disable-warnings`.

| Phạm vi | Đạt | Thất bại | Bỏ qua | Lỗi setup |
| --- | ---: | ---: | ---: | ---: |
| Server mặc định, lượt đầu | 4.630 | 27 | 147 | 0 |
| Server sau thay toàn nhóm E2E bằng lượt chạy lại | 4.634 | 23 | 147 | 0 |
| Đối chiếu từng ID với lượt PG thứ hai | 4.771 | 23 | 10 | 0 |

Trong 162 ca PostgreSQL có 137 ca đã bỏ qua ở Server và 25 ca trùng. 10 ca còn lại gồm 5 ca symlink do Windows thiếu quyền và 5 ca Ollama. [Kiến trúc](../../../.test-runtime/ps12-orphan/.test-runtime/server-matrix/architecture.xml) còn 18 ca HMAC V2 và 5 ca S2 mixed writer. Cả 23 thuộc [nhóm RED lịch sử](PS_PERSONAL_R07_HISTORICAL_FAILURE_TRIAGE_20261210.md). Không miễn trừ, thay oracle hay bật writer.

## R08 · nguồn bằng chứng

[Sổ biên nhận](PS_PERSONAL_BE4AAB42_RECEIPTS_20261213.json) SHA-256 `bf863604920b7d687edcf92f2af0a405d3dd3312e3b063f945cb2d8388e865ae`. Đã kiểm 15 lượt chạy, 77 tệp, PID/port theo log launcher, trạng thái dừng và 5 ZIP SQL/CAS qua CRC, hash DB và manifest. So trước/sau restore bộ MCP ba nguồn cho thấy cùng ba turn, bốn execution hoàn tất không giữ lease và hai invocation terminal. Hai DB đều đạt integrity và không vi phạm khóa ngoại. Các commit bổ sung chỉ thay đổi kiểm thử, chưa chạy toàn ma trận trên các commit đó.

## Khoảng trống nghiệm thu

| Gate | Phần cần tiếp tục |
| --- | --- |
| [U01–U04](../../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) | Tuyến chat Personal vẫn dùng DIRECT. Chưa hoàn tất chuyển sang AgentRuntime với mặc định tin cậy, selector và vòng đời taskless. |
| U05–U08 | Còn parity batch/restricted và retry, Skill/Memory/Asset qua đường chat hội tụ, B3/B4/B5 với quyền xuyên suốt mọi lần gửi và đối soát khi kết quả chưa rõ. |
| U09–U11 | Cần chứng minh thứ tự commit và terminal HTTP/SSE, hủy, deadline, resume và phục hồi qua đường hội tụ. Khi execution hết lease và Task còn RUNNING, [runbook](../../personal_server/RUNBOOK.md) yêu cầu kiểm tra các nhánh và dùng quyết định R8/R9. |
| U12–U15 | Thiếu so sánh Client cũ/mới sau chuyển tuyến, regression Task, lịch sử, multimodal, cấu hình và số liệu Agent đối chiếu với DIRECT theo ngưỡng Owner. |
| [GA01–GA04](../../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) | [Hợp đồng Goal](AOS2_UAR02A_GOAL_CONTRACT_20261211.md) còn ở mức đề xuất. Cần CRUD, provenance, revision, compaction và chứng cứ hoàn tất theo tiêu chí. |
| GA05–GA09 | Thiếu báo cáo bao phủ batch/nested/retry, restrictions hai phạm vi, scanner và kiểm fingerprint khi thay đổi. |
| GA10–GA14 | Chưa nghiệm thu ba mode HITL, ma trận rủi ro, consent gắn chính xác invocation, thay đổi quyền, timeout/reconnect, xử lý kết quả chưa chắc chắn. |

Chưa diễn tập với dữ liệu đại diện, chưa thống nhất RTO/RPO, chưa có review độc lập và quyết định Owner. Giữ R07 và UAR-08 ở HOLD.
