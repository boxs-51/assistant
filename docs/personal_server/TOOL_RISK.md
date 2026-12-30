# Cảnh báo rủi ro của Personal Server

Bản thiết kế triển khai v1 · 08/12/2026 · Phạm vi Personal trước khi mở rộng đa kênh

## Sau rà soát reconnect · 16/12/2026

[Ứng viên a5cdf9a1](../checkpoints/current/PS_PERSONAL_A5CDF9A1_20261216.md) · RELEASE HOLD, ENFORCED OFF.

Khi cùng lô có Tool từ xa và Agent con, Agent có thể chờ AGENT trong lúc một invocation Tool chờ CONNECTION. Giữ riêng mã invocation, cảnh báo, attempt và quyết định của từng Tool. Đối soát sau khi cha ghi checkpoint kiểm lại biên nhận TOOL_CALL cả ở cha lẫn con. Nếu dữ liệu đã thay đổi thì giữ chờ. Không phát lại cảnh báo như một lần dispatch mới.

## Đối soát Tool của Agent con · 16/12/2026

[Ứng viên 094c3353](../checkpoints/current/PS_PERSONAL_094C3353_20261216.md) · Personal một Owner, loopback, ENFORCED OFF, release HOLD.

Khi Agent gọi Agent con, từng invocation lưu nguồn cảnh báo theo lần gọi tương ứng. Đối soát kết quả cũ từ Desktop không tạo attempt, quyết định HITL hoặc tác động mới. Kiểm tra bằng [ca TCP/WS ba cấp](../../se/tests/e2e/test_uar01b4_child_reconnect.py). Khi chưa xác định được kết quả, giữ WAITING.

## Yêu cầu

| ID | Điều phải quan sát |
| --- | --- |
| PS-RW-01 | Tool/MCP khớp quy định của dự án, Session hoặc chỉ thị tường minh của người dùng trong lượt đang chạy tạo cảnh báo trước lần gọi driver, kể cả thao tác chỉ đọc. |
| PS-RW-02 | Dự án được xác định từ liên kết SQL của Session đã thuộc Owner. Agent, tool result và metadata định tuyến không đặt được quy định dự án hoặc thay thế quyền hiện hành. |
| PS-RW-03 | HTTP chat stream và Desktop hiển thị cảnh báo của đúng lượt. HTTP chat đồng bộ có thể trả cảnh báo cùng kết quả. API chi tiết Personal Task và màn hình Agent Studio hiển thị cảnh báo của đúng Task đang theo dõi hoặc mở lại. Cảnh báo chứa mã công cụ, mã invocation, số attempt và phạm vi quy định khớp. |
| PS-RW-04 | Cảnh báo bổ sung vào CapabilityRuntime hiện có. Quyền, xác nhận HITL, timeout, retry, kết quả terminal và hành vi khi cấu hình không có quy định tiếp tục được kiểm theo đường hiện hữu. |

[Ứng viên 83c10468](../checkpoints/current/PS_PERSONAL_83C10468_20261214.md) đạt 20/20 khi chạy lại ma trận tám tổ hợp. Với Agent lồng nhau, kiểm tra qua một giao dịch đọc riêng khi driver nhận việc, trước khi cấp suất cho execution con. Lần gọi con khớp Project và Session. Lần gọi cháu khớp thêm chỉ thị prompt của Task gốc. Trong thử nghiệm MCP stdio qua Desktop, cảnh báo đọc được khi chờ HITL và hiển thị lại sau restore. Duyệt có một lần gọi driver, từ chối không gọi.

[Ma trận tám tổ hợp trên a4ba3459](../checkpoints/current/PS_PERSONAL_A4BA3459_20261213.md) có 16 ca Task qua hai quyết định tại guard và bốn ca chat với tám invocation đồng thời mỗi lượt. Kiểm riêng nguồn trước dispatch và số lần gọi. Kết quả với transport giả lập được tách khỏi lượt MCP stdio và WebView2 thật.

## Thiết kế áp dụng

