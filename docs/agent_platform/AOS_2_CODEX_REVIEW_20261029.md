# AOS-2 — Codex Independent Documentation Review (2026-10-29)

| Field | Value |
| --- | --- |
| Review artifact | AOS-2-CODEX-REVIEW-001 |
| Reviewer execution | External Codex CLI `0.164.0`, read-only, ephemeral, separate review process |
| Codex thread | `01a18622-5c62-7562-9d2b-d9a560fb21b6` |
| Reviewed repository HEAD | `858004fae17732f3b388383c28146c12b36ecdb9` |
| Review source | `artifacts/AOS2_CODEX_REVIEW.txt` (raw CLI output, local/ignored); copied and source-link-normalized below |
| Reviewed docs | ADR-001 v0.2, ADR-002 v0.2, project documentation index, historical archive index, and F-01..F-09 review ledger |
| Scope restriction | Read-only review, no source edits, no implementation changes, no testing |
| Verdict | **HOLD — 0 new P0 / 3 P1 / 2 P2**; contract **NOT FROZEN** |
| Relation to prior review | [Pre-freeze F-01..F-09](AOS_2_PRE_FREEZE_REVIEW_20261029.md) — original findings remain evidence, not automatically closed |

This file records the **actual Codex CLI final output**, rather than self-labeling an author review as independent. Relative source links replace Windows absolute URLs without changing the finding wording. Review verdict does not grant implementation, merge, deploy or approval authority.

---

**Kết luận: HOLD — chưa đủ điều kiện freeze.** Không phát hiện P0 mới; còn **3 vấn đề P1 và 2 vấn đề P2** trong hợp đồng/tài liệu.

Đã đối chiếu mã nguồn tại HEAD `858004fae17732f3b388383c28146c12b36ecdb9`. Cả ba tài liệu được yêu cầu hiện là **untracked**, nên đây là review nội dung working tree đối chiếu source tại HEAD, không phải ba tài liệu đã được commit.

