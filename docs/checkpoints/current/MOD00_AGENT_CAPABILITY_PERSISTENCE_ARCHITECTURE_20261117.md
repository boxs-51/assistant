# MOD-00 — Owner và đồ thị phụ thuộc Agent–Capability–Persistence

**Artifact:** MOD00-ARCH-OWNERSHIP-20261117/v1.0
**Ngày:** 2026-11-17, Asia/Ho_Chi_Minh
**Source baseline:** 91522dc96fa41ee4f5956a77978af3bf5cdea996
**Status:** AS-IS SOURCE-VERIFIED / ARCHITECTURE PROPOSED / NOT OWNER-APPROVED
**Phạm vi:** tài liệu + kiểm kê tĩnh, KHÔNG sửa runtime, API, DB/migration, grant, Main hoặc mở MOD-01 và R14 recovery.

Tài liệu nền: [AOS-2 ADR-001](../../agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md), [ADR-002](../../agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md), [SYS-02 Capability](../../agent_platform/systems/AOS2_SYS_02_CAPABILITY_TOOLS_HITL.md), [SYS-03 Agent Execution](../../agent_platform/systems/AOS2_SYS_03_AGENT_EXECUTION.md), [SYS-09 Budget](../../agent_platform/systems/AOS2_SYS_09_BUDGET_ORCHESTRATION.md). Tất cả hợp đồng AOS-2 này vẫn PROPOSED/NOT FROZEN.

## 1. Dữ liệu định lượng và giới hạn

| File kiểm toán | Nội dung |
|---|---|
| [Node/owner CSV](MOD00_AGENT_CAPABILITY_PERSISTENCE_NODES_20261117.csv) | 210 nút: 121 anchor Agent–Capability–SQL/UoW và 89 module lân cận có import liên quan |
| [Import edge CSV](MOD00_AGENT_CAPABILITY_PERSISTENCE_EDGES_20261117.csv) | 562 cạnh import tĩnh, có source file, dòng, target và owner hai phía |
| [Owner/operation CSV](MOD00_OWNER_ENTRYPOINT_MATRIX_20261117.csv) | 42 entrypoint/operation đã kiểm tra symbol, line và source SHA |
| Agent đến Capability | 32 import tĩnh |
| Capability đến Agent | 4 import tĩnh, 3 trong agent_driver.py, 1 trong skill_driver.py |
| Agent đến SQL/Storage | 13 import tĩnh; không tính DI/getattr/UoW dynamic |
| Capability đến SQL/Storage | 1 import tĩnh; không tính store được inject |

Có 471 cạnh phân loại CROSS_OWNER theo nhóm owner chi tiết: **không được diễn giải thành 471 lỗi dependency**. AST import không phải runtime call graph, không phát hiện đầy đủ dynamic DI hay quan hệ SQL.

## 2. AS-IS thực thi Chat, Task, Tool và Persistence

~~~mermaid
flowchart TB
  UI["UIBridge/ClientRuntime"] -->|"Online chat"| CHAT["Gateway chat_router"]
  UI -->|"LOCAL_OFFLINE compatibility"| CL["Client AgentEngine"]
  CHAT --> WF["WorkflowRuntime"]
  WF --> SEL["AgentResolver"]
  WF -->|"DIRECT/fallback"| DIRECT["DirectChatRuntime"]
  SEL --> AGENT["Server AgentRuntime"]
  API["Gateway multi_agent_router"] --> COORD["MultiAgentCoordinator"]
  COORD --> BUD["TaskBudgetService"]
  COORD -->|"Task executor bound by main"| AGENT
  WS["Gateway events_router WS"] -->|"Resume/control"| AGENT
  AGENT --> TOOL["AgentToolExecutionCoordinator"]
  TOOL --> ADAPTER["CapabilityToolExecutionAdapter"]
  ADAPTER --> CAP["CapabilityRuntime"]
  CAP --> LIFE["CapabilityInvocationLifecycle"]
  CAP --> DRIVERS["Capability drivers"]
  DRIVERS -->|"Registered Agent delegation"| AGENT
  LIFE --> INV["SqlCapabilityInvocationStore"]
  AGENT --> STORE["DurableAgentStore"]
  STORE --> SQLA["AgentRepository"]
  BUD --> UOW["SqlAlchemyUnitOfWork"]
  SQLA --> UOW
  INV --> UOW
  UOW --> MODEL["Agent/Capability SQL models"]
~~~

Các nhánh biểu diễn wiring/caller AS-IS đã đối chiếu source, **không hàm ý tất cả mũi tên trong một SQL transaction**. Một SqlAlchemyUnitOfWork tạo AgentRepository và CapabilityInvocationRepository trên cùng AsyncSession, nhưng từng operation ở AE, Capability hoặc Budget có thể mở UoW riêng. Việc tách module không được tách một *mutation hiện đang atomic* thành hai commit.