- **Quy định dự án và Session.** Owner/operator cấu hình danh sách theo ID thật trong `tool_risk.project_rules` và `tool_risk.session_rules`. Mỗi mục có `capability_id` chính xác và có thể giới hạn bằng các trường chuỗi trong `match_arguments`. Một thao tác có thể khớp nhiều nguồn. Bộ kiểm so sánh trực tiếp với đối số chuỗi hoặc từng mục trong đối số dạng danh sách. Bỏ `match_arguments` để bao phủ mọi cách gọi capability. Đường dẫn tương đương và alias riêng của từng driver cần hợp đồng phân giải đích trước khi áp dụng quy định theo file cho các dạng đó.
- **Quy định trong prompt.** Owner có thể thêm một dòng tường minh dạng `@warn {"capability_id":"file.read","match_arguments":{"file_paths":"notes/report.md"}}`. Với chat, máy chủ đọc tin user đã lưu của đúng lượt và Session. Với Agent Task, máy chủ đọc `input.prompt` đã lưu qua liên kết Execution, Task, Session và Owner. Quy định có hiệu lực trong phạm vi đã khai báo. Quy định áp cho cả Session dùng cấu hình Session. Việc diễn giải tự động từ văn xuôi vẫn là phần thiết kế đang mở.
- **Thời điểm.** Ngay trước lần gọi driver của CapabilityRuntime, đánh giá nguồn cảnh báo theo Identity, Session, dự án và đối số hiện hành. Emit cảnh báo theo invocation/attempt cùng các nguồn khớp. Không đưa mô tả quy định, nội dung file hoặc giá trị đối số vào thông báo. Nhánh cảnh báo chỉ bổ sung đánh giá và hiển thị. Authorization, grant và HITL giữ vai trò quyết định truy cập.
- **Hiển thị.** Dùng frame SSE chat riêng, ghép theo Session, turn và Owner. HTTP đồng bộ có danh sách thông báo nếu đã ghi nhận. Cảnh báo được phát trước khi gọi driver, còn thời điểm người dùng thấy UI phụ thuộc tốc độ truyền và render. Các driver hiện có vẫn tự áp ranh giới bảo vệ của chúng. Lỗi tra nguồn cảnh báo dừng lượt gọi driver để tránh bỏ qua cảnh báo bắt buộc.
- **Agent Task.** Khi invocation có execution, runtime ghi các nguồn cảnh báo vào metadata của attempt đang chạy trước khi gọi driver. API chi tiết Task trả tối đa 64 cảnh báo mới nhất qua liên kết Task, Execution, Session và Owner. Agent Studio đọc dữ liệu qua vòng cập nhật trạng thái và khi Owner mở Task đã lưu. Trạng thái Task, kết quả Tool và quyết định HITL vẫn có trường riêng. Thời điểm màn hình cập nhật phụ thuộc chu kỳ đọc trạng thái.
- **Kiểm quyền sau HITL.** Khi Server yêu cầu xác nhận cuối, Desktop phải nhận được quyết định hợp lệ cho đúng lần gửi trước khi gọi driver hoặc trả lại kết quả đã lưu. Nếu grant bị thu hồi rồi cấp lại trong lúc chờ, lần gửi cũ không được dùng grant mới. Việc kiểm lại không tính thêm quota và không thay đổi các nguồn cảnh báo. [Kiểm thử R7 và R12-F3](../checkpoints/current/PS_PERSONAL_CB45FA43_20261213.md)
- **Tool chạy dài.** Trên runner có lease, đăng ký và driver tại lần gửi phải khớp với lần đã duyệt. Đổi loại thực thi hoặc thay binding trong khi chờ làm mất quyền gửi của invocation cũ. Đánh giá cảnh báo đi trước dispatch. [Ca kiểm quyền và hủy khi đang chạy](../checkpoints/current/PS_PERSONAL_A4BA3459_20261213.md)
- **Khôi phục Tool đang chờ.** Trạng thái execution lưu liên kết turn do Workflow tạo, gắn với đúng execution. Sau resume, chỉ tra lại quy định prompt khi liên kết vẫn khớp invocation đã lưu. Execution cũ thiếu liên kết vẫn dùng quy định Project/Session. Log ghi cảnh báo khi stream chat đã đóng. Phát lại cảnh báo cho Desktop đã ngắt kết nối còn cần bằng chứng và hợp đồng riêng.
- **AI chuyên gia.** Lát đầu ưu tiên bộ quy định tất định để cảnh báo được cả khi model không khả dụng. Báo cáo cung cấp ranh giới cho AI chuyên gia bổ sung sau khi đo bao phủ, độ trễ và chi phí. AI chuyên gia không tự cấp quyền hoặc đổi quy định.

Đối chiếu [ADR-004, S01–S07 và H05](../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md), [Project và Session](../../se/src/infrastructure/storage/models/sql/chat_data/project.py) và [CapabilityRuntime](../../se/src/runtimes/capability/runtime.py).

## Cấu hình Personal mẫu

`default_project_rules` là quy định chung của dự án Personal, áp cả khi Session chưa liên kết với một Project trong SQL. `project_rules` bổ sung quy định của Project thật. Mở phần cấu hình này trong cấu hình Personal do Owner quản lý rồi kiểm bằng một lượt dữ liệu thử.

```yaml
tool_risk:
  enabled: true
  prompt_rules_enabled: true
  default_project_rules:
    - capability_id: file.read
      match_arguments:
        file_paths: notes/report.md
  project_rules:
    project-id:
      - capability_id: file.read
  session_rules:
    session-id:
      - capability_id: file.read
```

Trên PowerShell có thể kiểm cấu hình theo phiên terminal mà không sửa YAML:

```powershell
$env:GATEWAY_TOOL_RISK__DEFAULT_PROJECT_RULES = '[{"capability_id":"file.read","match_arguments":{"file_paths":"notes/report.md"}}]'
```

Cấu hình `GATEWAY_TOOL_RISK__ENABLED=false` tắt lớp cảnh báo sau khi khởi động lại Personal Server.
