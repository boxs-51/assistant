# Bộ tài liệu chuẩn đề xuất cho Personal Server

PS-DOC v1.0 · 08/12/2026 (UTC+7) · Baseline mã `b0a7d21b783a7ea091aeedc785f90cb140720126` · Hồ sơ nghiên cứu để Owner rà soát

## Phạm vi và mục tiêu

> truoc khi tiep tuc vao cac buoc trien khai toi muon thuc hien lai quy trinh nguyen cuu lai kien truc va chon mot bo tai lieu chuan de hoa thanh truoc muc tieu hoan thien server ca nhan he thong hoat dong on dinh

Mục tiêu là một Owner có thể dùng Desktop Client để đăng nhập vào máy chủ cá nhân, chat với Provider thật, chạy và giám sát Agent/Task, kiểm soát Tool/Skill/MCP/HITL, đọc lại dữ liệu và lịch sử sau khi máy chủ khởi động lại hoặc được khôi phục. Nghiên cứu giữ đủ tám mục tiêu R01–R08 và các quyết định ADR-003, ADR-004 đã ghi trong repo. [Mục tiêu ban đầu](../checkpoints/current/PROJECT_PERSONAL_SERVER_FIRST_20261119.md) · [PS-COMPLETE-V1](../checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md) · [ADR-003](../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) · [ADR-004](../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md)

Phạm vi phát hành Personal đề xuất là một máy, một Owner, một tiến trình Gateway, Client online qua loopback và SQLite/CAS trên đĩa cục bộ. Client offline, định nghĩa Agent, Task/API và dữ liệu cũ đi cùng các gate tương thích. Multi-user, HA, chuyển database chính sang PostgreSQL, Docker làm môi trường phát hành Personal và triển khai từ xa nằm ngoài đường nghiệm thu Personal đề xuất. Tương thích PostgreSQL của các đường Agent/Skill hiện có và gate parity B3 vẫn được giữ. [Roadmap](../checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md) · [Personal launcher](../../se/src/personal_server.py)

Sau khi Personal ổn định, Telegram chatbot là kênh mở rộng đầu tiên. Khi thu hồi liên kết kênh, lịch sử đã lưu vẫn có thể phục vụ Memory của Owner theo quyền của từng nguồn. Bản ghi bên thứ ba cần nhãn nguồn riêng và quản lý tập trung. Tần suất gọi AI chuyên gia vẫn là quyết định mở. [Tài liệu có ghi chú Owner](../../artifacts/Kien-truc-va-luong-hoat-dong-Assistant-20261208.docx) · [Nghiên cứu Multi-Channel](../../artifacts/Nghien-cuu-Multi-Channel-Assistant-20261208.docx)

## Bốn tài liệu và quyền sở hữu nội dung

| Tài liệu | Câu hỏi trả lời | Nguồn gốc và người xác nhận |
| --- | --- | --- |
| **PS-DOC-01** · Trang này | Làm hệ thống cho ai, phạm vi nào, đọc tài liệu nào trước? | Owner xác nhận phạm vi. PS-COMPLETE-V1 giữ mục tiêu và thứ tự UAR. |
| [**PS-DOC-02** · Kiến trúc và quyết định](ARCHITECTURE.md) | Thành phần nào sở hữu quyền và dữ liệu, vì sao chọn kiến trúc này, chuyển tiếp thế nào? | Người phụ trách Gateway/Agent/Client/Storage đối chiếu với mã. ADR-003 và ADR-004 giữ các quyết định gốc. |
| [**PS-DOC-03** · Yêu cầu và nghiệm thu](ACCEPTANCE.md) | Khi nào được gọi là chạy được, khi nào đủ ổn định, cần chứng minh điều gì trên đúng SHA? | Người thực hiện cung cấp receipt. Reviewer độc lập và Owner đánh giá ứng viên phát hành. |
| [**PS-DOC-04** · Vận hành và khôi phục](RUNBOOK.md) | Kiểm tra trước khi chạy, quan sát, dừng, backup/restore và quay lui theo quy trình nào? | Người vận hành diễn tập trên dữ liệu thử. Owner quyết định vận hành dữ liệu thật. |

