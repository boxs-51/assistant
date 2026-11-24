# PS-CTX-CLAIM-V2 — Thiết kế RED-first cho Personal Server
Ngày: 2026-11-22 | Trạng thái: DESIGN PROPOSED / RED CONFIRMED / NO PRODUCTION CHANGE
Workspace: E:\assistant | nhánh feature/mod01-s2-server-default-red-first | HEAD dc123e92
Quyền: thiết kế và kiểm thử RED, ENFORCED OFF, không stage/commit/merge/deploy.

## 1. Bằng chứng nguồn hiện có
Luồng: Owner Identity → SessionRepository/UoW → ContextEngine.summarize_session → Session.metadata_json.summary_v1 → ContextEngine.get_verified_compaction_summary → Provider ChatExecutionHandler._prepare_model_context → compact_model_context.

Message gốc: messages.id, session_id, role, content JSON, turn_id, sequence, timestamps. Session: user_id, metadata_json, next_message_sequence. SessionRepository.get_messages_by_session_id lấy thứ tự sequence tăng; ContextEngine._summary_digest băm toàn bộ sequence/turn_id/role/content, nhưng không gắn từng claim với từng Message. summary_facts_supported chỉ kiểm tra KEY=VALUE theo toàn nguồn, không hiểu đính chính có thứ tự thời gian hay câu tự nhiên. Prefix summary_v1 có thể còn đúng byte nguồn nhưng sai với quyết định User mới sau watermark. Không thêm bảng hay migration cho thiết kế này.

## 2. Hợp đồng bổ sung (PROPOSED, không bật)
Dùng cùng Session.metadata_json, bổ sung khóa summary_v2, không overwrite summary_v1 hoặc Message. Giữ API v1 và model/Provider cũ tương thích. Việc nâng một summary thành đầu vào cho model sau compact phải qua validator v2 (opt-in, default OFF đến khi GREEN).
- version=2, model, through_sequence, source_digest, covered_digest, validation_version, validation_state.
- claims là mảng tối đa 64 phần tử, mỗi claim có key/subject (slot có miền được hỗ trợ), value, status ACTIVE|SUPERSEDED|DISPUTED|UNVERIFIED, evidence[], supersedes_sequences[] và loại authority. Không coi confidence tự đánh giá của model là bằng chứng.
- Candidate model chỉ được trả key, value, quote, evidence_sequences và supersedes_sequences; mọi message_id, role, content_digest, span_start/end phải được server tra từ Message gốc của đúng Owner/Session sau khi kiểm tra nguồn.
- Mỗi evidence gồm {sequence, message_id, role, quote, content_digest, span_start, span_end}. quote phải là đoạn nguyên văn xác định được trong Message, với hash của content canonical; sequence/role/id lấy từ SQL, không tin id do model khai.
- Không cấp authority cho claim dựa vào assistant, tool output, quote, câu hỏi giả định hoặc nội dung lẫn trong tài liệu. Chỉ phát hành claim ACTIVE khi source trực tiếp hỗ trợ và không có correction chưa xử lý.

