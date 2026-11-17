# Kiểm toán sâu chức năng và ranh giới module — assistant

**Hồ sơ:** ARCH-MOD-AUDIT-20261117 / v1.0
**Ngày:** 2026-11-17 (Asia/Ho_Chi_Minh)
**HEAD kiểm toán:** f1a2d9a790e1c3e7c4d7c76ecace486bc6df0e5e
**Nhánh:** audit/module-function-matrix-20261117
**Trạng thái:** AS-IS audit + kiểm thử đại diện + kế hoạch ĐỀ XUẤT. Không sửa mã ứng dụng, không mở lại A2/R14 hoặc merge main.

[Ma trận 582 file — CSV](ARCHITECTURE_MODULE_INVENTORY_20261117.csv) cho từng module gồm source SHA, file, nhóm chủ sở hữu, LOC, symbol, import caller, test reference, dấu hiệu stub/clone và review queue. Các nhãn chỉ phản ánh SOURCE/STATIC, tuyệt đối không coi là chứng nhận hoàn thiện chức năng.

## 1. Phương pháp và kết quả

| Hạng mục | Đã xác minh |
|---|---|
| Phạm vi thực quét | 582 file nguồn, trong đó 556 Python (479 server, 50 client, 25 Tools V1, 2 ops) và 26 JS UI |
| Test-index | 454 file test Python được phân tích AST để tìm import trực tiếp |
| Source implemented signal | 458 file Python có logic triển khai; không chứng minh full behavior |
| Migration/schema | 39; không coi không-import từ test là thiếu |
| Abstract/interface stub | 19; NotImplementedError hợp lệ |
| Config/constant/import & package marker | 27 + 10 |
| Concrete NotImplemented to review | 3 file (GeminiProvider, GeminiModels, OllamaProvider) |
| Direct Python test import | 313/582 file; 269 không thấy import trực tiếp, gồm 26 JS. Không phải 269 file thiếu test |
| Duplicate signal | 15 nhóm body-hash AST tại nhiều file, 28 file có clone candidate |
| Unit/architecture tests đã chạy trong venv | 14 Agent/Capability + 12 client + 34 Auth/Context + 16 CAS/mock provider + 23 MCP/Game/Tools = **99 PASS, 0 FAIL**, 1 warning deprecated argon2 |
| Chưa kiểm chứng | Full browser/visual UI, provider SaaS thật, migration toàn hệ, multiworker/restart và full recovery |

Quy tắc: SOURCE = có triển khai, TEST-SCOPED = các test được chạy chỉ chứng minh phạm vi tương ứng, PARTIAL = đường gọi chưa triển khai được chỉ ra bằng mã, RESERVED = chưa mở theo roadmap, NOT-VERIFIED = chưa có bằng chứng, PARITY/DRY = clone hoặc hai bản giao thức cần đánh giá trước khi gom.

## 2. Ma trận chức năng theo phân hệ

