# AOS-2 — CR-02 Admission Fence Codex Design Review (2026-10-29)

| Field | Value |
| --- | --- |
| Review ID | AOS2-CODEX-CR02-003 |
| Scope | CR-02 race correction only, in AOS-2 ADR-001, ADR-002 and Project Documentation Index |
| Tool | Codex CLI independent read-only delta review (`exec --ephemeral --sandbox read-only`) |
| Inspected local HEAD | `858004fae17732f3b388383c28146c12b36ecdb9`, local `main` and `origin/main` remote-tracking ref |
| Input ADR-001 SHA-256 | `2d951f386e41b12bafc00a12cf1c9560c71c987be92d676a1fa548f4d72a33b4` |
| Input ADR-002 SHA-256 | `9ea71f12511e387bcd4866d3d5f0e62460679f06ea5c4b7ac33dc5ee56093c62` |
| Input Index SHA-256 | `8a70a1ba80c493546c4ce2a0b93870f02930a1f1113b832d4b6a0b4ffd362bb6` |
| Raw evidence | `artifacts/AOS2_CR02_FENCE_CODEX_FINAL.txt` (local ignored artifact, SHA-256 `c5d1b813dee5a33f163f88e00f1912379375ff8f3af3d58efae3db0defb8d92f`) |
| Review verdict | **PASS_DESIGN** on proposed CR-02 semantics; 0 P0/P1/P2 identified within scope |
| Contract / runtime verdict | **HOLD / NOT FROZEN**. Owners must approve and multiworker/backend ordering must be verified; no source/test changes |

This file preserves Codex's review text below. Absolute Windows source links were converted into repository-relative references. No implementation, owner signature, freeze or release is inferred from PASS_DESIGN.

---

**PASS_DESIGN cho delta CR-02 ở mức hợp đồng đề xuất.** Không còn P0/P1/P2 về thiết kế có đủ bằng chứng trong phạm vi review. **Freeze/cutover vẫn HOLD** vì owner chưa chấp thuận và cơ chế durable ordering chưa được chứng minh.

Đã xác minh `HEAD = main = origin/main = 858004fa` bằng ref cục bộ; không fetch, sửa file, thay đổi Git/settings hay chạy tests.

- **L/R nhất quán:** [ADR-002 §3.5.1](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L125) đã giải quyết câu hỏi còn mở trong [review trước](../../docs/agent_platform/AOS_2_CODEX_DELTA_REVIEW_CR01_CR05_20261029.md#L60): T1 ALLOW không cấp quyền dispatch; `R < L` phải deny trước handoff; `L < R` chỉ cho phép attempt đã được admission tiếp tục. Check quyền và admission phải cùng một thứ tự atomic quan sát được qua nhiều worker.
- **Remote effect muộn:** tài liệu cho phép effect của chính attempt đã admitted xảy ra sau `R`, không hứa rollback/cancel tức thời. [SSA-06/08](../../docs/agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md#L79) diễn đạt cùng semantics.
- **Retry/queue/replay:** admission single-use, gắn invocation/attempt/target; retry, đổi route/connection, queued redispatch và resumed effect cần `L` mới. Terminal replay chỉ đọc kết quả; outcome không chắc chắn phải reconciliation, không retry để lấy admission mới. Oracle đã bao gồm queue delay và hai worker.
- **Durable ordering:** gate được nêu đúng và trung thực. Hiện [authorization](../../se/src/application/policy/authorization.py#L36) vẫn đọc permissions từ Identity; [CAS invocation](../../se/src/infrastructure/storage/repositories/capability_invocations.py#L351) chỉ kiểm revision của invocation, còn [revoke key](../../se/src/transport/gateway/authentication/services/api_key_service.py#L100) commit riêng. Chúng chưa chứng minh fence `L/R`. Hạ tầng [UoW chung](../../se/src/infrastructure/storage/core/unit_of_work.py#L67) là cơ sở triển khai tiềm năng, chưa đủ chứng minh isolation/serialization.

**Owner decisions còn lại:** AUTH chốt authority và mọi đường mutation ảnh hưởng effective grants/key/owner; Capability chốt admission/consume receipt tại handoff; AE chốt crash/restart và attempt reconciliation. Ba owner phải duyệt ordering domain, isolation/CAS và bằng chứng multiworker trước freeze. Đây là gate công khai, không phải finding mới.

**Architecture assessment:** phân quyền Auth–Capability–AE hợp lý; không thấy Auth redesign ngầm. Storage/revision extension vẫn cần phê duyệt riêng.

**Structure assessment:** ADR-002 chứa hợp đồng và oracle; SSA dẫn chiếu nhất quán; [index](../../docs/PROJECT_DOCUMENTATION_INDEX.md#L59) ghi review cũ là lịch sử và proposal chưa implemented. Không thấy tự đóng CR-02 hoặc biến review tài liệu thành release approval.