## 3. Luồng xác thực và sửa đổi (PROPOSED)
1. Sau khi đọc bounded canonical Message (giới hạn hiện có 5000), tạo source_digest và map sequence → Message thuộc một Session/Owner. Không tin sequence hay message_id từ Client/model trước khi đối chiếu SQL.
2. Model tạo candidate JSON schema v2, trong đó quote + sequence là con trỏ chứng cứ chứ KHÔNG phải chứng cứ đã xác minh. Kiểm tra JSON, schema, độ dài, source span, role và digest; unknown → UNVERIFIED, không commit thành summary có authority.
3. Với ngôn ngữ tự nhiên: so khớp theo slot/ontology P0 được kiểm toán (ví dụ storage.database: SQLite, PostgreSQL). Xác định polarity, assertion vs hypothesis/quotation, người nói, time/order; khi không thể kết luận đáng tin, kết quả UNKNOWN (fail-closed), không tự chọn giá trị. Không quảng cáo phát hiện mọi mâu thuẫn ngôn ngữ tự nhiên bằng regex hay model tự chứng nhận.
4. User correction: chỉ User thuộc Owner mới được đổi quyết định đã có. Nội dung phải thể hiện hành vi sửa quyết định rõ ràng; lấy sequence lớn hơn, quote chứng cứ và supersedes_sequences tham chiếu quyết định cũ hợp lệ. Claim cũ giữ trong audit với status SUPERSEDED, claim mới ACTIVE. Assistant không thể tự nâng quyết định; câu hỏi "Nếu ...", văn bản trích dẫn không phải correction.
5. Source conflict chưa được giải quyết → DISPUTED hoặc UNVERIFIED; không ép một giá trị thành ACTIVE. User correction rõ ràng → resolution SUPERSEDED → ACTIVE, không coi hai giá trị lịch sử là mâu thuẫn không thể giải quyết.
6. Trước SQL commit, khóa Session (get_by_id(..., for_update=True)), kiểm tra lại owner, digest, sequence/watermark của nguồn. Nếu đổi giữa lúc gọi Provider: rollback/no-write, trả lỗi typed, không lưu record nửa vời. Giữ nguyên transcript gốc.
7. Khi đọc/đưa vào compact: xác minh source_digest, từng evidence, authority và các Message mới HƠN through_sequence. Nếu có correction cùng slot sau watermark, summary cũ không còn là quyết định hiện hành dù prefix source hash còn đúng. Nếu query hậu watermark không liên quan, prefix vẫn dùng được.
8. Chỉ render vào model prompt những claim đã VERIFIED/ACTIVE ở thời điểm đọc; loại raw prose chưa được chứng minh hoặc gắn trạng thái unknown không khẳng định. Giữ system, User mới nhất, tool pairing; fallback sang old-turn pruning nếu không có summary hợp lệ. Không chuyển nội bộ message_id/digest vào OpenAI wire (chỉ giữ provenance server-side).

### Trạng thái validator 3 giá trị
- SUPPORTED: đúng Owner/Session/sequence, quote nằm đúng row, claim được nguồn hỗ trợ, không bị một User correction mới hơn phủ định.
- CONTRADICTED: nguồn rõ ràng khẳng định điều khác; candidate bị từ chối, không write/không replay.
- UNKNOWN: suy đoán, phủ định phức tạp, ý định mơ hồ, trích dẫn, thiếu chứng cứ, trường hợp ngoài ontology; không gắn authority, không dùng làm factual summary.

Ranh giới: semantic entailment tự do và tiếng địa phương chưa thể chứng minh bằng từ khóa. Không gọi model làm "judge" rồi tin ngay kết quả; nếu dùng independent local NLI sau này phải có benchmark calibration, threshold, provenance, rollback và không gửi private data ra ngoài.

## 4. Ví dụ receipt v2 (định dạng đề xuất, không phải schema đã triển khai)

```json
{
  "summary_v2": {
    "version": 2,
    "model": "selected-summary-model",
    "validation_state": "SUPPORTED",
    "validation_version": "ctx-claims-v2.1",
    "through_sequence": 4,
    "source_digest": "<canonical SHA256>",
    "covered_digest": "<canonical SHA256>",
    "claims": [
      {
        "key": "storage.database",
        "value": "PostgreSQL",
        "status": "ACTIVE",
        "evidence": [
          {
            "sequence": 3,
            "message_id": "<SQL-owned row ID>",
            "role": "user",
            "quote": "Tôi đính chính: bỏ SQLite, từ giờ hãy dùng PostgreSQL.",
            "content_digest": "<SQL-row SHA256>"
          }
        ],
        "supersedes_sequences": [1]
      }
    ]
  }
}
```