| ID | Phân hệ & mã nguồn | Tính năng hiện có | Bằng chứng | Khoảng trống/chưa hoàn thiện | Trùng lặp/coupling | Ưu tiên |
|---|---|---|---|---|---|---|
| M01 | Client Agent/UI: cl/src/core/agent_engine.py, core/client_runtime.py, ui/bridge.py | Local ReAct, online Chat, auth/realtime/tool host | 12 client contract PASS; một phần trong 23 MCP/Tools PASS | Chưa quyết định chính sách LOCAL_OFFLINE và di trú Agent Loop | UIBridge dùng AgentEngine làm cả brain và gateway/registry holder | A1 |
| M02 | Chat/Workflow: se/src/runtimes/workflow/runtime.py, chat/direct.py, agent/resolver.py | DIRECT và AGENT, read-only Direct tool loop, fallback | Agent/routing tests thuộc 14 PASS | AGENT thiếu agent_id có thể fallback DIRECT, chưa có approved default policy | Direct + AgentRuntime có hai tool decision loops | A1 |
| M03 | Server Agent Core: agent/runtime.py, coordinator.py, adapters | Durable inference/tool/task/branch orchestration | Một phần 14 PASS | One-brain AOS-2 chưa được phê duyệt/cutover; không chứng minh mọi branch | AgentRuntime 3.304 LOC, execute-loop ~889 LOC | A1/A2 |
| M04 | Capability/DCS: capability/runtime.py, catalog, drivers, agent/adapters/tool.py | Tool policy/target/invocation/continuation và client dispatch | Capability tests thuộc 14 PASS | CR-02 L/R admission fence ở AOS-2 mới PROPOSED | Agent→Capability 32 import; Capability→Agent 4 import trong drivers | A2 |
| M05 | AE persistence: agent/persistence.py, storage/repositories/agent.py | DurableAgentStore, UoW, Task/Claim/Branch/CAS | Có test lịch sử, KHÔNG chạy full SQL ở lượt này | Chưa chia rõ facade theo aggregate; phải giữ single UoW | 6.639 + 2.373 LOC, AgentRepository 104 method | A3 |
| M06 | TaskBudget/UBQ: agent/task_budget.py, application/user_budget.py, user_*_quota.py | Reservations, accounting, activation, delegated task | Source + test references; dedicated budget suite NOT_RUN | Ranh giới TaskBudget với UBQ/Task lifecycle chưa rõ; TBO RESERVED | TaskBudget 6.027 LOC tích hợp admission/reconcile | A4 |
| M07 | Auth/Identity: gateway/authentication, auth_router, application/policy | JWT/API-key/guest/authz, validated identity | Auth tests thuộc 34 PASS | AOS-2 Auth/Core principal seam và key-only owner admission vẫn PROPOSED | Nhiều tuyến admission; không thêm Auth parser ở Core | A1/A6 |
| M08 | Provider: provider/core, openai/gemini/ollama, handlers | Chat/model/files/embeddings, model capability resolver | Mock provider tests thuộc 16 PASS | Gemini image_generation, model_capabilities và một số optional operation NotImplemented; live API NOT_RUN | Gemini khai báo BATCH_API/FINE_TUNING nhưng không thấy instance handler tương ứng | A5 |
| M09 | Context/Memory: context/*, storage/repositories/memory.py | Source ref, discovery, structural access, user-wide memory promotion | CTX thuộc 34 PASS | Private Agent memory theo AIC/CTX chưa được tự động mở | freeze/thaw JSON body giống nhau ở 4 module, validator khác nhau | A6 |
| M10 | CAS/Assets: application/assets, gateway asset router, provider projection | Canonical asset authority, hydration/projection, media handling | CAS thuộc 16 PASS | Chưa chứng minh mọi provider/media path live; mỗi stage có gate riêng | Giữ CAS là chủ bytes, không tạo shadow storage | A6 |
| M11 | Skill/DCS: agent/capabilities, Skill publication, client loader | Discovery, select Skill, trust-bound publication/registration | Client Skill test thuộc 12 PASS | Approval/profile/default binding còn hợp đồng riêng; không tạo Agent khác | Client/server registry có trách nhiệm khác nhau | A2/A7 |
| M12 | MCP/local tool/HITL: cl/src/mcp_client, core/capability_dispatcher, hitl | Owner-loop, local execution, HITL, invocation ledger | MCP/Tool tests thuộc 23 PASS | Transactional reload của /init cố ý chặn khi adapter active; post-R14 deferred | Registry/dispatcher lifecycle cần một owner rõ | A7 |
| M13 | Tool V1/Game: tools/v1, cl/src/game_automation | File/desktop/window/web/terminal và action scheduling | Tool/game tests thuộc 23 PASS | Không chạy real device/desktop UI E2E lượt này | V1 metadata và client adapter có contract parity riêng | A7 |
| M14 | Client Web JS/UI: cl/src/ui/web/js, ui/bridge.py | Console, stream, input, sidebar, sanitizer, gateway panel | JS chỉ static inventory; GUI visual NOT_RUN | State ownership/DOM lifecycle cần audit thực tế sau interface | 26 JS, state có thể trùng Python bridge | A7 |
| M15 | Protocol schemas: cl/src/schemas và se/src/domain/schemas | Typed attachment/message/execution/request DTO | Client schema tests thuộc 12 PASS | Chưa có full cross-version contract parity evidence | AST clones ở attachment validator, message normalize/decode, timeout mapping | A6 |
| M16 | Storage/config/DI/kernel: infrastructure, application/container.py, se/src/main.py | UoW, migration, config, composition root, event bus | Chỉ vài phần được indirect test, full migration NOT_RUN | ApplicationContainer dùng Any/Optional, dynamic resolution; cần typed seam | Bootstrap 464 LOC, không split runtime binding tùy tiện | A3/A6 |
| M17 | Observability/ops: infrastructure/observability, event_bus, ops | Logging, metrics, tracing, operations scripts | Dedicated ops E2E NOT_RUN | Cần audit redaction/provenance nếu chia module | Không tạo telemetry/event bus thứ hai | Sau A1–A7 |
| M18 | AIC/AAT/TBO | Roadmap/namespace và contracts | Không có stage acceptance | **RESERVED/NOT OPEN** — không phải lỗi | Không tạo shadow AgentInstance hay scheduler | Ngoài scope |

## 3. Các phát hiện lớn, truy nguyên từ caller về implementation

### F01 — P1 kiến trúc: ba decision/tool loops, thiếu thống nhất Agent authority

- [Client main](../../../cl/src/main.py) dựng AgentEngine; [UIBridge](../../../cl/src/ui/bridge.py) gọi run_agent_session trong LOCAL_OFFLINE và phụ thuộc AgentEngine.registry/gateway_client cho phần lớn UI.
- [WorkflowRuntime](../../../se/src/runtimes/workflow/runtime.py) lựa chọn AGENT/DIRECT; [AgentResolver](../../../se/src/runtimes/agent/resolver.py) ưu tiên ID explicit hoặc metadata routing; thiếu ID thì luồng AGENT có thể fallback DIRECT.
- [DirectChatRuntime](../../../se/src/runtimes/chat/direct.py) hiện có bounded read-only tool loop bên cạnh [AgentRuntime](../../../se/src/runtimes/agent/runtime.py).

Đây là tình trạng **AS-IS hiện có**, không mặc định bug. Mục tiêu AOS-2 một server-owned Agent chưa được freeze. Không xóa LOCAL_OFFLINE, DIRECT hoặc public multi-agent APIs trước inventory callers/compatibility và policy owner.

### F02 — P1 kiến trúc: Agent ↔ Capability phụ thuộc hai chiều

32 import tĩnh Agent→Capability và 4 chiều ngược lại, chủ yếu trong [AgentCapabilityDriver](../../../se/src/runtimes/capability/drivers/agent_driver.py), skill_driver.py. [CapabilityToolExecutionAdapter](../../../se/src/runtimes/agent/adapters/tool.py) là port sẵn có. Đây là **cross-domain bidirection**, không chứng minh một runtime circular import bug. Cần định nghĩa interface/DTO và chuyển từng caller, không nhân bản dispatcher/policy.

### F03 — P1 maintainability: transaction-heavy modules khổng lồ

DurableAgentStore 6.639 LOC, TaskBudget 6.027 LOC, AgentRepository 2.373 LOC, AgentRuntime 3.304 LOC, CapabilityRuntime 2.716 LOC. Điều này làm khó cô lập side-effect và kiểm soát dependency, nhưng không đủ kết luận lỗi. Phân tách phải giữ **cùng UnitOfWork, CAS, lock, revision và accounting** cho Task/Claim/Budget; không thay DB schema để giảm LOC.

### F04 — P2: Provider declaration so với đường thực thi

[GeminiProvider](../../../se/src/provider/gemini/__init__.py) khai báo BATCH_API/FINE_TUNING nhưng dựng Chat/Files/Models/Embeddings; nhiều operation concrete dùng NotImplementedError. [BaseProvider.has_provider_capability](../../../se/src/provider/core/provider.py) không có caller trong se/src từ grep tĩnh. Đặt gate kiểm toán capability metadata là mô tả ngoại vi hay executable adapter, không nói provider SaaS không hỗ trợ. [GeminiFiles.download_file](../../../se/src/provider/gemini/api/files.py) từ chối binary reverse-download theo chủ đích, không đánh dấu bug. [Storage BaseDriver](../../../se/src/infrastructure/storage/core/registry.py) có NotImplemented connect/disconnect là interface, không tính chức năng thiếu.

### F05 — P2 DRY: Context JSON helpers duplicate thật, nhưng validator khác

Các hàm freeze/thaw JSON trùng AST tại [memory](../../../se/src/context/memory.py), [source_identity](../../../se/src/context/source_identity.py), [memory_promotion](../../../se/src/context/memory_promotion.py), [tool_response_payload](../../../se/src/context/tool_response_payload.py). Các validator liền kề có khác về float, shape và exception type. Chỉ gom helper sau khi có test tương đương behavior và bảo toàn serialization/hash.

### F06 — P2 parity: schema client/server clone có mục đích triển khai độc lập

[Client attachment](../../../cl/src/schemas/attachment.py) và [Server attachment](../../../se/src/domain/schemas/attachment.py) có validator cùng AST; tương tự message/timeout. Chưa tìm được bằng chứng hợp đồng parity toàn diện cho mọi field/version. Không cho client import trực tiếp code server; chọn schema parity tests hoặc shared/generated contract có version.

### F07 — P2: MCP transactional reload chưa triển khai có chủ đích

[DynamicRegistry](../../../cl/src/loader/registry.py) chặn reload khi MCP active để không rơi vào partial generation. Đây là **gated feature**, không xóa chặn để xanh giả. [Hướng cải tiến MCP](../../POST_R14_MCP_CLIENT_INTEGRATION_NOTE.md) hiện deferred.

### F08 — P2: composition root/dynamic DI khó kiểm soát

[ApplicationContainer](../../../se/src/application/container.py) dùng nhiều Any/Optional và fallback get_dependency trả class nếu không resolve instance. [Server bootstrap](../../../se/src/main.py) dựng nhiều runtime trong hàm lớn. Cần ghi startup/lifecycle owner, typed ports và fail-fast sau đó mới di chuyển composition; không suy diễn container hiện sai trong runtime.

### F09 — NOT A DEFECT: reserved plans

[AIC](../../agent_interconnect/AIC_ROADMAP.md), [AAT](../../agent_automation/AAT_ROADMAP.md), [TBO](../../task_budget_orchestration/TBO_ROADMAP_CONTRACT_FREEZE.md) ghi RESERVED / NOT OPEN. Không đưa chúng vào backlog sửa lỗi hoặc tự mở stage.

### F10 — test traceability không bằng code coverage

269/582 modules không có đường import trực tiếp từ Python tests theo AST. Đặc biệt JS, migration, dynamic import và HTTP routes không được đại diện chính xác bởi phép đo này. Cần thu thập reachability/coverage có chạy mới phân loại tính năng chưa kiểm thử.

## 4. Thứ tự làm việc khuyến nghị, chưa cấp quyền refactor

| Slice | Mục tiêu | DRY và ranh giới bắt buộc | Exit gate |
|---|---|---|---|
| MOD-00 | Chốt owner/module/entrypoint, trạng thái contract | Tái dùng AOS-2 và tài liệu chủ sở hữu hiện hành | Bản đồ caller, owner, AS-IS vs PROPOSED/RESERVED |
| MOD-01 | Server Agent default/routing, client compatibility | Dùng AgentResolver, không tạo loop mới | Không thay public behavior ngầm; có decision/denial/alias contract |
| MOD-02 | Agent–Capability contracts | Dùng ToolExecutionPort/driver hiện có | Không bypass grant/HITL/target, không duplicate dispatcher |
| MOD-03 | Persistence facades theo Task/Execution/Claim/Branch | Giữ một UoW và transaction lock/CAS | Diff nhỏ, test dữ liệu SQL/SQLite đúng scope |
| MOD-04 | TaskBudget và UBQ ownership | Không split commit, không double charge | Contract kế toán, không mở TBO mới |
| MOD-05 | Provider operation/capability truth table | Không quảng bá feature chưa có executable path | Negative unsupported/typed 501 tests |
| MOD-06 | Context helper DRY và schema parity | Giữ JSON fingerprint/serialization | Equivalence fixtures và client/server wire roundtrip |
| MOD-07 | UI/MCP/Tools, typed DI/observability | Không mất offline/HITL/skill ownership | Component tests rồi UI visual nghiệm thu |
| DEFER | Multiworker, SQL crash/restart, HITL K1/K2, R14 A2 | Không chạy trước khi interface ổn định | Exact-source composed evidence sau kiến trúc |

**An toàn:** không big-bang refactor, không đổi DB schema/permission/owner, không xóa compatibility callers. Chỉ đổi một module contract tại một thời điểm, xác minh test trước/sau, lưu rollback Git.

## 5. Trạng thái evidence, tài liệu và source

- AOS-2 ADR-001/002 và [System Atlas](../../agent_platform/AOS_2_PLATFORM_SYSTEM_ARCHITECTURE_PROPOSED.md) vẫn PROPOSED, NOT FROZEN; giữ các track-specific security gates.
- Audit này chỉ đọc source/tests/hợp đồng, chạy 99 targeted unit/architecture tests; không thực hiện test E2E tổng hợp, provider thật, browser UI hoặc migration/recovery.
- Trước audit đã có **hai file R14 thay đổi chưa commit**: CHECK_POINT_ACTION.md và AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md. Không ghi đè, stage hay commit chúng.
- CSV được sinh từ source tại HEAD đã ghim; file hash từng module cho phép đối chiếu sau khi code thay đổi. Review priority chỉ là queue, không là severity runtime.

**Quyết định:** Đủ bằng chứng để định thứ tự refactor, **chưa đủ để tuyên bố từng chức năng hoàn thiện hoặc bật kiến trúc mới**. Ưu tiên MOD-00 rồi MOD-01; các test multiworker/restart/R14 giữ HOLD.

[Kiểm toán kiến trúc trước đó](ARCHITECTURE_COHESION_MODULE_PRIORITIES_20261117.md) | [Index tài liệu dự án](../../PROJECT_DOCUMENTATION_INDEX.md).
