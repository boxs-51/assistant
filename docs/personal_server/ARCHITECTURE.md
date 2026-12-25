# Kiến trúc Personal Server

PS-DOC-02 v1.0 · Kiến trúc đề xuất và đối chiếu mã ở `b0a7d21b` · [Phạm vi](README.md) · [Nghiệm thu](ACCEPTANCE.md)

## Sau rà soát reconnect · 16/12/2026

[Ứng viên a5cdf9a1](../checkpoints/current/PS_PERSONAL_A5CDF9A1_20261216.md) · RELEASE HOLD, ENFORCED OFF.

Sau mỗi lần Desktop đăng ký, Gateway quét tối đa hai trang, mỗi trang tám kết quả theo Owner, Client và Session. Con trỏ luân phiên trong bộ nhớ của worker. Lúc Agent gốc ghi xong checkpoint chờ, Store đánh thức kết nối cùng phạm vi để đọc lại riêng Task từ đầu. Thông báo có thể gộp theo Task và tự hủy theo socket. SQL vẫn quyết định quyền ghi từng kết quả. Kiểm lại biên nhận quota của Tool tại mọi cấp. Phạm vi này dùng một worker trên loopback.

## Đối soát Tool của Agent con · 16/12/2026

[Ứng viên 094c3353](../checkpoints/current/PS_PERSONAL_094C3353_20261216.md) · Personal một Owner, loopback, ENFORCED OFF, release HOLD.

Khi mất phản hồi của Tool ở Agent con, execution gọi Tool chờ CONNECTION và cha chờ AGENT. Capability ủy quyền chờ DEPENDENCY. Sau khi Desktop đăng ký, Gateway hỏi lại đúng invocation ngoài giao dịch SQL. Trong giao dịch mới, Store kiểm lại quyền và chuỗi ủy quyền trước khi ghi terminal ở CapabilityInvocation. Quyền tiếp tục execution cần được chứng minh riêng.

## 1. Kiến trúc quan sát được

Desktop Client có Gateway client, WebView bridge và Capability/HITL cục bộ. Server FastAPI lắp Auth, Chat, Session, Agent, Capability và Provider trong một tiến trình qua ApplicationContainer và RuntimeKernel. Personal launcher ghim loopback, một worker, auth bật và guest tắt. Nhánh hiện tại vẫn khởi tạo cả hai đường DIRECT và AgentRuntime. [Client entrypoint](../../cl/src/main.py) · [ClientRuntime](../../cl/src/core/client_runtime.py) · [Gateway/Container wiring](../../se/src/main.py) · [Personal launcher](../../se/src/personal_server.py)

```mermaid
flowchart LR
    C["Desktop Client"] --> G["Gateway và Auth"]
    G --> W["Workflow và định tuyến chat"]
    W --> D["DirectChatRuntime"]
    W --> A["AgentRuntime"]
    D --> P["Provider adapter"]
    A --> P
    A --> K["Capability Runtime"]
    K --> H["Host Client / MCP / HITL"]
    G --> S["SQLite qua SQL UoW"]
    A --> S
    G --> B["CAS local cho file/blob"]
```

Sơ đồ mô tả đường chính tại snapshot. DIRECT có đường capability đọc giới hạn theo chính sách hiện hành. Writer turn và post-audit lifecycle có gate riêng. Server default của UAR-01A là opt-in mặc định tắt, độc lập với `ENFORCED`. Các lớp hiện có cần thêm bằng chứng hoạt động để xác nhận khả năng taskless/turn theo UAR-04. [Workflow](../../se/src/runtimes/workflow/runtime.py) · [DIRECT](../../se/src/runtimes/chat/direct.py) · [Cấu hình lựa chọn và writer](../../se/src/infrastructure/config/schemas.py)

## 2. So sánh phương án