Khi cần cập nhật tiến độ, dùng [sổ công việc](../../CHECK_POINT_ACTION.md) và checkpoint của lượt chạy. Khi cần chi tiết UAR, dùng ADR theo tên và mã gate. Atlas AOS-2 và tài liệu AE-R0–R14 vẫn là tham chiếu theo phạm vi của chúng. Trạng thái lịch sử trong những tài liệu này không cập nhật tự động theo checkout. Bộ tài liệu này dẫn về các nguồn đó và bổ sung phần vận hành và nghiệm thu riêng của Personal. [Chỉ mục dự án](../PROJECT_DOCUMENTATION_INDEX.md) · [Atlas](../agent_platform/AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) · [AE checkpoint index](../checkpoints/tracks/AE_CHECKPOINT_INDEX.md)

## Đọc theo thứ tự quyết định

[Hợp đồng cảnh báo Tool/MCP cho Personal](TOOL_RISK.md) và [kế hoạch triển khai theo bước](IMPLEMENTATION.md) đưa quy định Project, Session và chỉ thị người dùng vào cùng đường đánh giá trước khi gọi công cụ.

1. Chốt phạm vi trên trang này và các quyết định trong tài liệu kiến trúc.
2. Đối chiếu mỗi mục tiêu R01–R08 với phép nghiệm thu và nguồn mã, rồi dùng runbook để kiểm tra tính khả thi của các bước vận hành.
3. Khi trở lại phát triển, dựng lại baseline test của đúng revision và chứng minh luồng Personal có thể vận hành. Giữ UAR ở thứ tự B3 → B4 → B5 → UAR-02/03 → UAR-04 → UAR-05/06/07 → UAR-08. Hai kết luận riêng là **chạy được Personal trong môi trường kiểm thử** và **đủ ổn định để Owner nghiệm thu ứng viên**. [Ma trận nghiệm thu](ACCEPTANCE.md)

## Đối chiếu tài liệu

| Vấn đề | Cách đọc tại revision ghim |
| --- | --- |
| `F-001` · Tài liệu điều hướng nói UAR-01 là bước sắp tới, trong khi checkpoint ghi đã tới B3. | Tra roadmap và checkpoint mới nhất khi đánh giá tiến độ. B3 còn partial, B4 HOLD. [README gốc](../../README.md) · [Receipt hiện tại](../checkpoints/current/AOS2_UAR01B3_GRANT_ORGANIZATION_CONTINUITY_20261207.md) |
| `F-002` · DIRECT xuất hiện cả trong tiêu chí P0 lịch sử và mục loại bỏ của ADR-003. | P0 mô tả đường kiểm thử baseline có chủ ý. Kiến trúc đích theo ADR-003 đưa mọi chat online đã được tiếp nhận qua AgentRuntime. [Mục tiêu tháng 11](../checkpoints/current/PROJECT_PERSONAL_SERVER_FIRST_20261119.md) · [ADR-003](../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) |
| `F-003` · Tín hiệu readiness, launcher thường và preflight dữ liệu có phạm vi khác nhau. | `/ready` đọc SQL và ping cache. Launcher thường đi thẳng vào Uvicorn. Launcher nghiêm ngặt kiểm tra dữ liệu SQLite sẵn có trước khi bind. Cần thêm phép nghiệm thu ghi/đọc lại và restore. [Readiness](../../se/src/transport/gateway/api/v1/health_router.py) · [Preflight launcher](../../se/src/personal_preflight_launch.py) |
| `F-004` · Hai phạm vi sao lưu sử dụng chung từ “backup”. | CLI hiện có sao lưu SQLite. Bundle SQL/CAS đi qua API riêng và cần tất cả writer dừng. Duyệt nghiệm thu khôi phục ở cấp bundle. [SQLite CLI](../../se/src/personal_storage.py) · [SQL/CAS bundle](../../se/src/personal_bundle.py) |

Phương pháp nghiên cứu gồm khảo sát repository (RS-63), so sánh kiến trúc bằng ADR (RS-64), đánh giá giai đoạn Legacy/Modern cùng tồn tại (RS-13) và đối chiếu tài liệu (RS-18). Bản v1.0 tự kiểm tra truy vết yêu cầu, đường dẫn và khớp mã. Tính khả thi vận hành được đánh giá từ mã và bằng chứng đã ghi. Nghiệm thu runtime, xác nhận reviewer độc lập và quyết định áp dụng bản v1.0 còn mở.
