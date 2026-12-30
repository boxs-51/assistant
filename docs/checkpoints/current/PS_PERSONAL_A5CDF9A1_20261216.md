# Personal Server · a5cdf9a1 · 16/12/2026

**DEVELOPMENT · RELEASE HOLD · ENFORCED OFF · Multi-Channel đóng.** [Nghiệm thu](../../personal_server/ACCEPTANCE.md) · [Triển khai](../../personal_server/IMPLEMENTATION.md) · [Biên bản trước rà soát](PS_PERSONAL_094C3353_20261216.md)

## R08 · mã nguồn

SHA `a5cdf9a13281051b8d2613020eb8643794e59084`, tree `34d9810a4ce4bf4fe1b59bd2a8f1bb239239d0a4`, parent `2bfcf92b0d39a895b2061f92d0c74ac5533ec731`. Checkout riêng `.test-runtime/ps16-wake`. [Bundle Git](../../../.test-runtime/personal-ps16-wake.bundle) SHA-256 `152953ce552bb088c2cbc70dfae62102abe0838710e9591113214310fcc9eaad` cần nền `09bd5fa9dca4202def9812800a2b07a592d1c839`. HEAD chính giữ nguyên. Đường dẫn .test-runtime chỉ có trên máy kiểm thử. Chưa đẩy lên remote.

## R03/R04 · mất phản hồi của Tool qua Desktop

[AgentRuntime](../../../se/src/runtimes/agent/runtime.py) phân biệt chờ Agent con và chờ kết nối. Agent cha không gọi Provider thêm để suy đoán kết quả khi Agent con đã ghi checkpoint chờ. [Gateway](../../../se/src/transport/gateway/api/v1/events_router.py) hỏi Desktop sau ACK đăng ký. [Store](../../../se/src/runtimes/agent/persistence.py) kiểm socket, thế hệ kết nối và quyền của chuỗi ủy quyền trước và sau khi hỏi. Giao dịch SQL không chờ mạng. [Repository](../../../se/src/infrastructure/storage/repositories/agent.py) kiểm Owner, Session, trạng thái Task và nhánh, lease đã nhả, checkpoint, ToolCall, quota từng cấp, attempt và fingerprint trước khi ghi kết quả theo revision.

Kết quả đã lưu ở Desktop chỉ chốt CapabilityInvocation của Tool. AgentToolResult vẫn PROVISIONAL. Các execution chờ AGENT hoặc CONNECTION. Chưa có bằng chứng tự tiếp tục toàn bộ chuỗi sau khi nhận được kết quả. Giữ đường RECOVERY trước ACK thiếu biên nhận R12-E ở trạng thái dừng theo [quyết định B5](PS_B5_FINAL_ACCEPTANCE_20261210.md).

### Phát hiện từ rà soát và phép thử trước sửa

| Mục | Tình huống | Xử lý |
| --- | --- | --- |
| F-001 · P2 | [Hai thứ tự Tool và Agent cháu](../../../.test-runtime/ps16-batch/.test-runtime/final-mixed-red.xml) trên 0b66aad5 chỉ nhận được một kết quả dù Desktop lưu đủ hai. | Xét từng invocation CONNECTION thuộc checkpoint của Agent con. Giữ execution ở AGENT trong khi chờ Agent cháu. |
| F-002 · P2 | [16 dòng đầu chưa rõ kết quả](../../../.test-runtime/ps16-batch/.test-runtime/final-rotation-red.xml) che dòng thứ 17 qua nhiều ACK. | Giới hạn 16 lần hỏi cho mỗi lượt đăng ký, xoay con trỏ trong Gateway theo Owner, Desktop và Session. Giữ tối đa 256 phạm vi. Con trỏ chỉ là gợi ý, mất khi đổi tiến trình. |
| F-003 · P2 | [Đăng ký sớm](../../../.test-runtime/ps16-batch/.test-runtime/final-mixed-red.xml) xảy ra trước khi cha nhả lease. | Đăng ký nhận thông báo trước lần quét đầu. Sau khi ghi checkpoint cha, đánh thức đúng phạm vi. Dừng theo vòng đời kết nối. |
| Quota | [Đổi biên nhận](../../../.test-runtime/ps16-batch/.test-runtime/final-quota-red.xml) ở lá hoặc cha trong khi chờ Desktop vẫn ghi COMPLETED trên 9d6dd17f. | So lại fingerprint biên nhận TOOL_CALL theo incarnation của budget cho từng cấp trước và sau truy vấn. |
| F-003 kết hợp | [Trên 2bfcf92b](../../../.test-runtime/ps16-wake/.test-runtime/final-early-paged-red.xml), thông báo sau commit dùng con trỏ trang kế tiếp nên bỏ qua dòng đã đủ điều kiện ở trang trước. | Quét riêng Task vừa commit từ đầu, từng trang tám dòng theo thứ tự tăng, tách khỏi con trỏ ACK và không chọn RECOVERY. |

