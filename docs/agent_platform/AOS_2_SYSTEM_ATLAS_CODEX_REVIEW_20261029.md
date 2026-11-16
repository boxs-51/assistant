# AOS-2 System Atlas — Codex Independent Design Review (2026-10-29)

| Field | Evidence |
| --- | --- |
| Review ID | AOS2-ATLAS-CODEX-001 |
| Reviewer run | External Codex CLI, separate ephemeral read-only process, thread `01a18672-e4d1-7f52-9077-128ed79c47aa` |
| Reviewed code HEAD | `858004fae17732f3b388383c28146c12b36ecdb9` |
| Reviewed artifacts | Atlas, Cross-System Matrix, 11 subsystem dossiers and navigation indexes (working tree drafts, pre-P2-fix snapshot) |
| Original raw report | `artifacts/AOS2_SYSTEM_ATLAS_CODEX_REVIEW_RAW.txt` (ignored local file; SHA-256 `e7dc615d682c164b2552c3cb03a566bb5c3ecdb4bbbe27e0bce3063476b3379e`) |
| Verdict at reviewed snapshot | **REVISE — 0 P0 / 0 P1 / 1 P2** |
| Finding | Wrong CTX-F6 owner mapping for Agent-private Memory in SYS-06; correct owner is CTX-F5, with CTX-F5-3L boundary and AIC-0-P1 identity prerequisite |
| Review limitations | Static source/doc review; no runtime tests or owner approval; no production certification |
| Follow-up state | **P2 text corrected** in SYS-06 (SHA-256 `c1f9b9fc83df0972a21dc7d71bb66201c590901261f41361830cb0492a78e197`); static owner-link check completed. Separate Codex delta retry **BLOCKED by CLI usage limit**; no independent post-fix PASS claimed |

The report below preserves the original independent findings as historical evidence. Absolute Windows links have been normalized to repository-relative links. **Do not interpret this original REVISE as a review of the amended SYS-06.**

---

**REVISE — 0 P0, 0 P1, 1 P2.** Review chỉ đọc trên source HEAD `858004fae17732f3b388383c28146c12b36ecdb9` và các bản nháp trong working tree; không sửa tệp, Git, tests hay settings.

**Đánh giá kiến trúc: REVISE**

1. **P2 — Gán sai stage chủ quản cho Agent-private Memory.**
   Vị trí: [AOS2_SYS_06_CONTEXT_MEMORY.md:29](../../docs/agent_platform/systems/AOS2_SYS_06_CONTEXT_MEMORY.md#L29), ô authority ghi `Future CTX-F6/AIC owner`.

   [Roadmap chủ quản:61](../../docs/context_future/CTX_USER_AGENT_MEMORY_SCOPE_ROADMAP.md#L61) phân Agent-private Memory scope/binding cho **CTX-F5**; CTX-F6 phụ trách personalization facts. [Hợp đồng CTX-F5-3L:35](../../docs/context_future/CTX_F5_3L_AGENT_PRIVATE_MEMORY_AUTHORITY_BOUNDARY_CONTRACT_7332AF46.md#L35) đã xác định boundary nhưng **không cấp production authority**; [dòng 46](../../docs/context_future/CTX_F5_3L_AGENT_PRIVATE_MEMORY_AUTHORITY_BOUNDARY_CONTRACT_7332AF46.md#L46) xác định AIC-0-P1 là dependency về identity. Dòng hiện tại có thể dẫn handoff/release gate sang sai stage.

   **Sửa tối thiểu:** đổi authority thành `CTX Issue #15 / CTX-F5; AGENT_PRIVATE boundary: CTX-F5-3L-C0; AIC-0-P1 identity prerequisite`, giữ rõ **NOT RELEASED** và thêm liên kết hợp đồng.
   **Độ tin cậy: cao.**

Các boundary trọng yếu còn lại nhất quán trong phần đã đối chiếu:

- **AS_IS:** quota owner của standard API key có thể được resolve qua dữ liệu server; điều này không cấp quyền owner-scoped Agent Core.
- **PROPOSED:** CR-02 yêu cầu admission `L` được serialize với revoke `R`; `R < L` deny, còn attempt đã admitted với `L < R` có thể gây remote effect sau `R`. Tài liệu không nhận cơ chế này đã implemented.
- **RESERVED / chưa có production authority:** Agent-private Memory, CAS Agent grants, AIC/AAT/TBO. AIC-0-R0 hiện có contract/evidence authority riêng, không phải runtime release.
- Không thấy mâu thuẫn trọng yếu khác giữa Atlas và dossiers. Cross-system negative/fault tests và rollback invariants đã được mô tả; SYS-10 `OPS-08` có oracle rollback không lặp hoặc xóa remote effects.

**Đánh giá cấu trúc tài liệu: PASS_DOCS trong phạm vi điều hướng**

Atlas → matrix → 11 dossiers tạo đường đọc rõ, giữ ownership ở subsystem gốc và phân biệt proposal với release evidence. Không phát hiện broken local link hoặc source/test path đầy đủ không tồn tại trong kiểm tra tĩnh.

**Bằng chứng kiểm tra giới hạn**

- Đọc 11 dossiers, Atlas, matrix và indexes; đối chiếu chọn lọc source và owner contracts.
- Kiểm tra **149 local links: 0 đích thiếu**; **60 lượt tham chiếu source/test path đầy đủ: 0 đích thiếu**.
- Kiểm kê **34 case IDs trong cross-system matrix + 87 trong dossiers**; không trùng ID trong từng tài liệu.
- Không chạy application tests, SQL races, HTTP/SSE/WS hay Windows host E2E. Các hành vi runtime đó vẫn **UNVERIFIED**.

**Freeze/cutover: HOLD.** Finding P2 cần sửa trước khi chốt bộ docs; owner approvals và implementation evidence vẫn là gate riêng. [AE-R14:25](../../docs/agent_execution_r14/R14_E_FINAL_PRODUCTION_EXIT_EVIDENCE_9D9A6F20.md#L25) tiếp tục ghi `R14_E_FINAL_EXIT=HOLD`, `PRODUCTION_AUTHORITY=NONE`.