Có hai DurableAgentStore instances ở bootstrap: trong MultiAgentCoordinator quanh se/src/main.py:1123 và trong container quanh dòng 1261, cùng dùng eventing_manager.uow_factory. Không kết luận có hai kho SQL/authority độc lập; cần kiểm toán object lifecycle, cache, transaction trước khi hợp nhất.

## 3. Sơ đồ owner logic và ranh giới dữ liệu

~~~mermaid
flowchart LR
  subgraph CL["Client host"]
    UI2["UI + ClientRuntime"]
    TOOLHOST["Local Tool/MCP/HITL"]
    LEGACY["Legacy LOCAL_OFFLINE AgentEngine"]
  end
  subgraph GATEWAY["Gateway/Auth"]
    INGRESS["HTTP/WS routes"]
    IDENT["Validated Identity"]
  end
  subgraph AE["Agent execution owner"]
    ROUTE["Agent selection"]
    ENGINE["AgentRuntime"]
    CONTROL["Coordinator + TaskBudget"]
    PORT["ToolExecutionPort/adapter"]
    DURABLE["DurableAgentStore"]
  end
  subgraph CAP["Capability owner"]
    POLICY["Registry + policy"]
    RUNTIME["CapabilityRuntime"]
    DRIVER["Drivers + invocation lifecycle"]
  end
  subgraph SQL["SQL owner"]
    AGENTREPO["AgentRepository"]
    CAPREPO["Capability invocation repository"]
    UNIT["SQL UoW / shared AsyncSession"]
  end
  UI2 --> INGRESS
  LEGACY --> INGRESS
  INGRESS --> IDENT
  IDENT --> ROUTE
  IDENT --> CONTROL
  ROUTE --> ENGINE
  CONTROL --> ENGINE
  ENGINE --> PORT
  PORT --> RUNTIME
  RUNTIME --> POLICY
  RUNTIME --> DRIVER
  DRIVER --> TOOLHOST
  DRIVER -->|"Delegation callback AS-IS"| ENGINE
  ENGINE --> DURABLE
  DURABLE --> AGENTREPO
  CONTROL --> UNIT
  AGENTREPO --> UNIT
  DRIVER --> CAPREPO
  CAPREPO --> UNIT
~~~

## 4. Ma trận quyền sở hữu

| Owner logic AS-IS | Operation và state | Invariant cần giữ | Thành phần nguồn |
|---|---|---|---|
| Client/UI | session UI, online/offline, local tool/HITL | client metadata không cấp capability grant hoặc Auth | cl/src/ui/bridge.py, core/agent_engine.py |
| Gateway/Auth | authenticated HTTP/WS ingress, trusted Identity | không làm LLM decision hoặc SQL business mutation thay Core | chat_router, events_router, auth middleware |
| Workflow/Agent selection | routing AGENT/DIRECT, selector resolution | metadata.routing.default_agent_id chưa phải trusted default | WorkflowRuntime, AgentResolver |
| AE Task control | Task/session, executor callback | coordinator không là autonomous Agent loop | MultiAgentCoordinator |
| AE canonical execution | inference/tool iteration, result, checkpoint | không tạo loop suy luận thứ hai | AgentRuntime |
| AE tool adapter | ToolExecutionPort, policy/visibility bridge | không bypass Capability current grant/physical dispatch | AgentToolExecutionCoordinator, CapabilityToolExecutionAdapter |
| Capability registry | catalog/implementation/target/authorization | LLM/Skill/quota không tự cấp Tool permission | CapabilityRuntime, catalog, policy |
| Capability invocation | invocation attempts, continuation, reconciliation | không replay unknown physical effect như new | CapabilityInvocationLifecycle |
| Capability drivers | physical Tool, Skill inference, Agent delegation | giữ child limits, owner affinity, TaskBudget/error semantics | agent_driver, skill_driver, remote_client_driver |
| AE durable facade | Task/Execution/Claim/lease/checkpoint CAS | paired mutation phải giữ cùng UoW/lock/revision | DurableAgentStore |
| AE TaskBudget | reserve/consume/retry/fork/task activation | độc lập với UBQ renewable user quota | TaskBudgetService |
| SQL UoW | session, commit/rollback | không split một transaction thành nhiều session | SqlAlchemyUnitOfWork |
| SQL AgentRepo | SQL row lock, Task/Agent state, revision CAS | repository không quyết định Agent selection | AgentRepository + models/sql/agent |
| SQL CapRepo | persisted invocation/attempt, serialization fence | không tách lock khỏi transaction dùng nó | SqlCapabilityInvocationStore |
| External owners | Auth, UBQ, Provider, CTX/CAS, Client tool host | không tạo shadow identity, quota, context hoặc bytes trong AE | các service theo contract hiện hữu |

Owner là **phép chiếu trách nhiệm từ implementation**. Không có chứng cứ Owner đã ký AOS-2 ADR-001/002 hay chấp thuận đổi interface.

## 5. Truy vết ngược caller → execution → state