## 5. Kế hoạch nghiệm thu GREEN tiếp theo (chưa được kích hoạt)
A. Parser contract: tối đa 64 claims × tối đa 8 evidence/claim, reject model-supplied id; server làm nguồn canonical, không đặt trust ở JSON từ LLM. Không duplicate hàm băm đã có.
B. Evidence validator thuần, có ba giá trị và bộ slot từ vựng giới hạn, bắt đầu với quyết định lưu trữ/cấu hình server. Tests phải chứng minh quote đúng, role đúng, seq tồn tại, id do SQL gắn, mâu thuẫn có chứng cứ. Chưa hỗ trợ ý nghĩa tự do phải trả UNKNOWN.
C. Correction resolver trên chronology: xử lý User explicit correction, supersedes; câu trích dẫn/giả định và lời Assistant không đổi authority; kiểm tra appended Message sau watermark để tránh quảng bá quyết định cũ.
D. ContextEngine tích hợp chọn v2 khi feature opt-in, lưu vào metadata_json sau SQL revalidation một giao dịch; v1 mặc định không thay đổi, không migrate. Nếu validator fail: no-write hoặc UNVERIFIED và DIRECT Chat chỉ old-turn compact.
E. Acceptance: RED hiện tại thành GREEN, hai baseline PASS giữ nguyên, test tích hợp SQLite isolated owner/restart/replay/correction/delete/edit, HTTP DIRECT+SSE với Mock, Provider converter không có provenance leak, không mất canonical Message. Không dùng data/secret thật.
F. Chỉ sau đó chạy QA với model thật được Owner cho phép, chấm factual recall, contradiction, ambiguous correction, source attribution và latency; không gọi API ra ngoài khi chưa có quyền.

### Rủi ro và rollback
- **Bảo mật:** model có thể giả mạo sequence/quote; chỉ server SQL cấp id, role và digest, quote phải khớp thật. User text có thể chứa prompt injection; không nâng thành system.
- **Nhận thức:** từ vựng khép kín không chứng minh đúng mọi câu văn; tuyệt đối không đánh dấu UNKNOWN là SUPPORTED.
- **Dữ liệu:** metadata_json có thể lớn, cần giới hạn kích thước/chunk; immutable Message không thay đổi, old summary_v1 có thể rollback bằng feature flag OFF.
- **Race:** User correction đến khi đang chạy model: revalidate dưới lock trước commit; lúc đọc compact phải kiểm tra hậu watermark hoặc fail closed.
- **Hiệu năng:** validation O(messages + claim_evidence) theo chỉ mục sequence; không thêm vòng compact O(n²). Không mở rộng multi-tenant hay auto Memory promotion.
- **Tương thích:** giữ nguyên legacy API/Owner auth/ENFORCED OFF. Không main/merge/deploy.

## 6. Chứng cứ RED, kiểm thử đối chứng
Test-only mới: se/tests/transport/test_ps_ctx_claim_evidence_v2_red.py. Lần chạy cuối: **10 FAILED, 2 PASSED**, exit 1 đúng RED-first. Hai PASS là hợp đồng v1 không bị phá và câu hỏi mới không liên quan không vô hiệu hóa prefix.
RED bao gồm:
1. Thiếu summary_v2, claim evidence sequence→message_id/content_digest.
2. Model khai sequence không có trong SQL nhưng vẫn được lưu.
3. Tuyên bố tự nhiên "đã chọn PostgreSQL" trái với User "Tôi chọn SQLite" mà digest vẫn hợp lệ.
4. Không có supersedes và claim ACTIVE khi User đính chính chọn PostgreSQL sau SQLite.
5. Assistant tự đổi quyền quyết định User.
6. Câu hỏi giả định, câu trích dẫn bị tưởng thành ý định sửa quyết định (2 trường hợp).
7. Correction không tham chiếu evidence quyết định cũ.
8. Model tự khai message_id thuộc phiên khác.
9. Prefix summary_v1 vẫn được tái sử dụng khi có User correction mới sau watermark.

Test hiện có (không chọn RED mới): se/tests/transport/test_ps_summary_fact_source_red.py, test_ps_verified_summary_source_red.py, test_ps_session_summary_owner_red.py, test_ps_context_compact_red.py → **20 PASSED**, exit 0, 7.46s. Không chạy PostgreSQL hoặc External Provider. Proof này không phải GREEN của summary_v2.

## 7. Kết luận và quyền
DESIGN_PROPOSED / RED_FIRST_READY. Không production implementation; chưa thể tuyên bố hỗ trợ claim-evidence hay nhận biết mọi mâu thuẫn ngôn ngữ tự nhiên. Chỉ tạo test và checkpoint; giữ nguyên toàn bộ dirty diff và tài liệu cũ; không stage/commit/merge/push/deploy; ENFORCED OFF. Pha GREEN cần quyền production được issue/canonical gate cấp, theo kế hoạch trong mục 5, không tự động kích hoạt.
