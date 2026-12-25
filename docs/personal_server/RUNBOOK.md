# Runbook Personal Server

PS-DOC-04 v1.0 · Quy trình đề xuất để diễn tập · Kiểm tra đường vào từ mã tại `b0a7d21b` · [Phạm vi](README.md) · [Nghiệm thu](ACCEPTANCE.md)

## Sau rà soát reconnect · 16/12/2026

[Ứng viên a5cdf9a1](../checkpoints/current/PS_PERSONAL_A5CDF9A1_20261216.md) · RELEASE HOLD, ENFORCED OFF.

Nếu ACK đến sớm, đợi cha ghi xong checkpoint và đọc lại Task trên kết nối hiện có. Lần đăng ký quét tối đa 16 mục. Các lượt đăng ký tiếp theo trong cùng tiến trình có thể thấy những trang sau. Nếu kết quả Tool đã có nhưng Task vẫn chờ AGENT, giữ nguyên dữ liệu và ghi lại trạng thái của từng cấp. Con trỏ phân trang chỉ lưu trong tiến trình. Khi cần khôi phục sau sự cố, dùng cùng Desktop có sổ invocation gốc.

## Đối soát Tool của Agent con · 16/12/2026

[Ứng viên 094c3353](../checkpoints/current/PS_PERSONAL_094C3353_20261216.md) · Personal một Owner, loopback, ENFORCED OFF, release HOLD.

Nếu Tool của Agent con mất phản hồi, kết nối lại bằng đúng Desktop, Owner và Session. Đối chiếu invocation, attempt, trạng thái của Tool và lịch sử cảnh báo trước khi quyết định tiếp. Nếu Desktop thiếu kết quả hoặc quyền đã thay đổi, giữ WAITING và bảo toàn cả hai sổ. Không gọi lại Tool để dò trạng thái. Khi đã tìm được terminal, kiểm tra riêng trạng thái Task và execution cha. Không tự sửa checkpoint, quota hay lease.

## 1. Chuẩn bị ứng viên

1. Ghi SHA, interpreter/venv, phiên bản SQLite của chính interpreter, OS, cổng, đường dẫn tuyệt đối SQLite/CAS, các driver bắt buộc/tùy chọn và provider/model đã chọn. Dữ liệu diễn tập đặt ở thư mục riêng. Kiểm tra cổng thuộc đúng process trước khi gửi thử. [Personal config](../../se/src/personal_server.py) · [Client config](../../cl/src/main.py)
2. Dùng cấu hình Personal loopback, một worker, auth bật, guest tắt, LEGACY và `ENFORCED` OFF. Giữ các writer gate theo trạng thái ứng viên. Cấu hình được ghép từ `se/config/default.yaml`, `.env` và môi trường OS có tiền tố `GATEWAY_` theo thứ tự ưu tiên tăng dần, rồi launcher áp ràng buộc Personal. Xác định có cấu hình đường Skill PostgreSQL hay dùng đường Personal SQLite. Chỉ ghi tên biến và kết quả kiểm tra, giữ bí mật ở nguồn cấu hình được quản lý. [ConfigLoader](../../se/src/infrastructure/config/core.py) · [Personal launcher](../../se/src/personal_server.py) · [Skill authority](../../se/src/main.py)
3. Xác nhận database ứng viên đã được chuẩn bị theo Alembic head của đúng SHA, là file hợp lệ và là đích mong muốn. Tạo database/migrate là thao tác vận hành riêng, diễn tập trước với `ASSISTANT_ALEMBIC_DATABASE_URL` trỏ tường minh vào bản sao hoặc DB thử. Launcher và preflight chỉ đọc DB ở bước kiểm tra trước bind. Công cụ tạo Owner đầu tiên chạy tương tác trên DB đã chuẩn bị và không đi kèm thao tác mở rộng người dùng. [SQL migration env](../../se/src/infrastructure/storage/migrations/sql/env.py) · [Owner bootstrap](../../se/src/personal_owner.py) · [Preflight](../../se/src/personal_preflight.py)
4. Kiểm tra lệch dependency và SQLite journal mode hiệu lực trên bộ dữ liệu diễn tập. Nếu dùng WAL, áp tiêu chí binary đã vá trong kiến trúc. Xem `pip check`, CI và suite trên venv đã chuẩn bị. Ứng viên Docker cần có kiểm chứng build, entrypoint và smoke riêng trước khi dùng cho Personal. [Kiến trúc · PS-ADR-04](ARCHITECTURE.md) · [Requirements](../../requirements-test.txt) · [Dockerfile](../../Dockerfile)

Kiểm kê không sửa database, chạy từ gốc repo với interpreter đã chọn.

```powershell
python --version
python -c "import sqlite3; print(sqlite3.sqlite_version)"
python -m pip check
python -m alembic -c alembic.ini heads
python -m se.src.personal_storage --help
```

