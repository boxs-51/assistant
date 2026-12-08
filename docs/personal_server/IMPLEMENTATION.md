# Kế hoạch triển khai Personal Server

Baseline b0a7d21b · 08/12/2026 · Local development

| Bước | Thay đổi và phụ thuộc | Điều kiện xác minh |
| --- | --- | --- |
| 1 · Tài liệu | Hoàn thiện kiến trúc Personal và hợp đồng cảnh báo theo Session/dự án. Giữ mốc nghiệm thu R01–R08, không đổi cờ UAR. | Truy vết PS-RW-01–04 tới mã và test. |
| 2 · Cấu hình và phân giải nguồn | Thêm schema cảnh báo cùng bộ đọc Session/Project và chỉ thị của lượt hiện tại. Dùng SQL UoW hiện có. | Ca read-only khớp, đúng Owner và Project, không khớp, không nhầm lượt, và phủ cả chỉ thị prompt. |
| 3 · Tại lần gọi tool | Nối bộ đánh giá vào Personal composition và điểm gọi driver dùng chung. Pass turn ở DIRECT. | Cảnh báo đi trước driver, ca không có rule vẫn chạy, lỗi nguồn không dispatch, authority hiện có vẫn làm việc. |
| 4 · Hiển thị | Nối frame cảnh báo vào HTTP/SSE và Desktop bằng contract riêng, bảo toàn complete/WAITING/SSE timeout. | Chứng minh cảnh báo đúng turn, không lộ đối số, SSE vẫn hoàn tất, Desktop render độc lập với nội dung của model. |
| 5 · Kiểm chứng Personal | Chạy test mới, hồi quy auth/chat/capability và smoke boot/readiness có thể tái lập. Ghi bằng chứng và khoảng trống môi trường. | Chỉ đánh dấu ổn định khi ứng viên đạt [R01–R08](ACCEPTANCE.md) và các gate UAR hiện hành. |

Quay lui bằng cách tắt `tool_risk.enabled` hoặc hoàn nguyên lát mã/tài liệu. Lát cảnh báo dùng cấu hình và model SQL hiện hữu. Các mốc triển khai thực tế, provider thật, phục hồi trên dữ liệu Owner và thay đổi `ENFORCED` tuân theo gate đã ghi ở [runbook](RUNBOOK.md). Các điểm Personal và UAR đang chờ xác minh giữ nguyên trong [roadmap](../checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md).

## Bằng chứng triển khai cục bộ

Kiểm tra trên worktree phát triển dựa trên `b0a7d21b` với SQLite/CAS thử và Provider giả lập. Dữ liệu nghiệm thu được tạo riêng cho lần chạy.

| Lát | Kết quả |
| --- | --- |
| PS-RW-01–04 | **102 ca đạt** trong nhóm hồi quy Chat/Capability/Client. Kiểm nạp cấu hình từ môi trường, quy định Project/Session và tin người dùng, một thao tác đọc khớp nhiều nguồn, lỗi tra cứu chặn driver, cảnh báo SSE đúng Owner/lượt, Client vẫn nhận hoàn tất luồng. [Test Server](../../se/tests/transport/test_personal_tool_risk.py) · [Test Client](../../cl/tests/test_p0_02_sse_recovery_transport.py) |
| Khởi động và UAR‑01 foundation | **28 ca đạt** sau khi chạy trong môi trường Windows có quyền truy cập thư mục tạm pytest. Migration SQLite thử hoàn thành tới `33e_personal_memory_state` và preflight báo `HEAD_VERIFIED`. [Bootstrap](../../se/tests/architecture/test_ps_f01_personal_bootstrap.py) · [UAR foundation](../../se/tests/transport/test_uar01_agent_chat_foundation.py) |
| Personal lifecycle, lịch sử và warning | Lifespan thật và HTTP ASGI có đăng nhập, `/health` và `/ready` đạt. Cảnh báo Project + prompt xuất hiện trước read driver trong lượt SSE. Lượt kế tiếp qua JSON chỉ báo Project. Sau khi tạo lại ứng dụng, Client API đọc được lịch sử đã commit. |
| TCP restart và bao dữ liệu | Hai tiến trình loopback riêng khởi động với SQLite/CAS thử. Sau khi dừng tiến trình đầu và chạy PID mới, Owner đăng nhập và đọc lại lịch sử cùng bytes đã upload. Sao lưu SQL/CAS, restore vào đích mới rồi đọc lại từ PID riêng đều đạt. |
| Agent Task và HITL | Trên Personal chạy qua TCP, Owner tạo Agent Session, tạo Task, start và đọc trạng thái `COMPLETED` với Provider giả lập. **3 ca Tool/HITL đạt**, gồm approve/deny qua TCP/WebSocket với SQLite thử và thiếu callback phê duyệt. [Test Tool/HITL](../../se/tests/integration/test_ps_f04_tool_hitl_persistence.py) |
| Hồi quy offline | Ca đọc Tool trả 504 trên bản sao sạch `b0a7d21b` và trên worktree trước khi sửa fixture. Fixture giả lập context và Provider nhưng thiếu SessionRuntime phát terminal sau khi lưu kết quả. Sau khi nối SessionRuntime với bộ ghi tin nhắn trong bộ nhớ, cả phản hồi JSON và SSE đều có bản ghi khớp. **21 ca đạt** trong nhóm gateway offline và kiểm tra terminal. [Fixture offline](../../se/tests/e2e/test_v1_offline.py) · [Kiểm tra terminal](../../se/tests/transport/test_p0_02_direct_commit_emission.py) |
| Context và Memory | **11 ca đạt** trên worktree. Nhóm Signed HTTP dùng SQLite thử để đối chiếu phiên bản lựa chọn, Session và dữ liệu đưa vào model. Nhóm Desktop kiểm tra hợp đồng Client. [Signed HTTP](../../se/tests/transport/test_ps_memory_selection_signed_http.py) · [Client](../../cl/tests/test_ps_memory_selection_client_red.py) |
| Task trên PostgreSQL | **5 ca đạt** trong 9,53 giây trên đúng worktree với PostgreSQL 18.7 thử trên loopback và role giới hạn. Phạm vi gồm tranh quyền nhận root Task, replay và rollback ResumeClaim, hai claim cạnh tranh, và đọc kết quả sau commit khi quyền hợp lệ. Cluster đã dừng và `pg_ctl status` xác nhận. Receipt này thuộc worktree đang phát triển, tách khỏi số liệu B3 đã chốt trên `0167ddc2`. [Task parity](../../se/tests/integration/test_uar01b3_postgres_parity.py) · [Post-commit](../../se/tests/integration/test_uar01b3_postgres_grant.py) |
| Phạm vi còn mở | Lượt thu thập trong ba thư mục test nhận diện 5.381 ca khi dùng Pillow đã cài ngoài venv, trước ca Client bổ sung. Suite đầy đủ, parity UAR‑01B3, Provider thật, WebView vật lý và review độc lập vẫn cần bằng chứng. **Release HOLD.** [Gate B3](../checkpoints/current/AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md) |