Tiêu chí là khớp nhu cầu một Owner, tận dụng dữ liệu và API đang có, gom chủ sở hữu quyền và trạng thái, chứng minh được restart/restore và có thể quay lui khi chưa qua cutover. Lịch sử và giới hạn quyền tuân theo các ADR hiện hành.

| Phương án | Thuận lợi | Chi phí và rủi ro | Quyết định |
| --- | --- | --- | --- |
| A · Duy trì DIRECT và Agent như hai tuyến dài hạn | Có đường chạy hiện tại, dễ so baseline. | Hai nơi cần giữ quyền, Memory, lỗi, timeout, commit và SSE tương đương. Lệch định hướng ADR-003. | Dùng tại giai đoạn tương thích để so sánh và giữ an toàn cho đường hiện hữu. |
| B · Một Gateway, hợp nhất online vào AgentRuntime hiện có, SQLite/CAS cục bộ | Tái sử dụng resolver, Task/AgentStore, Capability, Provider, SQL UoW và Desktop Client. Có thể kiểm thử theo lát và giữ API/dữ liệu. | Phải chứng minh parity policy, lease, recovery, commit/SSE và UI qua các gate UAR. Có giới hạn đồng thời của SQLite cần đo. | **Chọn cho Personal.** Nối đường mới theo gate và chỉ chuyển mặc định sau khi chứng minh parity. |
| C · Đưa PostgreSQL/Redis, nhiều worker hoặc runner bên ngoài thành yêu cầu ban đầu | Có đường mở rộng khi tải hoặc nhiều máy là yêu cầu thực tế. | Tăng số backend, bộ phận đồng bộ/recovery và chi phí chuyển dữ liệu, phân quyền, backup. Quyền và checkpoint hiện nằm trong runtime và kho dữ liệu đang có. | Để sau Personal. Giữ contract PostgreSQL của phần đang dùng trong quá trình phát triển. Xem xét lại nếu Owner cần nhiều máy/HA hoặc số liệu tải cho thấy phương án B không đạt. |