[Kiểm tra trước sửa kết hợp](../../../.test-runtime/ps16-batch/.test-runtime/final-watch.xml) đạt 22/22 trên mã 4ef93dfa. Dừng các nhóm hồi quy còn dở trên bản đó để chuyển sang ứng viên hiện tại. [Kiểm tra sau sửa](../../../.test-runtime/ps16-wake/.test-runtime/final-wake-target.xml) đạt 23/23 trên mã đã chốt thành a5cdf9a1. Các lượt trước commit, thử lặp và nhóm con không cộng vào tổng hồi quy. [Ca WebSocket](../../../se/tests/e2e/test_uar01b4_child_reconnect.py) dùng Desktop ledger SQLite, Tool vô hại không idempotent, một kết quả thật từ Agent con và 16 dòng tồn mô phỏng trong ca kết hợp. [Ca Gateway](../../../se/tests/transport/test_b5_client_ready_reconciliation.py) kiểm con trỏ và dọn đăng ký bằng store thử.

### Rà soát riêng

Phiên chỉ đọc `/root/review_personal` đã rà lần lượt `83c10468..094c3353`, `094c3353..4ef93dfa` và `4ef93dfa..a5cdf9a1`. Kết luận ban đầu REVISE. F-001, F-002 và quota đã có bằng chứng sửa. F-003 đóng trong phạm vi Personal một worker sau lượt cuối. Reviewer kiểm cả thay đổi mã, JUnit và chạy lại logic Gateway với 17 dòng tổng hợp. Việc đăng ký lại trên cùng socket đúng lúc commit có thể gộp hai tín hiệu và để lượt quét chung tới ACK kế. [Desktop hiện hành](../../../cl/src/core/client_runtime.py) thay kết nối khi đăng ký lại. Chưa có kiểm chứng toàn bộ backlog thật trên SQL hoặc nhiều worker. Rà soát này không xác nhận vật lý, không thay thế nghiệm thu phát hành hay quyết định Owner.

## Điều kiện chạy

Windows, Python của venv dự án và thư viện hệ thống Python 3.12 sau venv. Các suite dùng thư mục tạm riêng, `-B -q -p no:cacheprovider --tb=short --show-capture=no --disable-warnings`. [Bộ chạy](../../../.test-runtime/personal_matrix_a5cdf9a1.py) kiểm HEAD sạch và [4.925 selector](../../../.test-runtime/ps16-wake/.test-runtime/server-selectors.txt). [Đối chiếu JUnit](../../../.test-runtime/personal_junit_a5cdf9a1.py) theo ID và SHA. Mỗi cụm PostgreSQL dùng cổng loopback riêng cho hồi quy. SQLite là DB của profile Personal.

Chuỗi vận hành dùng `PERSONAL_QA_EXPECTED_SHA` bằng SHA đầy đủ của ứng viên, một Owner thử, một worker trên IPv4 loopback, SQLite head `33e_personal_memory_state` và CAS cục bộ. WebView2 thật chạy ẩn theo kịch bản. Mỗi lần restore dùng đích mới. Dữ liệu và quyết định HITL là fixture. Lượt Gemini chỉ gửi chuỗi thử tổng hợp. Các mốc thời gian ghi theo biên nhận từng tiến trình.