- Chat: UIBridge.submit_prompt → Gateway chat_completions_proxy → WorkflowRuntime._execute_agent → AgentResolver.select/resolve → AgentRuntime.execute. Thiếu Agent ID hiện có AGENT_FALLBACK sang DIRECT; không tự đổi hành vi khi chưa chốt product default.
- Task: multi_agent_router create/start/execute → MultiAgentCoordinator → TaskBudgetService và callback được bind tại se/src/main.py → AgentRuntime.execute. API multi-Agent là compatibility surface.
- Tool: AgentRuntime._execute_loop → AgentToolExecutionCoordinator.execute → CapabilityToolExecutionAdapter.execute → CapabilityRuntime.execute_capability → invocation lifecycle/driver. AgentCapabilityDriver có nhánh quay lại AgentRuntime cho delegation, với TaskBudget guard.
- Durable state: DurableAgentStore dùng uow.agents/AgentRepository; TaskBudgetService cũng dùng UoW. CapabilityInvocationLifecycle sử dụng SqlCapabilityInvocationStore. Single SQL session chỉ được xác nhận **bên trong từng UoW**.
- Resume: Gateway events_router._resume_execution gọi AE planning/claim/runtime, không sở hữu Claim CAS. Đây là source map; R14 A2 và combined recovery vẫn HOLD.

Từng operation, symbol, line và SHA nguồn: [42-row matrix](MOD00_OWNER_ENTRYPOINT_MATRIX_20261117.csv).

## 6. Coupling và nơi cần thiết kế trước khi code

1. CAP→AE bốn import tĩnh: agent_driver sử dụng AgentExecutionContext, AgentExecutionIdFactory, TaskBudgetError; skill_driver sử dụng Agent inference DTO. Cần cân nhắc inversion port **tái dùng interface hiện có**, nhưng không sửa để chỉ giảm import count.
2. AE→CAP ba mươi hai import: chủ yếu contracts, catalog, target/definition và adapters hợp lệ; không tự coi tất cả là dependency lỗi.
3. Hai DurableAgentStore facade instances dùng UoW factory chung; phải kiểm chứng cache/projection và lifecycle trước khi thay đổi.
4. AE TaskBudget so với UBQ resource quotas là hai account domain riêng, Capability grant lại là ranh giới thứ ba. Không hợp nhất các gate.
5. Gateway realtime có một số caller gọi thẳng AgentRuntime và DurableAgentStore; việc thêm adapter sau này không được tạo owner resume thứ hai.
6. Client LOCAL_OFFLINE và DirectChat read-only tool rounds là hành vi tương thích hiện có, không được xóa bởi một commit kiến trúc.
7. Existing ToolExecutionPort, CapabilityInvocationLifecycle, ApplicationContainer và SqlAlchemyUnitOfWork là reusable seams; không tạo duplicate framework.

## 7. Decisions OPEN / HOLD

| ID | Quyết định cần Owner hoặc subsystem review | Tạm giữ an toàn |
|---|---|---|
| D00-01 | Server product default AgentDefinition và selector alias policy | Giữ routing AS-IS, không trust metadata thành default |
| D00-02 | DIRECT tool rounds/LOCAL_OFFLINE/public multi-Agent compatibility | Giữ API, lập caller/rollback trước cutover |
| D00-03 | Delegation port cho AgentCapabilityDriver | Giữ hiện trạng, đánh giá AE/Capability dependency inversion |
| D00-04 | Facade/UoW split, Task/Claim/Checkpoint/Invocation transaction authority | Không tách commit, không đổi DB schema |
| D00-05 | AE TaskBudget với UBQ charge owner | Giữ hai authority/receipt riêng |
| D00-06 | Gateway WS/resume adapter và owner epoch/connection | Không cấp quyền AE cho Gateway |
| D00-07 | AOS-2 ADR freeze/approval, release readiness | PROPOSED/NOT FROZEN; R14 combined HOLD |

Không quyết định nào được chấp thuận chỉ vì báo cáo MOD-00 được commit.

## 8. Kiểm chứng và bàn giao

MOD-00 acceptance: kiểm tra node/edge CSV hai lần SHA không đổi, xác minh AST import lines, 42 owner symbol line/SHA, Markdown links, Mermaid block structure, Git scope không chạm source. Sau MOD-00, ưu tiên Owner review D00-01…07, rồi MOD-01 RED-first routing compatibility; tiếp theo MOD-02 port boundary, MOD-03 facade/persistence. Không chạy lại multiworker/restart/HITL/K1K2 khi module chưa ổn định.

Hai file R14 dirty từ trước vẫn được giữ nguyên không stage: CHECK_POINT_ACTION.md và AE_R14_COMP02_PHASEA_CLEANUP_P1_RED_GREEN_20261117.md.

[Checkpoint MOD-00](MOD00_AGENT_CAPABILITY_PERSISTENCE_ACTION_20261117.md) | [Kiểm kê nguồn 582 module](ARCHITECTURE_MODULE_INVENTORY_20261117.csv).