`alembic heads` đọc head từ mã migration. Head quan sát ở baseline là `33e_personal_memory_state`. Giá trị revision của file SQLite là một bằng chứng riêng cần đọc bằng preflight. Quyết định schema sai/mất dừng ở bước chuẩn bị dữ liệu. [Migration head của baseline](../../se/src/infrastructure/storage/migrations/sql/versions/33e_personal_memory_state.py) · [Preflight đọc revision](../../se/src/personal_preflight.py)

## 2. Khởi động và đọc tín hiệu

Với DB và cấu hình diễn tập đã kiểm tra, chạy preflight rồi launcher nghiêm ngặt. Chờ `HEAD_VERIFIED` từ bước đầu. CLI preflight có thể in `ABSENT` khi thiếu bảng Alembic, còn launcher nghiêm ngặt yêu cầu đúng `HEAD_VERIFIED` mới bind. Dùng địa chỉ loopback với cổng của profile. Các ví dụ dưới đây áp dụng cho cổng mặc định 8000.

```powershell
python -m se.src.personal_preflight
python -m se.src.personal_preflight_launch
```

Trong terminal khác, sau khi kiểm tra PID/cổng.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/ready
python -m cl.src.main
```

Nếu dùng cổng khác, Client đọc `ASSISTANT_PERSONAL_GATEWAY_URL` hoặc `gateway_url` trỏ tới cùng cổng loopback. Sau readiness, đăng nhập qua Client, thực hiện một turn vào Session thử, xem kết quả và đọc lại lịch sử. Ghi route, profile, Provider/model thật hay mock, terminal ID và readback, rồi chạy thêm Agent Task và Tool/HITL theo mốc nghiệm thu. [Strict launcher](../../se/src/personal_preflight_launch.py) · [Client URL](../../cl/src/main.py) · [Ma trận R01–R05](ACCEPTANCE.md)

Personal Server giữ file `<sqlite>.personal.lock` cho suốt lifecycle. Khi launcher báo `Personal SQLite database is already in use`, đối chiếu tiến trình đang phục vụ và cổng đã cấu hình. Dừng tiến trình đó theo quy trình rồi thử khởi động lại. Khi nâng cấp, dừng launcher cũ trước khi mở cùng DB bằng ứng viên mới. Giữ file khóa tại chỗ vì nó lưu định danh profile. Bản restore vào đích mới tự tạo định danh khác, nên execution đang dở trong bundle cần đối soát. [Personal launcher](../../se/src/personal_server.py)

Lượt kiểm Gemini thật đã đạt với `gemini-3.5-flash-lite`. Profile đọc khóa từ `PROVIDER__CONFIGS__GEMINI__API_KEY` trong `.env` của repo. Chọn Provider `gemini` và model định danh tường minh trong Client. Với chat DIRECT đơn giản, kiểm một lần gọi `generateContent` cho mỗi lượt và nguồn Provider trên frame SSE của Gateway. Dùng nội dung giả lập trong các lượt diễn tập. [Kết quả kiểm chứng](IMPLEMENTATION.md) · [Google · vòng đời model](https://aistudio.google.com/docs/deprecations)

Để kiểm cảnh báo, cấu hình một quy định chung của dự án hoặc quy định theo Project/Session, rồi dùng một lượt thử với capability chỉ đọc. Có thể thêm dòng `@warn` vào tin nhắn thử để đối chiếu nguồn. Trong SSE kỳ vọng frame `tool_risk_warning` của đúng lượt trước terminal. Trong phản hồi JSON đồng bộ kiểm `tool_risk_warnings`. Dùng dữ liệu giả khi diễn tập đọc file. [Cấu hình mẫu và contract](TOOL_RISK.md)

## 3. Theo dõi và dừng có kiểm soát

| Tín hiệu | Xử lý |
| --- | --- |
| `/health` 200, `/ready` 503 | Xác nhận đúng process rồi kiểm lifecycle, wiring provider, truy vấn đọc SQL và cache. Chỉ dùng log đã khử nhạy cảm. Chờ readiness và một signed read/write mới tiếp tục nhận điểm nghiệm thu. |
| `/ready` 200, chat thật lỗi | Ghi error category, request/turn ID và driver/model. Đối soát stream/receipt với history. Giữ lượt ở trạng thái chưa chắc chắn nếu nguồn sự thật chưa có terminal. |
| Tool/Task chưa rõ kết quả | Lấy checkpoint và invocation/receipt. Ghi Owner decision và lần dispatch đã biết từ fixture. Chỉ cho chạy tiếp khi reconciliation xác định được trạng thái và quyền theo contract tương ứng. |
| Shutdown theo kế hoạch | Dừng nhận công việc mới, chờ quiesce và ghi trạng thái Task/Invocation còn dở. Dừng đúng PID do phiên vận hành sở hữu. Kiểm port đã rời và kiểm dữ liệu/asset sau lần chạy nếu đang diễn tập. |
| Crash/restart | Ghi PID cũ/mới, thời điểm lỗi và `/ready`. Kiểm lại terminal đã commit, WAITING/claim/lease và xem Client có đọc lại đúng turn. Giữ bằng chứng cho từng snapshot. |

[Health router](../../se/src/transport/gateway/api/v1/health_router.py) · [Lifespan và cleanup](../../se/src/main.py) · [Chat turn status](../../se/src/application/messages/status.py) · [Invocation store](../../se/src/infrastructure/storage/repositories/capability_invocations.py)

Trong diễn tập với execution dùng lease gia hạn, đối chiếu `GET /v1/multi-agent/executions/{execution_id}` bằng JWT của Owner. Khi bộ quét kết thúc execution quá hạn, phản hồi có `state=FAILED` và `result.error_code=AGENT_EXECUTION_LEASE_EXPIRED`. Biên nhận SQL xác nhận đúng một lần trả suất chạy. Nếu Task vẫn đang `RUNNING`, đọc trạng thái các nhánh và dùng quyết định xử lý Task theo R8/R9 để chọn bước tiếp theo. [Bằng chứng restart](IMPLEMENTATION.md#trả-suất-chạy-khi-lease-gia-hạn-của-agent-task-hết-hạn)

[Diễn tập a4ba3459](../checkpoints/current/PS_PERSONAL_A4BA3459_20261213.md) đã đối chiếu danh sách tại `GET /v1/multi-agent/tasks/{task_id}/branches` và nhánh tại `GET /v1/multi-agent/branches/{branch_id}`. Kiểm tra current_execution_id và mã lỗi trước khi Owner chọn cách xử lý. Nếu Owner chọn dừng Task, `POST /v1/multi-agent/tasks/{task_id}/cancel` đưa Task sang CANCELLED và đóng budget trong tình huống đã thử. Kiểm lại sau restart. Execution hết lease vẫn FAILED, active_executions bằng 0. Nhánh gốc giữ OPEN và active_branches bằng 1 trong budget CLOSED. Không tự gọi start lại hoặc sửa bộ đếm SQL.

## 4. Sao lưu, diễn tập restore và quay lui

1. Ghi rõ phạm vi backup. `python -m se.src.personal_storage` có `backup`/ `restore` cho SQLite, với `--source` và `--output`. SQL và bytes của Asset cần gói SQL/CAS. Repo cung cấp API `backup_personal_bundle` và `restore_personal_bundle` để dùng trong bước diễn tập. [SQLite CLI](../../se/src/personal_storage.py) · [Bundle API](../../se/src/personal_bundle.py)
2. Trước khi tạo bundle, dừng toàn bộ writer SQL và object. Người vận hành xác nhận quiescence thực tế trước khi truyền `writers_quiesced=True` cho API. Lưu bundle ở đường mới, khác database và asset root, rồi kiểm manifest và digest. Snapshot SQLite dùng Online Backup API. Quiesce giữ SQL và CAS cùng phạm vi nhất quán. [Bundle backup](../../se/src/personal_bundle.py) · [SQLite · Online Backup](https://sqlite.org/backup.html)
3. Restore vào DB và asset root mới, có parent directory riêng đã chuẩn bị. Kiểm head, integrity, foreign keys, counts dự kiến và byte hash trên cùng bộ restore. Dùng profile diễn tập trỏ vào bộ đó, chạy preflight, mở Client đọc lại một Session, một Task và Asset đại diện. Với bundle có Memory, so revision và provenance với snapshot trước khi sao lưu. Memory đã thu hồi phải tiếp tục ẩn khỏi danh sách và API chi tiết của Owner, đồng thời giữ dữ liệu nguồn trong SQL. Ghi mốc snapshot gần nhất và thời gian tới readback thành công. [Restore implementation](../../se/src/personal_bundle.py) · [SQL/CAS test](../../se/tests/transport/test_ps_f05_sql_cas_bundle_red.py) · [Lượt khôi phục Memory](../../.test-runtime/goal-personal-process-proof-20261208/memory-restore-794a031dece1/receipt.json)
4. Nếu cần quay lui ứng viên, ngừng admission, quiesce, đối soát turn/execution/invocation và bảo toàn bundle của trạng thái đang có. Kiểm tương thích schema và kho file trước khi chạy revision trước. Khi cần restore, chỉ dùng bộ nguồn có digest đã kiểm và xác nhận mốc dữ liệu chấp nhận mất. Chỉ nối lại Client vào đích được chọn sau khi `/ready`, signed read/write và readback thật qua. Sau UAR-07, đường quay lui là bản hoàn nguyên được review với migration tương thích. Ghi nhận rủi ro của invocation chưa biết kết quả trước khi cho phép thao tác tiếp theo. [ADR-003 · Rollback](../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) · [Mốc R05/R07](ACCEPTANCE.md)

## 5. Receipt vận hành tối thiểu

Lưu SHA/config đã khử nhạy cảm, PID và cổng, profile DB và asset, phiên bản SQLite/driver, thời điểm start và ready, kết quả Client readback, bundle hash, thời gian restart/restore, danh sách ca còn thiếu và người xác nhận. Cho tới khi có receipt đầy đủ, runbook v1.0 được xem là tài liệu diễn tập và ứng viên vẫn ở HOLD.
