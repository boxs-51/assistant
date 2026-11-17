# MOD-01 Slice S1 — Agent selection/routing RED-first

**Ngày:** 2026-11-17 (Asia/Ho_Chi_Minh)
**Baseline:** 424543e321d79747c16e3d5179d7b5449c93167d
**Branch:** feature/mod01-agent-selector-validation-red-first
**Trạng thái:** S1_IMPLEMENTED_TESTED / D00-01_AND_D00-02_HOLD
**Phạm vi:** sửa AgentResolver, WorkflowRuntime, UIBridge preferences và test tương ứng. Không đổi DB schema, grants, CapabilityRuntime, TaskBudget, Main hay R14.

Cơ sở owner: [MOD-00 diagram](MOD00_AGENT_CAPABILITY_PERSISTENCE_ARCHITECTURE_20261117.md). AOS-2 vẫn [PROPOSED/NOT FROZEN](../../agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md), do đó chưa có authority chọn default Agent mới hay xóa các nhánh DIRECT/LOCAL_OFFLINE.

## 1. Truy vết ngược nguyên nhân

- UI Gateway Panel gửi null khi chọn No agent selected. Client UIBridge.set_chat_preferences trước đó dùng str(None), làm thành tên Agent "None". Điều này phá nhánh AGENT_FALLBACK dự kiến của UI.
- AgentResolver._normalized_id trả None cho kiểu sai và chuỗi trắng; AgentResolver.select coi như ID vắng mặt, rồi đi sang DEFAULT hoặc DIRECT. Đây là silent routing downgrade khi selector được gửi nhưng sai.
- WorkflowRuntime._handle_context_built khi request đã chọn AGENT nhưng AgentRuntime bị thiếu vẫn phát provider.chat.execute. Thiếu canonical owner nhưng luồng vẫn chạy như direct provider.

## 2. Bằng chứng RED → GREEN

| RED trước sửa | Kết quả |
|---|---|
| 6 biến thể explicit/default invalid | 6 FAIL: không phát sinh lỗi validation |
| 2 biến thể Workflow invalid selector | 2 FAIL: gọi _execute_direct ngoài dự kiến |
| Baseline cùng lượt | 9 PASS |
| Missing AgentRuntime khi mode AGENT | 1 FAIL: phát provider.chat.execute; DIRECT control PASS |
| Client null/blank và type mismatch | 2 FAIL: null thành chuỗi "None", số bị chuyển thành chuỗi |

**GREEN:** toàn bộ các trường hợp trên PASS sau khi sửa. Kiểm thử dùng repo venv và các mock có kiểm soát; không gọi provider thật, không mở DB.

## 3. Mã đã chỉnh sửa và tái sử dụng

1. **AgentResolver:** nếu selector là None/omitted thì vẫn UNSPECIFIED. Nếu đã cung cấp nhưng sai kiểu/trống thì nâng lỗi AgentSelectionError, mã AGENT_INVALID_SELECTOR, failure_domain AGENT_SELECTION. Giá trị selector gốc không xuất hiện trong error; giữ ưu tiên EXPLICIT > DEFAULT.
2. **WorkflowRuntime:** chuyển lỗi typed thành provider.failed với HTTP 400, retryable false, selection_field và selection_source. Thiếu AgentRuntime trong chế độ AGENT thì trả lỗi AGENT_RUNTIME_UNAVAILABLE, HTTP 503, retryable true; không fallback sang provider.chat.execute. Giữ permission-first khi catalog có definition và giữ unknown-agent 404.
3. **UIBridge:** null, chuỗi rỗng và chuỗi chỉ có khoảng trắng được lưu thành None; số/bool/list sai kiểu bị từ chối trước mutation. Giá trị agent-coordinator mặc định, selection hợp lệ, DIRECT mode và LOCAL_OFFLINE không đổi.

Không tạo selector/dispatcher/Agent loop mới. Không sửa chính sách Auth, ToolExecutionPort, Capability, SQL, quyền, các public multi-Agent endpoints.

## 4. Ma trận tương thích

| Trường hợp | Hành vi sau sửa |
|---|---|
| AGENT + explicit ID đúng | giữ nguyên, ưu tiên explicit |
| AGENT + metadata default hợp lệ, không explicit | compatibility DEFAULT, chưa phải server-approved |
| AGENT + không có selector, kể cả explicit null | AGENT_FALLBACK sang DIRECT như trước |
| AGENT + selector explicit/default sai kiểu/trống | trả AGENT_INVALID_SELECTOR 400, không dispatch |
| AGENT + runtime không có | AGENT_RUNTIME_UNAVAILABLE 503, không direct downgrade |
| AGENT + catalog policy không cho phép | policy denial trước lazy-loading, như trước |
| DIRECT + thiếu DirectChatRuntime | giữ legacy provider path |
| Client UI chọn No agent selected | gửi None, Gateway model_dump(exclude_none=True) bỏ trường agent_id |

**Thay đổi tương thích có chủ đích:** client gửi selector sai dạng rỗng/nonstring trước đây có thể đi sang fallback; nay phải omit/null để fallback. Chế độ AGENT khi server AgentRuntime unavailable nay trả 503 thay vì âm thầm chuyển mode. Không đổi wire DTO hoặc public endpoint.

## 5. Chứng cứ test và giới hạn

- Server Agent/compatibility: 40 PASS trước khi bổ sung hai Gateway DTO checks; hai checks này sau đó PASS, cho tổng suite 42 tests tại lần chạy tổng hợp.
- Client UI/auth/schema: 27 PASS.
- Control-plane/routing: 23 PASS.
- Delegation/TaskBudget: 11 PASS.
- **Combined regression at current source:** 16 selected test files, **103 PASS / 0 FAIL / 0 SKIP** in 9.93 seconds, project venv.
- Chưa chạy E2E toàn diện, browser/GUI visual, live provider, PostgreSQL restart hoặc multiworker; các mục ấy được ưu tiên sau hoàn thiện kiến trúc. Không nâng cấp PASS lịch sử của R14.
- Cần exact-commit verification, Git scope check, và giữ nguyên byte-for-byte hai dirty docs R14.

## 6. Decision gate

**HOLD:** D00-01 product default Agent source/server registry/compat aliases; D00-02 chính sách DIRECT tool rounds/LOCAL_OFFLINE/public multi-Agent migration; AOS-2 ADR-001/002 owner approval. Slice S1 chỉ xử lý validation/routing hardening và client null parity; không phải full product-default cutover.

[MOD-01 checkpoint](MOD01_AGENT_SELECTION_ACTION_20261117.md) | [MOD-00 operation owners](MOD00_OWNER_ENTRYPOINT_MATRIX_20261117.csv).

## 7. Exact implementation-commit acceptance

At implementation commit 52b81be26026641dcf48e718e88f807b1ed67786, reran the same 16 targeted pytest files using the repo virtual environment: **103 PASS, 0 FAIL, 0 SKIP in 3.52s**. Git readback found only the two pre-existing dirty R14 checkpoint documents; they were not staged or committed. S1 is accepted only within this scope. D00-01/02, AOS-2 owner approval and full feature cutover remain HOLD.