1. **P1 — Hợp đồng principal chưa xử lý API key không có `user_id`.**
   [ADR-002:60](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L60) bắt buộc `Identity.user_id` cho yêu cầu Agent theo owner, nhưng cả standard/admin API key hiện tạo Identity không có trường này: [api_key_service.py:158](../../se/src/transport/gateway/authentication/services/api_key_service.py#L158), [api_key_service.py:206](../../se/src/transport/gateway/authentication/services/api_key_service.py#L206). Tài liệu vẫn đưa API key vào luồng Auth và AUTH-05 nhưng chưa quyết định rõ loại principal này bị từ chối ở Core hay được ánh xạ owner bằng chính sách server nào. Nếu triển khai nguyên văn, API key hợp lệ sẽ vướng điều kiện đầu vào, còn tự suy diễn owner có thể làm sai isolation. Cần ghi rõ chính sách và kiểm thử tương ứng; không tự lấy `organization_id` thay `user_id`.

2. **P1 — F-05 vẫn chưa có mốc thu hồi quyền kiểm chứng được.**
   [ADR-002:115](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L115) yêu cầu kiểm tra trước hiệu ứng mới nhưng để cadence, TTL và nguồn thông báo thu hồi quyền chờ owner quyết định ở dòng 116. Điều kiện “after a revocation is known” chưa giới hạn được thời gian dùng snapshot cũ. Source hiện chỉ kiểm tra Identity được truyền vào: [policy.py:48](../../se/src/runtimes/agent/adapters/policy.py#L48), [authorization.py:36](../../se/src/application/policy/authorization.py#L36). Vì vậy, phép thử “revoke rồi resume” chưa có oracle thống nhất cho execution tiếp tục chạy mà không reconnect. Cần chốt điểm kiểm tra bắt buộc, nguồn quyết định quyền và giới hạn freshness trước freeze.

3. **P1 — Điều kiện isolation của AUTH harness mâu thuẫn với dependency hiện hữu.**
   [ADR-002:150](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L150) vừa yêu cầu dùng JWT authenticator hiện tại, vừa yêu cầu AE stores không được import. Tuy nhiên [jwt_authenticator.py:9](../../se/src/transport/gateway/authentication/authenticators/jwt_authenticator.py#L9) import `SqlAlchemyUnitOfWork`; [unit_of_work.py:17](../../se/src/infrastructure/storage/core/unit_of_work.py#L17) import `AgentRepository` cùng repository capability invocation. Harness nguyên văn không thể thỏa điều kiện này. Cần phân biệt **import lớp repository/schema dùng chung** với **khởi tạo, truy cập hoặc chạy AE store**, rồi đặt spy/assertion tại ranh giới thực sự cần cô lập.

4. **P2 — Ma trận F-03 khẳng định quá rộng về credential lỗi.**
   [ADR-002:107](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L107) mô tả credential được cung cấp nhưng không hợp lệ luôn bị middleware từ chối. Thực tế [manager.py:49](../../se/src/transport/gateway/authentication/manager.py#L49) chỉ nhận diện header bắt đầu đúng `"Bearer "` hoặc cookie guest. Với `Authorization: Bearer` thiếu phần sau, không cookie và Auth disabled, middleware đi vào nhánh tạo guest tại [middleware.py:53](../../se/src/transport/gateway/authentication/middleware.py#L53). Cần tách credential **được nhận diện nhưng validation thất bại** khỏi header malformed/unsupported; nếu mục tiêu là từ chối cả hai, phải ghi đó là thay đổi target và thêm negative case.

5. **P2 — Baseline trong ba tài liệu chưa phản ánh checkout hiện tại.**
   [ADR-001:9](../../docs/agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md#L9), [ADR-002:9](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L9) và [Index:8](../../docs/PROJECT_DOCUMENTATION_INDEX.md#L8) vẫn ghi local main `9729097`, trước fast-forward, và `858004fa` chưa checkout. Hiện HEAD đã là `858004fa`. Delta sáu commit được mô tả đúng: chỉ capability runtime và test UBQ3, siết retry sau remote timeout không chắc chắn/terminal client error. Tuy nhiên cần cập nhật baseline và bằng chứng review chính xác trước freeze.

Đối chiếu đầy đủ F-01–F-09:

| Finding | Kết quả độc lập |
|---|---|
| F-01 | Đã sửa rõ quyền chọn default thuộc server, selector không đáng tin, alias cùng definition và authorization cho catalog/legacy. Không còn P0 trong cách diễn đạt; cấu hình/default và owner approval chưa chốt. |
| F-02 | Đã phân biệt product single Agent, public API compatibility và DIRECT; phù hợp source còn tool loop tại `direct.py:67`. Còn quyết định compatibility cho API-key principal nêu trên. |
| F-03 | Đã sửa anonymous/guest theo cấu hình; còn ngoại lệ malformed header. |
| F-04 | Phân biệt đúng refresh-token revoke với access JWT; source xác nhận logout xóa refresh hash, refresh tạo thêm token record và router vẫn trả 204 khi lỗi. Không thấy lỗi diễn đạt còn lại. |
| F-05 | **Chưa đóng:** cadence/freshness còn thiếu quyết định cụ thể. |
| F-06 | Đã ghi đúng gap silent return tại `session/runtime.py:103–111` và yêu cầu terminal HTTP/SSE. Chưa có bằng chứng runtime đã khắc phục. |
| F-07 | **Chưa đóng:** cần sửa điều kiện import/isolation của harness. |
| F-08 | Đã kiểm tra lại source và delta tại HEAD hiện tại; baseline trong tài liệu còn cũ. |
| F-09 | Đã tách DOCS-PRESENT, review/freeze và implementation/release; không tự nâng thành FROZEN hoặc xóa AE-R14 HOLD. |

Có thể giữ ba tài liệu ở **PROPOSED v0.2** để hoàn thiện. Chưa nên đóng toàn bộ F-01–F-09 hoặc freeze khi các P1 và quyết định owner còn mở. Review này chỉ dùng đọc source/Git; không chạy test, không sửa tệp, trạng thái working tree giữ nguyên.
