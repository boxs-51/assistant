# AOS-2 — Codex Delta Review CR-01…CR-05 (2026-10-29)

| Field | Evidence |
| --- | --- |
| Review ID | AOS-2-CODEX-DELTA-002 |
| Review type | Separate Codex CLI process, `0.164.0`, `exec --ephemeral --sandbox read-only` |
| Review thread | `01a18639-bc91-7a60-b211-73b8267130ab` |
| Source HEAD | local `main` = `origin/main` = `858004fae17732f3b388383c28146c12b36ecdb9` (remote-tracking reference, no fetch in review) |
| ADR-001 input SHA-256 | `60cf5570465e8934bb505426bae7cf1a65f0995c86c18d69a93c4a8a244d8e82` |
| ADR-002 input SHA-256 | `f1c35422f83f714ae8bcfa882af456986320069b92959559436c0807f60f9feb` |
| Project index input SHA-256 | `0a5989263d78dc87bba421b7e2b7f55f9df65df503086a6fed6100921f925d7a` |
| Previous independent review | [AOS-2 Codex review before CR fixes](AOS_2_CODEX_REVIEW_20261029.md) |
| Raw CLI output | `artifacts/AOS2_CR_DELTA_CODEX_REVIEW_20261029.txt` (local ignored artifact); SHA-256 `a0f29b796921086f544863c2477c598573e08f295656a6ddb92ec48341babbdf` |
| Findings | CR-01/03/04/05 `RESOLVED_IN_DESIGN`; CR-02 `OWNER_DECISION_REQUIRED` |
| Verdict | **HOLD / REVISE — NOT FROZEN; implementation and release unverified** |
| Modification scope | This file only records review; reviewer did not edit production source, tests, or the input ADRs |

The content below reproduces the Codex review findings; absolute Windows source links are converted to repository-relative Markdown links and original trailing spacing is normalized. This is independent review evidence, **not** authority to freeze, merge, deploy, or redesign Auth/Provider/Memory.

---

**Quyết định: HOLD/REVISE — CR-02 còn cần quyết định về race giữa kiểm tra quyền và dispatch.** Bốn correction còn lại đã giải quyết vấn đề thiết kế được nêu trong báo cáo trước. Không phát hiện mâu thuẫn thiết kế mới đủ bằng chứng để gán P0/P1/P2.