Một agent loop có thể tích hợp tool và dừng tại kết quả cuối. Checkpoint execution và bộ nhớ dài hạn có vai trò khác nhau. Hai mô hình tham chiếu củng cố quyết định giữ AgentRuntime/AgentStore và tách conversation memory khỏi quyền tiếp tục thực thi. Nghiệm thu repo dựa vào kiểm thử của repo. [OpenAI Agents SDK · Agent loop](https://openai.github.io/openai-agents-python/running_agents/#the-agent-loop) · [LangGraph · Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

## 3. Thành phần và chủ sở hữu đích

| Thành phần | Trách nhiệm | Mã để đối chiếu |
| --- | --- | --- |
| Client, Gateway và Auth | Client hiển thị và đối soát lịch sử/stream. Gateway sở hữu transport và Identity tin cậy. Auth/Core giữ ranh giới logic trong một server. | [Client bridge](../../cl/src/ui/personal_chat_bridge.py) · [Chat HTTP/SSE](../../se/src/transport/gateway/api/v1/chat_router.py) · [Auth](../../se/src/transport/gateway/api/v1/auth_router.py) |
| Admission và AgentRuntime | Workflow chọn Agent theo policy do server sở hữu. Một AgentRuntime xử lý chat online và execution của Task, có fence theo version, grant và lease. Chat thường ưu tiên taskless theo ADR-003. | [Workflow](../../se/src/runtimes/workflow/runtime.py) · [Resolver](../../se/src/runtimes/agent/resolver.py) · [AgentRuntime](../../se/src/runtimes/agent/runtime.py) · [AgentStore](../../se/src/runtimes/agent/persistence.py) |
| Context, Memory và Skill | History, summary, Memory selection, Skill và Asset cung cấp dữ liệu đã kiểm quyền cho đúng Session/Owner và revision. Quyền bị thu hồi phải được kiểm lại ở điểm sử dụng theo contract. | [Context manager](../../se/src/context/manager.py) · [Personal Memory](../../se/src/infrastructure/storage/services/personal_memory_read.py) · [Agent Context adapter](../../se/src/runtimes/agent/adapters/context.py) |
| Capability, MCP và HITL | Server sở hữu admission, invocation identity, receipts và đối soát. Client/driver sở hữu tác động cục bộ sau khi có quyền. Goal và Risk Scanner tham gia theo ADR-004 và giữ ranh giới đồng ý của Owner. | [CapabilityRuntime](../../se/src/runtimes/capability/runtime.py) · [Invocation store](../../se/src/infrastructure/storage/repositories/capability_invocations.py) · [MCP Adapter](../../cl/src/mcp_client/mcp_adapter.py) · [ADR-004](../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) |
| Provider | Adapter chọn model/capability phù hợp, quản deadline, trả lỗi rõ ràng và giữ chính sách egress. Model/File/Embedding tiếp tục có contract riêng. QA dùng fake/mock. Nghiệm thu có ít nhất một provider thật đã định danh. | [Provider runtime](../../se/src/runtimes/provider/runtime.py) · [Inference adapter](../../se/src/runtimes/agent/adapters/inference.py) · [Provider dispatcher](../../se/src/transport/gateway/api/v1/provider_dispatch.py) |
| SQL và CAS | SQL UoW nắm canonical Session, Message, Task, Execution, checkpoint, grant và receipt. CAS nắm bytes có digest, SQL nắm metadata và liên kết. Cache và chỉ mục có tính dẫn xuất trong kiến trúc đề xuất. | [SQL UoW](../../se/src/infrastructure/storage/core/unit_of_work.py) · [MessageService](../../se/src/application/messages/service.py) · [Assets](../../se/src/application/assets/service.py) · [Storage manager](../../se/src/infrastructure/storage/core/manager.py) |

### Quyết định triển khai chi tiết đề xuất

- **PS-ADR-01 · Một tiến trình, một bộ dữ liệu cá nhân.** Lifecycle Personal giữ khóa độc quyền trong file `<sqlite>.personal.lock` ở cùng thư mục với SQLite. Factory lấy khóa trước khi khởi tạo storage và giữ đến khi tài nguyên đã đóng. Tiến trình thứ hai dùng cùng đường dẫn phải dừng trước readiness. Hồ sơ cấu hình khi nghiệm thu ghi rõ driver bắt buộc và tùy chọn. YAML hiện bật Redis và Chroma tùy chọn, dùng SQLite và Object Local bắt buộc. Storage engine dùng cache in-memory mặc định khi caller không chỉ định driver. Skill publication có đường SQLite Personal và đường PostgreSQL khi được cấu hình. [Personal launcher](../../se/src/personal_server.py) · [Lifespan](../../se/src/main.py) · [YAML](../../se/config/default.yaml) · [Storage manager](../../se/src/infrastructure/storage/core/manager.py)
- **PS-ADR-02 · Một turn có một kết quả terminal đã commit.** Session giữ cuộc hội thoại. Turn đại diện yêu cầu và kết quả. Execution đại diện một lần chạy. Task có thể rỗng cho chat theo hướng đích. Client gặp ngắt kết nối đọc lại theo tương quan turn/session, giữ trạng thái chưa chắc chắn tới khi có receipt. Provider/Tool có tác động chưa rõ phải đi qua đối soát invocation trước khi cho chạy tiếp. [ADR-003](../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) · [Turn receipts](../../se/src/infrastructure/storage/repositories/chat_data/turn_receipts.py) · [Chat status service](../../se/src/application/messages/status.py)
- **PS-ADR-03 · Tách readiness và phục hồi cấp ứng dụng.** `/health` báo liveness. `/ready` kiểm tra wiring Provider, truy vấn đọc SQL và ping cache. Signed Chat/Task đối soát bằng SQL và diễn tập restore chứng minh đường làm việc. Dùng launcher preflight nghiêm ngặt cho ứng viên có DB đã chuẩn bị nếu đạt nghiệm thu, giữ bước chuẩn bị database riêng. [Health/ready](../../se/src/transport/gateway/api/v1/health_router.py) · [Strict preflight](../../se/src/personal_preflight.py) · [Runbook](RUNBOOK.md)
- **PS-ADR-04 · Lưu trên đĩa cục bộ và kiểm tra SQLite đến đúng binary.** Repo hiện không ghim `journal_mode` ở SQLite driver. Interpreter kiểm toán báo SQLite `3.49.1`, còn mode và binary của máy vận hành chưa được đo. Trước khi sử dụng WAL, xác minh journal mode hiệu lực và phiên bản hoặc build đã có bản vá WAL-reset theo upstream. Giữ SQLite trên đĩa cục bộ. SQLite Online Backup API tạo snapshot SQL. Snapshot SQL/CAS nhất quán cần quiesce cả hai loại writer theo hợp đồng bundle của repo. [SQLite driver](../../se/src/infrastructure/storage/drivers/sqlite/driver.py) · [SQLite · WAL](https://sqlite.org/wal.html) · [SQLite · Online Backup](https://sqlite.org/backup.html) · [Personal bundle](../../se/src/personal_bundle.py)

## 4. Chuyển tiếp và xử lý lỗi

Lát cảnh báo rủi ro cho Personal đọc quy định Project và Session từ nguồn đã xác minh, đánh giá tại điểm gọi driver chung và gắn cảnh báo vào lượt chat. Tool chỉ đọc vẫn được đối chiếu với quy định tài nguyên. [Hợp đồng cảnh báo](TOOL_RISK.md)

Trên tuyến Agent có lease đang thử nghiệm, Server lưu lô ToolCall vào iteration trước khi tính quota. Lần gửi đầu kiểm các bản ghi đã lưu, quyền runner và lease. Với Remote Tool, Server kiểm trước frame WebSocket và xác nhận lại đúng lần gửi khi Desktop đã qua HITL, ngay trước lúc Desktop kiểm đăng ký và gọi driver. Bước xác nhận này cũng áp dụng khi R7 tiếp tục Tool và khi R12-F3 khôi phục Tool có kiểm quyền. Nếu Desktop đã có kết quả terminal, nó chờ xác nhận cho lần gửi mới rồi mới trả lại kết quả, không gọi lại driver. Vòng đời consent theo UAR-03 còn mở. [Lần gửi đầu](IMPLEMENTATION.md#kiểm-quyền-server-ở-bước-cuối-sau-hitl) · [Tiếp tục và đọc lại](../checkpoints/current/PS_PERSONAL_CB45FA43_20261213.md)

[Ứng viên 83c10468](../checkpoints/current/PS_PERSONAL_83C10468_20261214.md) cho Agent con dùng chung nhánh với cha trên runner thử nghiệm. Execution con có lease riêng và một suất song song. Cha giữ vị trí đầu nhánh. Trước khi giao việc, gửi suy luận, gọi Tool hoặc ghi kết quả, runtime xác minh chuỗi quyền của cha. Khi dừng đột ngột ở bước chuẩn bị suy luận của con, recovery đã trả suất của cả hai sau khi hết lease trong fixture SQLite. Chưa bật runner này làm tuyến mặc định.

[Ứng viên a4ba3459](../checkpoints/current/PS_PERSONAL_A4BA3459_20261213.md) cho phép Tool chạy dài trên runner có lease trong deadline của execution và iteration. Trước lúc gọi, runtime kiểm lại đăng ký, driver và implementation đã duyệt. Khi đọc lại Skill cục bộ đã nạp để gửi Provider, kể cả retry và fallback, hệ thống xác minh manifest và nội dung instruction. Mất tệp hoặc thay đổi nội dung sẽ chặn gửi bản cũ. Kết quả đã ghi ở lượt trước được giữ nguyên.

Với Task Personal lần chạy đầu, runtime lưu định danh profile SQLite và định danh lượt khởi động vào execution. Khi Owner hủy sau crash, TaskBudget chỉ kết thúc root execution còn ở revision đầu nếu bản ghi thuộc cùng profile và lượt khởi động trước. Task, execution và số suất đang dùng cập nhật cùng giao dịch. File khóa mang định danh profile riêng cho từng bộ dữ liệu. Lịch sử invocation được giữ để đối soát kết quả bên ngoài. [Personal lifespan](../../se/src/personal_server.py) · [TaskBudget](../../se/src/runtimes/agent/task_budget.py)

| Điểm lỗi hoặc thay đổi | Hành vi yêu cầu | Bằng chứng cần lấy |
| --- | --- | --- |
| Khởi động, lỗi schema hoặc cache/driver | Preflight từ chối DB thiếu/sai revision trước khi bind trong profile nghiêm ngặt. Readiness thể hiện phụ thuộc bắt buộc. Phụ thuộc tùy chọn có hành vi degrade đã kiểm tra. | PID/port, version DB, `/health`, `/ready`, signed read/write, shutdown. |
| Mất SSE, timeout hoặc mất quyền | Giữ correlation, đọc committed history, báo trạng thái chưa rõ khi nguồn không đủ. Revoke/cancel làm vô hiệu quyền cũ theo contract và giải phóng tài nguyên sở hữu. | Timestamp/sequence, receipt, lookup Client và số runner/lease còn giữ. |
| Process crash ở RUNNING/WAITING | Giữ dữ liệu đã commit. Chỉ Owner lease hợp lệ mới có quyền tiếp tục. Đối soát invocation chưa biết kết quả. | Hai PID, SQL checkpoint/lease và số lần dispatch của fixture vô hại. |
| Cutover DIRECT → AgentRuntime | B3/B4/B5 trước activation. UAR-02/03/04 đạt parity trước UAR-05. Đo cả online và offline Client. UAR-07 cần rà toàn bộ caller online, UAR-08 giữ U01–U15 cùng GA01–GA14. | [ADR-003](../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md) · [ADR-004](../agent_platform/AOS_2_GOAL_RISK_HITL_V2.md) · [Ma trận nghiệm thu](ACCEPTANCE.md) |

Trong tuyến thử nghiệm có lease gia hạn, lượt chat không gắn Task đã hết lease được bộ quét hoàn tất bằng `FAILED` sau khi SQL xác nhận chính xác owner, generation, expiry và revision. Biên nhận giữ căn cứ của lần chuyển trạng thái, còn quy trình khôi phục không tự gửi lại inference. Với Tool continuation hiện có, quyền được kiểm lại ngay tại điểm gửi frame WebSocket. Nếu quyền mất trước khi gửi, invocation có thể trở lại `WAITING` và giữ bằng chứng lần gửi trước, kể cả trạng thái kết quả chưa rõ. [Bộ quét H1-A](../../se/src/runtimes/agent/recovery_control_plane.py) · [CapabilityRuntime](../../se/src/runtimes/capability/runtime.py) · [Bằng chứng triển khai](IMPLEMENTATION.md)

Với execution thuộc Task, bộ quét khóa theo thứ tự Task, budget, nhánh và execution. Khi xác nhận đúng lease đã hết hạn, cùng một giao dịch ghi thất bại của execution, trả suất đang dùng và ghi biên nhận. Việc chấp nhận kết quả, thử lại hoặc chốt Task tổng hợp tiếp tục dùng luật nhánh R8/R9. Owner xem lý do hết lease qua bản ghi execution trên Gateway. [Hợp đồng H1-A](../agent_execution_r12/R12_H1A_STALE_RUNNING_EVACUATION_CONTRACT_683C614F.md#task-scoped-terminalization) · [Ma trận R03](ACCEPTANCE.md)
| Cần quay lui | Quiesce writer, đối soát turn/execution/invocation đang dở, lưu bundle và receipt. Rollback mã hoặc route chỉ sau khi duyệt tương thích schema và dữ liệu. | [Runbook](RUNBOOK.md) · [Roadmap](../checkpoints/current/PS_COMPLETE_V1_ROADMAP_20261124.md) |

### Hợp đồng đề xuất để chuyển Memory selection sang tuyến Agent

Trên `1e9464a4`, Workflow kiểm Memory ở ingress và trả 403 khi tuyến đã chọn là AGENT. DIRECT xác minh snapshot theo revision và chỉ ghép nội dung tham chiếu vào lời gọi suy luận. AgentRuntime có guard trước khi gửi Provider và ghi lại inference request vào checkpoint. Đó là hai điểm cần nối để giữ được hành vi đã kiểm trên Desktop khi chuyển tuyến online. [Workflow](../../se/src/runtimes/workflow/runtime.py) · [DIRECT](../../se/src/runtimes/chat/direct.py) · [AgentRuntime](../../se/src/runtimes/agent/runtime.py)

| Điểm nối | Hành vi cần giữ khi triển khai UAR-02 |
| --- | --- |
| Tiếp nhận turn | Dùng `PersonalMemorySelection` với JWT Owner, đúng Session và tối đa bốn tham chiếu có revision. Gắn những tham chiếu hợp lệ với turn do server cấp. Kiểm lời nhắc chỉ chứa văn bản. Ghi đầu vào gốc và các tham chiếu để lần tiếp theo có cùng căn cứ kiểm quyền. |
| Dựng yêu cầu suy luận | Tạo bản sao dùng cho lần gửi Provider và chỉ ghép tham chiếu vào tin user của đúng turn. Checkpoint lưu request chuẩn, reference ID, revision và digest. Khối Memory mở rộng chỉ có trong bản sao gửi Provider. |
| Kiểm ngay trước khi gửi | Guard Agent hiện có kiểm fence và quyền chạy. Nối thêm kiểm snapshot Memory bằng nguồn SQL và revision hiện tại ở mỗi lần gửi chưa diễn ra, gồm retry và fallback hợp lệ. Trả lỗi CONTEXT an toàn khi dữ liệu tham chiếu đã thay đổi. |
| Công cụ và realtime | Với turn chọn Memory, bỏ toàn bộ schema công cụ khỏi yêu cầu suy luận và chặn dispatch nếu Provider vẫn trả tool call. Quyền chọn Memory chỉ cấp việc dùng nội dung tham chiếu cho turn đã xác nhận. |
| Bằng chứng để chuyển tuyến | So với lượt DIRECT đã xác minh, đường AGENT phải đạt kiểm Owner/Session, revision cũ, revoke trước khi gửi và retry, tool call bất ngờ, đúng lượt khi gửi đồng thời, checkpoint không lưu bản mở rộng và SSE đọc lại đúng. Kiểm riêng một lần suy luận cho câu trả lời đơn giản. [U06/U09/U12](../agent_platform/AOS_2_UAR_UNIFIED_AGENT_CONVERGENCE.md#acceptance-oracles-not-run) |

Áp dụng theo mốc UAR-02 sau khi hợp đồng tiếp nhận và fence của UAR-01 ổn định. Quyết định này đang ở mức thiết kế. `ENFORCED` giữ **OFF**.

Các quyết định chi tiết còn mở trong ADR-003 gồm policy biểu diễn mode hạn chế, mặc định và alias, thời điểm hết đường tương thích. Hồ sơ này giữ chúng là đầu vào cho thiết kế lát tương ứng. Lựa chọn provider/model nghiệm thu, hồ sơ máy và mục tiêu latency/restore được ghi trong manifest ứng viên trước khi lấy bằng chứng phát hành.