Review chỉ xét CR-01…CR-05, đối chiếu [báo cáo trước](../../docs/agent_platform/AOS_2_CODEX_REVIEW_20261029.md#L23), ba tài liệu hiện tại và nguồn liên quan; không mở lại toàn bộ F-01…F-09.

**Bằng chứng baseline**

- Xác minh trực tiếp: `HEAD = main = origin/main = 858004fae17732f3b388383c28146c12b36ecdb9`. `origin/main` ở đây là remote-tracking ref cục bộ; không fetch.
- Ba tài liệu được review đều **untracked**: kết luận áp dụng cho nội dung working tree đã đọc, đối chiếu nguồn tại SHA trên.
- `git diff HEAD -- se/src cl/src` không có thay đổi. Delta từ `9729097740817e6194acfad9e247ebe998679f8e` gồm sáu commit, chỉ thay đổi Capability runtime và test UBQ3 như tài liệu mô tả.
- Working tree có sẵn README sửa đổi và các tài liệu staged rename; không can thiệp. Trạng thái Git đầu/cuối giống nhau. Không sửa tệp, cài công cụ hay chạy test.

| Correction | Kết quả | Nhận định |
|---|---|---|
| CR-01 | **RESOLVED_IN_DESIGN** | Chính sách principal và compatibility đã rõ |
| CR-02 | **OWNER_DECISION_REQUIRED** | Cadence/freshness đã rõ; semantics của dispatch-time race chưa chốt |
| CR-03 | **RESOLVED_IN_DESIGN** | Harness phù hợp dependency hiện hữu |
| CR-04 | **RESOLVED_IN_DESIGN** | AS-IS/TARGET, approval boundary và test matrix đã phân biệt |
| CR-05 | **RESOLVED_IN_DESIGN** | Baseline chính xác; còn ghi chú metadata không chặn |

**CR-01 — API key không có user owner**

Finding cũ yêu cầu quyết định rõ admission thay vì ngầm suy ra owner. Nguồn hiện tại xác nhận `Identity.user_id` mặc định `None`; cả [admin key](../../se/src/transport/gateway/authentication/services/api_key_service.py#L158) và [standard key](../../se/src/transport/gateway/authentication/services/api_key_service.py#L206) đều không gán trường này.

[ADR-002:60](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L60) và [ADR-001:78](../../docs/agent_platform/AOS_2_SINGLE_SERVER_OWNED_AGENT_ARCHITECTURE_PROPOSED.md#L78) nay yêu cầu owner-scoped Agent Core từ chối trước context/LLM/tool; cấm thay `user_id` bằng org/application/key ID hoặc `organization.owner_id`. Non-Agent endpoint tiếp tục theo hợp đồng authorization riêng. AUTH-05 và X-10 có oracle tương ứng.

Nguồn đang dùng `organization.owner_id` để phân giải **permissions của key** không đồng nghĩa đã cấp **user owner cho Identity**. Tài liệu sửa phân biệt đúng hai việc này. Owner approval cho thay đổi admission vẫn cần trước cutover; đó không phải mâu thuẫn còn lại trong đề xuất.

**CR-02 — Fresh grants trước mọi privileged dispatch**

Finding cũ về cadence, TTL và snapshot đã được sửa đáng kể. [ADR-002:117–119](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L117) quy định:

- Lookup authoritative từ trạng thái persisted trước **mỗi dispatch**, kể cả tool liên tiếp không reconnect.
- Kiểm tra lại sau queue delay, resume/reconnect; xét effective permissions, owner binding và API-key status.
- Không dùng positive TTL/cache xuyên invocation; lookup lỗi hoặc deny thì chặn effect mới.
- Giữ kết quả đã commit, không replay effect không chắc chắn.

CORE-04/X-05 có oracle revoke giữa A/B và lookup failure. Điều này khắc phục đúng thiếu sót trước: [policy hiện tại](../../se/src/runtimes/agent/adapters/policy.py#L48) và [AuthorizationService](../../se/src/application/policy/authorization.py#L36) vẫn đánh giá Identity truyền vào, không chứng minh lookup persisted mới.

**Phần còn thiếu là quyết định semantics, không chỉ thiếu implementation:** dòng 118 vẫn giao owner quyết định “how a dispatch-time race is handled before freeze”.

Trigger cụ thể: lookup cho phép ở T1 → revoke commit ở T2 → dispatch ở T3. Văn bản chưa chốt invocation được phép tiếp tục theo quyết định T1 hay phải bị chặn tại T3; cũng chưa có oracle cho interleaving này. “Immediately before” và “không cache” chưa tự xác định thứ tự hiệu lực giữa revoke và dispatch.

Auth/Capability/AE cần chốt điểm quyết định authorization có hiệu lực và kết quả kỳ vọng cho race trên, kể cả từng retry/dispatch attempt. Vì chưa có quyết định này, **không đóng hoàn toàn CR-02 hoặc freeze hợp đồng**. Không gán thêm P1: đây là quyết định còn mở được tài liệu công khai thừa nhận, chưa phải hai yêu cầu thiết kế đã chốt nhưng mâu thuẫn nhau.

**CR-03 — Auth-only harness thực tế**

Finding cũ cấm import AE trong khi JWT authenticator import UoW có repository AE. [ADR-002:152](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L152) đã bỏ điều kiện bất khả thi đó:

- Minimal FastAPI, real middleware/manager/authenticator, container Auth tối thiểu và DB cô lập.
- Cho phép shared imports và passive repository construction.
- Spy/assert **zero AE/Capability reads/writes**, zero runtime startup/execution và tool dispatch.

Điều này khớp [UoW:17](../../se/src/infrastructure/storage/core/unit_of_work.py#L17), [UoW:82](../../se/src/infrastructure/storage/core/unit_of_work.py#L82): module import repository và `__aenter__` tạo object. Constructor của hai repository chỉ giữ session. AUTH-10 và CI lane đã dùng cùng ranh giới kiểm chứng. Thiết kế harness khả thi qua kiểm tra tĩnh; chưa có bằng chứng harness chạy thành công.

**CR-04 — `Authorization: Bearer`, Auth disabled**

Nguồn xác nhận [manager:49](../../se/src/transport/gateway/authentication/manager.py#L49) chỉ nhận prefix `"Bearer "` hoặc guest cookie. Header đúng bằng `Bearer`, không cookie, khiến [middleware:53](../../se/src/transport/gateway/authentication/middleware.py#L53) tạo guest khi Auth disabled.

[ADR-002:108](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L108), AUTH-07 và X-01 nay tách đúng:

- **AS-IS:** trường hợp trên có thể cấp guest.
- **TARGET:** nonempty malformed/unsupported Authorization bị `401`, không cấp guest.
- TARGET cần Auth-owner approval riêng; test AS-IS không được tính là TARGET PASS.

Approval còn pending đã được ghi đúng; correction không giả nhận thay đổi runtime.

**CR-05 — SHA và metadata**

Baseline hai ADR và [Index:8](../../docs/PROJECT_DOCUMENTATION_INDEX.md#L8) khớp SHA xác minh trực tiếp. Index cũng phân biệt báo cáo HOLD trước correction, review lại và owner sign-off pending; không tự nâng thành FROZEN/release approval.

Có ghi chú metadata **không chặn**: [ADR-002:330](../../docs/agent_platform/AOS_2_AUTH_AGENT_CORE_BOUNDARY_AND_TEST_PLAN_PROPOSED.md#L330) còn “no local checkout”, ADR-001:198 còn cách diễn đạt tương tự. Trong ngữ cảnh delta trước pull, có thể hiểu là bằng chứng lịch sử; nên ghi rõ mốc lịch sử để tránh đọc nhầm với baseline hiện tại. Không làm sai SHA hoặc thay đổi quyết định thiết kế.

**Architecture assessment:** Trong phạm vi delta, hướng sửa nhất quán: Auth xác lập principal; Core kiểm tra owner admission; Capability/Auth giữ authority về grants. Không thêm token parser, permission store hoặc Agent engine. Điểm còn mở tập trung ở semantics revoke/dispatch của CR-02.

**Project structure assessment:** Ranh giới logical contexts và minimal harness phù hợp cấu trúc hiện tại có shared UoW. Không cần tái cấu trúc package để chứng minh Auth không thực hiện AE operations. Index giữ đúng vai trò navigation và trạng thái proposal.

**Tối ưu không chặn:** đồng bộ các dòng ledger lịch sử nêu trên; ngoài ra **NO_RECOMMENDATION** trong phạm vi delta.

**Triển khai/kiểm thử: UNVERIFIED trong review này.** HOLD/REVISE chỉ yêu cầu chốt phần race của CR-02 trước khi chấp nhận hoàn chỉnh thiết kế. Không kết luận implementation-ready hoặc release-ready; owner approval, kiểm thử mục tiêu và AE-R14 HOLD vẫn là các gate riêng.
